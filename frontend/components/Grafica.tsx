"use client";

// Gráfico de líneas en canvas, pensado para señales en vivo: retícula tipo papel de
// registro, líneas de referencia (RMS0, MDF0, umbrales), franja del semáforo y
// marcas de alerta. Sin dependencias externas.

import { useCallback, useEffect, useRef } from "react";

export interface Serie {
  x: ArrayLike<number>;
  y: ArrayLike<number | null>;
  color: string;
  ancho?: number;
  puntos?: boolean;
  guiones?: number[];
  nombre?: string;
  decimales?: number;
}

export interface LineaH {
  y: number;
  color: string;
  guiones?: number[];
  etiqueta?: string;
}

export interface Franja {
  x0: number;
  x1: number;
  color: string;
}

interface Props {
  series: Serie[];
  lineasH?: LineaH[];
  lineasV?: { x: number; color: string; etiqueta?: string }[];
  franjas?: Franja[];
  xMin: number;
  xMax: number;
  yMin?: number;
  yMax?: number;
  alto?: number;
  unidadY?: string;
  incluirLineasEnEscala?: boolean;
  version?: number;
  etiquetaVacia?: string;
}

const M = { izq: 50, der: 14, arr: 10, aba: 24 };
const PAPEL = "#fbfdfc";
const RETICULA_MENOR = "#e7f0ec";
const RETICULA_MAYOR = "#cfe0d8";
const TEXTO = "#56706a";
const FUENTE = '11px "Atkinson Hyperlegible Next Variable", system-ui, sans-serif';

function pasoBonito(rango: number, objetivo: number) {
  if (!(rango > 0)) return 1;
  const bruto = rango / objetivo;
  const pot = 10 ** Math.floor(Math.log10(bruto));
  const f = bruto / pot;
  const n = f < 1.5 ? 1 : f < 3 ? 2 : f < 7 ? 5 : 10;
  return n * pot;
}

function primerIndice(x: ArrayLike<number>, valor: number) {
  let lo = 0;
  let hi = x.length;
  while (lo < hi) {
    const mid = (lo + hi) >> 1;
    if (x[mid] < valor) lo = mid + 1;
    else hi = mid;
  }
  return lo;
}

function formatoTick(v: number, paso: number) {
  const dec = paso >= 1 ? 0 : Math.min(3, Math.ceil(-Math.log10(paso)));
  if (Math.abs(v) < paso * 1e-6) v = 0;
  return v.toLocaleString("es-CL", { minimumFractionDigits: dec, maximumFractionDigits: dec });
}

