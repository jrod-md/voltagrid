// VoltaGrid — panel web en vivo. Lee la API del puente y escucha /api/stream (Server-Sent Events).
"use strict";

const BATERIA_KWH = 60;          // igual que wokwi/logica.py
const $ = (id) => document.getElementById(id);
const fmt = (n, d = 1) => (Number.isFinite(n) ? n.toFixed(d) : "—");

const TEXTO_ESTADO = { NORMAL: "Normal", LIMITADO: "Limitado", EMERGENCIA: "Emergencia", FALLA: "Falla" };
const TEXTO_BAHIA = { LIBRE: "Libre", CARGANDO: "Cargando", PAUSADA: "En pausa", COMPLETA: "Carga completa", ESPERANDO: "Esperando potencia", DETENIDA: "Detenida" };

const estado = {
  telemetria: null,
  online: null,
  ultimoDato: 0,
  ventanaMin: 15,
  puntos: [],                    // historial para el gráfico (ordenado por ts)
  comandos: new Map(),           // id -> {texto, estado, t0}
};

// ---------- utilidades ----------
async function api(ruta, opciones) {
  const r = await fetch(ruta, opciones);
  const datos = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(datos.error || `HTTP ${r.status}`);
  return datos;
}

function hora(ts) {
  return new Date(ts * 1000).toLocaleTimeString("es-PA", { hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false });
}

function toast(texto, tipo = "") {
  const el = document.createElement("div");
  el.className = `toast ${tipo ? "toast--" + tipo : ""}`;
  el.textContent = texto;
  $("toasts").appendChild(el);
  setTimeout(() => el.remove(), 4200);
}

function duracionTexto(horas) {
  if (!Number.isFinite(horas) || horas <= 0) return "—";
  const min = Math.round(horas * 60);
  if (min < 60) return `${min} min`;
  return `${Math.floor(min / 60)} h ${String(min % 60).padStart(2, "0")} min`;
}

// ---------- telemetría en vivo ----------
function pintarTelemetria(t) {
  estado.telemetria = t;
  estado.ultimoDato = Date.now();

  // Cabecera
  const est = t.est;
  const chip = $("chip-estado");
  chip.textContent = TEXTO_ESTADO[est] || est;
  chip.className = `estado estado--${est.toLowerCase()}`;
  $("chip-modo").textContent = t.modo === "solar" ? "Solo solar" : "Modo normal";
  $("chip-modo").classList.toggle("pill--solar", t.modo === "solar");
  $("banner-emergencia").hidden = est !== "EMERGENCIA";
  $("banner-falla").hidden = est !== "FALLA";
  if (est === "FALLA") $("banner-falla-texto").textContent = `El cargador llegó a ${fmt(t.temp, 0)} °C y se apagó para protegerse. Vuelve solo al enfriarse.`;

  // Reparto: cuánto de lo entregado viene del sol y cuánto de la red
  const solarCarros = Math.min(t.sol, t.total);
  const redCarros = Math.max(0, t.total - solarCarros);
  const redTotal = redCarros + t.edif;
  const libre = Math.max(0, t.disp - t.total);

  $("v-sol").textContent = fmt(t.sol);
  $("v-red").textContent = fmt(redTotal);
  $("v-lim").textContent = fmt(t.lim, t.lim % 1 ? 1 : 0);
  $("v-edif").textContent = fmt(t.edif);
  $("v-total").textContent = fmt(t.total);
  $("v-disp").textContent = fmt(t.disp);

  // Sol más o menos lleno según la producción
  $("sol-icono").style.setProperty("--sol", 0.15 + 0.85 * Math.min(1, t.sol / 6));

  // Barra de reparto (base = disponible, nunca más que eso)
  const base = Math.max(t.disp, t.total, 0.1);
  // Los segmentos se recortan en vez de estirarse para que los puntos no se deformen
  const fin = (kw) => `inset(0 ${(100 - (kw / base) * 100).toFixed(2)}% 0 0)`;
  $("seg-sol").style.clipPath = fin(solarCarros);
  $("seg-red").style.clipPath = fin(solarCarros + redCarros);
  $("barra-presupuesto").setAttribute("aria-label", `De ${fmt(t.disp)} kW disponibles: ${fmt(solarCarros)} solares y ${fmt(redCarros)} de la red en uso, ${fmt(libre)} sin usar`);
  for (const [id, kw] of [["b-sol", solarCarros], ["b-red", redCarros], ["b-libre", libre]]) {
    $(id).style.width = `${(kw / base) * 100}%`;
    $(id).classList.toggle("corto", (kw / base) * $("barra-presupuesto").clientWidth < 110);
  }
  $("l-sol").textContent = fmt(solarCarros);
  $("l-red").textContent = fmt(redCarros);
  $("l-libre").textContent = fmt(libre);

  pintarBahia("A", t.A);
  pintarBahia("B", t.B);

  // Controles reflejan el estado real del Pico
  if (document.activeElement !== $("limite")) {
    $("limite").value = t.lim;
    $("limite-val").textContent = fmt(t.lim, t.lim % 1 ? 1 : 0);
  }
  $("modo-solar").setAttribute("aria-checked", String(t.modo === "solar"));
  $("nota-actualizado").textContent = `actualizado ${hora(t.ts)}`;
}

