"use client";

// Los cuatro gráficos del panel en vivo de la Ver 4.6 (PanelEnVivo + graficar_ensayo):
//   señal cruda · RMS por bloque · MDF por bloque · indicadores de fatiga con franja del semáforo.

import { useMemo, useState } from "react";
import { COLOR_ESTADO } from "@/lib/formato";
import type { Config, Fila, Motor } from "@/lib/tipos";
import Grafica, { type Franja, type LineaH } from "./Grafica";

export const COLOR = {
  crudo: "#0e6e8c",
  rms: "#c8364a",
  rmsTodos: "#9aa9a5",
  mdf: "#6d3fd6",
  caida: "#6d3fd6",
  logit: "#0f2a26",
  recta: "#0f2a26",
};

interface Props {
  filas: Fila[];
  motor: Motor | null;
  rawT: number[];
  rawV: number[];
  rawVersion: number;
  config: Config;
  revision?: boolean; // grabación guardada: se muestra completa
  enCurso?: boolean;
}

function Leyenda({ items }: { items: { color: string; texto: string; tipo?: "linea" | "guion" | "punto" | "puntos" }[] }) {
  return (
    <ul className="leyenda">
      {items.map((it) => (
        <li key={it.texto}>
          <span className={`muestra muestra-${it.tipo ?? "linea"}`} style={{ color: it.color }} />
          {it.texto}
        </li>
      ))}
    </ul>
  );
}

