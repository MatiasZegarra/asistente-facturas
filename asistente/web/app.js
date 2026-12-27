"use strict";
const $ = (id) => document.getElementById(id);
const MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre"];
const MONEDA = { USD: ["Dólares", "US$"], PEN: ["Soles", "S/"] };
const COLUMNAS = {
  numero: "Nro. de factura", fecha: "Fecha de emisión", nombre: "Razón social", receptor: "Emitida a", ruc: "RUC", concepto: "Concepto", moneda: "Moneda",
  importe: "Importe", igv: "IGV", total: "Importe total", detraccion: "Detracción", retencion: "Retención", neto: "Monto neto",
};
const GRUPO = { nombre: "Razón social", moneda: "Moneda", facturas: "Facturas", total: "Importe total", neto: "Monto neto" };
const RESUMEN = ["numero", "fecha", "nombre", "receptor", "concepto", "total", "neto"];
const LARGOS = new Set(["concepto", "nombre", "receptor"]);
const NUMEROS = new Set(["importe", "igv", "total", "detraccion", "retencion", "neto", "facturas"]);
const VACIO = {
  desde: null, hasta: null, moneda: null, proveedor: null, numero: null, con_detraccion: null,
  total_minimo: null, total_maximo: null, texto_concepto: null, agrupar_por_proveedor: false,
};

let estado = null;
let bloques = [];
let ultimo = null; // filtros de la búsqueda más reciente

/* Utilidades */
const esc = (s) => String(s).replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);
const dinero = (t) => Number(t).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const dia = (iso) => iso.split("-").reverse().join("/");
const plural = (n, uno, varios) => `${n.toLocaleString("en-US")} ${n === 1 ? uno : varios}`;
const mayus = (s) => s[0].toUpperCase() + s.slice(1);

async function pedir(ruta, cuerpo, metodo = cuerpo === undefined ? "GET" : "POST") {
  const opciones = { method: metodo };
  if (cuerpo !== undefined) {
    opciones.headers = { "Content-Type": "application/json" };
    opciones.body = JSON.stringify(cuerpo);
  }
  let r;
  try {
    r = await fetch(ruta, opciones);
  } catch {
    throw new Error("La aplicación no responde. Comprueba que su ventana siga abierta.");
  }
  if (!r.ok) {
    const detalle = await r.json().catch(() => ({}));
    throw new Error(typeof detalle.detail === "string" ? detalle.detail : "No se pudo completar. Revisa los filtros.");
  }
  return r;
}
const json = async (...a) => (await pedir(...a)).json();

/* Periodos */
function rangoMes(mes) {
  const [a, m] = mes.split("-").map(Number);
  return { desde: `${mes}-01`, hasta: `${mes}-${String(new Date(a, m, 0).getDate()).padStart(2, "0")}` };
}
const nombreMes = (mes) => `${MESES[Number(mes.slice(5)) - 1]} de ${mes.slice(0, 4)}`;
function periodo(f) {
  if (!f.desde && !f.hasta) return { valor: "", texto: "" };
  if (f.desde && f.hasta) {
    const mes = f.desde.slice(0, 7);
    const r = rangoMes(mes);
    if (r.desde === f.desde && r.hasta === f.hasta) return { valor: mes, texto: `de ${nombreMes(mes)}` };
    const anio = f.desde.slice(0, 4);
    if (f.desde === `${anio}-01-01` && f.hasta === `${anio}-12-31`) return { valor: anio, texto: `de ${anio}` };
    return { valor: "otro", texto: `del ${dia(f.desde)} al ${dia(f.hasta)}` };
  }
  return { valor: "otro", texto: f.desde ? `desde el ${dia(f.desde)}` : `hasta el ${dia(f.hasta)}` };
}

