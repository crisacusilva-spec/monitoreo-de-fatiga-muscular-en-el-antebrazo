// Tipos de los mensajes del backend (ver backend/app/servicio.py).

export type EstadoSemaforo = "—" | "VERDE" | "AMARILLO" | "ROJO";

export interface Fila {
  t: number;
  rms: number | null;
  mdf: number | null;
  asentamiento: boolean;
  activo: boolean;
  valido: boolean;
  rms_rel_pct: number | null;
  caida_pct: number | null;
  pend_ventana: number | null;
  p_ventana: number | null;
  pend_episodio: number | null;
  p_episodio: number | null;
  p_logit: number | null;
  estado: EstadoSemaforo;
  alerta: boolean;
  alerta_nueva: boolean;
  mvc_pct: number | null;
  calidad: string;
  motivo: string;
  mains_max: number | null;
}

export interface Motor {
  rms0: number | null;
  mdf0: number | null;
  snr: number | null;
  confiable: boolean;
  motivos_no_confiable: string[];
  reposo_ok: boolean;
  alerta: boolean;
  t_alerta: number | null;
  t_alertas: number[];
  ajuste: [number, number, number] | null;
  estado: EstadoSemaforo;
  base_cv_mdf: number | null;
  base_ruidosa: boolean;
  n_episodios: number;
  pausado: boolean;
  mvc_rms: number | null;
  umbral: number | null;
}

export interface Conexion {
  estado: "desconectado" | "conectando" | "conectado" | "sin_conexion" | "perdido";
  puerto: string | null;
  version: string | null;
  simulado: boolean;
  mensaje: string;
  ultimo_latido: number | null;
  conectado_desde: number | null;
  intento: number;
  proximo_intento: number | null;
  probando: string | null;
}

export type NombreFase = "inactivo" | "reposo" | "mvc" | "grabando";

export interface Fase {
  fase: NombreFase;
  detalle: Record<string, any>;
}

export interface Reposo {
  ok: boolean;
  motivos: string[];
  mediana: number | null;
  sd: number | null;
  mediana_uv: number | null;
  razon_max_min: number | null;
  umbral: number | null;
  fraccion_red: number | null;
  clipped: number;
  clipped_pct: number;
  lineas: { hz: number; rms: number }[];
  hora: number;
  simulado: boolean;
}

export interface Mvc {
  mvc_rms: number;
  mejores: number[];
  objetivo: [number, number];
  objetivo_pct: [number, number];
  aviso_umbral: boolean;
  hora: number;
}

export interface Resumen {
  nombre: string;
  veredicto: string;
  s_contraccion: number;
  pct_invalidos: number | null;
  rms0: number | null;
  mdf0: number | null;
  cv_mdf_base: number | null;
  pend_mdf: number | null;
  ic_mdf: number | null;
  p_mdf: number | null;
  pend_rms: number | null;
  p_rms: number | null;
  caida_final: number | null;
  rms_final: number | null;
  estado_max: EstadoSemaforo;
  t_alerta: number | null;
  t_alertas: number[];
  p_logit_final: number | null;
  perdidas: number;
  snr: number | null;
  confiable: boolean;
  base_ruidosa: boolean;
  caida_ajuste: number | null;
  duracion_s?: number;
  simulado?: boolean;
  interrumpida?: boolean;
  motivos_no_confiable?: string[];
}

export interface Grabacion {
  prefijo: string;
  archivos: Record<string, string>;
  duracion_s: number | null;
  n: number;
  n_total: number | null;
  perdidas: number;
  lentos: number;
  inicio: number;
  terminada: boolean;
  resumen: Resumen | null;
  simulado: boolean;
  fs: number;
  interrumpida: boolean;
  motor: Motor | null;
  n_filas: number;
  filas?: Fila[];
}

export interface Descanso {
  actual: { nombre: string; origen: string; inicio: number; duracion_s: number; restante_s: number } | null;
  alerta_pendiente: { t: number; caida_pct: number | null; minutos: number; prefijo: string; desde: number } | null;
  pospuesto_restante_s: number | null;
  hoy: { cantidad: number; minutos: number };
}

export interface Uso {
  hoy_s: number;
  sesion_s: number;
}

export interface Campo {
  clave: string;
  seccion: string;
  etiqueta: string;
  tipo: "texto" | "entero" | "decimal" | "porcentaje" | "bool" | "opcion" | "rango" | "vector";
  defecto: any;
  ayuda: string;
  unidad: string;
  minimo: number | null;
  maximo: number | null;
  paso: number | null;
  opciones: any[] | null;
  etiquetas_opciones: string[] | null;
  avanzado: boolean;
  nombres: string[] | null;
}

export type Config = Record<string, any>;

export interface Aviso {
  id: number;
  nivel: "info" | "ok" | "advertencia" | "error";
  texto: string;
}

export interface Plantilla {
  nombre: string;
  duracion_min: number;
}
