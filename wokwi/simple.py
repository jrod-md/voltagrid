# Copyright (c) 2016-2023 MicroPython contributors
# Released under the MIT License: https://opensource.org/licenses/MIT

import socket
import ssl
import struct


class MQTTException(Exception):
    pass


class MQTTClient:
    def __init__(
        self,
        client_id,
        server,
        port=0,
        user=None,
        password=None,
        keepalive=0,
        ssl_enabled=False,
        ssl_params=None,
    ):
        self.client_id = client_id
        self.server = server
        self.port = port or (8883 if ssl_enabled else 1883)
        self.user = user
        self.password = password
        self.keepalive = keepalive
        self.ssl_enabled = ssl_enabled
        self.ssl_params = ssl_params or {}
        self.sock = None
        self.cb = None
        self._pid = 0
        self.lw_topic = None
        self.lw_msg = None
        self.lw_retain = False
        self.lw_qos = 0

    def set_last_will(self, topic, msg, retain=False, qos=0):
        # "Testamento": el broker lo publica solo si el Pico se desconecta sin avisar.
        self.lw_topic = topic
        self.lw_msg = msg
        self.lw_retain = retain
        self.lw_qos = qos

    def _next_pid(self):
        self._pid = self._pid % 65535 + 1
        return self._pid

    def _encode_len(self, length):
        result = bytearray()
        while True:
            digit = length & 0x7F
            length >>= 7
            if length:
                digit |= 0x80
            result.append(digit)
            if not length:
                return bytes(result)

    def _encode_string(self, value):
        if isinstance(value, str):
            value = value.encode()
        return struct.pack("!H", len(value)) + value

    def _send_packet(self, packet):
        packet[1:2] = self._encode_len(len(packet) - 2)
        self.sock.send(bytes(packet))

    def _read_byte(self):
        value = self.sock.recv(1)
        if not value:
            raise MQTTException("Conexión MQTT cerrada")
        return value[0]

    def _read_packet(self, header=None):
        if header is None:
            header = self._read_byte()
        multiplier = 1
        length = 0
        while True:
            digit = self._read_byte()
            length += (digit & 0x7F) * multiplier
            if not digit & 0x80:
                break
            multiplier *= 128
        data = bytearray()
        while len(data) < length:
            chunk = self.sock.recv(length - len(data))
            if not chunk:
                raise MQTTException("Conexión MQTT cerrada")
            data.extend(chunk)
        return header, bytes(data)

    def _handle_packet(self, header, data):
        packet_type = header & 0xF0
        if packet_type == 0x30:
            topic_len = (data[0] << 8) | data[1]
            topic = bytes(data[2 : 2 + topic_len])
            index = 2 + topic_len
            qos = (header >> 1) & 0x03
            if qos:
                packet_id = (data[index] << 8) | data[index + 1]
                index += 2
                if qos == 1:
                    self._send_packet(
                        bytearray([0x40, 0x00]) + struct.pack("!H", packet_id)
                    )
            message = bytes(data[index:])
            if self.cb is not None:
                self.cb(topic, message)

    def set_callback(self, callback):
        self.cb = callback

    def _abrir_socket(self):
        # MicroPython no implementa socket.create_connection; CPython sí.
        crear = getattr(socket, "create_connection", None)
        if crear is not None:
            return crear((self.server, self.port))
        addr = socket.getaddrinfo(self.server, self.port)[0][-1]
        sock = socket.socket()
        # Sin timeout, un saludo TLS que no responde deja al Pico colgado para siempre.
        sock.settimeout(30)
        sock.connect(addr)
        return sock

    def connect(self):
        plain_socket = self._abrir_socket()
        if self.ssl_enabled:
            try:
                self.sock = ssl.wrap_socket(
                    plain_socket, server_hostname=self.server, **self.ssl_params
                )
            except TypeError:
                self.sock = ssl.wrap_socket(plain_socket)
        else:
            self.sock = plain_socket

        flags = 0x02
        if self.lw_topic is not None:
            flags |= 0x04 | (self.lw_qos << 3) | (0x20 if self.lw_retain else 0)
        if self.user is not None:
            flags |= 0x80
        if self.password is not None:
            flags |= 0x40

        packet = bytearray([0x10, 0])
        packet.extend(self._encode_string("MQTT"))
        packet.extend(bytes([4, flags]))
        packet.extend(struct.pack("!H", self.keepalive))
        packet.extend(self._encode_string(self.client_id))
        if self.lw_topic is not None:
            packet.extend(self._encode_string(self.lw_topic))
            packet.extend(self._encode_string(self.lw_msg))
        if self.user is not None:
            packet.extend(self._encode_string(self.user))
        if self.password is not None:
            packet.extend(self._encode_string(self.password))
        self._send_packet(packet)

        header, data = self._read_packet()
        if header != 0x20 or len(data) < 2 or data[1] != 0:
            raise MQTTException("CONNACK rechazado: %r" % (data,))

    def subscribe(self, topics, qos=0):
        if isinstance(topics, (str, bytes)):
            topics = [(topics, qos)]
        packet = bytearray([0x82, 0])
        packet.extend(struct.pack("!H", self._next_pid()))
        for topic, topic_qos in topics:
            packet.extend(self._encode_string(topic))
            packet.append(topic_qos)
        self._send_packet(packet)
        while True:
            header, _ = self._read_packet()
            if header == 0x90:
                return

    def publish(self, topic, message, retain=False, qos=0):
        if isinstance(message, str):
            message = message.encode()
        packet = bytearray([0x30, 0])
        packet.extend(self._encode_string(topic))
        packet_id = 0
        if qos:
            packet_id = self._next_pid()
            packet.extend(struct.pack("!H", packet_id))
        packet.extend(message)
        packet[0] |= (qos << 1) | (1 if retain else 0)
        self._send_packet(packet)
        return packet_id

    def check_msg(self):
        if self.sock is None:
            raise MQTTException("Cliente MQTT no conectado")
        self.sock.setblocking(False)
        try:
            primero = self.sock.recv(1)
        except OSError:
            primero = None
        finally:
            self.sock.setblocking(True)
        # Un socket TLS no bloqueante de MicroPython devuelve None si no hay datos;
        # solo b"" significa que el broker cerró la conexión.
        if primero is None:
            return
        if not primero:
            raise MQTTException("Conexión MQTT cerrada")
        header, data = self._read_packet(primero[0])
        self._handle_packet(header, data)

    def wait_msg(self):
        if self.sock is None:
            raise MQTTException("Cliente MQTT no conectado")
        self.sock.setblocking(True)
        header, data = self._read_packet()
        self._handle_packet(header, data)

    def ping(self):
        self._send_packet(bytearray([0xC0, 0x00]))

    def disconnect(self):
        if self.sock is not None:
            try:
                self._send_packet(bytearray([0xE0, 0x00]))
            finally:
                self.sock.close()
                self.sock = None
