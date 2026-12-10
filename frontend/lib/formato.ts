export const COLOR_ESTADO: Record<string, string> = {
  "—": "#d1d5db",
  VERDE: "#16a34a",
  AMARILLO: "#eab308",
  ROJO: "#dc2626",
};

export const NOMBRE_ESTADO: Record<string, string> = {
  "—": "Sin datos",
  VERDE: "Verde",
  AMARILLO: "Amarillo",
  ROJO: "Rojo",
};

export function num(v: number | null | undefined, decimales = 1, signo = false): string {
  if (v === null || v === undefined || !Number.isFinite(v)) return "—";
  const texto = v.toLocaleString("es-CL", { minimumFractionDigits: decimales, maximumFractionDigits: decimales });
  return signo && v > 0 ? `+${texto}` : texto;
}

export function reloj(segundos: number | null | undefined, conHoras = false): string {
  if (segundos === null || segundos === undefined || !Number.isFinite(segundos)) return "—";
  const s = Math.max(0, Math.round(segundos));
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const ss = s % 60;
  const dos = (x: number) => String(x).padStart(2, "0");
  return h > 0 || conHoras ? `${h}:${dos(m)}:${dos(ss)}` : `${dos(m)}:${dos(ss)}`;
}

export function duracionTexto(segundos: number | null | undefined): string {
  if (segundos === null || segundos === undefined) return "sin límite";
  if (segundos < 60) return `${num(segundos, 0)} s`;
  const m = Math.floor(segundos / 60);
  const s = Math.round(segundos % 60);
  return s ? `${m} min ${s} s` : `${m} min`;
}

export function haceCuanto(epoch: number | null | undefined, ahora = Date.now() / 1000): string {
  if (!epoch) return "—";
  const d = Math.max(0, ahora - epoch);
  if (d < 2) return "ahora";
  if (d < 60) return `hace ${Math.floor(d)} s`;
  if (d < 3600) return `hace ${Math.floor(d / 60)} min`;
  return `hace ${Math.floor(d / 3600)} h`;
}

export function fechaHora(epoch: number): string {
  return new Date(epoch * 1000).toLocaleString("es-CL", {
    day: "2-digit",
    month: "short",
    hour: "2-digit",
    minute: "2-digit",
  });
}

/** Tipo de veredicto para darle color: FATIGA, POSIBLE, SIN, NO VÁLIDO / NO CONCLUYENTE. */
export function tonoVeredicto(v: string | undefined | null): "rojo" | "amarillo" | "verde" | "gris" {
  if (!v) return "gris";
  if (v.startsWith("FATIGA")) return "rojo";
  if (v.startsWith("POSIBLE")) return "amarillo";
  if (v.startsWith("SIN FATIGA")) return "verde";
  return "gris";
}

export function partirVeredicto(v: string): [string, string] {
  const i = v.indexOf(":");
  if (i < 0) return [v, ""];
  return [v.slice(0, i), v.slice(i + 1).trim()];
}