function plantillaBahia(n) {
  return `<article class="bahia libre" id="card-${n}">
    <header class="bahia__cabeza">
      <div class="soc"><span id="soc-${n}">--</span><small>%</small></div>
      <div><h2>Bahía ${n}</h2><span class="tag" id="st-${n}">Libre</span></div>
      <button class="btn" id="pausa-${n}" data-cmd="pausar" data-bahia="${n}" disabled>Pausar</button>
    </header>
    <div class="cochera">
      <div class="carro" id="carro-${n}" role="img" aria-label="Bahía ${n}">
        <div class="carro__halo"></div>
        <div class="carro__sombra"></div>
        <img src="img/carro.webp" alt="" width="1012" height="378">
        <div class="carro__carga"></div>
        <div class="carro__brillo"></div>
        <div class="toma"><i class="toma__cable"></i><span class="toma__boton"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M13 4 6 14h5l-1 6 8-10h-5z"/></svg><b><span id="kw-${n}">0.0</span> kW</b></span></div>
        <div class="regla" aria-hidden="true"><i></i></div>
      </div>
    </div>
    <dl class="datos">
      <div><dt>Esta sesión</dt><dd><span id="kwh-${n}">0.0</span> kWh</dd></div>
      <div><dt>De origen solar</dt><dd><span id="pct-${n}">0</span> %</dd></div>
      <div><dt>Lleno en</dt><dd id="eta-${n}">—</dd></div>
    </dl>
  </article>`;
}
$("bahias").innerHTML = plantillaBahia("A") + plantillaBahia("B");

function pintarBahia(nombre, b) {
  const st = b.st;
  const conectado = b.on === 1;
  const cargando = st === "CARGANDO";
  $(`st-${nombre}`).textContent = TEXTO_BAHIA[st] || st;
  $(`st-${nombre}`).className = `tag tag--${st.toLowerCase()}`;
  $(`soc-${nombre}`).textContent = conectado ? Math.floor(b.soc) : "--";
  $(`carro-${nombre}`).style.setProperty("--p", conectado ? b.soc : 0);
  $(`carro-${nombre}`).setAttribute("aria-label", conectado ? `Batería de la bahía ${nombre} al ${Math.floor(b.soc)} %` : `Bahía ${nombre} sin carro`);
  $(`kw-${nombre}`).textContent = fmt(b.kw);
  $(`kwh-${nombre}`).textContent = fmt(b.kwh || 0, 1);
  $(`pct-${nombre}`).textContent = b.kwh > 0 ? Math.round((b.kws / b.kwh) * 100) : 0;
  // Tiempo real que tardaría un carro de 60 kWh con la potencia actual
  const horas = cargando ? ((100 - b.soc) / 100) * BATERIA_KWH / b.kw : NaN;
  $(`eta-${nombre}`).textContent = st === "COMPLETA" ? "listo" : duracionTexto(horas);

  const card = $(`card-${nombre}`);
  card.className = `bahia ${conectado ? st.toLowerCase() : "libre"}`;
  // Más potencia = flujo más rápido
  card.style.setProperty("--vel", `${Math.max(0.35, 1.8 - b.kw * 0.18)}s`);

  const boton = $(`pausa-${nombre}`);
  const pausada = st === "PAUSADA";
  boton.dataset.cmd = pausada ? "reanudar" : "pausar";
  boton.textContent = pausada ? "Reanudar" : "Pausar";
  boton.disabled = !(pausada || cargando || st === "ESPERANDO");
}

