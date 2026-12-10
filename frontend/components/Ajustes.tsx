"use client";

// Ajustes: todas las constantes de configuración de la Ver 4.6, agrupadas igual que en
// el notebook, más las de la app (pausas, conexión). Se guardan en datos/config.json.

import { useEffect, useMemo, useRef, useState } from "react";
import { almacen, useAlmacen } from "@/lib/almacen";
import { api, ErrorApi } from "@/lib/api";
import type { Campo, Config } from "@/lib/tipos";

function igual(a: any, b: any) {
  return JSON.stringify(a) === JSON.stringify(b);
}

function mostrar(campo: Campo, v: any): string {
  if (v === null || v === undefined) return "—";
  if (campo.tipo === "bool") return v ? "sí" : "no";
  if (campo.tipo === "porcentaje") return `${+(v * 100).toFixed(3)} %`;
  if (campo.tipo === "opcion" && campo.etiquetas_opciones) {
    const i = (campo.opciones ?? []).findIndex((o) => o === v);
    if (i >= 0) return campo.etiquetas_opciones[i];
  }
  if (Array.isArray(v)) return v.map((x) => +Number(x).toFixed(6)).join(" – ");
  if (typeof v === "number") return `${+v.toFixed(6)}${campo.unidad ? ` ${campo.unidad}` : ""}`;
  return String(v);
}

function Entrada({ campo, valor, cambiar, error }: { campo: Campo; valor: any; cambiar: (v: any) => void; error?: string }) {
  const id = `c-${campo.clave}`;
  const unidad = campo.tipo === "porcentaje" ? "%" : campo.unidad;
  if (campo.tipo === "bool") {
    return (
      <label className="interruptor" htmlFor={id}>
        <input id={id} type="checkbox" checked={!!valor} onChange={(e) => cambiar(e.target.checked)} />
        <span className="riel" aria-hidden />
        <span>{valor ? "Activado" : "Desactivado"}</span>
      </label>
    );
  }
  if (campo.tipo === "opcion") {
    const opciones = campo.opciones ?? [];
    return (
      <select id={id} value={String(valor)} onChange={(e) => cambiar(opciones.find((o) => String(o) === e.target.value))}>
        {opciones.map((o, i) => (
          <option key={String(o)} value={String(o)}>
            {campo.etiquetas_opciones?.[i] ?? String(o)}
          </option>
        ))}
      </select>
    );
  }
  if (campo.tipo === "rango" || campo.tipo === "vector") {
    const lista: any[] = Array.isArray(valor) ? valor : campo.defecto;
    return (
      <div className="entrada-multiple">
        {lista.map((v, i) => (
          <label key={i}>
            <span>{campo.nombres?.[i] ?? i + 1}</span>
            <input
              type="number"
              step={campo.paso ?? "any"}
              value={v ?? ""}
              aria-invalid={!!error}
              onChange={(e) => {
                const copia = [...lista];
                copia[i] = e.target.value === "" ? "" : Number(e.target.value);
                cambiar(copia);
              }}
            />
          </label>
        ))}
        {unidad && <span className="unidad">{unidad}</span>}
      </div>
    );
  }
  if (campo.tipo === "texto") {
    return <input id={id} value={valor ?? ""} spellCheck={false} onChange={(e) => cambiar(e.target.value)} aria-invalid={!!error} />;
  }
  const escala = campo.tipo === "porcentaje" ? 100 : 1;
  const mostrado = valor === "" || valor === null || valor === undefined ? "" : +(Number(valor) * escala).toPrecision(10);
  return (
    <div className="entrada-numero">
      <input
        id={id}
        type="number"
        step={campo.paso ? campo.paso * escala : "any"}
        min={campo.minimo != null ? campo.minimo * escala : undefined}
        max={campo.maximo != null ? campo.maximo * escala : undefined}
        value={mostrado}
        aria-invalid={!!error}
        onChange={(e) => cambiar(e.target.value === "" ? "" : Number(e.target.value) / escala)}
      />
      {unidad && <span className="unidad">{unidad}</span>}
    </div>
  );
}