/* Tablas */
function valor(k, r) {
  if (k === "moneda") return MONEDA[r.moneda][0];
  if (k === "fecha") return dia(r.fecha);
  if (k === "facturas") return r.facturas;
  return NUMEROS.has(k) ? dinero(r[k]) : r[k];
}
function tabla(filas, columnas, etiquetas, abrible) {
  const clase = (k, i) => ` class="${NUMEROS.has(k) ? "n" : ""}${LARGOS.has(k) ? " con" : ""}${i ? "" : " pin"}"`;
  const cabecera = columnas.map((k, i) => `<th scope="col"${clase(k, i)}>${etiquetas[k]}</th>`).join("");
  const cuerpo = filas.map((r) => {
    const celdas = columnas.map((k, i) => {
      const v = esc(valor(k, r));
      return `<td${clase(k, i)}${LARGOS.has(k) ? ` title="${v}"` : ""}>${abrible && !i ? `<button>${v}</button>` : v}</td>`;
    });
    return `<tr${abrible ? ` data-f="${r.id}"` : ""}>${celdas.join("")}</tr>`;
  });
  return `<table><thead><tr>${cabecera}</tr></thead><tbody>${cuerpo.join("")}</tbody></table>`;
}

/* Resultado de una búsqueda */
function titulo(b) {
  const f = b.filtros;
  const n = b.datos.facturas.length;
  if (f.numero && n === 1) return `Factura ${b.datos.facturas[0].numero}`;
  const prov = estado.proveedores.find((p) => p.ruc === f.proveedor);
  const detalle = [
    f.moneda && `en ${MONEDA[f.moneda][0].toLowerCase()}`,
    periodo(f).texto,
    f.con_detraccion === true && "con detracción",
    f.con_detraccion === false && "sin detracción",
    f.numero && `con número ${f.numero}`,
    f.total_minimo && `desde ${dinero(f.total_minimo)}`,
    f.total_maximo && `hasta ${dinero(f.total_maximo)}`,
    f.texto_concepto && `sobre “${f.texto_concepto}”`,
  ].filter(Boolean).join(" ");
  const inicio = !n ? "No hay facturas" : f.agrupar_por_proveedor ? "Total por proveedor" : plural(n, "factura", "facturas");
  return `${inicio}${detalle ? ` ${detalle}` : ""}${prov ? `, ${prov.nombre}` : ""}`;
}
function menu(k, etiqueta, opciones, actual) {
  const o = opciones.map(([v, t]) => `<option value="${esc(v)}"${v === actual ? " selected" : ""}>${esc(t)}</option>`).join("");
  return `<select data-k="${k}" aria-label="${etiqueta}" class="${actual ? "on" : ""}">${o}</select>`;
}
function menus(b) {
  const f = b.filtros;
  const p = periodo(f);
  const anios = [...new Set(estado.meses.map((m) => m.slice(0, 4)))];
  const fechas = [["", "Todas las fechas"], ...anios.map((a) => [a, `Todo ${a}`]), ...estado.meses.map((m) => [m, mayus(nombreMes(m))])];
  if (p.valor && !fechas.some(([v]) => v === p.valor)) fechas.push([p.valor, mayus(p.texto.replace(/^de /, ""))]);
  const provs = [["", "Todos los proveedores"], ...estado.proveedores.map((x) => [x.ruc, x.nombre])];
  const extra = [f.numero, f.texto_concepto, f.total_minimo, f.total_maximo].filter(Boolean).length;
  const campo = (k, t, tipo) => `<label>${t}<input name="${k}" value="${esc(f[k] ?? "")}" ${tipo}></label>`;
  return `<div class="ent"><span>${b.pregunta && !b.aviso ? "Entendí:" : "Filtros:"}</span>
    ${menu("periodo", "Periodo", fechas, p.valor)}
    ${menu("moneda", "Moneda", [["", "Ambas monedas"], ["USD", "Dólares"], ["PEN", "Soles"]], f.moneda ?? "")}
    ${menu("proveedor", "Proveedor", provs, f.proveedor ?? "")}
    ${menu("con_detraccion", "Detracción", [["", "Con y sin detracción"], ["true", "Con detracción"], ["false", "Sin detracción"]], String(f.con_detraccion ?? ""))}
    <details class="mas${extra ? " on" : ""}"><summary>Más filtros${extra ? ` (${extra})` : ""}</summary><form class="pop"><div class="campos">
      ${campo("numero", "Número de factura", 'maxlength="30"')}
      ${campo("texto_concepto", "El concepto contiene", 'maxlength="100"')}
      ${campo("total_minimo", "Total desde", 'type="number" min="0" step="0.01"')}
      ${campo("total_maximo", "Total hasta", 'type="number" min="0" step="0.01"')}
      <button class="p">Aplicar</button></div></form></details>
    ${JSON.stringify(f) !== JSON.stringify(VACIO) ? '<button class="a" data-limpiar>Quitar filtros</button>' : ""}</div>`;
}
function columnasDe(b) {
  // Mientras no se elijan a mano, la moneda aparece solo si hay de las dos.
  return b.columnas ?? RESUMEN.flatMap((k) => (k === "total" && b.datos.totales.length > 1 ? ["moneda", k] : [k]));
}
function pintar(b) {
  const { facturas, totales, grupos } = b.datos;
  const agrupado = b.filtros.agrupar_por_proveedor;
  const columnas = columnasDe(b);
  const sumas = totales.map((t) => `<span>Total <strong>${MONEDA[t.moneda][1]} ${dinero(t.total)}</strong></span><span>Neto <strong>${MONEDA[t.moneda][1]} ${dinero(t.neto)}</strong></span>`).join("");
  let resultado = "";
  if (facturas.length) {
    const cuerpo = agrupado ? tabla(grupos, Object.keys(GRUPO), GRUPO) : columnas.length ? tabla(facturas, columnas, COLUMNAS, true) : '<p class="titulo-vacio">Marca al menos una columna.</p>';
    const opciones = agrupado ? '<button class="o" data-detalle>Ver las facturas</button>' : `<details class="cols"${b.abierto ? " open" : ""}><summary class="o">Columnas en pantalla (${columnas.length})</summary><div class="pop">
      <div class="pre"><button class="a" data-c="todas">Todas</button><button class="a" data-c="resumen">Resumen</button></div>
      <div class="g">${Object.entries(COLUMNAS).map(([k, t]) => `<label><input type="checkbox" value="${k}"${columnas.includes(k) ? " checked" : ""}>${t}</label>`).join("")}</div></div></details>`;
    resultado = `<div class="caja" tabindex="0" role="region" aria-label="Resultado">${cuerpo}</div>
      <div class="acc"><button class="p" data-excel>Descargar Excel</button>${opciones}<span class="suave" data-msg role="status"></span></div>`;
  }
  b.el.innerHTML = `${b.aviso ? `<div class="nota">${esc(b.aviso)}</div>` : ""}<h2>${esc(titulo(b))}</h2>
    <div class="tot">${sumas || "<span>Cambia o quita un filtro para ampliar la búsqueda.</span>"}</div>${menus(b)}${Object.entries(b.correcciones).map(([de, a]) => `<p class="ia">Leí “${esc(de)}” como <strong>${esc(a)}</strong>.</p>`).join("")}${b.conIA && !b.aviso ? '<p class="ia">Interpretado con la IA local. Comprueba que los filtros sean los que querías.</p>' : ""}${resultado}`;
}
async function actualizar(b, foco) {
  const turno = (b.turno = (b.turno ?? 0) + 1);
  b.el.classList.add("ocupado");
  try {
    const datos = await json("/api/buscar", { filtros: b.filtros });
    if (turno !== b.turno) return; // ya hay una búsqueda más nueva
    b.datos = datos;
    pintar(b);
    ultimo = b.filtros;
    sugerencias();
    if (foco) b.el.querySelector(foco)?.focus();
  } catch (e) {
    if (turno === b.turno) b.el.innerHTML = `<h2>No se pudo buscar</h2><p class="mal">${esc(e.message)}</p>`;
  } finally {
    if (turno === b.turno) b.el.classList.remove("ocupado");
  }
}
async function nuevaBusqueda(texto, filtros) {
  document.body.classList.remove("ini");
  $("hola").hidden = true;
  const seccion = document.createElement("section");
  seccion.innerHTML = `<div class="yo">${esc(texto)}</div><div class="re"><p class="suave">Buscando…</p></div>`;
  $("msgs").append(seccion);
  const b = { el: seccion.querySelector(".re"), pregunta: texto, filtros: { ...VACIO, ...filtros }, columnas: null, abierto: false, aviso: "", conIA: false, correcciones: {} };
  bloques.push(b);
  escuchar(b);
  reciente(texto, seccion);
  if (!filtros) {
    try {
      const r = await json("/api/interpretar", { pregunta: texto, anteriores: ultimo });
      b.filtros = { ...VACIO, ...r.filtros };
      b.aviso = r.aviso ?? "";
      b.conIA = r.con_ia;
      b.correcciones = r.correcciones;
    } catch (e) {
      b.aviso = `No pude interpretar el texto. ${e.message} Elige lo que buscas con los menús.`;
    }
  }
  await actualizar(b);
  $("hilo").scrollTop = seccion.offsetTop - $("hilo").offsetTop - 24;
}
function reciente(texto, seccion) {
  $("rec").querySelector("p")?.remove();
  const boton = document.createElement("button");
  boton.textContent = boton.title = texto;
  boton.onclick = () => seccion.scrollIntoView({ block: "start" });
  $("rec").prepend(boton);
}
async function descargar(b, boton) {
  const mensaje = b.el.querySelector("[data-msg]");
  boton.disabled = true;
  mensaje.textContent = "Creando el Excel…";
  try {
    const r = await pedir("/api/excel", { filtros: b.filtros, pregunta: b.pregunta });
    const nombre = r.headers.get("Content-Disposition").match(/filename="(.+)"/)[1];
    const enlace = document.createElement("a");
    enlace.href = URL.createObjectURL(await r.blob());
    enlace.download = nombre;
    enlace.click();
    setTimeout(() => URL.revokeObjectURL(enlace.href), 10000);
    mensaje.textContent = `Descargado: ${nombre}`;
  } catch (e) {
    mensaje.textContent = e.message;
  }
  boton.disabled = false;
}
function escuchar(b) {
  const cambiar = (cambios, foco) => {
    b.filtros = { ...b.filtros, ...cambios };
    b.abierto = false;
    return actualizar(b, foco);
  };
  b.el.addEventListener("change", (e) => {
    const { k } = e.target.dataset;
    const v = e.target.value;
    if (k === "periodo") {
      if (v === "otro") return;
      const r = !v ? { desde: null, hasta: null } : v.length === 4 ? { desde: `${v}-01-01`, hasta: `${v}-12-31` } : rangoMes(v);
      cambiar(r, "[data-k=periodo]");
    } else if (k) {
      cambiar({ [k]: !v ? null : k === "con_detraccion" ? v === "true" : v }, `[data-k=${k}]`);
    } else if (e.target.type === "checkbox") {
      const antes = columnasDe(b);
      b.columnas = Object.keys(COLUMNAS).filter((c) => (c === v ? e.target.checked : antes.includes(c)));
      b.abierto = true;
      pintar(b);
      b.el.querySelector(`[value=${v}]`).focus();
    }
  });
  b.el.addEventListener("submit", (e) => {
    e.preventDefault();
    cambiar(Object.fromEntries([...new FormData(e.target)].map(([k, v]) => [k, v.trim() || null])), ".mas summary");
  });
  b.el.addEventListener("click", (e) => {
    const t = e.target;
    const fila = t.closest("[data-f]");
    if (fila) ficha(b, Number(fila.dataset.f), fila);
    else if (t.matches("[data-excel]")) descargar(b, t);
    else if (t.matches("[data-limpiar]")) cambiar(VACIO, "[data-k=periodo]");
    else if (t.matches("[data-detalle]")) cambiar({ agrupar_por_proveedor: false }, "[data-excel]");
    else if (t.dataset.c) {
      b.columnas = t.dataset.c === "todas" ? Object.keys(COLUMNAS) : null;
      b.abierto = true;
      pintar(b);
      b.el.querySelector(".cols summary").focus();
    }
  });
}