function pintarOnline(online) {
  estado.online = online;
  const pill = $("pill-pico");
  pill.classList.toggle("ok", online === true);
  pill.classList.toggle("mal", online === false);
  pill.querySelector("span").textContent = online === false ? "Pico sin conexión" : "Pico W en línea";
  $("banner-offline").hidden = online !== false;
}

// ---------- KPIs y sesiones ----------
async function cargarResumen() {
  try {
    const r = await api("/api/resumen");
    $("k-kwh").textContent = fmt(r.kwh, 1);
    $("k-pct").textContent = Math.round(r.pct_solar);
    $("k-co2").textContent = fmt(r.co2_kg, 1);
    $("k-ahorro").textContent = fmt(r.ahorro, 2);
  } catch (e) { /* el puente puede estar reiniciando */ }
}

async function cargarSesiones() {
  try {
    const { sesiones } = await api("/api/sesiones?limite=8");
    const cuerpo = $("sesiones");
    if (!sesiones.length) return;
    cuerpo.innerHTML = "";
    for (const s of sesiones) {
      const pct = s.kwh > 0 ? Math.round((s.kwh_solar / s.kwh) * 100) : 0;
      const li = document.createElement("li");
      li.innerHTML = `<b>Bahía ${s.bahia}, ${Math.round(s.soc_ini)} a ${Math.round(s.soc_fin)} %</b><b>${fmt(s.kwh, 1)} kWh</b>
        <small>${hora(s.ts_fin)}, duró ${duracionTexto((s.minutos || 0) / 60)}</small><small>${pct} % solar</small>`;
      cuerpo.appendChild(li);
    }
  } catch (e) { /* sin sesiones todavía */ }
}

// ---------- eventos ----------
const COLOR_EVENTO = {
  conectado: "ok", desconectado: "info", carga_completa: "info", arranque: "info",
  emergencia: "peligro", falla: "peligro", emergencia_liberada: "ok", falla_liberada: "ok",
  red_caida: "aviso", red_restaurada: "ok", comando: "info",
};

function agregarEvento(ev, nuevo) {
  const lista = $("eventos");
  const li = document.createElement("li");
  if (nuevo) li.className = "nuevo";
  const texto = ev.texto || ev.tipo;
  li.innerHTML = `<time>${hora(ev.ts)}</time><span class="punto punto--${COLOR_EVENTO[ev.tipo] || "info"}"></span><span></span>`;
  li.lastChild.textContent = texto;
  if (ev.reenviado || ev.rep === 1) {
    const tag = document.createElement("span");
    tag.className = "rep";
    tag.textContent = "recuperado";
    li.lastChild.appendChild(tag);
  }
  if (nuevo) lista.prepend(li); else lista.appendChild(li);
  while (lista.children.length > 60) lista.lastChild.remove();
}

async function cargarEventos() {
  try {
    const { eventos } = await api("/api/eventos?limite=30");
    $("eventos").innerHTML = "";
    for (const ev of eventos) agregarEvento({ ...ev, texto: textoEvento(ev) }, false);
  } catch (e) { /* vacío */ }
}

// Mismo texto que backend/adafruit.py para los eventos que vienen de la base
function textoEvento(ev) {
  const d = ev.datos || {};
  const b = ev.bahia || "?";
  switch (ev.tipo) {
    case "arranque": return "Estación encendida";
    case "conectado": return `Carro conectado en bahía ${b} (${Math.round(d.soc_ini || 0)}%)`;
    case "desconectado": return `Bahía ${b} liberada: ${fmt(d.kwh || 0)} kWh (${fmt(d.kwh_solar || 0)} solar)`;
    case "carga_completa": return `Bahía ${b}: carga completa`;
    case "emergencia": return "PARO DE EMERGENCIA";
    case "emergencia_liberada": return "Emergencia liberada";
    case "falla": return `Falla por temperatura (${Math.round(d.temp || 0)} °C)`;
    case "falla_liberada": return "Temperatura normal de nuevo";
    case "red_caida": return "Estación sin internet";
    case "red_restaurada": return `Internet restaurado (${d.pendientes || 0} pendientes)`;
    case "comando": return `Comando ${d.cmd || "?"}: ${d.ok ? "aplicado" : "rechazado"}`;
    default: return ev.tipo;
  }
}

