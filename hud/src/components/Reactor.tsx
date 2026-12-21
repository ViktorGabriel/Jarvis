import { useEffect, useRef, type MutableRefObject } from 'react';
import type { AgentState } from '../types';

const TICKS = 60;
const COILS = 10;
const TAU = Math.PI * 2;

const LIGHT = '#bfe9f7';
const GOLD = '#e9b44c';
const RED = '#e2513f';
const OFF = '#486273';
const COPPER = '#8a6a35';

interface ReactorProps {
  state: AgentState;
  isConnected: boolean;
  /** Fração restante da sessão de foco (0 a 1), ou null fora de uma sessão */
  focusLeft: number | null;
  volumeListener: MutableRefObject<(volume: number) => void>;
}

/**
 * O reator é também um instrumento: as 60 marcas externas contam a sessão de foco e as
 * 10 bobinas mostram o volume do microfone e o estado. Parado, ele não consome quadros.
 */
export function Reactor({ state, isConnected, focusLeft, volumeListener }: ReactorProps) {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const latest = useRef({ state, isConnected, focusLeft });
  const requestDraw = useRef(() => {});

  useEffect(() => {
    const canvas = canvasRef.current!;
    const ctx = canvas.getContext('2d')!;
    const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)');
    let frame = 0;
    let level = 0;
    let micLevel = 0;
    let glow = 0.2;

    /** Traço radial entre dois raios, no ângulo dado. */
    const spoke = (angle: number, from: number, to: number) => {
      ctx.beginPath();
      ctx.moveTo(Math.cos(angle) * from, Math.sin(angle) * from);
      ctx.lineTo(Math.cos(angle) * to, Math.sin(angle) * to);
      ctx.stroke();
    };

    const drawTicks = (size: number, seconds: number, moving: boolean) => {
      const { state, focusLeft } = latest.current;
      const sweep = ((seconds * 0.55) % 1) * TICKS;
      for (let i = 0; i < TICKS; i++) {
        const major = i % 5 === 0;
        let color = OFF;
        let alpha = 0.8;
        if (state === 'awaiting_approval' || state === 'error') {
          color = RED;
        } else if (state === 'thinking') {
          const behind = (sweep - i + TICKS) % TICKS;
          if (!moving || behind < 18) {
            color = GOLD;
            alpha = moving ? 1 - behind / 22 : 0.9;
          }
        } else if (focusLeft !== null && i < Math.ceil(focusLeft * TICKS)) {
          color = GOLD;
          alpha = 1;
        }
        ctx.globalAlpha = alpha;
        ctx.strokeStyle = color;
        ctx.lineWidth = size * (major ? 0.012 : 0.007);
        spoke((i / TICKS) * TAU - Math.PI / 2, size * (major ? 0.435 : 0.45), size * 0.485);
      }
    };

    const drawCoils = (size: number, color: string, isConnected: boolean) => {
      const half = (TAU / COILS) * 0.37;
      const inner = size * 0.275;
      const outer = size * (0.345 + level * 0.045);
      for (let i = 0; i < COILS; i++) {
        const center = (i / COILS) * TAU - Math.PI / 2;
        ctx.globalAlpha = Math.min(1, glow + level * 0.2);
        ctx.fillStyle = color;
        ctx.shadowColor = color;
        ctx.shadowBlur = isConnected ? size * (0.04 + level * 0.12) : 0;
        ctx.beginPath();
        ctx.arc(0, 0, outer, center - half, center + half);
        ctx.arc(0, 0, inner, center + half * 0.88, center - half * 0.88, true);
        ctx.closePath();
        ctx.fill();
        ctx.shadowBlur = 0;

        // Enrolamentos de cobre
        ctx.globalAlpha = 0.9;
        ctx.strokeStyle = COPPER;
        ctx.lineWidth = size * 0.008;
        for (const offset of [-0.45, 0, 0.45]) {
          spoke(center + half * offset, inner - size * 0.012, outer + size * 0.012);
        }
      }
    };

    const drawCore = (size: number, color: string, isBright: boolean) => {
      ctx.globalAlpha = 1;
      ctx.strokeStyle = color;
      ctx.lineWidth = size * 0.008;
      ctx.beginPath();
      ctx.arc(0, 0, size * 0.235, 0, TAU);
      ctx.stroke();
      if (latest.current.focusLeft !== null) return; // o centro vira o relógio da sessão

      const light = ctx.createRadialGradient(0, 0, 0, 0, 0, size * 0.2);
      light.addColorStop(0, isBright ? '#f4fcff' : color);
      light.addColorStop(0.55, color);
      light.addColorStop(1, 'rgba(22, 34, 44, 0)');
      ctx.globalAlpha = Math.min(1, glow + 0.3);
      ctx.fillStyle = light;
      ctx.beginPath();
      ctx.arc(0, 0, size * 0.2, 0, TAU);
      ctx.fill();
    };

    const draw = (now: number) => {
      frame = 0;
      const { state, isConnected } = latest.current;
      const seconds = now / 1000;
      const moving = !reducedMotion.matches && ['listening', 'thinking', 'speaking'].includes(state);
      const waiting = state === 'awaiting_approval' || state === 'error';
      const color = !isConnected ? OFF : waiting ? RED : LIGHT;

      // O servidor não mede o volume da própria fala: a pulsação da voz é só indicativa
      const speech =
        state === 'speaking' && moving ? 0.35 + 0.25 * Math.sin(seconds * 9) * Math.sin(seconds * 3.7) : 0;
      const targetLevel = Math.max(micLevel, speech);
      const targetGlow = !isConnected ? 0.3 : state === 'idle' ? 0.7 : 0.95;
      glow += (targetGlow - glow) * 0.14;
      level += (targetLevel - level) * 0.25;

      const size = canvas.clientWidth;
      const ratio = window.devicePixelRatio || 1;
      const pixels = Math.round(size * ratio);
      if (canvas.width !== pixels) canvas.width = canvas.height = pixels;
      ctx.setTransform(ratio, 0, 0, ratio, pixels / 2, pixels / 2);
      ctx.clearRect(-size / 2, -size / 2, size, size);

      drawTicks(size, seconds, moving);
      ctx.globalAlpha = 1;
      ctx.strokeStyle = OFF;
      ctx.lineWidth = size * 0.006;
      ctx.beginPath();
      ctx.arc(0, 0, size * 0.41, 0, TAU);
      ctx.stroke();
      drawCoils(size, color, isConnected);
      drawCore(size, color, isConnected && !waiting);

      const settling = Math.abs(targetGlow - glow) > 0.01 || Math.abs(targetLevel - level) > 0.01;
      if (moving || settling) requestDraw.current();
    };

    requestDraw.current = () => {
      if (!frame) frame = requestAnimationFrame(draw);
    };
    volumeListener.current = (volume) => {
      micLevel = Math.min(1, volume / 50);
      requestDraw.current();
    };
    const observer = new ResizeObserver(() => requestDraw.current());
    observer.observe(canvas);

    return () => {
      cancelAnimationFrame(frame);
      observer.disconnect();
      requestDraw.current = () => {};
      volumeListener.current = () => {};
    };
  }, [volumeListener]);

  useEffect(() => {
    latest.current = { state, isConnected, focusLeft };
    requestDraw.current();
  }, [state, isConnected, focusLeft]);

  return <canvas ref={canvasRef} aria-hidden="true" className="block aspect-square w-full" />;
}
