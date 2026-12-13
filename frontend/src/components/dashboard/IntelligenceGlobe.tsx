/**
 * Intelligence visualization — a rotating "customer network globe".
 *
 * Rendered on a single 2D <canvas>: a Fibonacci-sphere dot matrix, thin
 * connection arcs between highlighted nodes and soft depth lighting. No
 * WebGL/three.js dependency, ~1% CPU on normal laptops, adapts to device
 * pixel ratio, pauses when the tab is hidden and renders a single static
 * frame when the user prefers reduced motion.
 *
 * The floating labels are provided by the caller and carry REAL figures
 * from the backend — the globe itself is decorative context, never data.
 */

import { useEffect, useRef } from "react";

interface GlobePoint {
  x: number;
  y: number;
  z: number;
  highlighted: boolean;
}

interface GlobeLink {
  a: number;
  b: number;
}

export function IntelligenceGlobe() {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const frameRef = useRef<number>(0);
  const visibleRef = useRef(true);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const context = canvas.getContext("2d");
    if (!context) return;

    const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

    // Fibonacci sphere — even distribution without clustering.
    const POINT_COUNT = 620;
    const points: GlobePoint[] = [];
    const golden = Math.PI * (3 - Math.sqrt(5));
    for (let index = 0; index < POINT_COUNT; index++) {
      const y = 1 - (index / (POINT_COUNT - 1)) * 2;
      const radius = Math.sqrt(1 - y * y);
      const theta = golden * index;
      points.push({
        x: Math.cos(theta) * radius,
        y,
        z: Math.sin(theta) * radius,
        highlighted: index % 9 === 0,
      });
    }

    // Stable connection set between nearby highlighted nodes.
    const links: GlobeLink[] = [];
    const highlighted = points.map((point, index) => ({ point, index })).filter((entry) => entry.point.highlighted);
    for (const entry of highlighted) {
      let nearest: { index: number; distance: number } | null = null;
      for (const other of highlighted) {
        if (other.index <= entry.index) continue;
        const distance =
          (entry.point.x - other.point.x) ** 2 +
          (entry.point.y - other.point.y) ** 2 +
          (entry.point.z - other.point.z) ** 2;
        if (!nearest || distance < nearest.distance) nearest = { index: other.index, distance };
      }
      if (nearest && nearest.distance < 1.1) links.push({ a: entry.index, b: nearest.index });
    }

    let width = 0;
    let height = 0;
    let dpr = 1;

    const resize = () => {
      const rect = canvas.getBoundingClientRect();
      dpr = Math.min(window.devicePixelRatio || 1, 2);
      width = rect.width;
      height = rect.height;
      canvas.width = Math.max(1, Math.round(width * dpr));
      canvas.height = Math.max(1, Math.round(height * dpr));
    };
    resize();
    const observer = new ResizeObserver(resize);
    observer.observe(canvas);

    const tilt = -0.35;
    let rotation = 0;
    let lastTime = performance.now();

    const drawFrame = (now: number) => {
      const delta = Math.min(now - lastTime, 100) / 1000;
      lastTime = now;
      if (visibleRef.current && !reducedMotion) rotation += delta * 0.14;

      const cosT = Math.cos(tilt);
      const sinT = Math.sin(tilt);
      const centerX = width / 2;
      const centerY = height / 2 + height * 0.02;
      const radius = Math.min(width, height) * 0.36;

      context.setTransform(dpr, 0, 0, dpr, 0, 0);
      context.clearRect(0, 0, width, height);

      // Ambient glow behind the sphere.
      const glow = context.createRadialGradient(centerX, centerY, radius * 0.1, centerX, centerY, radius * 1.7);
      glow.addColorStop(0, "rgba(45, 212, 191, 0.13)");
      glow.addColorStop(0.45, "rgba(37, 99, 235, 0.10)");
      glow.addColorStop(1, "rgba(37, 99, 235, 0)");
      context.fillStyle = glow;
      context.fillRect(0, 0, width, height);

      // Thin orbit ring for depth.
      context.beginPath();
      context.ellipse(centerX, centerY, radius * 1.32, radius * 0.42, 0.5, 0, Math.PI * 2);
      context.strokeStyle = "rgba(96, 165, 250, 0.14)";
      context.lineWidth = 1;
      context.stroke();

      const cosR = Math.cos(rotation);
      const sinR = Math.sin(rotation);
      const project = (point: GlobePoint) => {
        const x1 = point.x * cosR - point.z * sinR;
        const z1 = point.x * sinR + point.z * cosR;
        const y2 = point.y * cosT - z1 * sinT;
        const z2 = point.y * sinT + z1 * cosT;
        return { x: centerX + x1 * radius, y: centerY - y2 * radius, z: z2 };
      };

      // Connection arcs (drawn first, under the dots).
      for (const link of links) {
        const a = project(points[link.a]);
        const b = project(points[link.b]);
        if (a.z < -0.15 && b.z < -0.15) continue;
        const depth = (a.z + b.z) / 2;
        const alpha = 0.06 + Math.max(depth, 0) * 0.3;
        const midX = (a.x + b.x) / 2;
        const midY = (a.y + b.y) / 2;
        const dx = midX - centerX;
        const dy = midY - centerY;
        const norm = Math.hypot(dx, dy) || 1;
        const bulge = radius * 0.12;
        context.beginPath();
        context.moveTo(a.x, a.y);
        context.quadraticCurveTo(midX + (dx / norm) * bulge, midY + (dy / norm) * bulge, b.x, b.y);
        context.strokeStyle = `rgba(45, 212, 191, ${alpha.toFixed(3)})`;
        context.lineWidth = 1;
        context.stroke();
      }

      // Dot matrix with depth lighting.
      for (const point of points) {
        const projected = project(point);
        const depth = projected.z; // -1 back … +1 front
        if (depth < -0.2) {
          if (point.highlighted) {
            context.fillStyle = `rgba(45, 212, 191, ${0.10 + (depth + 1) * 0.06})`;
            context.beginPath();
            context.arc(projected.x, projected.y, 1.4, 0, Math.PI * 2);
            context.fill();
          }
          continue;
        }
        const alpha = 0.16 + depth * 0.5;
        if (point.highlighted) {
          const pulse = 1.9 + depth * 1.1;
          context.fillStyle = `rgba(94, 234, 212, ${Math.min(alpha + 0.25, 0.95).toFixed(3)})`;
          context.beginPath();
          context.arc(projected.x, projected.y, pulse, 0, Math.PI * 2);
          context.fill();
          if (depth > 0.25) {
            context.fillStyle = `rgba(45, 212, 191, ${(depth * 0.16).toFixed(3)})`;
            context.beginPath();
            context.arc(projected.x, projected.y, pulse * 3.2, 0, Math.PI * 2);
            context.fill();
          }
        } else {
          context.fillStyle = `rgba(148, 178, 216, ${alpha.toFixed(3)})`;
          context.beginPath();
          context.arc(projected.x, projected.y, 0.9 + depth * 0.7, 0, Math.PI * 2);
          context.fill();
        }
      }

      if (!reducedMotion) frameRef.current = requestAnimationFrame(drawFrame);
    };

    frameRef.current = requestAnimationFrame(drawFrame);

    const visibilityHandler = () => {
      visibleRef.current = !document.hidden;
      if (!document.hidden && !reducedMotion) {
        lastTime = performance.now();
        cancelAnimationFrame(frameRef.current);
        frameRef.current = requestAnimationFrame(drawFrame);
      }
    };
    document.addEventListener("visibilitychange", visibilityHandler);

    return () => {
      cancelAnimationFrame(frameRef.current);
      observer.disconnect();
      document.removeEventListener("visibilitychange", visibilityHandler);
    };
  }, []);

  return <canvas ref={canvasRef} aria-hidden />;
}