export default function Graficas({ filas, motor, rawT, rawV, rawVersion, config, revision, enCurso }: Props) {
  const [todo, setTodo] = useState(false);
  const verTodo = revision || todo;
  const ventanaBloques: number = config.BLOCK_WINDOW_S ?? 60;
  const ventanaCruda: number = config.RAW_WINDOW_S ?? 5;
  const rojo: number = config.MDF_DROP_ROJO ?? 0.05;
  const amarillo: number = config.MDF_DROP_AMARILLO ?? 0.04;
  const logistica: boolean = !!config.MOSTRAR_LOGISTICA;
  const umbralLogit: number = config.LOGIT_UMBRAL ?? 50;
  const refresco: number = Math.max(1, config.PANEL_REFRESH_BLOCKS ?? 1);

  // Con PANEL_REFRESH_BLOCKS > 1, los gráficos por bloque se redibujan cada k bloques (como el notebook).
  const nVisibles = enCurso ? filas.length - (filas.length % refresco) : filas.length;

  const datos = useMemo(() => {
    const f = filas.slice(0, nVisibles);
    const t = f.map((x) => x.t);
    return {
      t,
      rmsTodos: f.map((x) => x.rms),
      rmsActivo: f.map((x) => (x.activo ? x.rms : null)),
      mdf: f.map((x) => (x.activo && x.valido ? x.mdf : null)),
      caida: f.map((x) => x.caida_pct),
      logit: f.map((x) => x.p_logit),
      franjas: f.map<Franja>((x) => ({ x0: x.t - 0.5, x1: x.t + 0.5, color: COLOR_ESTADO[x.estado] ?? "#d1d5db" })),
    };
  }, [filas, nVisibles]);

  const tUlt = datos.t.length ? datos.t[datos.t.length - 1] : 0;
  const derecha = Math.max(ventanaBloques, tUlt + 0.5);
  const xB: [number, number] = verTodo ? [0, Math.max(10, tUlt + 1)] : [derecha - ventanaBloques, derecha];

  const rawUlt = rawT.length ? rawT[rawT.length - 1] : 0;
  const xR: [number, number] = revision
    ? [0, Math.max(1, rawUlt)]
    : [Math.max(0, rawUlt - ventanaCruda), Math.max(ventanaCruda, rawUlt)];

  const alertas = (motor?.t_alertas ?? []).map((x) => ({ x, color: COLOR_ESTADO.ROJO, etiqueta: "alerta" }));

  const lineasRms: LineaH[] = motor?.rms0 ? [{ y: motor.rms0, color: COLOR.rms, guiones: [6, 4], etiqueta: "RMS0" }] : [];
  const lineasMdf: LineaH[] = motor?.mdf0
    ? [
        { y: motor.mdf0, color: COLOR.mdf, guiones: [6, 4], etiqueta: "MDF0" },
        { y: motor.mdf0 * (1 - amarillo), color: "#c99a06", guiones: [2, 3] },
        { y: motor.mdf0 * (1 - rojo), color: COLOR_ESTADO.ROJO, guiones: [2, 3], etiqueta: `−${+(rojo * 100).toFixed(1)} %` },
      ]
    : [];

  const recta = useMemo(() => {
    if (!motor?.ajuste || config.CAIDA_METODO !== "ajuste" || !datos.t.length) return null;
    const [pend, inter, t0] = motor.ajuste;
    const t1 = datos.t[datos.t.length - 1];
    return { x: [t0, t1], y: [inter + pend * t0, inter + pend * t1] };
  }, [motor?.ajuste, config.CAIDA_METODO, datos.t]);

  return (
    <div className="graficas">
      <section className="panel-grafica ancho">
        <header>
          <h3>Señal cruda</h3>
          <span className="nota">{revision ? "grabación completa" : `últimos ${ventanaCruda} s`} · ADC · canal A{(config.CANAL ?? 0) + 1}</span>
        </header>
        <Grafica
          series={[{ x: rawT, y: rawV, color: COLOR.crudo, ancho: 1, nombre: "ADC", decimales: 0 }]}
          xMin={xR[0]}
          xMax={xR[1]}
          alto={170}
          version={rawVersion}
          etiquetaVacia="La señal aparece al medir"
        />
      </section>

      <div className="fila-dos">
        <section className="panel-grafica">
          <header>
            <h3>RMS por bloque</h3>
            <Leyenda
              items={[
                { color: COLOR.rmsTodos, texto: "todos" },
                { color: COLOR.rms, texto: "activos", tipo: "puntos" },
                ...(motor?.rms0 ? [{ color: COLOR.rms, texto: "RMS0", tipo: "guion" as const }] : []),
              ]}
            />
          </header>
          <Grafica
            series={[
              { x: datos.t, y: datos.rmsTodos, color: COLOR.rmsTodos, ancho: 1, nombre: "RMS", decimales: 2 },
              { x: datos.t, y: datos.rmsActivo, color: COLOR.rms, puntos: true },
            ]}
            lineasH={lineasRms}
            lineasV={alertas}
            xMin={xB[0]}
            xMax={xB[1]}
            alto={210}
            etiquetaVacia="Sin bloques todavía"
          />
        </section>
        <section className="panel-grafica">
          <header>
            <h3>MDF por bloque</h3>
            <Leyenda
              items={[
                { color: COLOR.mdf, texto: "activos válidos", tipo: "puntos" },
                ...(recta ? [{ color: COLOR.recta, texto: "recta robusta" }] : []),
                ...(motor?.mdf0 ? [{ color: COLOR.mdf, texto: "MDF0", tipo: "guion" as const }] : []),
              ]}
            />
          </header>
          <Grafica
            series={[
              { x: datos.t, y: datos.mdf, color: COLOR.mdf, puntos: true, nombre: "MDF Hz" },
              ...(recta ? [{ x: recta.x, y: recta.y, color: COLOR.recta, ancho: 2 }] : []),
            ]}
            lineasH={lineasMdf}
            lineasV={alertas}
            xMin={xB[0]}
            xMax={xB[1]}
            alto={210}
            etiquetaVacia="Sin bloques activos todavía"
          />
        </section>
      </div>

      <section className="panel-grafica ancho">
        <header>
          <h3>Índice de fatiga</h3>
          <Leyenda
            items={[
              { color: COLOR.caida, texto: config.CAIDA_METODO === "ajuste" ? "caída de MDF (recta robusta)" : "caída de MDF" },
              ...(logistica ? [{ color: COLOR.logit, texto: "P logística (no validada)" }] : []),
              { color: "#c99a06", texto: `amarillo ${+(amarillo * 100).toFixed(1)} %`, tipo: "guion" as const },
              { color: COLOR_ESTADO.ROJO, texto: `rojo ${+(rojo * 100).toFixed(1)} %`, tipo: "guion" as const },
            ]}
          />
          {!revision && (
            <div className="segmentado chico" role="group" aria-label="Rango de tiempo">
              <button className={!todo ? "activo" : ""} onClick={() => setTodo(false)}>
                {ventanaBloques} s
              </button>
              <button className={todo ? "activo" : ""} onClick={() => setTodo(true)}>
                Todo
              </button>
            </div>
          )}
        </header>
        <Grafica
          series={[
            { x: datos.t, y: datos.caida, color: COLOR.caida, ancho: 1.8, nombre: "Caída %" },
            ...(logistica ? [{ x: datos.t, y: datos.logit, color: COLOR.logit, ancho: 1.4, nombre: "P logística %", decimales: 0 }] : []),
          ]}
          lineasH={[
            { y: 100 * rojo, color: COLOR_ESTADO.ROJO, guiones: [2, 3] },
            { y: 100 * amarillo, color: "#c99a06", guiones: [2, 3] },
            ...(logistica ? [{ y: umbralLogit, color: "#6b7280", guiones: [2, 3] }] : []),
          ]}
          lineasV={alertas}
          franjas={datos.franjas}
          xMin={xB[0]}
          xMax={xB[1]}
          yMin={-20}
          yMax={logistica ? 100 : 50}
          alto={220}
          etiquetaVacia="El índice aparece después de la línea base"
        />
        <p className="pie-grafica">Franja inferior: semáforo de cada bloque de 1 s. Líneas rojas verticales: alertas.</p>
      </section>
    </div>
  );
}
