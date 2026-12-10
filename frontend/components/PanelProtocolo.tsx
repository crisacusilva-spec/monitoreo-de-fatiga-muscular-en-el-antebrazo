"use client";

// Protocolo de la Ver 4.6: 1) comprobación de reposo, 2) MVC (opcional), 3) grabación
// con duración configurable.

import { useEffect, useState } from "react";
import { almacen, useAlmacen } from "@/lib/almacen";
import { post } from "@/lib/api";
import { duracionTexto, num, reloj } from "@/lib/formato";

const PRESETS = [60, 120, 300, 600, 1800];

function ElegirDuracion({ deshabilitado }: { deshabilitado: boolean }) {
  const config = useAlmacen((e) => e.config);
  const [ilimitada, setIlimitada] = useState(false);
  const [min, setMin] = useState("2");
  const [seg, setSeg] = useState("0");

  useEffect(() => {
    if (!config) return;
    setIlimitada(!!config.DURACION_ILIMITADA);
    const d = Number(config.DURACION ?? 120);
    setMin(String(Math.floor(d / 60)));
    setSeg(String(Math.round(d % 60)));
  }, [config?.DURACION, config?.DURACION_ILIMITADA]);

  const segundos = (Number(min) || 0) * 60 + (Number(seg) || 0);
  const valida = ilimitada || (segundos >= 10 && segundos <= 36000);

  async function grabar() {
    if (!valida) {
      almacen.avisar("La duración debe estar entre 10 s y 10 horas.", "advertencia");
      return;
    }
    try {
      await post("/api/grabacion/iniciar", { duracion_s: ilimitada ? null : segundos, ilimitada });
    } catch (e: any) {
      almacen.avisar(e.message, "error");
    }
  }

  return (
    <div className="duracion">
      <span className="etiqueta-campo" id="l-duracion">Duración</span>
      <div className="chips" role="group" aria-labelledby="l-duracion">
        {PRESETS.map((p) => (
          <button
            key={p}
            className={`chip ${!ilimitada && segundos === p ? "activo" : ""}`}
            disabled={deshabilitado}
            onClick={() => {
              setIlimitada(false);
              setMin(String(Math.floor(p / 60)));
              setSeg("0");
            }}
          >
            {p / 60} min
          </button>
        ))}
        <button className={`chip ${ilimitada ? "activo" : ""}`} disabled={deshabilitado} onClick={() => setIlimitada(true)}>
          Sin límite
        </button>
      </div>
      {!ilimitada && (
        <div className="duracion-exacta">
          <label>
            <input type="number" min={0} max={600} value={min} disabled={deshabilitado} onChange={(e) => setMin(e.target.value)} aria-label="Minutos" />
            <span>min</span>
          </label>
          <label>
            <input type="number" min={0} max={59} value={seg} disabled={deshabilitado} onChange={(e) => setSeg(e.target.value)} aria-label="Segundos" />
            <span>s</span>
          </label>
        </div>
      )}
      {ilimitada && <p className="ayuda">Graba hasta que aprietes Detener. Útil para vigilar una jornada de trabajo.</p>}
      <button className="boton primario grande" disabled={deshabilitado || !valida} onClick={grabar}>
        Iniciar grabación {ilimitada ? "" : `de ${duracionTexto(segundos)}`}
      </button>
    </div>
  );
}

