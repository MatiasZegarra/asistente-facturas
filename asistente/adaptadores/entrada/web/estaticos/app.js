"use strict";
const $ = (id) => document.getElementById(id);
const MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre"];
const MONEDA = { USD: ["Dólares", "US$"], PEN: ["Soles", "S/"] };
const COLUMNAS = {
  numero: "Nro. de factura", fecha: "Fecha de emisión", nombre: "Razón social", estatus: "Estatus", fecha_pago: "Fecha de pago", receptor: "Emitida a", ruc: "RUC", concepto: "Concepto", moneda: "Moneda",
  importe: "Importe", igv: "IGV", total: "Importe total", detraccion: "Detracción", retencion: "Retención", neto: "Monto neto",
};
const GRUPO = { nombre: "Razón social", moneda: "Moneda", facturas: "Facturas", total: "Importe total", neto: "Monto neto" };
const RESUMEN = ["numero", "fecha", "nombre", "estatus", "fecha_pago", "receptor", "concepto", "total", "neto"];
const LARGOS = new Set(["concepto", "nombre", "receptor"]);
const NUMEROS = new Set(["importe", "igv", "total", "detraccion", "retencion", "neto", "facturas"]);
const VACIO = {
  desde: null, hasta: null, moneda: null, proveedor: null, numero: null, con_detraccion: null, cancelada: null,
  total_minimo: null, total_maximo: null, texto_concepto: null, agrupar_por_proveedor: false,
};