// ---------- gráfico histórico (SVG propio, sin librerías) ----------
function agregarPunto(t, reenviado) {
  estado.puntos.push({
    ts: t.ts, solar_kw: t.sol, edificio_kw: t.edif, total_kw: t.total, reenviado: reenviado ? 1 : 0,
  });
  estado.puntos.sort((a, b) => a.ts - b.ts);
}

async function cargarHistorial() {
  try {
    const { puntos } = await api(`/api/historial?minutos=${estado.ventanaMin}`);
    estado.puntos = puntos;
    dibujarGrafico();
  } catch (e) { /* vacío */ }
}

function dibujarGrafico() {
  const svg = $("grafico");
  const W = svg.clientWidth, H = svg.clientHeight, IZQ = 34, DER = 8, ARR = 8, ABA = 22;
  if (!W || !H) return;
  svg.setAttribute("viewBox", `0 0 ${W} ${H}`);
  const ahora = Date.now() / 1000;
  const desde = ahora - estado.ventanaMin * 60;
  const pts = estado.puntos.filter((p) => p.ts >= desde);
  const maxY = Math.max(8, ...pts.map((p) => Math.max(p.solar_kw, p.edificio_kw, p.total_kw))) * 1.1;
  const x = (ts) => IZQ + ((ts - desde) / (ahora - desde)) * (W - IZQ - DER);
  const y = (v) => ARR + (1 - v / maxY) * (H - ARR - ABA);

  let html = "";
  for (let v = 0; v <= maxY; v += H < 150 ? (maxY > 16 ? 10 : 5) : maxY > 16 ? 5 : 2) {
    html += `<line class="eje" x1="${IZQ}" x2="${W - DER}" y1="${y(v)}" y2="${y(v)}"/>`;
    html += `<text class="etq" x="${IZQ - 6}" y="${y(v) + 4}" text-anchor="end">${v}</text>`;
  }
  for (let i = 0; i <= 4; i++) {
    const ts = desde + ((ahora - desde) * i) / 4;
    html += `<text class="etq" x="${x(ts)}" y="${H - 6}" text-anchor="${i === 0 ? "start" : i === 4 ? "end" : "middle"}">${new Date(ts * 1000).toLocaleTimeString("es-PA", { hour: "2-digit", minute: "2-digit", hour12: false })}</text>`;
  }
  // Huecos: tramos sin datos de más de 15 s (ahí estuvo caída la red)
  for (let i = 1; i < pts.length; i++) {
    if (pts[i].ts - pts[i - 1].ts > 15) {
      html += `<rect class="hueco" x="${x(pts[i - 1].ts)}" y="${ARR}" width="${x(pts[i].ts) - x(pts[i - 1].ts)}" height="${H - ARR - ABA}"/>`;
    }
  }
  if (pts.length > 1) {
    // La línea se corta en los huecos: no se inventan datos donde no los hubo
    const tramos = [[pts[0]]];
    for (let i = 1; i < pts.length; i++) {
      if (pts[i].ts - pts[i - 1].ts > 15) tramos.push([]);
      tramos[tramos.length - 1].push(pts[i]);
    }
    const linea = (campo) => tramos.map((tr) => tr.map((p, i) => `${i ? "L" : "M"}${x(p.ts).toFixed(1)} ${y(p[campo]).toFixed(1)}`).join(" ")).join(" ");
    for (const tr of tramos) {
      if (tr.length < 2) continue;
      const d = tr.map((p, i) => `${i ? "L" : "M"}${x(p.ts).toFixed(1)} ${y(p.total_kw).toFixed(1)}`).join(" ");
      html += `<path class="area" d="${d} L${x(tr[tr.length - 1].ts)} ${y(0)} L${x(tr[0].ts)} ${y(0)} Z"/>`;
    }
    html += `<path class="l l--edif" d="${linea("edificio_kw")}"/>`;
    html += `<path class="l l--sol" d="${linea("solar_kw")}"/>`;
    html += `<path class="l l--carga" d="${linea("total_kw")}"/>`;
    for (const p of pts) if (p.reenviado) html += `<circle class="rep" cx="${x(p.ts)}" cy="${y(p.total_kw)}" r="4"/>`;
  } else {
    html += `<text class="etq" x="${W / 2}" y="${H / 2}" text-anchor="middle">Sin datos en esta ventana todavía</text>`;
  }
  svg.innerHTML = html;
  estado.escala = { pts, x, desde, ahora, IZQ, DER, W, H, ARR, ABA };
}