/* Detalle de una factura */
function ficha(b, id, fila) {
  const r = b.datos.facturas.find((f) => f.id === id);
  const s = MONEDA[r.moneda][1];
  const linea = (t, v, clase = "") => `<div class="${clase}"><dt>${t}</dt><dd>${v}</dd></div>`;
  document.querySelectorAll("tr.s").forEach((x) => x.classList.remove("s"));
  fila.classList.add("s");
  $("fic").innerHTML = `<header><div><h2>${esc(r.numero)}</h2><p>${esc(r.razon_legal)}</p></div><button class="o" id="cerrar">Cerrar</button></header>
    <h3>Cómo se obtiene el monto neto</h3><dl class="cu">
    ${linea("Importe", `${s} ${dinero(r.importe)}`)}${linea("+ IGV", dinero(r.igv))}${linea("Importe total", `${s} ${dinero(r.total)}`, "t")}
    ${linea(`− Detracción (${Number(r.pct_detraccion) ? `${esc(r.pct_detraccion)}%` : "no aplica"})`, dinero(r.detraccion))}
    ${linea("− Retención", dinero(r.retencion))}${linea("Monto neto", `${s} ${dinero(r.neto)}`, "f")}</dl>
    <h3>Datos de la factura</h3><dl class="da">${linea("Emisión", dia(r.fecha))}${linea("RUC", esc(r.ruc))}${linea("Emitida a", esc(r.receptor || "No se pudo leer"))}${linea("Concepto", esc(r.concepto))}</dl>
    <h3>Origen</h3><dl class="da">${linea(`Leída del ${esc(r.origen)}`, esc(r.archivo))}${r.pdf ? linea("PDF", `<a href="/api/facturas/${r.id}/pdf" target="_blank" rel="noopener">Ver el PDF</a>`) : ""}</dl>
    ${r.origen === "PDF" ? '<p class="nota">No hay XML de esta factura. Comprueba los datos con el PDF.</p>' : ""}
    ${r.diferencia ? `<p class="nota">${esc(r.diferencia)}</p>` : ""}
    <h3><label for="corto">Nombre corto del proveedor</label></h3>
    <form id="fcorto"><input id="corto" maxlength="80" value="${r.nombre === r.razon_legal ? "" : esc(r.nombre)}" placeholder="Usar la razón social"><button class="o">Guardar</button></form><p id="mcorto" role="status"></p>`;
  $("fic").hidden = false;
  $("cerrar").onclick = cerrarFicha;
  $("cerrar").focus();
  $("fcorto").onsubmit = async (e) => {
    e.preventDefault();
    try {
      await pedir(`/api/proveedores/${r.ruc}`, { nombre_corto: $("corto").value }, "PUT");
      $("mcorto").textContent = "Guardado. Se usará en la pantalla y en el Excel.";
      await refrescar();
    } catch (error) {
      $("mcorto").textContent = error.message;
    }
  };
}
function cerrarFicha() {
  $("fic").hidden = true;
  const fila = document.querySelector("tr.s");
  fila?.classList.remove("s");
  fila?.querySelector("button")?.focus();
}
function dialogo(t, html) {
  $("dt").textContent = t;
  $("db").innerHTML = html;
  $("d").showModal();
}

