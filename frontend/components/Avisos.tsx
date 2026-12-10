"use client";

import { almacen, useAlmacen } from "@/lib/almacen";

export default function Avisos() {
  const avisos = useAlmacen((e) => e.avisos);
  return (
    <div className="avisos" aria-live="polite">
      {avisos.map((a) => (
        <div key={a.id} className={`aviso aviso-${a.nivel}`} role={a.nivel === "error" ? "alert" : "status"}>
          <span>{a.texto}</span>
          <button aria-label="Cerrar aviso" onClick={() => almacen.quitarAviso(a.id)}>
            ×
          </button>
        </div>
      ))}
    </div>
  );
}
