"use client";

// Panel de conexión: elegir BITalino o simulador, elegir el puerto COM y reconectar.
// Muestra en tiempo real si el BITalino sigue respondiendo (latido).

import { useEffect, useState } from "react";
import { almacen, useAlmacen } from "@/lib/almacen";
import { api, post } from "@/lib/api";
import { haceCuanto } from "@/lib/formato";

interface Puerto {
  puerto: string;
  descripcion: string;
  bitalino: boolean;
  nota: string;
}

const TEXTO_ESTADO: Record<string, string> = {
  conectado: "Conectado",
  conectando: "Conectando…",
  desconectado: "Desconectado",
  sin_conexion: "Sin conexión",
  perdido: "Conexión perdida",
};

export function useAhora(intervaloMs = 1000) {
  const [ahora, setAhora] = useState(() => Date.now() / 1000);
  useEffect(() => {
    const id = setInterval(() => setAhora(Date.now() / 1000), intervaloMs);
    return () => clearInterval(id);
  }, [intervaloMs]);
  return ahora;
}

export default function PanelConexion() {
  const con = useAlmacen((e) => e.conexion);
  const config = useAlmacen((e) => e.config);
  const fase = useAlmacen((e) => e.fase.fase);
  const [puertos, setPuertos] = useState<Puerto[]>([]);
  const [puerto, setPuerto] = useState("");
  const [buscando, setBuscando] = useState(false);
  const [manual, setManual] = useState(false);
  const ahora = useAhora();

  const simulador = !!config?.USAR_SIMULADOR;
  const ocupado = fase !== "inactivo";

  async function refrescar() {
    setBuscando(true);
    try {
      const r = await api<{ puertos: Puerto[]; configurado: string }>("/api/puertos");
      setPuertos(r.puertos);
      setPuerto((actual) => actual || r.configurado || r.puertos[0]?.puerto || "");
    } catch (e: any) {
      almacen.avisar(`No se pudo leer la lista de puertos: ${e.message}`, "error");
    } finally {
      setBuscando(false);
    }
  }

  useEffect(() => {
    refrescar();
  }, []);

  useEffect(() => {
    if (config?.PUERTO && !puerto) setPuerto(config.PUERTO);
  }, [config?.PUERTO, puerto]);

  async function accion(fn: () => Promise<any>) {
    try {
      await fn();
    } catch (e: any) {
      almacen.avisar(e.message, "error");
    }
  }

  const estado = con?.estado ?? "desconectado";
  const latidoReciente = con?.ultimo_latido && ahora - con.ultimo_latido < Math.max(3, (config?.LATIDO_S ?? 5) * 2.2);
  const enListas = puertos.some((p) => p.puerto === puerto);
  const proximo = con?.proximo_intento ? Math.max(0, Math.ceil(con.proximo_intento - ahora)) : null;

  return (
    <section className="tarjeta conexion" aria-labelledby="t-conexion">
      <header className="tarjeta-cabeza">
        <h2 id="t-conexion">Conexión</h2>
        <span className={`pulso pulso-${estado} ${latidoReciente && estado === "conectado" ? "latiendo" : ""}`} aria-hidden />
        <span className="estado-con">{TEXTO_ESTADO[estado]}</span>
      </header>

      <div className="segmentado" role="group" aria-label="Fuente de la señal">
        <button
          className={!simulador ? "activo" : ""}
          disabled={ocupado}
          onClick={() => accion(() => post("/api/conexion/conectar", { simulador: false }))}
        >
          BITalino
        </button>
        <button
          className={simulador ? "activo" : ""}
          disabled={ocupado}
          onClick={() => accion(() => post("/api/conexion/conectar", { simulador: true }))}
        >
          Simulador
        </button>
      </div>

      {!simulador && (
        <div className="campo-puerto">
          <label htmlFor="puerto">Puerto</label>
          <div className="fila-puerto">
            {manual || (!enListas && puerto && puertos.length === 0) ? (
              <input
                id="puerto"
                value={puerto}
                onChange={(e) => setPuerto(e.target.value)}
                placeholder="COM5 o /dev/tty.bitalino"
                spellCheck={false}
              />
            ) : (
              <select id="puerto" value={puerto} onChange={(e) => setPuerto(e.target.value)}>
                {!enListas && puerto && <option value={puerto}>{puerto} (configurado)</option>}
                {puertos.map((p) => (
                  <option key={p.puerto} value={p.puerto}>
                    {p.puerto}
                    {p.bitalino ? " · BITalino" : ""}
                    {p.descripcion ? ` · ${p.descripcion}` : ""}
                    {p.nota ? ` (${p.nota})` : ""}
                  </option>
                ))}
                {puertos.length === 0 && !puerto && <option value="">No se encontraron puertos</option>}
              </select>
            )}
            <button className="icono" title="Buscar puertos de nuevo" aria-label="Buscar puertos de nuevo" onClick={refrescar} disabled={buscando}>
              <svg viewBox="0 0 20 20" width="16" height="16" className={buscando ? "girando" : ""} aria-hidden>
                <path d="M16 10a6 6 0 1 1-1.8-4.3M16 3.5v3.2h-3.2" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" />
              </svg>
            </button>
          </div>
          <button className="enlace" onClick={() => setManual(!manual)}>
            {manual ? "Elegir de la lista" : "Escribir el puerto a mano"}
          </button>
        </div>
      )}

      <div className="acciones">
        <button
          className="boton primario"
          disabled={ocupado || estado === "conectando"}
          onClick={() => accion(() => post("/api/conexion/conectar", simulador ? {} : { puerto: puerto || null }))}
        >
          {estado === "conectado" ? "Reconectar" : "Conectar"}
        </button>
        {!simulador && (
          <button className="boton" disabled={ocupado || estado === "conectando"} onClick={() => accion(() => post("/api/conexion/conectar", {}))}>
            Buscar solo
          </button>
        )}
        {(estado === "conectado" || estado === "conectando" || proximo !== null) && (
          <button className="boton suave" onClick={() => accion(() => post("/api/conexion/desconectar"))}>
            Desconectar
          </button>
        )}
      </div>

      <dl className="estado-detalle" aria-live="polite">
        <div>
          <dt>Dispositivo</dt>
          <dd>{con?.version ? con.version.replace(/^BITalino_?/i, "BITalino ") : "—"}</dd>
        </div>
        <div>
          <dt>Puerto</dt>
          <dd>{con?.probando ?? con?.puerto ?? "—"}</dd>
        </div>
        <div>
          <dt>Última respuesta</dt>
          <dd>{estado === "conectado" ? haceCuanto(con?.ultimo_latido, ahora) : "—"}</dd>
        </div>
      </dl>
      {estado !== "conectado" && con?.mensaje && (
        <p className={`mensaje-con ${estado === "perdido" || estado === "sin_conexion" ? "error" : ""}`}>
          {con.mensaje}
          {proximo !== null && <> Nuevo intento en {proximo} s.</>}
        </p>
      )}
    </section>
  );
}