export default function Grafica(props: Props) {
  const contenedor = useRef<HTMLDivElement>(null);
  const lienzo = useRef<HTMLCanvasElement>(null);
  const raton = useRef<number | null>(null);
  const propsRef = useRef(props);
  propsRef.current = props;

  const dibujar = useCallback(() => {
    const canvas = lienzo.current;
    const caja = contenedor.current;
    if (!canvas || !caja) return;
    const p = propsRef.current;
    const ancho = caja.clientWidth;
    const alto = p.alto ?? 200;
    const dpr = window.devicePixelRatio || 1;
    if (canvas.width !== Math.round(ancho * dpr) || canvas.height !== Math.round(alto * dpr)) {
      canvas.width = Math.round(ancho * dpr);
      canvas.height = Math.round(alto * dpr);
      canvas.style.width = `${ancho}px`;
      canvas.style.height = `${alto}px`;
    }
    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, ancho, alto);

    const x0 = M.izq;
    const x1 = ancho - M.der;
    const y0 = M.arr;
    const y1 = alto - M.aba;
    const { xMin, xMax } = p;
    const xr = xMax - xMin || 1;

    // --- escala Y ---
    let yMin = p.yMin;
    let yMax = p.yMax;
    if (yMin === undefined || yMax === undefined) {
      let lo = Infinity;
      let hi = -Infinity;
      for (const s of p.series) {
        const i0 = primerIndice(s.x, xMin);
        for (let i = i0; i < s.x.length && s.x[i] <= xMax; i++) {
          const v = s.y[i];
          if (v === null || v === undefined || !Number.isFinite(v)) continue;
          if (v < lo) lo = v;
          if (v > hi) hi = v;
        }
      }
      if (p.incluirLineasEnEscala !== false) {
        for (const l of p.lineasH ?? []) {
          if (Number.isFinite(l.y)) {
            lo = Math.min(lo, l.y);
            hi = Math.max(hi, l.y);
          }
        }
      }
      if (!Number.isFinite(lo)) {
        lo = 0;
        hi = 1;
      }
      if (hi - lo < 1e-9) {
        hi += 1;
        lo -= 1;
      }
      const margen = (hi - lo) * 0.1;
      yMin = yMin ?? lo - margen;
      yMax = yMax ?? hi + margen;
    }
    const yr = yMax - yMin || 1;
    const X = (v: number) => x0 + ((v - xMin) / xr) * (x1 - x0);
    const Y = (v: number) => y1 - ((v - yMin!) / yr) * (y1 - y0);

    // --- papel y retícula ---
    ctx.fillStyle = PAPEL;
    ctx.fillRect(x0, y0, x1 - x0, y1 - y0);
    const pasoX = pasoBonito(xr, Math.max(3, Math.floor((x1 - x0) / 90)));
    const pasoY = pasoBonito(yr, Math.max(2, Math.floor((y1 - y0) / 42)));
    ctx.lineWidth = 1;
    ctx.strokeStyle = RETICULA_MENOR;
    ctx.beginPath();
    for (let v = Math.ceil(xMin / (pasoX / 5)) * (pasoX / 5); v <= xMax; v += pasoX / 5) {
      const px = Math.round(X(v)) + 0.5;
      ctx.moveTo(px, y0);
      ctx.lineTo(px, y1);
    }
    for (let v = Math.ceil(yMin / (pasoY / 5)) * (pasoY / 5); v <= yMax; v += pasoY / 5) {
      const py = Math.round(Y(v)) + 0.5;
      ctx.moveTo(x0, py);
      ctx.lineTo(x1, py);
    }
    ctx.stroke();
    ctx.strokeStyle = RETICULA_MAYOR;
    ctx.fillStyle = TEXTO;
    ctx.font = FUENTE;
    ctx.beginPath();
    ctx.textAlign = "center";
    ctx.textBaseline = "top";
    for (let v = Math.ceil(xMin / pasoX) * pasoX; v <= xMax + 1e-9; v += pasoX) {
      const px = Math.round(X(v)) + 0.5;
      ctx.moveTo(px, y0);
      ctx.lineTo(px, y1);
      ctx.fillText(formatoTick(v, pasoX), px, y1 + 6);
    }
    ctx.textAlign = "right";
    ctx.textBaseline = "middle";
    for (let v = Math.ceil(yMin / pasoY) * pasoY; v <= yMax + 1e-9; v += pasoY) {
      const py = Math.round(Y(v)) + 0.5;
      ctx.moveTo(x0, py);
      ctx.lineTo(x1, py);
      ctx.fillText(formatoTick(v, pasoY), x0 - 7, py);
    }
    ctx.stroke();

    ctx.save();
    ctx.beginPath();
    ctx.rect(x0, y0, x1 - x0, y1 - y0);
    ctx.clip();

    // --- franja del semáforo (abajo, 12 % de la altura, como en el notebook) ---
    if (p.franjas?.length) {
      const hF = Math.max(8, (y1 - y0) * 0.12);
      for (const f of p.franjas) {
        if (f.x1 < xMin || f.x0 > xMax) continue;
        ctx.fillStyle = f.color;
        const a = X(f.x0);
        ctx.fillRect(a, y1 - hF, Math.max(1, X(f.x1) - a + 0.5), hF);
      }
    }

    // --- líneas horizontales de referencia ---
    for (const l of p.lineasH ?? []) {
      if (!Number.isFinite(l.y)) continue;
      ctx.strokeStyle = l.color;
      ctx.lineWidth = 1.2;
      ctx.setLineDash(l.guiones ?? []);
      ctx.beginPath();
      const py = Y(l.y);
      ctx.moveTo(x0, py);
      ctx.lineTo(x1, py);
      ctx.stroke();
      if (l.etiqueta) {
        ctx.setLineDash([]);
        ctx.font = FUENTE;
        const w = ctx.measureText(l.etiqueta).width;
        ctx.fillStyle = "rgba(251,253,252,.88)";
        ctx.fillRect(x1 - w - 10, py - 15, w + 8, 14);
        ctx.fillStyle = l.color;
        ctx.textAlign = "right";
        ctx.textBaseline = "bottom";
        ctx.fillText(l.etiqueta, x1 - 6, py - 2);
      }
    }
    ctx.setLineDash([]);

    // --- series ---
    for (const s of p.series) {
      const n = s.x.length;
      if (!n) continue;
      const i0 = Math.max(0, primerIndice(s.x, xMin) - 1);
      let i1 = primerIndice(s.x, xMax) + 1;
      if (i1 > n) i1 = n;
      ctx.strokeStyle = s.color;
      ctx.lineWidth = s.ancho ?? 1.4;
      ctx.lineJoin = "round";
      ctx.setLineDash(s.guiones ?? []);
      const muchos = i1 - i0 > (x1 - x0) * 3 && !s.puntos;
      ctx.beginPath();
      if (muchos) {
        // Decimación mín/máx por columna de píxeles (la señal cruda tiene miles de puntos).
        let col = -1;
        let mn = 0;
        let mx = 0;
        let abierto = false;
        const volcar = () => {
          if (col < 0) return;
          if (!abierto) {
            ctx.moveTo(col, Y(mn));
            abierto = true;
          } else ctx.lineTo(col, Y(mn));
          ctx.lineTo(col, Y(mx));
        };
        for (let i = i0; i < i1; i++) {
          const v = s.y[i];
          if (v === null || v === undefined || !Number.isFinite(v)) {
            volcar();
            col = -1;
            abierto = false;
            continue;
          }
          const c = Math.round(X(s.x[i]));
          if (c !== col) {
            volcar();
            col = c;
            mn = mx = v;
          } else {
            if (v < mn) mn = v;
            if (v > mx) mx = v;
          }
        }
        volcar();
      } else {
        let abierto = false;
        for (let i = i0; i < i1; i++) {
          const v = s.y[i];
          if (v === null || v === undefined || !Number.isFinite(v)) {
            abierto = false;
            continue;
          }
          const px = X(s.x[i]);
          const py = Y(v);
          if (!abierto) {
            ctx.moveTo(px, py);
            abierto = true;
          } else ctx.lineTo(px, py);
        }
      }
      ctx.stroke();
      ctx.setLineDash([]);
      if (s.puntos) {
        ctx.fillStyle = s.color;
        for (let i = i0; i < i1; i++) {
          const v = s.y[i];
          if (v === null || v === undefined || !Number.isFinite(v)) continue;
          ctx.beginPath();
          ctx.arc(X(s.x[i]), Y(v), 2.3, 0, Math.PI * 2);
          ctx.fill();
        }
      }
    }

    // --- marcas verticales (alertas) ---
    for (const l of p.lineasV ?? []) {
      if (l.x < xMin || l.x > xMax) continue;
      const px = X(l.x);
      ctx.strokeStyle = l.color;
      ctx.lineWidth = 1.8;
      ctx.beginPath();
      ctx.moveTo(px, y0);
      ctx.lineTo(px, y1);
      ctx.stroke();
      if (l.etiqueta) {
        ctx.fillStyle = l.color;
        ctx.font = `600 ${FUENTE}`;
        ctx.textAlign = px > x1 - 70 ? "right" : "left";
        ctx.textBaseline = "top";
        ctx.fillText(l.etiqueta, px + (px > x1 - 70 ? -5 : 5), y0 + 4);
      }
    }
    ctx.restore();

    // --- marco ---
    ctx.strokeStyle = "#b7cdc4";
    ctx.lineWidth = 1;
    ctx.strokeRect(x0 + 0.5, y0 + 0.5, x1 - x0 - 1, y1 - y0 - 1);

    const hayDatos = p.series.some((s) => s.x.length > 0);
    if (!hayDatos && p.etiquetaVacia) {
      ctx.fillStyle = "#86a098";
      ctx.font = '13px "Atkinson Hyperlegible Next Variable", system-ui, sans-serif';
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      ctx.fillText(p.etiquetaVacia, (x0 + x1) / 2, (y0 + y1) / 2);
    }

    // --- lectura bajo el ratón ---
    const mx = raton.current;
    if (mx !== null && mx >= x0 && mx <= x1 && hayDatos) {
      const xv = xMin + ((mx - x0) / (x1 - x0)) * xr;
      const lineas: { texto: string; color: string }[] = [];
      for (const s of p.series) {
        if (!s.nombre || !s.x.length) continue;
        let i = primerIndice(s.x, xv);
        if (i >= s.x.length) i = s.x.length - 1;
        if (i > 0 && Math.abs(s.x[i - 1] - xv) < Math.abs(s.x[i] - xv)) i--;
        const v = s.y[i];
        if (v === null || v === undefined || !Number.isFinite(v)) continue;
        lineas.push({
          texto: `${s.nombre}: ${v.toLocaleString("es-CL", { maximumFractionDigits: s.decimales ?? 1, minimumFractionDigits: s.decimales ?? 1 })}`,
          color: s.color,
        });
      }
      ctx.strokeStyle = "rgba(15,42,38,.35)";
      ctx.setLineDash([3, 3]);
      ctx.beginPath();
      ctx.moveTo(mx + 0.5, y0);
      ctx.lineTo(mx + 0.5, y1);
      ctx.stroke();
      ctx.setLineDash([]);
      const encabezado = `t = ${xv.toLocaleString("es-CL", { maximumFractionDigits: 1, minimumFractionDigits: 1 })} s`;
      ctx.font = FUENTE;
      const w = Math.max(ctx.measureText(encabezado).width, ...lineas.map((l) => ctx.measureText(l.texto).width)) + 16;
      const h = 18 + lineas.length * 16;
      const bx = mx + w + 12 > x1 ? mx - w - 8 : mx + 8;
      ctx.fillStyle = "rgba(15,42,38,.92)";
      ctx.beginPath();
      ctx.roundRect(bx, y0 + 6, w, h, 6);
      ctx.fill();
      ctx.textAlign = "left";
      ctx.textBaseline = "top";
      ctx.fillStyle = "#d7e6e0";
      ctx.fillText(encabezado, bx + 8, y0 + 10);
      lineas.forEach((l, k) => {
        ctx.fillStyle = l.color === "#9aa9a5" ? "#cfd8d5" : "#fff";
        ctx.fillText(l.texto, bx + 8, y0 + 26 + k * 16);
      });
    }
  }, []);

  useEffect(() => {
    dibujar();
  });

  useEffect(() => {
    const caja = contenedor.current;
    if (!caja) return;
    const obs = new ResizeObserver(() => dibujar());
    obs.observe(caja);
    return () => obs.disconnect();
  }, [dibujar]);

  return (
    <div
      ref={contenedor}
      className="grafica"
      style={{ height: props.alto ?? 200 }}
      onMouseMove={(e) => {
        raton.current = e.clientX - e.currentTarget.getBoundingClientRect().left;
        dibujar();
      }}
      onMouseLeave={() => {
        raton.current = null;
        dibujar();
      }}
    >
      <canvas ref={lienzo} role="img" aria-label="Gráfico" />
    </div>
  );
}
