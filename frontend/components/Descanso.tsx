"use client";

// Pausa en curso: cuenta regresiva a pantalla completa (se puede minimizar a una barra).

import { useEffect, useRef, useState } from "react";
import { almacen, useAlmacen } from "@/lib/almacen";
import { post } from "@/lib/api";
import { reloj } from "@/lib/formato";

const ESTIRAMIENTOS = [
  "Extiende el brazo con la palma hacia arriba y lleva los dedos hacia atrás con la otra mano, 20 s.",
  "Abre y cierra las manos lentamente diez veces.",
  "Gira las muñecas en círculos amplios, cinco veces en cada sentido.",
  "Deja caer los brazos a los costados y sacúdelos suavemente.",
];

export default function Descanso() {
  const actual = useAlmacen((e) => e.descanso?.actual ?? null);
  const [minimizado, setMinimizado] = useState(false);
  const fin = useRef<number>(0);
  const [restante, setRestante] = useState(0);

  useEffect(() => {
    if (!actual) {
      setMinimizado(false);
      return;
    }
    fin.current = Date.now() / 1000 + actual.restante_s;
    setRestante(actual.restante_s);
    const id = setInterval(() => setRestante(Math.max(0, fin.current - Date.now() / 1000)), 250);
    return () => clearInterval(id);
  }, [actual?.inicio, actual?.restante_s]);

  if (!actual) return null;

  const fraccion = actual.duracion_s ? 1 - restante / actual.duracion_s : 0;
  const r = 118;
  const circ = 2 * Math.PI * r;

  async function terminar() {
    try {
      await post("/api/descanso/terminar");
    } catch (e: any) {
      almacen.avisar(e.message, "error");
    }
  }

  if (minimizado) {
    return (
      <div className="barra-descanso" role="status">
        <span className="punto-descanso" aria-hidden />
        <span>
          {actual.nombre}: quedan <strong>{reloj(Math.ceil(restante))}</strong>
        </span>
        <button className="enlace claro" onClick={() => setMinimizado(false)}>
          Ver pausa
        </button>
        <button className="enlace claro" onClick={terminar}>
          Terminar antes
        </button>
      </div>
    );
  }

  return (
    <div className="velo velo-descanso" role="dialog" aria-modal="true" aria-labelledby="descanso-titulo">
      <div className="descanso">
        <h2 id="descanso-titulo">{actual.nombre}</h2>
        <div className="anillo">
          <svg viewBox="0 0 260 260" aria-hidden>
            <circle cx="130" cy="130" r={r} className="anillo-fondo" />
            <circle
              cx="130"
              cy="130"
              r={r}
              className="anillo-avance"
              strokeDasharray={circ}
              strokeDashoffset={circ * (1 - fraccion)}
              transform="rotate(-90 130 130)"
            />
          </svg>
          <div className="anillo-texto" aria-live="off">
            <strong>{reloj(Math.ceil(restante))}</strong>
            <span>de {reloj(actual.duracion_s)}</span>
          </div>
        </div>
        <p className="descanso-nota">Durante la pausa no se dispara la alerta de fatiga. Aléjate del teclado y del mouse.</p>
        <ul className="estiramientos">
          {ESTIRAMIENTOS.map((e) => (
            <li key={e}>{e}</li>
          ))}
        </ul>
        <div className="descanso-botones">
          <button className="boton claro" onClick={() => setMinimizado(true)}>
            Volver al monitor
          </button>
          <button className="boton contorno-claro" onClick={terminar}>
            Terminar antes
          </button>
        </div>
      </div>
    </div>
  );
}