/* Carpeta y estado */
function pintarEstado() {
  const { proceso: p } = estado;
  $("aviso").hidden = !(estado.aviso || estado.demo);
  $("aviso").textContent = estado.aviso ?? "Demostración con facturas ficticias.";
  $("est").innerHTML = p.activo
    ? `<b>Leyendo ${p.actual} de ${p.cantidad}</b><span class="suave">${esc(p.archivo)}</span>`
    : `<b>${plural(estado.facturas, "factura leída", "facturas leídas")}</b>${p.error ? `<span class="mal">${esc(p.error)}</span>` : ""}`;
  $("bar").hidden = !p.activo;
  $("bar").max = p.cantidad || 1;
  $("bar").value = p.actual;
  $("rev").hidden = !estado.revisar;
  $("rev").textContent = `Revisar ${plural(estado.revisar, "factura", "facturas")}`;
  $("aje").hidden = !estado.ajenos;
  $("aje").textContent = plural(estado.ajenos, "documento no es factura", "documentos no son facturas");
  $("aus").hidden = !p.ausentes.length;
  $("aus").textContent = `${plural(p.ausentes.length, "archivo ya no está", "archivos ya no están")}`;
  $("proc").disabled = p.activo || Boolean(estado.aviso);
  $("proc").textContent = p.activo ? "Procesando…" : estado.nuevos ? `Procesar ${plural(estado.nuevos, "nuevo", "nuevos")}` : "Procesar carpeta";
  $("sub").textContent = estado.facturas ? "Escríbelo con tus palabras y descárgalo en Excel." : "Primero procesa la carpeta para leer tus facturas.";
  if (!bloques.length) $("rec").innerHTML = "<p>Aquí verás lo que busques.</p>";
}
function sugerencias() {
  const inicio = document.body.classList.contains("ini");
  const lista = [];
  if (inicio && estado.facturas) {
    const mes = estado.meses[0];
    lista.push([`Facturas de ${nombreMes(mes)}`, rangoMes(mes)], ["Total por proveedor", { agrupar_por_proveedor: true }], ["Facturas en dólares", { moneda: "USD" }], ["Facturas con detracción", { con_detraccion: true }]);
  } else if (!inicio && ultimo) {
    if (ultimo.moneda !== "USD") lista.push(["Solo en dólares", { ...ultimo, moneda: "USD" }]);
    if (ultimo.moneda !== "PEN") lista.push(["Solo en soles", { ...ultimo, moneda: "PEN" }]);
    if (!ultimo.agrupar_por_proveedor) lista.push(["Total por proveedor", { ...ultimo, agrupar_por_proveedor: true }]);
  }
  $("sug").replaceChildren(...lista.map(([texto, filtros]) => {
    const boton = document.createElement("button");
    boton.className = "o";
    boton.textContent = texto;
    boton.onclick = () => nuevaBusqueda(texto, filtros);
    return boton;
  }));
}
async function leerEstado() {
  try {
    estado = await json("/api/estado");
  } catch (e) {
    $("aviso").hidden = false;
    $("aviso").textContent = e.message;
    return false;
  }
  pintarEstado();
  sugerencias();
  return true;
}
async function refrescar() {
  await leerEstado();
  const previo = ultimo;
  await Promise.all(bloques.map((b) => actualizar(b)));
  ultimo = previo;
  sugerencias();
}
async function seguirProceso() {
  while ((await leerEstado()) && estado.proceso.activo) await new Promise((r) => setTimeout(r, 400));
  await refrescar();
}

