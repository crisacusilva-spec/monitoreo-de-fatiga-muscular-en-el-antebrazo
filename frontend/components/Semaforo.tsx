"use client";

// Semáforo de la Ver 4.6: mismo estado (—, VERDE, AMARILLO, ROJO), mismos colores y
// mismo texto ("ALERTA: PAUSA ACTIVA", "(señal no confiable)") que el PanelEnVivo del notebook.

import { COLOR_ESTADO } from "@/lib/formato";
import type { EstadoSemaforo, Fila, Motor } from "@/lib/tipos";

const DESCRIPCION: Record<EstadoSemaforo, string> = {
  "—": "Todavía no hay índice de fatiga.",
  VERDE: "Sin signos de fatiga en la frecuencia mediana.",
  AMARILLO: "La frecuencia mediana empieza a bajar. Mantén la fuerza constante.",
  ROJO: "Fatiga confirmada: caída de MDF con pendiente significativa.",
};

export default function Semaforo({ fila, motor, pausado }: { fila: Fila | null; motor: Motor | null; pausado?: boolean }) {
  const estado: EstadoSemaforo = fila?.estado ?? "—";
  let titular: string = estado;
  if (motor?.alerta) titular = "ALERTA: PAUSA ACTIVA";
  else if (motor?.rms0 != null && !motor.confiable) titular = `${estado} (señal no confiable)`;

  const lamparas: EstadoSemaforo[] = ["ROJO", "AMARILLO", "VERDE"];
  return (
    <div className={`semaforo estado-${estado === "—" ? "nada" : estado.toLowerCase()}`}>
      <div className="carcasa" role="img" aria-label={`Semáforo: ${estado}`}>
        {lamparas.map((l) => (
          <span
            key={l}
            className={`lampara ${estado === l ? "encendida" : ""}`}
            style={{ "--color": COLOR_ESTADO[l] } as React.CSSProperties}
          />
        ))}
      </div>
      <div className="semaforo-texto">
        <p className={`titular ${motor?.alerta ? "titular-alerta" : ""}`} aria-live="polite">
          {titular}
        </p>
        <p className="descripcion">{fila && estado === "—" && fila.motivo ? fila.motivo : DESCRIPCION[estado]}</p>
        {fila && estado !== "—" && <p className="motivo">{fila.motivo}</p>}
        <div className="insignias">
          {motor && !motor.reposo_ok && <span className="insignia gris">Reposo sin PASS: índice suprimido</span>}
          {motor?.rms0 != null && !motor.confiable && (
            <span className="insignia ambar" title={motor.motivos_no_confiable.join("; ")}>
              Medición no confiable
            </span>
          )}
          {pausado && <span className="insignia azul">Alertas en pausa</span>}
          {motor?.mdf0 != null && (
            <span className="insignia neutra">
              Línea base: RMS0 {motor.rms0?.toFixed(1)} · MDF0 {motor.mdf0.toFixed(1)} Hz
            </span>
          )}
        </div>
      </div>
    </div>
  );
}
