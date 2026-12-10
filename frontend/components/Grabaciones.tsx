"use client";

// Grabaciones guardadas: descargar los archivos y volver a analizarlas con los
// parámetros actuales (reprocesamiento offline, celda 11 del notebook).

import { useEffect, useState } from "react";
import { almacen, useAlmacen } from "@/lib/almacen";
import { api, baseApi } from "@/lib/api";
import { COLOR_ESTADO, duracionTexto, fechaHora, partirVeredicto, tonoVeredicto } from "@/lib/formato";
import type { Fila, Motor, Resumen as TResumen } from "@/lib/tipos";
import Graficas from "./Graficas";
import Resumen from "./Resumen";

interface Item {
  prefijo: string;
  modificado: number;
  tamano: number;
  archivos: Record<string, string>;
  resumen: Partial<TResumen> & { inicio?: number } | null;
}

interface Revision {
  prefijo: string;
  filas: Fila[];
  motor: Motor;
  resumen: TResumen;
  crudo: { fs: number; v: number[] };
}

export default function Grabaciones() {
  const config = useAlmacen((e) => e.config);
  const grab = useAlmacen((e) => e.grabacion);
  const [lista, setLista] = useState<Item[] | null>(null);
  const [carpeta, setCarpeta] = useState("");
  const [revision, setRevision] = useState<Revision | null>(null);
  const [cargando, setCargando] = useState<string | null>(null);

  async function cargar() {
    try {
      const r = await api<{ grabaciones: Item[]; carpeta: string }>("/api/grabaciones");
      setLista(r.grabaciones);
      setCarpeta(r.carpeta);
    } catch (e: any) {
      almacen.avisar(e.message, "error");
    }
  }

  useEffect(() => {
    cargar();
  }, [grab?.terminada, grab?.prefijo]);

  async function abrir(prefijo: string) {
    setCargando(prefijo);
    try {
      const r = await api<Revision>(`/api/grabaciones/${prefijo}/reprocesar`, { metodo: "POST", cuerpo: {} });
      setRevision(r);
      window.scrollTo({ top: 0, behavior: "smooth" });
    } catch (e: any) {
      almacen.avisar(e.message, "error");
    } finally {
      setCargando(null);
    }
  }

  if (revision && config) {
    const rawT = revision.crudo.v.map((_, i) => i / revision.crudo.fs);
    const item = lista?.find((x) => x.prefijo === revision.prefijo);
    return (
      <div className="vista-grabacion">
        <div className="vista-cabeza">
          <button className="boton suave" onClick={() => setRevision(null)}>
            Volver a la lista
          </button>
          <div>
            <h2>{revision.prefijo}</h2>
            <p className="nota">
              Reprocesada con los ajustes actuales. Sin comprobación de reposo, el umbral de actividad es {config.OFFLINE_ACTIVE_FRAC} × percentil 90
              del RMS, como en el reprocesamiento offline del notebook.
            </p>
          </div>
        </div>
        <Resumen resumen={revision.resumen} prefijo={revision.prefijo} archivos={item?.archivos} titulo="Resultado reprocesado" />
        <Graficas filas={revision.filas} motor={revision.motor} rawT={rawT} rawV={revision.crudo.v} rawVersion={1} config={config} revision />
        {item?.archivos.png && (
          <figure className="figura-png">
            <img src={`${baseApi()}/api/grabaciones/${revision.prefijo}/archivo/png`} alt={`Gráfico guardado de ${revision.prefijo} al terminar la grabación`} />
            <figcaption>Gráfico guardado al terminar la grabación (EMG_TestNN_resumen.png).</figcaption>
          </figure>
        )}
      </div>
    );
  }

  return (
    <div className="vista-lista">
      <div className="vista-cabeza">
        <div>
          <h2>Grabaciones</h2>
          <p className="nota">Carpeta: {carpeta || "—"}</p>
        </div>
        <button className="boton suave" onClick={cargar}>
          Actualizar
        </button>
      </div>
      {lista === null ? (
        <p className="vacio">Cargando…</p>
      ) : lista.length === 0 ? (
        <p className="vacio">Todavía no hay grabaciones. Conecta el BITalino o el simulador y aprieta Iniciar grabación en el Monitor.</p>
      ) : (
        <table className="tabla-grabaciones">
          <thead>
            <tr>
              <th scope="col">Ensayo</th>
              <th scope="col">Fecha</th>
              <th scope="col">Duración</th>
              <th scope="col">Estado máx.</th>
              <th scope="col">Veredicto</th>
              <th scope="col">Archivos</th>
              <th scope="col" aria-label="Acciones" />
            </tr>
          </thead>
          <tbody>
            {lista.map((g) => {
              const r = g.resumen;
              const [cabeza] = r?.veredicto ? partirVeredicto(r.veredicto) : ["Sin resumen"];
              const enCurso = grab && !grab.terminada && grab.prefijo === g.prefijo;
              return (
                <tr key={g.prefijo}>
                  <th scope="row">
                    {g.prefijo}
                    {r?.simulado && <span className="insignia gris">simulado</span>}
                  </th>
                  <td>{fechaHora(r?.inicio ?? g.modificado)}</td>
                  <td>{r?.duracion_s != null ? duracionTexto(r.duracion_s) : "—"}</td>
                  <td>
                    {r?.estado_max ? (
                      <span className="estado-punto">
                        <i style={{ background: COLOR_ESTADO[r.estado_max] }} />
                        {r.estado_max}
                      </span>
                    ) : (
                      "—"
                    )}
                  </td>
                  <td>
                    <span className={`veredicto-corto tono-${tonoVeredicto(r?.veredicto)}`} title={r?.veredicto}>
                      {enCurso ? "Grabando…" : cabeza}
                    </span>
                  </td>
                  <td className="enlaces-archivos">
                    {Object.entries(g.archivos).map(([tipo, nombre]) => (
                      <a key={tipo} href={`${baseApi()}/api/grabaciones/${g.prefijo}/archivo/${tipo}`} download={nombre} title={nombre}>
                        {tipo}
                      </a>
                    ))}
                  </td>
                  <td>
                    <button className="boton chico" disabled={!!enCurso || cargando === g.prefijo} onClick={() => abrir(g.prefijo)}>
                      {cargando === g.prefijo ? "Analizando…" : "Ver análisis"}
                    </button>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      )}
    </div>
  );
}
