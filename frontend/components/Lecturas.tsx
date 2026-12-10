"use client";

// Equivalente a texto_info() del notebook: las lecturas del último bloque.

import { duracionTexto, num, reloj } from "@/lib/formato";
import type { Config, Fila, Grabacion, Motor } from "@/lib/tipos";

function Dato({ etiqueta, valor, unidad, tono }: { etiqueta: string; valor: string; unidad?: string; tono?: string }) {
  return (
    <div className={`dato ${tono ?? ""}`}>
      <dt>{etiqueta}</dt>
      <dd>
        {valor}
        {unidad && valor !== "—" && <small> {unidad}</small>}
      </dd>
    </div>
  );
}

export default function Lecturas({
  fila,
  motor,
  grab,
  config,
  simulado,
}: {
  fila: Fila | null;
  motor: Motor | null;
  grab: Grabacion | null;
  config: Config;
  simulado: boolean;
}) {
  const fs = grab?.fs ?? 1000;
  const n = grab?.n ?? 0;
  const objetivo = config.MVC_OBJETIVO_PCT ?? [40, 60];
  const calidadOk = !fila || fila.calidad === "OK";
  const pFmt = fila?.p_ventana != null ? (fila.p_ventana < 0.001 ? "<0,001" : num(fila.p_ventana, 3)) : "—";
  return (
    <div className="lecturas">
      <dl className="lecturas-principales">
        <Dato etiqueta="RMS" valor={num(fila?.rms, 1)} unidad={`ADC (${num(fila?.rms_rel_pct, 0, true)} %)`} />
        <Dato etiqueta="MDF" valor={num(fila?.mdf, 1)} unidad="Hz" />
        <Dato
          etiqueta="Caída de MDF"
          valor={num(fila?.caida_pct, 1)}
          unidad="%"
          tono={
            fila?.caida_pct != null && fila.caida_pct >= 100 * (config.MDF_DROP_ROJO ?? 0.05)
              ? "tono-rojo"
              : fila?.caida_pct != null && fila.caida_pct >= 100 * (config.MDF_DROP_AMARILLO ?? 0.04)
                ? "tono-ambar"
                : ""
          }
        />
        <Dato etiqueta="Pendiente 20 s" valor={num(fila?.pend_ventana, 1, true)} unidad={`%/min · p ${pFmt}`} />
      </dl>
      <dl className="lecturas-secundarias">
        <Dato etiqueta="Tiempo" valor={fila ? `${num(fila.t, 1)} s` : "—"} />
        <Dato etiqueta="Músculo" valor={fila ? (fila.activo ? "activo" : "en reposo") : "—"} />
        <Dato etiqueta="%MVC" valor={num(fila?.mvc_pct, 0)} unidad={`(objetivo ${objetivo[0]}–${objetivo[1]})`} />
        {config.MOSTRAR_LOGISTICA && <Dato etiqueta="P logística" valor={num(fila?.p_logit, 0)} unidad="% (no validada)" />}
        <Dato etiqueta="SNR" valor={motor?.snr != null ? `${num(motor.snr, 1)}×` : "—"} />
        <Dato etiqueta="Confiable" valor={motor?.rms0 != null ? (motor.confiable ? "sí" : "no") : "—"} />
        <Dato
          etiqueta="Muestras"
          valor={grab ? `${n.toLocaleString("es-CL")} / ${grab.n_total ? grab.n_total.toLocaleString("es-CL") : "∞"}` : "—"}
        />
        <Dato etiqueta="Perdidas · lentos" valor={grab ? `${grab.perdidas} · ${grab.lentos}` : "—"} />
        <Dato etiqueta="Calidad" valor={fila ? fila.calidad.replaceAll(";", " · ") : "—"} tono={calidadOk ? "" : "tono-ambar"} />
        <Dato etiqueta="Criterio" valor={`${config.CRITERIO_ALERTA ?? "mdf"} · ${config.CAIDA_METODO ?? "ajuste"}`} />
        <Dato etiqueta="Dispositivo" valor={`${simulado ? "SIMULADO" : "BITalino"} · A${(config.CANAL ?? 0) + 1}`} />
        <Dato
          etiqueta="Grabación"
          valor={grab ? `${grab.prefijo} · ${reloj(n / fs)} de ${duracionTexto(grab.duracion_s)}` : "—"}
        />
      </dl>
    </div>
  );
}
