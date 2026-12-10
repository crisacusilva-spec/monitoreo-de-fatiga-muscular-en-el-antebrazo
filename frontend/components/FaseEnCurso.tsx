"use client";

// Instrucciones grandes mientras corre la comprobación de reposo o la calibración MVC.

import { num } from "@/lib/formato";
import type { Fase } from "@/lib/tipos";

export default function FaseEnCurso({ fase }: { fase: Fase }) {
  const d = fase.detalle ?? {};
  if (fase.fase === "reposo") {
    const restante = Math.max(0, (d.total_s ?? 0) - (d.transcurrido_s ?? 0));
    return (
      <div className="fase-en-curso reposo">
        <div>
          <p className="fase-titulo">Mantén el antebrazo relajado</p>
          <p className="fase-texto">
            Midiendo el ruido de reposo para calcular el umbral de actividad. No muevas la mano ni apoyes peso.
          </p>
        </div>
        <div className="fase-numero" aria-live="polite">
          <strong>{Math.ceil(restante)}</strong>
          <span>s</span>
        </div>
        <p className="fase-lectura">RMS del bloque: {d.rms != null ? `${num(d.rms, 2)} ADC` : "asentando el filtro…"}</p>
      </div>
    );
  }
  if (fase.fase === "mvc") {
    const etapa: string = d.etapa ?? "cuenta";
    const titulo = etapa === "contraer" ? "¡Contrae al máximo!" : etapa === "cuenta" ? "Prepárate para contraer" : "Descansa";
    return (
      <div className={`fase-en-curso mvc etapa-${etapa}`}>
        <div>
          <p className="fase-titulo">{titulo}</p>
          <p className="fase-texto">
            Ensayo {d.ensayo} de {d.ensayos}.{" "}
            {etapa === "contraer"
              ? "Aprieta con toda la fuerza que puedas hasta que termine la cuenta."
              : etapa === "cuenta"
                ? "La contracción empieza cuando la cuenta llegue a cero."
                : "Suelta la mano y relaja el antebrazo."}
          </p>
          {d.mejores?.length > 0 && (
            <p className="fase-lectura">Mejor RMS por ensayo: {d.mejores.map((x: number) => num(x, 1)).join(" · ")} ADC</p>
          )}
        </div>
        <div className="fase-numero" aria-live="assertive">
          <strong>{Math.ceil(d.restante_s ?? 0)}</strong>
          <span>s</span>
        </div>
        {etapa === "contraer" && <p className="fase-lectura">RMS ahora: {d.rms != null ? `${num(d.rms, 1)} ADC` : "—"}</p>}
      </div>
    );
  }
  return null;
}
