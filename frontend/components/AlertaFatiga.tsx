"use client";

// Pop-up de fatiga: invita a tomar una pausa activa. Queda encima de todo y no se cierra
// con Escape ni haciendo clic afuera: se elige "Tomar pausa" o "Posponer".
// Además suena un aviso y, si el navegador lo permite, aparece una notificación.

import { useEffect, useRef, useState } from "react";
import { almacen, useAlmacen } from "@/lib/almacen";
import { post } from "@/lib/api";
import { num } from "@/lib/formato";

function sonar() {
  try {
    const Ctx = window.AudioContext || (window as any).webkitAudioContext;
    const ctx = new Ctx();
    const notas = [659.25, 523.25, 659.25];
    notas.forEach((f, i) => {
      const osc = ctx.createOscillator();
      const g = ctx.createGain();
      osc.type = "sine";
      osc.frequency.value = f;
      const t = ctx.currentTime + i * 0.22;
      g.gain.setValueAtTime(0, t);
      g.gain.linearRampToValueAtTime(0.22, t + 0.02);
      g.gain.exponentialRampToValueAtTime(0.001, t + 0.2);
      osc.connect(g).connect(ctx.destination);
      osc.start(t);
      osc.stop(t + 0.21);
    });
    setTimeout(() => ctx.close(), 1200);
  } catch {
    /* sin audio */
  }
}

export default function AlertaFatiga() {
  const pendiente = useAlmacen((e) => e.descanso?.alerta_pendiente ?? null);
  const config = useAlmacen((e) => e.config);
  const alertaLocal = useAlmacen((e) => e.alertaLocal);
  const [minutos, setMinutos] = useState<number>(10);
  const [enviando, setEnviando] = useState(false);
  const boton = useRef<HTMLButtonElement>(null);
  const tituloOriginal = useRef<string>("");

  useEffect(() => {
    if (pendiente) setMinutos(pendiente.minutos || config?.PAUSA_FATIGA_MIN || 10);
  }, [pendiente?.desde]);

  // Sonido y notificación solo cuando llega una alerta nueva (no al recargar la página).
  useEffect(() => {
    if (!alertaLocal) return;
    if (config?.SONIDO_ALERTA !== false) sonar();
    if (config?.NOTIFICACION_ALERTA !== false && "Notification" in window && Notification.permission === "granted") {
      try {
        new Notification("RSI Monitor: riesgo de fatiga", {
          body: "Tu antebrazo muestra fatiga. Haz una pausa activa.",
          tag: "rsi-fatiga",
          requireInteraction: true,
        });
      } catch {
        /* algunos navegadores no permiten notificaciones aquí */
      }
    }
  }, [alertaLocal]);

  // Título parpadeante mientras el aviso espera respuesta.
  useEffect(() => {
    if (!pendiente) return;
    tituloOriginal.current = document.title;
    let alterna = false;
    const id = setInterval(() => {
      alterna = !alterna;
      document.title = alterna ? "⚠ Pausa recomendada" : tituloOriginal.current;
    }, 1000);
    boton.current?.focus();
    return () => {
      clearInterval(id);
      document.title = tituloOriginal.current;
    };
  }, [!!pendiente]);

  if (!pendiente) return null;

  async function aceptar() {
    setEnviando(true);
    try {
      await post("/api/alerta/aceptar", { minutos });
    } catch (e: any) {
      almacen.avisar(e.message, "error");
    } finally {
      setEnviando(false);
    }
  }

  async function posponer() {
    try {
      await post("/api/alerta/posponer", { minutos: 5 });
    } catch (e: any) {
      almacen.avisar(e.message, "error");
    }
  }

  const opciones = Array.from(new Set([5, 10, 15, Math.round(config?.PAUSA_FATIGA_MIN ?? 10)])).sort((a, b) => a - b);

  return (
    <div className="velo velo-alerta" role="alertdialog" aria-modal="true" aria-labelledby="alerta-titulo" aria-describedby="alerta-texto"
      onKeyDown={(e) => {
        if (e.key === "Escape") e.preventDefault();
      }}>
      <div className="dialogo-alerta">
        <div className="alerta-sello" aria-hidden>
          <span />
          <span />
          <span className="encendida" />
        </div>
        <h2 id="alerta-titulo">Riesgo de fatiga muscular</h2>
        <p id="alerta-texto" className="alerta-texto">
          La frecuencia mediana de tu antebrazo bajó {num(pendiente.caida_pct, 0)} % y se mantuvo en rojo (t = {num(pendiente.t, 0)} s).
          Haz una pausa activa y estira los flexores del antebrazo.
        </p>
        <div className="alerta-duracion" role="group" aria-label="Duración de la pausa">
          {opciones.map((m) => (
            <button key={m} className={`chip ${minutos === m ? "activo" : ""}`} onClick={() => setMinutos(m)}>
              {m} min
            </button>
          ))}
        </div>
        <div className="alerta-botones">
          <button ref={boton} className="boton primario grande" onClick={aceptar} disabled={enviando}>
            Tomar pausa de {minutos} min
          </button>
          <button className="boton suave" onClick={posponer}>
            Posponer 5 min
          </button>
        </div>
        <p className="aclaracion">Resultado experimental, no validado clínicamente. No es un diagnóstico médico.</p>
      </div>
    </div>
  );
}
