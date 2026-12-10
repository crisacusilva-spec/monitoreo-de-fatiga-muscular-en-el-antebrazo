// Dirección del backend. Con `npm run dev` (puerto 3000) se usa el backend en :8000;
// compilada, la interfaz la sirve el mismo backend y se usa la misma dirección.

export function baseApi(): string {
  const env = process.env.NEXT_PUBLIC_API_URL;
  if (env) return env.replace(/\/$/, "");
  if (typeof window === "undefined") return "";
  const { protocol, hostname, port } = window.location;
  if (port === "3000") return `${protocol}//${hostname}:8000`;
  return "";
}

export function urlWs(): string {
  const base = baseApi();
  if (base) return base.replace(/^http/, "ws") + "/ws";
  const { protocol, host } = window.location;
  return `${protocol === "https:" ? "wss" : "ws"}://${host}/ws`;
}

export class ErrorApi extends Error {
  constructor(mensaje: string, public estado: number, public datos?: any) {
    super(mensaje);
  }
}

export async function api<T = any>(ruta: string, opciones: { metodo?: string; cuerpo?: any } = {}): Promise<T> {
  const respuesta = await fetch(baseApi() + ruta, {
    method: opciones.metodo ?? (opciones.cuerpo !== undefined ? "POST" : "GET"),
    headers: opciones.cuerpo !== undefined ? { "Content-Type": "application/json" } : undefined,
    body: opciones.cuerpo !== undefined ? JSON.stringify(opciones.cuerpo) : undefined,
  });
  let datos: any = null;
  try {
    datos = await respuesta.json();
  } catch {
    /* sin cuerpo */
  }
  if (!respuesta.ok) {
    const detalle = datos?.detail ?? (datos?.errores ? Object.values(datos.errores).join("; ") : respuesta.statusText);
    throw new ErrorApi(typeof detalle === "string" ? detalle : JSON.stringify(detalle), respuesta.status, datos);
  }
  return datos as T;
}

export const post = (ruta: string, cuerpo: any = {}) => api(ruta, { metodo: "POST", cuerpo });
