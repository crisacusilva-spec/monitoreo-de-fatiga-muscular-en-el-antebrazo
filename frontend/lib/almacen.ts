"use client";

// Estado de la app, alimentado por el WebSocket del backend.
// La señal cruda vive en arreglos mutables (rawT/rawV) para no copiar miles de puntos
// en cada mensaje; los componentes se enteran de que cambió por `rawVersion`.

import { useSyncExternalStore } from "react";
import { urlWs } from "./api";
import type {
  Aviso,
  Config,
  Conexion,
  Descanso,
  Fase,
  Fila,
  Grabacion,
  Motor,
  Mvc,
  Plantilla,
  Reposo,
  Uso,
} from "./tipos";

export interface Estado {
  ws: "conectando" | "abierto" | "cerrado";
  versionMotor: string;
  conexion: Conexion | null;
  fase: Fase;
  reposo: Reposo | null;
  mvc: Mvc | null;
  grabacion: Grabacion | null;
  filas: Fila[];
  motor: Motor | null;
  descanso: Descanso | null;
  uso: Uso | null;
  config: Config | null;
  avisos: Aviso[];
  rawVersion: number;
  plantillas: Plantilla[] | null;
  alertaLocal: number; // contador de alertas nuevas (para sonido/notificación)
}

const inicial: Estado = {
  ws: "conectando",
  versionMotor: "4.6",
  conexion: null,
  fase: { fase: "inactivo", detalle: {} },
  reposo: null,
  mvc: null,
  grabacion: null,
  filas: [],
  motor: null,
  descanso: null,
  uso: null,
  config: null,
  avisos: [],
  rawVersion: 0,
  plantillas: null,
  alertaLocal: 0,
};

const MAX_RAW = 30_000;

class Almacen {
  estado: Estado = inicial;
  rawT: number[] = [];
  rawV: number[] = [];
  private oyentes = new Set<() => void>();
  private socket: WebSocket | null = null;
  private reintento = 0;
  private temporizador: ReturnType<typeof setTimeout> | null = null;
  private idAviso = 1;
  private iniciado = false;

  suscribir = (oyente: () => void) => {
    this.oyentes.add(oyente);
    return () => this.oyentes.delete(oyente);
  };

  private cambiar(parcial: Partial<Estado>) {
    this.estado = { ...this.estado, ...parcial };
    this.oyentes.forEach((o) => o());
  }

  iniciar() {
    if (this.iniciado || typeof window === "undefined") return;
    this.iniciado = true;
    this.abrir();
  }

  private abrir() {
    this.cambiar({ ws: "conectando" });
    let socket: WebSocket;
    try {
      socket = new WebSocket(urlWs());
    } catch {
      this.programarReintento();
      return;
    }
    this.socket = socket;
    socket.onopen = () => {
      this.reintento = 0;
      this.cambiar({ ws: "abierto" });
    };
    socket.onmessage = (ev) => {
      try {
        const m = JSON.parse(ev.data);
        this.recibir(m.tipo, m.datos);
      } catch (e) {
        console.error("Mensaje no válido", e);
      }
    };
    socket.onclose = () => {
      this.socket = null;
      this.cambiar({ ws: "cerrado" });
      this.programarReintento();
    };
    socket.onerror = () => socket.close();
  }

  private programarReintento() {
    if (this.temporizador) return;
    const espera = Math.min(1000 * 2 ** this.reintento, 8000);
    this.reintento++;
    this.temporizador = setTimeout(() => {
      this.temporizador = null;
      this.abrir();
    }, espera);
  }

  avisar(texto: string, nivel: Aviso["nivel"] = "info") {
    const aviso = { id: this.idAviso++, texto, nivel };
    this.cambiar({ avisos: [...this.estado.avisos.slice(-4), aviso] });
    setTimeout(() => this.quitarAviso(aviso.id), nivel === "error" ? 9000 : 5500);
  }

  quitarAviso(id: number) {
    this.cambiar({ avisos: this.estado.avisos.filter((a) => a.id !== id) });
  }

  private agregarCrudo(t0: number, fs: number, v: number[]) {
    for (let i = 0; i < v.length; i++) {
      this.rawT.push(t0 + i / fs);
      this.rawV.push(v[i]);
    }
    if (this.rawT.length > MAX_RAW) {
      const sobra = this.rawT.length - MAX_RAW;
      this.rawT.splice(0, sobra);
      this.rawV.splice(0, sobra);
    }
  }

  private limpiarCrudo() {
    this.rawT = [];
    this.rawV = [];
  }

  private recibir(tipo: string, d: any) {
    const e = this.estado;
    switch (tipo) {
      case "estado": {
        this.rawT = d.crudo?.t ?? [];
        this.rawV = d.crudo?.v ?? [];
        const grab: Grabacion | null = d.grabacion;
        this.cambiar({
          versionMotor: d.version_motor,
          conexion: d.conexion,
          fase: d.fase,
          reposo: d.reposo,
          mvc: d.mvc,
          grabacion: grab ? { ...grab, filas: undefined } : null,
          filas: grab?.filas ?? [],
          motor: grab?.motor ?? null,
          descanso: d.descanso,
          uso: d.uso,
          config: d.config,
          rawVersion: e.rawVersion + 1,
        });
        break;
      }
      case "conexion":
        this.cambiar({ conexion: d });
        break;
      case "fase": {
        const nueva = d.fase !== e.fase.fase && d.fase !== "inactivo";
        if (nueva) this.limpiarCrudo();
        this.cambiar({ fase: d, rawVersion: nueva ? e.rawVersion + 1 : e.rawVersion });
        break;
      }
      case "crudo":
        this.agregarCrudo(d.t0, d.fs, d.v);
        this.cambiar({ rawVersion: e.rawVersion + 1 });
        break;
      case "bloque": {
        const filas = [...e.filas, d.fila as Fila];
        const grab = e.grabacion
          ? { ...e.grabacion, n: d.progreso.n, n_total: d.progreso.n_total, perdidas: d.progreso.perdidas, lentos: d.progreso.lentos, motor: d.motor, n_filas: filas.length }
          : e.grabacion;
        this.cambiar({ filas, motor: d.motor, grabacion: grab });
        break;
      }
      case "grabacion": {
        const { evento, filas: _f, ...g } = d;
        if (evento === "inicio") {
          this.limpiarCrudo();
          this.cambiar({ grabacion: g, filas: [], motor: g.motor, rawVersion: e.rawVersion + 1 });
        } else {
          this.cambiar({ grabacion: g, motor: g.motor ?? e.motor });
        }
        break;
      }
      case "reposo":
        this.cambiar({ reposo: d });
        break;
      case "mvc":
        this.cambiar({ mvc: d });
        break;
      case "alerta":
        this.cambiar({ alertaLocal: e.alertaLocal + 1 });
        break;
      case "descanso":
        this.cambiar({ descanso: d });
        break;
      case "uso":
        this.cambiar({ uso: d });
        break;
      case "config":
        this.cambiar({ config: d });
        break;
      case "plantillas":
        this.cambiar({ plantillas: d });
        break;
      case "aviso":
        this.avisar(d.texto, d.nivel);
        break;
    }
  }
}

export const almacen = new Almacen();

export function useAlmacen<T>(selector: (e: Estado) => T): T {
  return useSyncExternalStore(
    almacen.suscribir,
    () => selector(almacen.estado),
    () => selector(inicial),
  );
}