// Lectura al pasar el mouse: el punto más cercano en el tiempo
function ocultarLectura() {
  $("lectura").hidden = true;
  $("grafico").querySelector(".cursor")?.remove();
}

$("grafico").addEventListener("pointermove", (e) => {
  const c = estado.escala;
  if (!c || !c.pts.length) return;
  ocultarLectura();
  const px = e.clientX - $("grafico").getBoundingClientRect().left;
  const ts = c.desde + ((px - c.IZQ) / (c.W - c.IZQ - c.DER)) * (c.ahora - c.desde);
  const p = c.pts.reduce((m, q) => (Math.abs(q.ts - ts) < Math.abs(m.ts - ts) ? q : m));
  if (Math.abs(c.x(p.ts) - px) > 30) return;
  $("grafico").insertAdjacentHTML("beforeend", `<line class="cursor" x1="${c.x(p.ts)}" x2="${c.x(p.ts)}" y1="${c.ARR}" y2="${c.H - c.ABA}"/>`);
  const caja = $("lectura");
  caja.innerHTML = `<b>${hora(p.ts)}</b>Carros ${fmt(p.total_kw)} kW, solar ${fmt(p.solar_kw)} kW, edificio ${fmt(p.edificio_kw)} kW`;
  caja.hidden = false;
  caja.style.left = `${Math.max(0, Math.min(c.W - caja.offsetWidth, c.x(p.ts) - caja.offsetWidth / 2))}px`;
});
$("grafico").addEventListener("pointerleave", ocultarLectura);
new ResizeObserver(() => dibujarGrafico()).observe($("grafico"));

// ---------- comandos ----------
async function enviarComando(cmd, texto) {
  try {
    const { id } = await api("/api/comando", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(cmd),
    });
    estado.comandos.set(id, { texto, estado: "espera", t0: performance.now() });
    pintarComandos();
    setTimeout(() => {
      const c = estado.comandos.get(id);
      if (c && c.estado === "espera") { c.estado = "error"; c.detalle = "sin respuesta del Pico"; pintarComandos(); }
    }, 15000);
  } catch (e) {
    toast(`No se pudo enviar: ${e.message}`, "error");
  }
}

function pintarComandos() {
  const ul = $("lista-comandos");
  ul.innerHTML = "";
  for (const c of [...estado.comandos.values()].slice(-20).reverse()) {
    const li = document.createElement("li");
    const marca = c.estado === "ok" ? `✓ ${c.ms} ms` : c.estado === "error" ? `✗ ${c.detalle || ""}` : "esperando al Pico…";
    li.innerHTML = `<span></span><span class="${c.estado}"></span>`;
    li.firstChild.textContent = c.texto;
    li.lastChild.textContent = marca;
    ul.appendChild(li);
  }
}

function alAck(ack) {
  const c = estado.comandos.get(ack.id);
  if (!c) { toast(ack.detalle, ack.ok ? "ok" : "error"); return; }   // vino de Adafruit IO
  c.estado = ack.ok ? "ok" : "error";
  c.ms = Math.round(performance.now() - c.t0);
  c.detalle = ack.detalle;
  pintarComandos();
  toast(ack.detalle, ack.ok ? "ok" : "error");
}

document.addEventListener("click", (e) => {
  const b = e.target.closest("[data-cmd]");
  if (!b) return;
  const cmd = { cmd: b.dataset.cmd };
  if (b.dataset.bahia) cmd.bahia = b.dataset.bahia;
  const textos = { pausar: `Pausar bahía ${cmd.bahia}`, reanudar: `Reanudar bahía ${cmd.bahia}`, reset: "Liberar emergencia" };
  enviarComando(cmd, textos[cmd.cmd] || cmd.cmd);
});

$("limite").addEventListener("input", (e) => { $("limite-val").textContent = e.target.value; });
$("aplicar-limite").addEventListener("click", () => {
  const valor = Number($("limite").value);
  enviarComando({ cmd: "limite", valor }, `Límite de red ${valor} kW`);
});
$("modo-solar").addEventListener("click", (e) => {
  const solar = e.currentTarget.getAttribute("aria-checked") !== "true";
  enviarComando({ cmd: "modo", valor: solar ? "solar" : "normal" }, solar ? "Modo solo solar" : "Modo normal");
});
document.querySelectorAll(".segmentado button").forEach((b) => b.addEventListener("click", () => {
  document.querySelectorAll(".segmentado button").forEach((o) => o.setAttribute("aria-pressed", String(o === b)));
  estado.ventanaMin = Number(b.dataset.min);
  cargarHistorial();
}));