let estado = null;
// La única búsqueda en pantalla: cada una reemplaza a la anterior.
const vista = { pregunta: "", filtros: { ...VACIO }, columnas: null, abierto: false, aviso: "", conIA: false, correcciones: {}, datos: null, turno: 0,
  elegidas: new Set(), fechaPago: "", mensaje: "", deshacer: null }; // selección para marcar varias, por id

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
const PAGO = {
  estatus: (r) => `<select data-pago="estatus" aria-label="Estatus de ${esc(r.numero)}" class="${r.cancelada ? "on" : ""}"><option value=""></option><option value="si"${r.cancelada ? " selected" : ""}>Cancelado</option></select>`,
  fecha_pago: (r) => `<input type="date" data-pago="fecha" min="2000-01-01" max="2099-12-31" aria-label="Fecha de pago de ${esc(r.numero)}" value="${r.fecha_pago ?? ""}"${r.cancelada ? "" : " disabled"}>`,
};
function tabla(filas, columnas, etiquetas, abrible) {
  const clase = (k, i) => ` class="${NUMEROS.has(k) ? "n" : ""}${LARGOS.has(k) ? " con" : ""}${i ? "" : " pin"}"`;
  const cabecera = (abrible ? '<th class="ele"><label title="Seleccionar todas"><input type="checkbox" data-todas aria-label="Seleccionar todas las facturas del resultado"></label></th>' : "")
    + columnas.map((k, i) => `<th scope="col"${clase(k, i)}>${etiquetas[k]}</th>`).join("");
  const cuerpo = filas.map((r) => {
    const celdas = columnas.map((k, i) => {
      if (PAGO[k]) return `<td class="pago${i ? "" : " pin"}">${PAGO[k](r)}</td>`;
      const v = esc(valor(k, r));
      return `<td${clase(k, i)}${LARGOS.has(k) ? ` title="${v}"` : ""}>${abrible && !i ? `<button>${v}</button>` : v}</td>`;
    });
    if (!abrible) return `<tr>${celdas.join("")}</tr>`;
    const si = vista.elegidas.has(r.id);
    return `<tr data-f="${r.id}"${si ? ' class="m"' : ""}><td class="ele"><label><input type="checkbox" data-elegir aria-label="Seleccionar ${esc(r.numero)}"${si ? " checked" : ""}></label></td>${celdas.join("")}</tr>`;
  });
  return `<table${abrible ? ' class="elegible"' : ""}><thead><tr>${cabecera}</tr></thead><tbody>${cuerpo.join("")}</tbody></table>`;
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
    f.cancelada === true && (n === 1 ? "cancelada" : "canceladas"),
    f.cancelada === false && "sin cancelar",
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
    ${menu("cancelada", "Estatus", [["", "Todos los estatus"], ["false", "Sin cancelar"], ["true", "Canceladas"]], String(f.cancelada ?? ""))}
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
function acciones(b, columnas) {
  const agrupado = b.filtros.agrupar_por_proveedor;
  const cambio = `<button class="o" data-agrupar>${agrupado ? "Ver las facturas" : "Total por proveedor"}</button>`;
  if (agrupado) return `${cambio}<button class="p" data-excel="todas">Descargar Excel</button>`;
  return `${cambio}<details class="cols"${b.abierto ? " open" : ""}><summary class="o">Columnas (${columnas.length})</summary><div class="pop">
      <div class="pre"><button class="a" data-c="todas">Todas</button><button class="a" data-c="resumen">Resumen</button></div>
      <div class="g">${Object.entries(COLUMNAS).map(([k, t]) => `<label><input type="checkbox" value="${k}"${columnas.includes(k) ? " checked" : ""}>${t}</label>`).join("")}</div></div></details>
    <details class="baj"><summary class="p">Descargar Excel</summary><div class="pop">
      <button data-excel="todas"><strong>Formato completo</strong><span>Las 16 columnas de siempre</span></button>
      <button data-excel="vista"${columnas.length ? "" : " disabled"}><strong>Solo las columnas que veo</strong><span>${plural(columnas.length, "columna marcada", "columnas marcadas")} en “Columnas”</span></button></div></details>`;
}
const elegidas = () => vista.datos.facturas.filter((f) => vista.elegidas.has(f.id));
function sumas(facturas) {
  return Object.keys(MONEDA).map((m) => {
    // En céntimos enteros, para no arrastrar errores de decimales.
    const propias = facturas.filter((f) => f.moneda === m);
    return propias.length ? `<b>${MONEDA[m][1]} ${dinero(propias.reduce((s, f) => s + Math.round(Number(f.total) * 100), 0) / 100)}</b>` : "";
  }).filter(Boolean).join(" · ");
}
function barra(b) {
  const e = b.filtros.agrupar_por_proveedor ? [] : elegidas();
  if (!e.length) return `<div class="acc">${acciones(b, columnasDe(b))}<span class="suave" data-msg role="status">${esc(b.mensaje)}</span>${b.deshacer ? '<button class="a" data-deshacer>Deshacer</button>' : ""}</div>`;
  return `<div class="sel" role="region" aria-label="Facturas seleccionadas"><strong>${plural(e.length, "seleccionada", "seleccionadas")}</strong><span class="sumas">${sumas(e)}</span>
    <button class="a" data-quitar>Quitar selección</button><label title="Opcional">Fecha de pago <input type="date" data-fecha-varias min="2000-01-01" max="2099-12-31" value="${b.fechaPago}"></label>
    <button class="p" data-marcar>Marcar como canceladas</button><span class="suave" data-msg role="status"></span></div>`;
}
/* Solo la barra y las casillas: volver a dibujar miles de filas en cada clic sería lento. */
function pintarSeleccion() {
  const lugar = $("res").querySelector("[data-barra]");
  if (!lugar) return;
  lugar.innerHTML = barra(vista);
  document.querySelectorAll("tr[data-f]").forEach((fila) => {
    const si = vista.elegidas.has(Number(fila.dataset.f));
    fila.classList.toggle("m", si);
    fila.querySelector("[data-elegir]").checked = si;
  });
  marcarTodas();
}
function marcarTodas() {
  const todas = $("res").querySelector("[data-todas]");
  if (!todas) return;
  const n = vista.elegidas.size;
  todas.checked = n > 0 && n === vista.datos.facturas.length;
  todas.indeterminate = n > 0 && !todas.checked;
}
function pintar(b, conservar = b.abierto) {
  const { facturas, totales, grupos } = b.datos;
  if (!estado.facturas) {
    $("res").innerHTML = `<h2>Todavía no hay facturas</h2><p class="suave">Pulsa “Procesar carpeta” para leer tus XML y PDF.</p>`;
    return;
  }
  const agrupado = b.filtros.agrupar_por_proveedor;
  const columnas = columnasDe(b);
  const sumas = totales.map((t) => `<span>Total <strong>${MONEDA[t.moneda][1]} ${dinero(t.total)}</strong></span><span>Neto <strong>${MONEDA[t.moneda][1]} ${dinero(t.neto)}</strong></span>`).join("");
  const cuerpo = agrupado ? tabla(grupos, Object.keys(GRUPO), GRUPO) : columnas.length ? tabla(facturas, columnas, COLUMNAS, true) : '<p class="titulo-vacio">Marca al menos una columna.</p>';
  const caja = document.querySelector(".caja");
  const lugar = [caja?.scrollLeft ?? 0, caja?.scrollTop ?? 0];
  $("res").innerHTML = `${b.aviso ? `<div class="nota">${esc(b.aviso)}</div>` : ""}<h2>${esc(titulo(b))}</h2>
    <div class="tot">${sumas || "<span>Cambia o quita un filtro para ampliar la búsqueda.</span>"}</div>${menus(b)}
    ${Object.entries(b.correcciones).map(([de, a]) => `<p class="ia">Leí “${esc(de)}” como <strong>${esc(a)}</strong>.</p>`).join("")}${b.conIA && !b.aviso ? '<p class="ia">Interpretado con la IA local. Comprueba que los filtros sean los que querías.</p>' : ""}
    ${facturas.length ? `<div data-barra>${barra(b)}</div><div class="caja" tabindex="0" role="region" aria-label="Resultado">${cuerpo}</div>` : ""}`;
  marcarTodas();
  if (conservar) document.querySelector(".caja")?.scrollTo(...lugar); // al marcar columnas no se pierde el lugar
}
async function actualizar(foco) {
  const b = vista;
  const turno = ++b.turno;
  $("res").classList.add("ocupado");
  try {
    const datos = await json("/api/buscar", { filtros: b.filtros });
    if (turno !== b.turno) return; // ya hay una búsqueda más nueva
    // La selección es de este resultado: nunca se marcan facturas que ya no se ven.
    Object.assign(b, { datos, elegidas: new Set(), fechaPago: "", mensaje: "", deshacer: null });
    pintar(b);
    if (foco) $("res").querySelector(foco)?.focus();
  } catch (e) {
    if (turno === b.turno) $("res").innerHTML = `<h2>No se pudo buscar</h2><p class="mal">${esc(e.message)}</p>`;
  } finally {
    if (turno === b.turno) $("res").classList.remove("ocupado");
  }
}
async function buscar(texto) {
  const turno = ++vista.turno;
  cerrarFicha();
  $("res").classList.add("ocupado");
  const cambios = { pregunta: texto, aviso: "", conIA: false, correcciones: {}, abierto: false };
  try {
    const r = await json("/api/interpretar", { pregunta: texto, anteriores: vista.filtros });
    Object.assign(cambios, { filtros: { ...VACIO, ...r.filtros }, aviso: r.aviso ?? "", conIA: r.con_ia, correcciones: r.correcciones });
  } catch (e) {
    cambios.aviso = `No pude interpretar el texto. ${e.message} Elige lo que buscas con los menús.`;
  }
  if (turno !== vista.turno) return;
  if (cambios.aviso) cambios.pregunta = ""; // no se entendió: el Excel no debe citarla
  Object.assign(vista, cambios);
  await actualizar();
}
async function descargar(cuales) {
  const b = vista;
  await guardando; // que el Excel incluya el último cambio
  const mensaje = $("res").querySelector("[data-msg]");
  document.querySelectorAll(".baj[open]").forEach((d) => (d.open = false));
  mensaje.textContent = "Creando el Excel…";
  try {
    const r = await pedir("/api/excel", { filtros: b.filtros, pregunta: b.pregunta, ...(cuales === "vista" ? { columnas: columnasDe(b) } : {}) });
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
}
function cambiar(cambios, foco) {
  Object.assign(vista, { filtros: { ...vista.filtros, ...cambios }, abierto: false, aviso: "" });
  cerrarFicha();
  return actualizar(foco);
}
let guardando = Promise.resolve(); // de uno en uno, para que valga siempre el último cambio
function marcarPago(control) {
  const fila = control.closest("[data-f]");
  const r = vista.datos.facturas.find((f) => f.id === Number(fila.dataset.f));
  const esFecha = control.dataset.pago === "fecha";
  if (esFecha && control.validity.badInput) return;
  if (esFecha && control.value && control.value < "2000") return; // el año está a medio escribir
  const pago = esFecha ? { cancelada: true, fecha_pago: control.value || null } : { cancelada: Boolean(control.value), fecha_pago: null };
  const antes = { cancelada: r.cancelada, fecha_pago: r.fecha_pago };
  const mostrar = (datos) => {
    Object.assign(r, datos);
    // La tabla pudo cambiar mientras se guardaba.
    const actual = vista.datos.facturas.includes(r) && document.querySelector(`tr[data-f="${r.id}"]`);
    if (!actual) return;
    const estatus = actual.querySelector("[data-pago=estatus]");
    const fecha = actual.querySelector("[data-pago=fecha]");
    if (estatus) {
      estatus.value = r.cancelada ? "si" : "";
      estatus.classList.toggle("on", r.cancelada);
    }
    if (fecha) {
      fecha.disabled = !r.cancelada;
      if (fecha.value !== (r.fecha_pago ?? "")) fecha.value = r.fecha_pago ?? "";
    }
  };
  const avisar = (texto) => {
    const mensaje = $("res").querySelector("[data-msg]");
    if (mensaje) mensaje.textContent = texto;
  };
  mostrar(pago);
  Object.assign(vista, { deshacer: null, mensaje: "" });
  $("res").querySelector("[data-deshacer]")?.remove();
  guardando = guardando.then(() => pedir("/api/pagos", { ruc: r.ruc, numero: r.numero, ...pago }, "PUT")).then(
    () => avisar(`Guardado: ${r.numero}${pago.cancelada ? ` cancelada${pago.fecha_pago ? ` el ${dia(pago.fecha_pago)}` : ""}` : " sin cancelar"}`),
    (e) => {
      mostrar(antes);
      avisar(`No se guardó ${r.numero}. ${e.message}`);
    },
  );
}
const referencia = ({ ruc, numero }) => ({ ruc, numero });
const llave = (f) => `${f.ruc} ${f.numero}`;
/* Guarda varias a la vez: todas o ninguna. `alTerminar` recibe las que cambiaron. */
function guardarVarias(facturas, pago, alTerminar) {
  const { datos } = vista;
  document.querySelectorAll("[data-marcar], [data-deshacer]").forEach((x) => (x.disabled = true));
  guardando = guardando.then(() => pedir("/api/pagos/varias", { facturas: facturas.map(referencia), ...pago }, "PUT")).then((r) => r.json()).then(
    ({ cambiadas }) => {
      if (vista.datos !== datos) return void actualizar(); // hubo otra búsqueda mientras se guardaba
      const claves = new Set(cambiadas.map(llave));
      const nuevas = facturas.filter((f) => claves.has(llave(f)));
      nuevas.forEach((f) => Object.assign(f, pago));
      alTerminar(nuevas);
      pintar(vista, true);
      $("res").querySelector(vista.deshacer ? "[data-deshacer]" : "[data-todas]")?.focus();
    },
    (e) => {
      if (vista.datos !== datos) return;
      pintarSeleccion();
      $("res").querySelector("[data-msg]").textContent = `No se guardó ninguna. ${e.message}`;
    },
  );
}
function pedirMarcar() {
  const todas = elegidas();
  const nuevas = todas.filter((f) => !f.cancelada);
  const ya = todas.length - nuevas.length;
  if (!nuevas.length) {
    Object.assign(vista, { elegidas: new Set(), mensaje: "Las que elegiste ya estaban canceladas. No cambié nada.", deshacer: null });
    pintarSeleccion();
    return;
  }
  const fecha = vista.fechaPago || null;
  $("ct").textContent = `¿Marcar ${plural(nuevas.length, "factura como cancelada", "facturas como canceladas")}?`;
  $("cp").innerHTML = `Suman ${sumas(nuevas)}. ${fecha ? `Fecha de pago: ${dia(fecha)}.` : `${nuevas.length === 1 ? "Quedará" : "Quedarán"} sin fecha de pago.`}${ya ? ` ${ya === 1 ? "Otra ya estaba cancelada y no cambia" : `Otras ${ya} ya estaban canceladas y no cambian`}.` : ""}`;
  $("conf").returnValue = "";
  $("conf").onclose = () => {
    if ($("conf").returnValue !== "si") return;
    guardarVarias(todas, { cancelada: true, fecha_pago: fecha }, (marcadas) => {
      const otras = todas.length - marcadas.length;
      const mensaje = `${plural(marcadas.length, "factura marcada", "facturas marcadas")}${otras ? `; ${otras} ya ${otras === 1 ? "estaba cancelada" : "estaban canceladas"}` : ""}`;
      Object.assign(vista, { elegidas: new Set(), fechaPago: "", mensaje, deshacer: marcadas.length ? marcadas : null });
    });
  };
  $("conf").showModal();
}
function deshacer() {
  guardarVarias(vista.deshacer, { cancelada: false, fecha_pago: null }, (f) => {
    Object.assign(vista, { mensaje: `Deshecho: ${plural(f.length, "factura volvió", "facturas volvieron")} a blanco`, deshacer: null });
  });
}
$("res").addEventListener("change", (e) => {
  if (e.target.dataset.pago) return marcarPago(e.target);
  if ("fechaVarias" in e.target.dataset) {
    if (!e.target.value || e.target.value >= "2000") vista.fechaPago = e.target.value;
    return;
  }
  if ("todas" in e.target.dataset) {
    vista.elegidas = new Set(e.target.checked ? vista.datos.facturas.map((f) => f.id) : []);
    return pintarSeleccion();
  }
  if ("elegir" in e.target.dataset) {
    vista.elegidas[e.target.checked ? "add" : "delete"](Number(e.target.closest("tr").dataset.f));
    return pintarSeleccion();
  }
  const { k } = e.target.dataset;
  const v = e.target.value;
  if (k === "periodo") {
    if (v === "otro") return;
    const r = !v ? { desde: null, hasta: null } : v.length === 4 ? { desde: `${v}-01-01`, hasta: `${v}-12-31` } : rangoMes(v);
    cambiar(r, "[data-k=periodo]");
  } else if (k) {
    cambiar({ [k]: !v ? null : ["con_detraccion", "cancelada"].includes(k) ? v === "true" : v }, `[data-k=${k}]`);
  } else if (e.target.type === "checkbox") {
    const antes = columnasDe(vista);
    vista.columnas = Object.keys(COLUMNAS).filter((c) => (c === v ? e.target.checked : antes.includes(c)));
    vista.abierto = true;
    pintar(vista);
    $("res").querySelector(`[value=${v}]`).focus();
  }
});
$("res").addEventListener("submit", (e) => {
  e.preventDefault();
  cambiar(Object.fromEntries([...new FormData(e.target)].map(([k, v]) => [k, v.trim() || null])), ".mas summary");
});
$("res").addEventListener("click", (e) => {
  if (e.target.closest(".pago, .ele")) return; // editar o seleccionar no abre el detalle
  const t = e.target.closest("button") ?? e.target;
  const fila = t.closest("[data-f]");
  if (fila) ficha(vista, Number(fila.dataset.f), fila);
  else if (t.matches("[data-marcar]")) pedirMarcar();
  else if (t.matches("[data-deshacer]")) deshacer();
  else if (t.matches("[data-quitar]")) {
    vista.elegidas = new Set();
    pintarSeleccion();
    $("res").querySelector("[data-todas]").focus();
  } else if (t.matches("[data-excel]")) descargar(t.dataset.excel);
  else if (t.matches("[data-limpiar]")) {
    vista.pregunta = $("q").value = "";
    Object.assign(vista, { conIA: false, correcciones: {} });
    cambiar(VACIO, "[data-k=periodo]");
  } else if (t.matches("[data-agrupar]")) cambiar({ agrupar_por_proveedor: !vista.filtros.agrupar_por_proveedor }, "[data-agrupar]");
  else if (t.dataset.c) {
    vista.columnas = t.dataset.c === "todas" ? Object.keys(COLUMNAS) : null;
    vista.abierto = true;
    pintar(vista);
    $("res").querySelector(".cols summary").focus();
  }
});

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

/* Documentos apartados */
function lista(documentos) {
  return `<ul class="docs">${documentos.map((x) => `<li><div><strong>${esc(x.archivo)}</strong><p>${esc(x.motivo)}</p></div>${/\.pdf$/i.test(x.archivo) ? `<a class="o" href="/api/revisar/pdf?archivo=${encodeURIComponent(x.archivo)}" target="_blank" rel="noopener" aria-label="Ver el PDF ${esc(x.archivo)}">Ver el PDF</a>` : ""}</li>`).join("")}</ul>`;
}
async function pintarApartados() {
  let todos;
  try {
    todos = await json("/api/revisar");
  } catch (e) {
    $("revisar").innerHTML = $("otros").innerHTML = `<h2>No se pudo cargar</h2><p class="mal">${esc(e.message)}</p>`;
    return;
  }
  const sinUsar = todos.filter((x) => !x.usada && !x.ajeno);
  const distintos = todos.filter((x) => x.usada);
  const ajenos = todos.filter((x) => x.ajeno);
  $("revisar").innerHTML = !sinUsar.length && !distintos.length
    ? '<h2>No hay facturas por revisar</h2><p class="suave">Todas las que se encontraron se pudieron usar.</p>'
    : `${sinUsar.length ? `<h2>${plural(sinUsar.length, "factura no se pudo usar", "facturas no se pudieron usar")}</h2><p class="suave">No aparecen en los resultados ni en los totales. Corrige o reemplaza el archivo y vuelve a procesar la carpeta.</p>${lista(sinUsar)}` : ""}
      ${distintos.length ? `<h2>${plural(distintos.length, "PDF no coincide con su XML", "PDF no coinciden con su XML")}</h2><p class="suave">La factura sí aparece, con los datos del XML.</p>${lista(distintos)}` : ""}`;
  $("otros").innerHTML = ajenos.length
    ? `<h2>${plural(ajenos.length, "documento no es factura", "documentos no son facturas")}</h2><p class="suave">No entran en los resultados ni en los totales. No tienes que hacer nada.</p>${lista(ajenos)}`
    : '<h2>Todos los documentos son facturas</h2><p class="suave">Aquí aparecen las notas de crédito, los recibos y otros documentos que encuentre en la carpeta.</p>';
}

/* Secciones, carpeta y estado */
const SECCIONES = ["facturas", "revisar", "otros"];
function mostrarSeccion() {
  const actual = SECCIONES.includes(location.hash.slice(1)) ? location.hash.slice(1) : "facturas";
  for (const x of SECCIONES) {
    $(x).hidden = x !== actual;
    const enlace = document.querySelector(`nav a[href="#${x}"]`);
    if (x === actual) enlace.setAttribute("aria-current", "page");
    else enlace.removeAttribute("aria-current");
  }
  if (actual !== "facturas") cerrarFicha();
  $("main").scrollTop = 0;
}
function pintarEstado() {
  const { proceso: p } = estado;
  const n = (v) => v.toLocaleString("en-US");
  $("aviso").hidden = !(estado.aviso || estado.demo);
  $("aviso").textContent = estado.aviso ?? "Demostración con facturas ficticias.";
  $("nfac").textContent = n(estado.facturas);
  $("nrev").textContent = n(estado.revisar);
  $("naje").textContent = n(estado.ajenos);
  $("est").innerHTML = p.activo ? `<b>Leyendo ${p.actual} de ${p.cantidad}</b><span class="suave">${esc(p.archivo)}</span>` : p.error ? `<span class="mal">${esc(p.error)}</span>` : "";
  $("bar").hidden = !p.activo;
  $("bar").max = p.cantidad || 1;
  $("bar").value = p.actual;
  $("aus").hidden = !p.ausentes.length;
  $("aus").textContent = `${plural(p.ausentes.length, "archivo ya no está", "archivos ya no están")}`;
  $("proc").disabled = p.activo || Boolean(estado.aviso);
  $("proc").textContent = p.activo ? "Procesando…" : estado.nuevos ? `Procesar ${plural(estado.nuevos, "nuevo", "nuevos")}` : "Procesar carpeta";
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
  return true;
}
async function refrescar() {
  if (await leerEstado()) await Promise.all([actualizar(), pintarApartados()]);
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
$("aus").onclick = () => dialogo("Archivos que ya no están", `<p>Sus facturas se conservan en la aplicación.</p><ul class="lista">${estado.proceso.ausentes.map((x) => `<li>${esc(x)}</li>`).join("")}</ul>`);
$("f").onsubmit = (e) => {
  e.preventDefault();
  const texto = $("q").value.trim();
  if (texto && estado) buscar(texto);
};
document.addEventListener("keydown", (e) => {
  if (e.key !== "Escape" || $("d").open || $("conf").open) return;
  const abierto = document.querySelector("details[open]");
  if (abierto) {
    abierto.open = vista.abierto = false;
    abierto.querySelector("summary").focus();
  } else if (!$("fic").hidden) cerrarFicha();
});
document.addEventListener("click", (e) => {
  document.querySelectorAll("details[open]").forEach((d) => {
    if (e.target.isConnected && !d.contains(e.target)) d.open = vista.abierto = false;
  });
});
window.addEventListener("hashchange", mostrarSeccion);
mostrarSeccion();
refrescar().then(() => { if (estado?.proceso.activo) seguirProceso(); });