$("proc").onclick = async () => {
  $("proc").disabled = true;
  try {
    await pedir("/api/procesar", {});
  } catch (e) {
    dialogo("No se pudo procesar", `<p>${esc(e.message)}</p>`);
  }
  await seguirProceso();
};
const grupo = (t, p, l) => (l.length ? `<h3>${t}</h3><p>${p}</p><ul class="lista">${l.map((x) => `<li><strong>${esc(x.archivo)}</strong><br>${esc(x.motivo)}</li>`).join("")}</ul>` : "");
async function mostrarApartados(titulo, contenido) {
  try {
    dialogo(titulo, contenido(await json("/api/revisar")));
  } catch (e) {
    dialogo(titulo, `<p>${esc(e.message)}</p>`);
  }
}
$("rev").onclick = () => mostrarApartados("Facturas por revisar", (lista) =>
  grupo("No se usan", "No aparecen en los resultados ni en los totales. Corrige o reemplaza el archivo y vuelve a procesar la carpeta.", lista.filter((x) => !x.usada && !x.ajeno)) +
  grupo("El PDF no coincide con el XML", "La factura sí aparece, con los datos del XML.", lista.filter((x) => x.usada)));
$("aje").onclick = () => mostrarApartados("No son facturas", (lista) =>
  grupo("Documentos apartados", "No entran en los resultados ni en los totales. No tienes que hacer nada.", lista.filter((x) => x.ajeno)));
$("aus").onclick = () => dialogo("Archivos que ya no están", `<p>Sus facturas se conservan en la aplicación.</p><ul class="lista">${estado.proceso.ausentes.map((x) => `<li>${esc(x)}</li>`).join("")}</ul>`);
$("nueva").onclick = () => {
  document.body.classList.add("ini");
  $("hola").hidden = false;
  $("msgs").replaceChildren();
  $("rec").replaceChildren();
  $("fic").hidden = true;
  bloques = [];
  ultimo = null;
  pintarEstado();
  sugerencias();
  $("q").focus();
};
$("f").onsubmit = (e) => {
  e.preventDefault();
  const texto = $("q").value.trim();
  if (!texto || !estado) return;
  $("q").value = "";
  nuevaBusqueda(texto);
};
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && !$("fic").hidden && !$("d").open) cerrarFicha();
});
document.addEventListener("click", (e) => {
  document.querySelectorAll("details[open]").forEach((d) => { if (!d.contains(e.target) && e.target.isConnected) d.open = false; });
});
leerEstado().then((ok) => { if (ok && estado.proceso.activo) seguirProceso(); });