export default function PanelProtocolo() {
  const fase = useAlmacen((e) => e.fase);
  const con = useAlmacen((e) => e.conexion);
  const reposo = useAlmacen((e) => e.reposo);
  const mvc = useAlmacen((e) => e.mvc);
  const grab = useAlmacen((e) => e.grabacion);
  const config = useAlmacen((e) => e.config);
  const conectado = con?.estado === "conectado";
  const ocupado = fase.fase !== "inactivo";
  const d = fase.detalle ?? {};

  async function accion(ruta: string, cuerpo: any = {}) {
    try {
      await post(ruta, cuerpo);
    } catch (e: any) {
      almacen.avisar(e.message, "error");
    }
  }

  const progresoGrab = grab && !grab.terminada && grab.n_total ? grab.n / grab.n_total : null;

  return (
    <section className="tarjeta protocolo" aria-labelledby="t-protocolo">
      <header className="tarjeta-cabeza">
        <h2 id="t-protocolo">Protocolo</h2>
        {!conectado && <span className="nota">Conecta primero</span>}
      </header>

      <ol className="pasos">
        <li className={`paso ${fase.fase === "reposo" ? "en-curso" : reposo ? (reposo.ok ? "hecho" : "aviso") : ""}`}>
          <div className="paso-cabeza">
            <span className="paso-num">1</span>
            <div>
              <h3>Reposo</h3>
              <p className="ayuda">{config?.REST_CHECK_S ?? 15} s con el antebrazo relajado. Define el umbral de actividad.</p>
            </div>
          </div>
          {fase.fase === "reposo" ? (
            <div className="progreso-fase">
              <div className="pista">
                <span style={{ width: `${(100 * (d.transcurrido_s ?? 0)) / (d.total_s || 1)}%` }} />
              </div>
              <span>{reloj((d.total_s ?? 0) - (d.transcurrido_s ?? 0))}</span>
            </div>
          ) : reposo ? (
            <div className={`resultado ${reposo.ok ? "ok" : "warn"}`}>
              <strong>{reposo.ok ? "PASS" : "WARN"}</strong>
              <span>
                RMS {num(reposo.mediana, 2)} ADC ({num(reposo.mediana_uv, 1)} µV) · umbral {num(reposo.umbral, 2)} ADC · máx/mín{" "}
                {num(reposo.razon_max_min, 2)}
              </span>
              {!reposo.ok && <span className="motivos">{reposo.motivos.join("; ")}. El índice quedará suprimido; corrige y repite.</span>}
              <details>
                <summary>Líneas de red y saturación</summary>
                <p>
                  Clipping: {reposo.clipped} muestras ({num(reposo.clipped_pct, 3)} %) · potencia residual cerca de la red:{" "}
                  {reposo.fraccion_red != null ? `${num(100 * reposo.fraccion_red, 1)} %` : "—"}
                </p>
                <p className="lineas-red">
                  {reposo.lineas.map((l) => (
                    <span key={l.hz}>
                      {l.hz} Hz <b>{num(l.rms, 1)}</b>
                    </span>
                  ))}
                </p>
              </details>
            </div>
          ) : null}
          {fase.fase !== "reposo" && (
            <button className="boton" disabled={!conectado || ocupado} onClick={() => accion("/api/reposo/iniciar")}>
              {reposo ? "Repetir reposo" : "Comprobar reposo"}
            </button>
          )}
        </li>

        <li className={`paso ${fase.fase === "mvc" ? "en-curso" : mvc ? "hecho" : ""}`}>
          <div className="paso-cabeza">
            <span className="paso-num">2</span>
            <div>
              <h3>
                MVC <span className="opcional">opcional</span>
              </h3>
              <p className="ayuda">
                {config?.MVC_TRIALS ?? 3} contracciones máximas de {config?.MVC_S ?? 5} s. Permite controlar la fuerza (%MVC).
              </p>
            </div>
          </div>
          {fase.fase === "mvc" ? (
            <div className="progreso-fase mvc-vivo">
              <span>
                Ensayo {d.ensayo}/{d.ensayos} · {d.etapa === "cuenta" ? "prepárate" : d.etapa === "contraer" ? "contrae al máximo" : "descansa"}
              </span>
              <strong>{Math.ceil(d.restante_s ?? 0)} s</strong>
            </div>
          ) : mvc ? (
            <div className="resultado ok">
              <strong>{num(mvc.mvc_rms, 1)} ADC</strong>
              <span>
                Objetivo {mvc.objetivo_pct[0]}–{mvc.objetivo_pct[1]} % MVC = {num(mvc.objetivo[0], 1)}–{num(mvc.objetivo[1], 1)} ADC
              </span>
              {mvc.aviso_umbral && <span className="motivos">No supera el umbral de actividad; revisa los electrodos.</span>}
            </div>
          ) : null}
          {fase.fase !== "mvc" && (
            <div className="fila-botones">
              <button className="boton" disabled={!conectado || ocupado} onClick={() => accion("/api/mvc/iniciar")}>
                {mvc ? "Repetir MVC" : "Calibrar MVC"}
              </button>
              {mvc && (
                <button className="boton suave" disabled={ocupado} onClick={() => accion("/api/mvc/borrar")}>
                  Quitar
                </button>
              )}
            </div>
          )}
        </li>

        <li className={`paso ${fase.fase === "grabando" ? "en-curso" : grab?.terminada ? "hecho" : ""}`}>
          <div className="paso-cabeza">
            <span className="paso-num">3</span>
            <div>
              <h3>Grabación</h3>
              <p className="ayuda">Contrae y mantén la fuerza constante. Se guardan los CSV crudo, bloques y tendencias.</p>
            </div>
          </div>
          {fase.fase === "grabando" && grab ? (
            <div className="grabando">
              <div className="progreso-fase">
                <div className={`pista ${progresoGrab === null ? "indeterminada" : ""}`}>
                  <span style={{ width: progresoGrab === null ? "100%" : `${100 * progresoGrab}%` }} />
                </div>
                <span>
                  {reloj(grab.n / grab.fs)}
                  {grab.n_total ? ` / ${reloj(grab.n_total / grab.fs)}` : ""}
                </span>
              </div>
              <div className="fila-botones">
                {grab.n_total && (
                  <button
                    className="boton suave"
                    onClick={() => accion("/api/grabacion/duracion", { duracion_s: grab.n_total! / grab.fs + 60 })}
                  >
                    +1 min
                  </button>
                )}
                {grab.n_total && (
                  <button className="boton suave" onClick={() => accion("/api/grabacion/duracion", { ilimitada: true })}>
                    Sin límite
                  </button>
                )}
              </div>
            </div>
          ) : (
            <ElegirDuracion deshabilitado={!conectado || ocupado} />
          )}
        </li>
      </ol>

      {ocupado && (
        <button className="boton peligro grande" onClick={() => accion("/api/detener")}>
          Detener {fase.fase === "grabando" ? "grabación" : fase.fase === "mvc" ? "calibración" : "comprobación"}
        </button>
      )}
    </section>
  );
}