export default function Ajustes({ abierto, cerrar }: { abierto: boolean; cerrar: () => void }) {
  const config = useAlmacen((e) => e.config);
  const fase = useAlmacen((e) => e.fase.fase);
  const [esquema, setEsquema] = useState<Campo[]>([]);
  const [carpeta, setCarpeta] = useState("");
  const [borrador, setBorrador] = useState<Config>({});
  const [errores, setErrores] = useState<Record<string, string>>({});
  const [avanzados, setAvanzados] = useState(false);
  const [buscar, setBuscar] = useState("");
  const [guardando, setGuardando] = useState(false);
  const cuerpo = useRef<HTMLDivElement>(null);
  const panel = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!abierto) return;
    api<{ esquema: Campo[]; valores: Config; carpeta_datos: string }>("/api/config")
      .then((r) => {
        setEsquema(r.esquema);
        setCarpeta(r.carpeta_datos);
        setBorrador(r.valores);
        setErrores({});
      })
      .catch((e) => almacen.avisar(`No se pudieron leer los ajustes: ${e.message}`, "error"));
    setTimeout(() => panel.current?.focus(), 50);
  }, [abierto]);

  useEffect(() => {
    if (!abierto) return;
    const tecla = (e: KeyboardEvent) => e.key === "Escape" && cerrar();
    window.addEventListener("keydown", tecla);
    return () => window.removeEventListener("keydown", tecla);
  }, [abierto, cerrar]);

  const cambiados = useMemo(
    () => Object.keys(borrador).filter((k) => config && !igual(borrador[k], config[k])),
    [borrador, config],
  );
  const secciones = useMemo(() => {
    const q = buscar.trim().toLowerCase();
    const grupos: { nombre: string; campos: Campo[] }[] = [];
    for (const c of esquema) {
      const coincide = !q || `${c.etiqueta} ${c.clave} ${c.ayuda}`.toLowerCase().includes(q);
      if (!coincide) continue;
      if (c.avanzado && !avanzados && !q && igual(borrador[c.clave], c.defecto)) continue;
      let g = grupos.find((x) => x.nombre === c.seccion);
      if (!g) grupos.push((g = { nombre: c.seccion, campos: [] }));
      g.campos.push(c);
    }
    return grupos;
  }, [esquema, buscar, avanzados, borrador]);
  const nAvanzados = esquema.filter((c) => c.avanzado).length;

  async function guardar() {
    const cambios = Object.fromEntries(cambiados.map((k) => [k, borrador[k]]));
    setGuardando(true);
    try {
      await api("/api/config", { metodo: "PUT", cuerpo: cambios });
      setErrores({});
      almacen.avisar(`Ajustes guardados (${cambiados.length}). Se aplican en la próxima medición.`, "ok");
    } catch (e: any) {
      if (e instanceof ErrorApi && e.datos?.errores) {
        setErrores(e.datos.errores);
        almacen.avisar(e.datos.errores._general ?? "Revisa los valores marcados.", "error");
      } else almacen.avisar(e.message, "error");
    } finally {
      setGuardando(false);
    }
  }

  async function restaurarTodo() {
    try {
      const r = await api<{ valores: Config }>("/api/config/restaurar", { metodo: "POST", cuerpo: null });
      setBorrador(r.valores);
      setErrores({});
      almacen.avisar("Se restauraron los valores del notebook Ver 4.6.", "ok");
    } catch (e: any) {
      almacen.avisar(e.message, "error");
    }
  }

  if (!abierto) return null;

  return (
    <div className="velo velo-lateral" onMouseDown={(e) => e.target === e.currentTarget && cerrar()}>
      <aside className="ajustes" role="dialog" aria-modal="true" aria-labelledby="ajustes-titulo" tabIndex={-1} ref={panel}>
        <header className="ajustes-cabeza">
          <div>
            <h2 id="ajustes-titulo">Ajustes</h2>
            <p className="nota">
              Parámetros del algoritmo Ver 4.6 y de la app.{fase !== "inactivo" && " La medición en curso sigue con los valores con que empezó."}
            </p>
          </div>
          <button className="icono" onClick={cerrar} aria-label="Cerrar ajustes">
            <svg viewBox="0 0 20 20" width="18" height="18" aria-hidden>
              <path d="M5 5l10 10M15 5L5 15" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" />
            </svg>
          </button>
        </header>
        <div className="ajustes-filtros">
          <input type="search" placeholder="Buscar un parámetro (p. ej. MDF_DROP o pendiente)" value={buscar} onChange={(e) => setBuscar(e.target.value)} />
          <label className="interruptor chico">
            <input type="checkbox" checked={avanzados} onChange={(e) => setAvanzados(e.target.checked)} />
            <span className="riel" aria-hidden />
            <span>Avanzados ({nAvanzados})</span>
          </label>
        </div>
        <nav className="ajustes-indice" aria-label="Secciones">
          {secciones.map((s) => (
            <button
              key={s.nombre}
              onClick={() => cuerpo.current?.querySelector(`[data-seccion="${s.nombre}"]`)?.scrollIntoView({ behavior: "smooth" })}
            >
              {s.nombre}
            </button>
          ))}
        </nav>
        <div className="ajustes-cuerpo" ref={cuerpo}>
          {errores._general && <p className="error-general">{errores._general}</p>}
          {secciones.map((s) => (
            <fieldset key={s.nombre} data-seccion={s.nombre}>
              <legend>{s.nombre}</legend>
              {s.campos.map((c) => {
                const valor = borrador[c.clave];
                const distintoDefecto = !igual(valor, c.defecto);
                const cambiado = config && !igual(valor, config[c.clave]);
                return (
                  <div key={c.clave} className={`ajuste ${cambiado ? "cambiado" : ""} ${errores[c.clave] ? "con-error" : ""}`}>
                    <div className="ajuste-texto">
                      <label htmlFor={`c-${c.clave}`}>{c.etiqueta}</label>
                      <code>{c.clave}</code>
                      {c.ayuda && <p>{c.ayuda}</p>}
                      {errores[c.clave] && <p className="error">{errores[c.clave]}</p>}
                    </div>
                    <div className="ajuste-control">
                      <Entrada campo={c} valor={valor} error={errores[c.clave]} cambiar={(v) => setBorrador((b) => ({ ...b, [c.clave]: v }))} />
                      {distintoDefecto && (
                        <button className="enlace" onClick={() => setBorrador((b) => ({ ...b, [c.clave]: c.defecto }))}>
                          Volver a {mostrar(c, c.defecto)}
                        </button>
                      )}
                    </div>
                  </div>
                );
              })}
            </fieldset>
          ))}
          {secciones.length === 0 && <p className="vacio">Ningún parámetro coincide con «{buscar}».</p>}
          <p className="nota carpeta">Carpeta de datos: {carpeta}</p>
        </div>
        <footer className="ajustes-pie">
          <button className="boton suave" onClick={restaurarTodo}>
            Restaurar valores del notebook
          </button>
          <span className="espacio" />
          {cambiados.length > 0 && (
            <button className="boton suave" onClick={() => config && setBorrador(config)}>
              Descartar
            </button>
          )}
          <button className="boton primario" disabled={!cambiados.length || guardando} onClick={guardar}>
            {cambiados.length ? `Guardar ${cambiados.length} ${cambiados.length === 1 ? "cambio" : "cambios"}` : "Sin cambios"}
          </button>
        </footer>
      </aside>
    </div>
  );
}
