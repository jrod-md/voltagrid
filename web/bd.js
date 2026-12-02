"use strict";
// Base de datos en vivo: pregunta al puente cada 2 s y marca lo que cambió.

const $ = (id) => document.getElementById(id);
const CADA_MS = 2000;
const PAGINA = 50;

let tablas = [];
let actual = "eventos";
let desplazar = 0;
let pausado = false;
let conteos = {};
let vistas = null; // id -> fila en texto, de la tabla y página que se muestran
let ultimaRejilla = null;
let ultimoSql = null;

function el(etiqueta, texto, clase) {
  const nodo = document.createElement(etiqueta);
  if (texto !== undefined) nodo.textContent = texto;
  if (clase) nodo.className = clase;
  return nodo;
}

async function pedir(ruta, opciones) {
  const r = await fetch(ruta, opciones);
  const datos = await r.json();
  if (!r.ok) throw Object.assign(new Error(datos.error || "Error"), { api: true });
  return datos;
}

const esFecha = (columna) => columna === "ts" || columna.startsWith("ts_");

function fecha(valor) {
  const d = new Date(valor * 1000);
  const dos = (n) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${dos(d.getMonth() + 1)}-${dos(d.getDate())} ${dos(d.getHours())}:${dos(d.getMinutes())}:${dos(d.getSeconds())}`;
}

function celda(columna, valor) {
  if (valor === null) return el("td", "NULL", "nulo");
  if (typeof valor === "number") {
    if (esFecha(columna) && $("fechas").checked) {
      const td = el("td", fecha(valor));
      td.title = String(valor);
      return td;
    }
    return el("td", String(valor), "num");
  }
  const td = el("td", String(valor));
  if (td.textContent.length > 50) { td.className = "largo"; td.title = td.textContent; }
  return td;
}

function pintar(caja, columnas, filas, nuevas) {
  if (!filas.length) {
    caja.replaceChildren(el("p", "Sin filas. Aparecen aquí en cuanto se guarde una."));
    return;
  }
  const tabla = el("table");
  if (columnas[0] === "id") tabla.className = "fija";
  const cabeza = el("tr");
  columnas.forEach((c, i) => {
    const numero = filas.some((f) => typeof f[i] === "number") && !(esFecha(c) && $("fechas").checked);
    const th = el("th", c, numero ? "num" : "");
    th.scope = "col";
    cabeza.append(th);
  });
  const thead = el("thead");
  thead.append(cabeza);
  const cuerpo = el("tbody");
  for (const fila of filas) {
    const tr = el("tr");
    if (nuevas && nuevas.has(fila[0])) tr.className = "llega";
    fila.forEach((v, i) => tr.append(celda(columnas[i], v)));
    cuerpo.append(tr);
  }
  tabla.append(thead, cuerpo);
  caja.replaceChildren(tabla);
}

function pintarTablas(datos) {
  const primera = !tablas.length;
  tablas = datos.tablas;
  $("archivo").textContent = datos.archivo;
  $("peso").textContent = `SQLite, ${(datos.bytes / 1024).toLocaleString("es", { maximumFractionDigits: 0 })} KB`;
  if (primera) {
    $("tablas").replaceChildren(...tablas.map((t) => {
      const li = el("li");
      const boton = el("button", t.nombre);
      boton.dataset.tabla = t.nombre;
      boton.append(el("span"));
      boton.addEventListener("click", () => elegir(t.nombre));
      li.append(boton);
      return li;
    }));
  }
  for (const t of tablas) {
    const boton = $("tablas").querySelector(`[data-tabla="${t.nombre}"]`);
    if (!boton) continue;
    boton.setAttribute("aria-current", String(t.nombre === actual));
    const cuenta = boton.querySelector("span");
    cuenta.textContent = t.filas.toLocaleString("es");
    if (conteos[t.nombre] !== undefined && conteos[t.nombre] !== t.filas) {
      cuenta.classList.remove("cambio");
      void cuenta.offsetWidth; // reinicia la animación
      cuenta.classList.add("cambio");
    }
    conteos[t.nombre] = t.filas;
  }
  if (primera) pintarEstructura();
}

function pintarEstructura() {
  const t = tablas.find((x) => x.nombre === actual);
  if (!t) return;
  pintar($("estructura"), ["columna", "tipo", "clave", "nulo"], t.columnas.map((c) => [
    c.nombre, c.tipo, c.pk ? "primaria" : "", c.obligatoria || c.pk ? "no" : "sí",
  ]));
  $("crear").textContent = t.sql;
}

function pintarFilas(datos) {
  const ahora = new Map(datos.filas.map((f) => [f[0], JSON.stringify(f)]));
  const nuevas = new Set();
  if (vistas) for (const [id, texto] of ahora) if (vistas.get(id) !== texto) nuevas.add(id);
  const igual = vistas && !nuevas.size && vistas.size === ahora.size;
  vistas = ahora;
  ultimaRejilla = datos;
  const desde = datos.filas.length ? desplazar + 1 : 0;
  $("rango").textContent = `${desde} a ${desplazar + datos.filas.length} de ${datos.total.toLocaleString("es")} filas`;
  $("nuevas").disabled = desplazar === 0;
  $("viejas").disabled = desplazar + PAGINA >= datos.total;
  $("sentencia").textContent = `SELECT * FROM ${actual} ORDER BY id DESC LIMIT ${PAGINA}${desplazar ? ` OFFSET ${desplazar}` : ""}`;
  if (!igual) pintar($("rejilla"), datos.columnas, datos.filas, nuevas);
}

function estado(texto, clase) {
  const pill = $("pill-vivo");
  pill.className = `pill ${clase}`;
  const span = pill.querySelector("span");
  if (span.textContent !== texto) span.textContent = texto;
}

let pedido = 0;
async function actualizar() {
  const mio = ++pedido;
  try {
    const [bd, filas] = await Promise.all([
      pedir("/api/bd"),
      pedir(`/api/bd/filas?tabla=${encodeURIComponent(actual)}&limite=${PAGINA}&desplazar=${desplazar}`),
    ]);
    if (mio !== pedido) return; // se cambió de tabla mientras llegaba
    pintarTablas(bd);
    pintarFilas(filas);
    estado(pausado ? "En pausa" : "En vivo", pausado ? "" : "ok");
  } catch (error) {
    if (mio === pedido) estado(error.api ? error.message : "Sin conexión con el puente", "mal");
  }
}

async function ciclo() {
  if (!pausado && !document.hidden) await actualizar();
  setTimeout(ciclo, CADA_MS);
}

function elegir(nombre) {
  actual = nombre;
  desplazar = 0;
  cambiarVista();
  pintarEstructura();
}

function cambiarVista() {
  vistas = null;
  $("rejilla").scrollTo(0, 0);
  actualizar();
}

$("viejas").addEventListener("click", () => { desplazar += PAGINA; cambiarVista(); });
$("nuevas").addEventListener("click", () => { desplazar = Math.max(0, desplazar - PAGINA); cambiarVista(); });
$("pausa").addEventListener("click", () => {
  pausado = !pausado;
  $("pausa").setAttribute("aria-pressed", String(pausado));
  $("pausa").textContent = pausado ? "Reanudar" : "Pausar";
  estado(pausado ? "En pausa" : "En vivo", pausado ? "" : "ok");
  if (!pausado) actualizar();
});
$("fechas").addEventListener("change", () => {
  if (ultimaRejilla) pintar($("rejilla"), ultimaRejilla.columnas, ultimaRejilla.filas);
  if (ultimoSql) pintar($("resultado"), ultimoSql.columnas, ultimoSql.filas);
});

// Pestañas
const pestanas = [...document.querySelectorAll('[role="tab"]')];
function abrir(tab) {
  for (const t of pestanas) {
    const activa = t === tab;
    t.setAttribute("aria-selected", String(activa));
    t.tabIndex = activa ? 0 : -1;
    $(t.getAttribute("aria-controls")).hidden = !activa;
  }
}
pestanas.forEach((tab, i) => {
  tab.addEventListener("click", () => abrir(tab));
  tab.addEventListener("keydown", (e) => {
    const paso = { ArrowRight: 1, ArrowLeft: -1 }[e.key];
    if (!paso) return;
    const otra = pestanas[(i + paso + pestanas.length) % pestanas.length];
    abrir(otra);
    otra.focus();
  });
});

// SQL
async function ejecutar() {
  const aviso = $("sql-estado");
  try {
    const datos = await pedir("/api/bd/consulta", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ sql: $("sql").value }),
    });
    ultimoSql = datos;
    aviso.className = "";
    aviso.textContent = `${datos.filas.length} filas en ${datos.ms} ms${datos.recortado ? ", se muestran las primeras 200" : ""}`;
    pintar($("resultado"), datos.columnas, datos.filas);
  } catch (error) {
    aviso.className = "mal";
    aviso.textContent = error.api ? error.message : "Sin conexión con el puente";
    $("resultado").replaceChildren();
    ultimoSql = null;
  }
}
$("form-sql").addEventListener("submit", (e) => { e.preventDefault(); ejecutar(); });
$("sql").addEventListener("keydown", (e) => {
  if (e.key === "Enter" && e.ctrlKey) { e.preventDefault(); ejecutar(); }
});
document.querySelectorAll("[data-sql]").forEach((b) => b.addEventListener("click", () => {
  $("sql").value = b.dataset.sql;
  ejecutar();
}));

ciclo();