// ---------- pestañas ----------
const tabs = [...document.querySelectorAll("[role=tab]")];
function abrirTab(tab) {
  for (const t of tabs) {
    t.setAttribute("aria-selected", String(t === tab));
    t.tabIndex = t === tab ? 0 : -1;
    $(t.getAttribute("aria-controls")).hidden = t !== tab;
  }
}
tabs.forEach((t, i) => {
  t.addEventListener("click", () => abrirTab(t));
  t.addEventListener("keydown", (e) => {
    const paso = { ArrowRight: 1, ArrowLeft: -1 }[e.key];
    if (!paso) return;
    const otra = tabs[(i + paso + tabs.length) % tabs.length];
    abrirTab(otra);
    otra.focus();
  });
});

// ---------- tiempo real (SSE) ----------
let reenviadosRecientes = 0;
let avisoReenvio = null;

function conectarStream() {
  const fuente = new EventSource("/api/stream");
  const pill = $("pill-stream");
  fuente.addEventListener("hola", () => { pill.classList.add("ok"); pill.classList.remove("mal"); pill.querySelector("span").textContent = "En vivo"; });
  fuente.onerror = () => { pill.classList.remove("ok"); pill.classList.add("mal"); pill.querySelector("span").textContent = "Reconectando…"; };
  fuente.addEventListener("telemetria", (e) => {
    const t = JSON.parse(e.data);
    pintarTelemetria(t);
    if (estado.online !== true) pintarOnline(true);
    agregarPunto(t, false);
    dibujarGrafico();
  });
  fuente.addEventListener("reenviado", (e) => {
    // Lecturas que el Pico guardó en su flash durante la caída: rellenan el hueco del gráfico
    agregarPunto(JSON.parse(e.data), true);
    dibujarGrafico();
    reenviadosRecientes++;
    clearTimeout(avisoReenvio);
    avisoReenvio = setTimeout(() => {
      toast(`Llegaron ${reenviadosRecientes} lecturas guardadas durante la caída, con su hora original`, "aviso");
      reenviadosRecientes = 0;
    }, 1500);
  });
  fuente.addEventListener("evento", (e) => {
    const ev = JSON.parse(e.data);
    agregarEvento(ev, true);
    if (ev.tipo === "desconectado") { cargarSesiones(); cargarResumen(); }
    if (ev.tipo === "emergencia") toast("Paro de emergencia activado en la estación", "error");
  });
  fuente.addEventListener("estado", (e) => pintarOnline(JSON.parse(e.data).online));
  fuente.addEventListener("ack", (e) => alAck(JSON.parse(e.data)));
}

// Si dejan de llegar datos se avisa, aunque el broker todavía no haya publicado el testamento (LWT)
setInterval(() => {
  const sinDatos = estado.ultimoDato && Date.now() - estado.ultimoDato > 12000;
  if (sinDatos) $("nota-actualizado").textContent = `sin datos nuevos desde ${hora(estado.telemetria.ts)}`;
  $("banner-offline").hidden = !(sinDatos || estado.online === false);
  document.body.classList.toggle("con-aviso", Boolean(document.querySelector(".banner:not([hidden])")));
  document.body.classList.toggle("sin-datos", Boolean(sinDatos) || estado.online === false);
  $("pill-pico").classList.toggle("mal", Boolean(sinDatos) || estado.online === false);
  $("pill-pico").classList.toggle("ok", !sinDatos && estado.online === true);
}, 2000);
setInterval(dibujarGrafico, 5000);
setInterval(cargarResumen, 10000);

// ---------- arranque ----------
(async function iniciar() {
  try {
    const e = await api("/api/estado");
    if (e.telemetria) pintarTelemetria(e.telemetria);
    if (e.online !== null) pintarOnline(e.online);
  } catch (err) { toast("No se pudo leer el estado del puente", "error"); }
  await Promise.all([cargarResumen(), cargarSesiones(), cargarEventos(), cargarHistorial()]);
  conectarStream();
})();
