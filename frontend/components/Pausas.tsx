"use client";

// Pausas: tomar una pausa cuando quieras, editar las plantillas y ver el historial.

import { useEffect, useState } from "react";
import { almacen, useAlmacen } from "@/lib/almacen";
import { api, post } from "@/lib/api";
import { num } from "@/lib/formato";
import type { Plantilla } from "@/lib/tipos";

interface Registro {
  nombre: string;
  origen: string;
  inicio: string;
  fin: string;
  duracion_planeada_min: number;
  duracion_real_min: number;
  completado: boolean;
}

export function TomarPausa({ compacto }: { compacto?: boolean }) {
  const plantillasVivo = useAlmacen((e) => e.plantillas);
  const descanso = useAlmacen((e) => e.descanso);
  const [plantillas, setPlantillas] = useState<Plantilla[]>([]);
  const [libre, setLibre] = useState("5");

  useEffect(() => {
    api<{ plantillas: Plantilla[] }>("/api/descansos")
      .then((r) => setPlantillas(r.plantillas))
      .catch(() => undefined);
  }, []);
  useEffect(() => {
    if (plantillasVivo) setPlantillas(plantillasVivo);
  }, [plantillasVivo]);

  async function iniciar(nombre: string, minutos: number) {
    try {
      await post("/api/descanso/iniciar", { nombre, minutos });
    } catch (e: any) {
      almacen.avisar(e.message, "error");
    }
  }

  const enPausa = !!descanso?.actual;
  return (
    <div className={`tomar-pausa ${compacto ? "compacto" : ""}`}>
      <div className="chips">
        {plantillas.map((p) => (
          <button key={p.nombre} className="chip" disabled={enPausa} onClick={() => iniciar(p.nombre, p.duracion_min)}>
            {p.nombre} · {num(p.duracion_min, 0)} min
          </button>
        ))}
      </div>
      <div className="pausa-libre">
        <label>
          <input type="number" min={1} max={240} value={libre} onChange={(e) => setLibre(e.target.value)} aria-label="Minutos de pausa libre" />
          <span>min</span>
        </label>
        <button className="boton" disabled={enPausa || !(Number(libre) >= 1)} onClick={() => iniciar("Pausa libre", Number(libre))}>
          Tomar pausa
        </button>
      </div>
    </div>
  );
}

export default function Pausas() {
  const descanso = useAlmacen((e) => e.descanso);
  const [historial, setHistorial] = useState<Registro[]>([]);
  const [plantillas, setPlantillas] = useState<Plantilla[]>([]);
  const [editando, setEditando] = useState(false);

  async function cargar() {
    try {
      const r = await api<{ historial: Registro[]; plantillas: Plantilla[] }>("/api/descansos");
      setHistorial(r.historial);
      setPlantillas(r.plantillas);
    } catch (e: any) {
      almacen.avisar(e.message, "error");
    }
  }

  useEffect(() => {
    cargar();
  }, [descanso?.actual?.inicio, descanso?.hoy.cantidad]);

  async function guardarPlantillas() {
    try {
      const r = await api<{ plantillas: Plantilla[] }>("/api/descansos/plantillas", { metodo: "PUT", cuerpo: plantillas });
      setPlantillas(r.plantillas);
      setEditando(false);
      almacen.avisar("Plantillas guardadas.", "ok");
    } catch (e: any) {
      almacen.avisar(e.message, "error");
    }
  }

  const porDia = historial.reduce<Record<string, Registro[]>>((acc, r) => {
    const dia = r.inicio.slice(0, 10);
    (acc[dia] ??= []).push(r);
    return acc;
  }, {});

  return (
    <div className="vista-pausas">
      <section className="tarjeta">
        <header className="tarjeta-cabeza">
          <h2>Tomar una pausa ahora</h2>
        </header>
        <p className="ayuda">Durante la pausa no se dispara la alerta de fatiga. Al terminar, la vigilancia vuelve sola.</p>
        <TomarPausa />
      </section>

      <section className="tarjeta">
        <header className="tarjeta-cabeza">
          <h2>Plantillas</h2>
          {!editando && (
            <button className="boton suave chico" onClick={() => setEditando(true)}>
              Editar
            </button>
          )}
        </header>
        {editando ? (
          <div className="editor-plantillas">
            {plantillas.map((p, i) => (
              <div key={i} className="fila-plantilla">
                <input
                  value={p.nombre}
                  aria-label="Nombre"
                  onChange={(e) => setPlantillas(plantillas.map((x, j) => (j === i ? { ...x, nombre: e.target.value } : x)))}
                />
                <input
                  type="number"
                  min={0.5}
                  max={240}
                  value={p.duracion_min}
                  aria-label="Minutos"
                  onChange={(e) => setPlantillas(plantillas.map((x, j) => (j === i ? { ...x, duracion_min: Number(e.target.value) } : x)))}
                />
                <span>min</span>
                <button className="enlace" onClick={() => setPlantillas(plantillas.filter((_, j) => j !== i))}>
                  Quitar
                </button>
              </div>
            ))}
            <div className="fila-botones">
              <button className="boton suave" onClick={() => setPlantillas([...plantillas, { nombre: "Nueva pausa", duracion_min: 5 }])}>
                Agregar plantilla
              </button>
              <span className="espacio" />
              <button className="boton suave" onClick={() => { setEditando(false); cargar(); }}>
                Descartar
              </button>
              <button className="boton primario" onClick={guardarPlantillas}>
                Guardar plantillas
              </button>
            </div>
          </div>
        ) : (
          <ul className="lista-plantillas">
            {plantillas.map((p) => (
              <li key={p.nombre}>
                {p.nombre} <span>{num(p.duracion_min, 0)} min</span>
              </li>
            ))}
          </ul>
        )}
      </section>

      <section className="tarjeta historial">
        <header className="tarjeta-cabeza">
          <h2>Historial</h2>
          <span className="nota">
            Hoy: {descanso?.hoy.cantidad ?? 0} pausas, {num(descanso?.hoy.minutos ?? 0, (descanso?.hoy.minutos ?? 0) < 10 ? 1 : 0)} min
          </span>
        </header>
        {historial.length === 0 ? (
          <p className="vacio">Todavía no hay pausas registradas.</p>
        ) : (
          Object.entries(porDia).map(([dia, registros]) => (
            <div key={dia} className="dia">
              <h3>
                {new Date(`${dia}T12:00:00`).toLocaleDateString("es-CL", { weekday: "long", day: "numeric", month: "long" })}
              </h3>
              <ul>
                {registros.map((r) => (
                  <li key={r.inicio}>
                    <span className="hora">{r.inicio.slice(11, 16)}</span>
                    <span className={`origen origen-${r.origen}`}>{r.nombre}</span>
                    <span>
                      {num(r.duracion_real_min, 1)} de {num(r.duracion_planeada_min, r.duracion_planeada_min < 1 ? 1 : 0)} min
                    </span>
                    <span className="nota">{r.completado ? "completa" : "terminada antes"}</span>
                  </li>
                ))}
              </ul>
            </div>
          ))
        )}
      </section>
    </div>
  );
}
