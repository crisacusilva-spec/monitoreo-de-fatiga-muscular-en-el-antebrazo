"use client";

// Resumen del ensayo (resumen_ensayo() del notebook): veredicto y métricas.

import { baseApi } from "@/lib/api";
import { duracionTexto, num, partirVeredicto, tonoVeredicto } from "@/lib/formato";
import type { Resumen as TResumen } from "@/lib/tipos";

const NOMBRE_ARCHIVO: Record<string, string> = {
  crudo: "Señal cruda",
  bloques: "Bloques",
  tendencias: "Tendencias",
  png: "Gráfico",
  json: "Resumen",
};

export default function Resumen({
  resumen,
  prefijo,
  archivos,
  titulo,
}: {
  resumen: TResumen;
  prefijo: string;
  archivos?: Record<string, string>;
  titulo?: string;
}) {
  const tono = tonoVeredicto(resumen.veredicto);
  const [cabeza, cuerpo] = partirVeredicto(resumen.veredicto);
  return (
    <section className={`resumen tono-${tono}`} aria-labelledby={`r-${prefijo}`}>
      <div className="resumen-veredicto">
        <h3 id={`r-${prefijo}`}>{titulo ?? `Resultado de ${prefijo}`}</h3>
        <p className="veredicto-cabeza">{cabeza}</p>
        {cuerpo && <p className="veredicto-cuerpo">{cuerpo}</p>}
        {resumen.interrumpida && <p className="veredicto-cuerpo">La grabación se cortó porque se perdió la conexión.</p>}
        {resumen.simulado && <p className="nota">Señal simulada: no valida hardware ni electrodos.</p>}
      </div>
      <dl className="resumen-datos">
        <div>
          <dt>Contracción analizada</dt>
          <dd>{resumen.s_contraccion} s{resumen.duracion_s ? ` de ${duracionTexto(resumen.duracion_s)}` : ""}</dd>
        </div>
        <div>
          <dt>Bloques inválidos</dt>
          <dd>{num(resumen.pct_invalidos, 0)} %</dd>
        </div>
        <div>
          <dt>Línea base</dt>
          <dd>
            {resumen.mdf0 != null ? `RMS0 ${num(resumen.rms0, 1)} ADC · MDF0 ${num(resumen.mdf0, 1)} Hz (CV ${num(resumen.cv_mdf_base, 0)} %)` : "—"}
          </dd>
        </div>
        <div>
          <dt>Pendiente MDF</dt>
          <dd>
            {num(resumen.pend_mdf, 1, true)} %/min
            {resumen.ic_mdf != null && ` (IC95 ±${num(resumen.ic_mdf, 1)}, p = ${resumen.p_mdf != null ? resumen.p_mdf.toPrecision(3) : "—"})`}
          </dd>
        </div>
        <div>
          <dt>Pendiente RMS</dt>
          <dd>
            {num(resumen.pend_rms, 1, true)} %/min{resumen.p_rms != null && ` (p = ${resumen.p_rms.toPrecision(3)})`}
          </dd>
        </div>
        <div>
          <dt>Caída de MDF</dt>
          <dd>
            final {num(resumen.caida_final, 1)} %{resumen.caida_ajuste != null && ` · recta robusta ${num(resumen.caida_ajuste, 1)} %`}
          </dd>
        </div>
        <div>
          <dt>SNR</dt>
          <dd>
            {resumen.snr != null ? `${num(resumen.snr, 1)}× reposo` : "sin dato de reposo"} · {resumen.confiable ? "confiable" : "no confiable"}
          </dd>
        </div>
        <div>
          <dt>Estado máximo · alerta</dt>
          <dd>
            {resumen.estado_max} ·{" "}
            {resumen.t_alertas?.length
              ? resumen.t_alertas.map((t) => `${num(t, 1)} s`).join(", ")
              : resumen.t_alerta != null
                ? `${num(resumen.t_alerta, 1)} s`
                : "no"}
          </dd>
        </div>
        <div>
          <dt>Muestras perdidas</dt>
          <dd>{resumen.perdidas}</dd>
        </div>
      </dl>
      {archivos && (
        <div className="resumen-archivos">
          {Object.entries(archivos).map(([tipo, nombre]) => (
            <a key={tipo} className="archivo" href={`${baseApi()}/api/grabaciones/${prefijo}/archivo/${tipo}`} download={nombre}>
              <span>{NOMBRE_ARCHIVO[tipo] ?? tipo}</span>
              <small>{nombre}</small>
            </a>
          ))}
        </div>
      )}
    </section>
  );
}
