"use client";

import { useCallback, useEffect, useState } from "react";
import { almacen, useAlmacen } from "@/lib/almacen";
import { reloj } from "@/lib/formato";
import Ajustes from "./Ajustes";
import AlertaFatiga from "./AlertaFatiga";
import Avisos from "./Avisos";
import Descanso from "./Descanso";
import FaseEnCurso from "./FaseEnCurso";
import Grabaciones from "./Grabaciones";
import Graficas from "./Graficas";
import Lecturas from "./Lecturas";
import PanelConexion from "./PanelConexion";
import PanelProtocolo from "./PanelProtocolo";
import Pausas, { TomarPausa } from "./Pausas";
import Resumen from "./Resumen";
import Semaforo from "./Semaforo";

type Vista = "monitor" | "grabaciones" | "pausas";

function Marca() {
  return (
    <div className="marca">
      <svg viewBox="0 0 40 24" width="40" height="24" aria-hidden>
        <path d="M1 12h8l3-8 4 16 4-13 3 9 2-4h14" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinejoin="round" strokeLinecap="round" />
      </svg>
      <span>RSI Monitor</span>
    </div>
  );
}

function Monitor() {
  const fase = useAlmacen((e) => e.fase);
  const filas = useAlmacen((e) => e.filas);
  const motor = useAlmacen((e) => e.motor);
  const grab = useAlmacen((e) => e.grabacion);
  const config = useAlmacen((e) => e.config);
  const rawVersion = useAlmacen((e) => e.rawVersion);
  const con = useAlmacen((e) => e.conexion);
  const descanso = useAlmacen((e) => e.descanso);
  const ultima = filas.length ? filas[filas.length - 1] : null;
  const pausado = !!descanso?.actual || descanso?.pospuesto_restante_s != null;

  if (!config) return <p className="vacio">Conectando con el servidor…</p>;

  return (
    <div className="monitor">
      <aside className="lateral">
        <PanelConexion />
        <PanelProtocolo />
        <section className="tarjeta">
          <header className="tarjeta-cabeza">
            <h2>Pausa</h2>
            {descanso?.pospuesto_restante_s != null && (
              <span className="nota">Aviso pospuesto: {reloj(descanso.pospuesto_restante_s)}</span>
            )}
          </header>
          <TomarPausa compacto />
        </section>
      </aside>
      <div className="principal">
        {fase.fase === "reposo" || fase.fase === "mvc" ? (
          <FaseEnCurso fase={fase} />
        ) : (
          <div className="cabecera-monitor">
            <Semaforo fila={ultima} motor={motor} pausado={pausado && fase.fase === "grabando"} />
            <Lecturas fila={ultima} motor={motor} grab={grab} config={config} simulado={!!con?.simulado} />
          </div>
        )}
        {grab?.terminada && grab.resumen && fase.fase === "inactivo" && (
          <Resumen resumen={grab.resumen} prefijo={grab.prefijo} archivos={grab.archivos} />
        )}
        <Graficas
          filas={filas}
          motor={motor}
          rawT={almacen.rawT}
          rawV={almacen.rawV}
          rawVersion={rawVersion}
          config={config}
          enCurso={fase.fase === "grabando"}
        />
      </div>
    </div>
  );
}

export default function Aplicacion() {
  const [vista, setVista] = useState<Vista>("monitor");
  const [ajustes, setAjustes] = useState(false);
  const ws = useAlmacen((e) => e.ws);
  const uso = useAlmacen((e) => e.uso);
  const con = useAlmacen((e) => e.conexion);
  const fase = useAlmacen((e) => e.fase.fase);
  const notificar = useAlmacen((e) => e.config?.NOTIFICACION_ALERTA);
  const version = useAlmacen((e) => e.versionMotor);
  const [permiso, setPermiso] = useState<string>("granted");
  const cerrarAjustes = useCallback(() => setAjustes(false), []);

  useEffect(() => {
    almacen.iniciar();
    if ("Notification" in window) setPermiso(Notification.permission);
  }, []);

  const textoFase: Record<string, string> = { reposo: "Comprobando reposo", mvc: "Calibrando MVC", grabando: "Grabando" };

  return (
    <>
      <header className="barra">
        <Marca />
        <nav className="pestanas" aria-label="Secciones">
          {(
            [
              ["monitor", "Monitor"],
              ["grabaciones", "Grabaciones"],
              ["pausas", "Pausas"],
            ] as [Vista, string][]
          ).map(([v, t]) => (
            <button key={v} className={vista === v ? "activa" : ""} aria-current={vista === v ? "page" : undefined} onClick={() => setVista(v)}>
              {t}
            </button>
          ))}
        </nav>
        <div className="barra-derecha">
          {fase !== "inactivo" && (
            <span className="en-vivo">
              <i aria-hidden />
              {textoFase[fase]}
            </span>
          )}
          <span className={`pastilla-con con-${con?.estado ?? "desconectado"}`}>
            {con?.estado === "conectado" ? (con.simulado ? "Simulador" : con.puerto) : con?.estado === "conectando" ? "Conectando…" : "Sin BITalino"}
          </span>
          <span className="uso" title="Tiempo medido hoy">
            Hoy {reloj(uso?.hoy_s ?? 0, true)}
          </span>
          {notificar && permiso === "default" && (
            <button
              className="boton suave chico"
              onClick={() => Notification.requestPermission().then((p) => setPermiso(p))}
            >
              Activar notificaciones
            </button>
          )}
          <button className="boton suave chico" onClick={() => setAjustes(true)}>
            Ajustes
          </button>
        </div>
      </header>

      {ws !== "abierto" && (
        <div className="franja-servidor" role="status">
          {ws === "conectando" ? "Conectando con el servidor…" : "Se perdió la conexión con el servidor. Reintentando…"}
        </div>
      )}

      <main className={`contenido vista-${vista}`}>
        {vista === "monitor" && <Monitor />}
        {vista === "grabaciones" && <Grabaciones />}
        {vista === "pausas" && <Pausas />}
      </main>

      <footer className="pie">
        Algoritmo Ver {version} · Detección experimental de fatiga por EMG de superficie. No es un diagnóstico médico.
      </footer>

      <Descanso />
      <AlertaFatiga />
      <Ajustes abierto={ajustes} cerrar={cerrarAjustes} />
      <Avisos />
    </>
  );
}
