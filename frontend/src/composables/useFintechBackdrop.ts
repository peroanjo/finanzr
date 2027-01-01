import { onBeforeUnmount, onMounted, type Ref } from "vue";

interface Ripple {
  x: number;
  y: number;
  radius: number;
  alpha: number;
}

interface Palette {
  dotBase: string;
  accentRgb: [number, number, number];
  secondaryRgb: [number, number, number];
  baseAlpha: number;
  activeAlpha: number;
  lineAlpha: number;
  glowAlpha: number;
}

const LIGHT_PALETTE: Palette = {
  dotBase: "rgba(21, 32, 25, 0.15)",
  accentRgb: [20, 138, 98],
  secondaryRgb: [46, 139, 139],
  baseAlpha: 0.15,
  activeAlpha: 0.68,
  lineAlpha: 0.24,
  glowAlpha: 0.13,
};

const DARK_PALETTE: Palette = {
  dotBase: "rgba(237, 243, 239, 0.12)",
  accentRgb: [75, 210, 160],
  secondaryRgb: [82, 189, 189],
  baseAlpha: 0.12,
  activeAlpha: 0.82,
  lineAlpha: 0.28,
  glowAlpha: 0.16,
};

export function useFintechBackdrop(
  canvasRef: Ref<HTMLCanvasElement | null>,
  theme: Ref<"light" | "dark">,
) {
  let rafId = 0;
  let width = 0;
  let height = 0;
  let dpr = 1;

  // Pointer target & smoothed spring position
  let targetX = 0;
  let targetY = 0;
  let currentX = 0;
  let currentY = 0;
  let pointerActive = false;
  let lastPointerMove = 0;
  const ripples: Ripple[] = [];

  const SPACING = 38;
  const INFLUENCE_RADIUS = 230;
  const LINK_RADIUS = 135;

  function prefersReducedMotion(): boolean {
    return Boolean(
      globalThis.matchMedia?.("(prefers-reduced-motion: reduce)").matches,
    );
  }

  function resize() {
    const canvas = canvasRef.value;
    if (!canvas) return;
    const rect = canvas.getBoundingClientRect();
    width = Math.max(1, rect.width || window.innerWidth);
    height = Math.max(1, rect.height || window.innerHeight);
    dpr = Math.min(window.devicePixelRatio || 1, 2);
    canvas.width = Math.round(width * dpr);
    canvas.height = Math.round(height * dpr);
    if (!pointerActive) {
      targetX = width * 0.34;
      targetY = height * 0.44;
      currentX = targetX;
      currentY = targetY;
    }
  }

  function handlePointerMove(event: PointerEvent) {
    const canvas = canvasRef.value;
    if (!canvas) return;
    const rect = canvas.getBoundingClientRect();
    targetX = event.clientX - rect.left;
    targetY = event.clientY - rect.top;
    pointerActive = true;
    lastPointerMove = performance.now();
  }

  function handlePointerDown(event: PointerEvent) {
    if (prefersReducedMotion()) return;
    const canvas = canvasRef.value;
    if (!canvas) return;
    const rect = canvas.getBoundingClientRect();
    ripples.push({
      x: event.clientX - rect.left,
      y: event.clientY - rect.top,
      radius: 12,
      alpha: 0.42,
    });
    if (ripples.length > 4) ripples.shift();
  }

  function handlePointerLeave() {
    pointerActive = false;
  }

  function drawFrame(now: number, staticOnly = false) {
    const canvas = canvasRef.value;
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;

    const palette = theme.value === "dark" ? DARK_PALETTE : LIGHT_PALETTE;
    const [ar, ag, ab] = palette.accentRgb;
    const [sr, sg, sb] = palette.secondaryRgb;

    // Gentle autonomous drift when the user hasn't moved the pointer recently
    if (!staticOnly && (!pointerActive || now - lastPointerMove > 4500)) {
      const t = now * 0.00038;
      targetX = width * (0.46 + Math.sin(t) * 0.24);
      targetY = height * (0.48 + Math.sin(t * 1.6) * 0.18);
    }

    const ease = staticOnly ? 1 : 0.11;
    currentX += (targetX - currentX) * ease;
    currentY += (targetY - currentY) * ease;

    ctx.save();
    ctx.scale(dpr, dpr);
    ctx.clearRect(0, 0, width, height);

    // 1. Soft pointer-following ambient radial glow
    const glow = ctx.createRadialGradient(
      currentX,
      currentY,
      0,
      currentX,
      currentY,
      INFLUENCE_RADIUS * 1.35,
    );
    glow.addColorStop(0, `rgba(${ar}, ${ag}, ${ab}, ${palette.glowAlpha})`);
    glow.addColorStop(
      0.48,
      `rgba(${sr}, ${sg}, ${sb}, ${palette.glowAlpha * 0.45})`,
    );
    glow.addColorStop(1, `rgba(${ar}, ${ag}, ${ab}, 0)`);
    ctx.fillStyle = glow;
    ctx.fillRect(0, 0, width, height);

    // 2. Interactive lattice points + local mesh links
    const cols = Math.ceil(width / SPACING) + 1;
    const rows = Math.ceil(height / SPACING) + 1;
    const offsetX = (width - (cols - 1) * SPACING) * 0.5;
    const offsetY = (height - (rows - 1) * SPACING) * 0.5;

    const highlighted: Array<{ x: number; y: number; intensity: number }> = [];

    for (let r = 0; r < rows; r += 1) {
      const baseY = offsetY + r * SPACING;
      for (let c = 0; c < cols; c += 1) {
        const baseX = offsetX + c * SPACING;
        const dx = baseX - currentX;
        const dy = baseY - currentY;
        const dist = Math.hypot(dx, dy);

        let drawX = baseX;
        let drawY = baseY;
        let intensity = 0;

        if (!staticOnly && dist < INFLUENCE_RADIUS && dist > 0.001) {
          const proximity = 1 - dist / INFLUENCE_RADIUS;
          const eased = proximity * proximity;
          // Subtle magnetic displacement away from cursor
          const push = eased * 11;
          drawX += (dx / dist) * push;
          drawY += (dy / dist) * push;
          intensity = eased;
        }

        // Apply subtle click-ripple boost
        for (const ripple of ripples) {
          const rDist = Math.hypot(baseX - ripple.x, baseY - ripple.y);
          const ringDelta = Math.abs(rDist - ripple.radius);
          if (ringDelta < 34) {
            const boost = (1 - ringDelta / 34) * ripple.alpha;
            intensity = Math.min(1, intensity + boost * 0.9);
          }
        }

        if (intensity > 0.04) {
          const mix = Math.min(1, dist / INFLUENCE_RADIUS);
          const cr = Math.round(ar + (sr - ar) * mix);
          const cg = Math.round(ag + (sg - ag) * mix);
          const cb = Math.round(ab + (sb - ab) * mix);
          const alpha =
            palette.baseAlpha +
            (palette.activeAlpha - palette.baseAlpha) * intensity;
          const radius = 1.25 + intensity * 1.9;

          ctx.fillStyle = `rgba(${cr}, ${cg}, ${cb}, ${alpha.toFixed(3)})`;
          ctx.beginPath();
          ctx.arc(drawX, drawY, radius, 0, Math.PI * 2);
          ctx.fill();

          if (dist < LINK_RADIUS) {
            highlighted.push({ x: drawX, y: drawY, intensity });
          }
        } else {
          ctx.fillStyle = palette.dotBase;
          ctx.fillRect(drawX - 0.9, drawY - 0.9, 1.8, 1.8);
        }
      }
    }

    // 3. Precision connecting hairlines between nearby illuminated nodes
    if (!staticOnly && highlighted.length > 1) {
      ctx.lineWidth = 1;
      for (let i = 0; i < highlighted.length; i += 1) {
        const a = highlighted[i];
        for (let j = i + 1; j < highlighted.length; j += 1) {
          const b = highlighted[j];
          const pairDist = Math.hypot(a.x - b.x, a.y - b.y);
          if (pairDist < SPACING * 1.55) {
            const strength = Math.min(a.intensity, b.intensity);
            const alpha = palette.lineAlpha * strength;
            if (alpha > 0.015) {
              ctx.strokeStyle = `rgba(${ar}, ${ag}, ${ab}, ${alpha.toFixed(3)})`;
              ctx.beginPath();
              ctx.moveTo(a.x, a.y);
              ctx.lineTo(b.x, b.y);
              ctx.stroke();
            }
          }
        }
      }
    }

    // 4. Advance and draw expanding click ripples
    for (let i = ripples.length - 1; i >= 0; i -= 1) {
      const ripple = ripples[i];
      ripple.radius += 5.5;
      ripple.alpha *= 0.945;
      if (ripple.alpha < 0.015 || ripple.radius > 380) {
        ripples.splice(i, 1);
      } else {
        ctx.strokeStyle = `rgba(${ar}, ${ag}, ${ab}, ${(ripple.alpha * 0.55).toFixed(3)})`;
        ctx.lineWidth = 1.25;
        ctx.beginPath();
        ctx.arc(ripple.x, ripple.y, ripple.radius, 0, Math.PI * 2);
        ctx.stroke();
      }
    }

    ctx.restore();
  }

  function loop(now: number) {
    if (!document.hidden) {
      drawFrame(now, false);
    }
    rafId = requestAnimationFrame(loop);
  }

  onMounted(() => {
    if (
      typeof navigator !== "undefined" &&
      navigator.userAgent.includes("jsdom")
    ) {
      return;
    }
    resize();
    window.addEventListener("resize", resize);
    window.addEventListener("pointermove", handlePointerMove, {
      passive: true,
    });
    window.addEventListener("pointerdown", handlePointerDown, {
      passive: true,
    });
    document.addEventListener("mouseleave", handlePointerLeave);

    if (prefersReducedMotion() || typeof requestAnimationFrame !== "function") {
      drawFrame(performance.now(), true);
      return;
    }
    rafId = requestAnimationFrame(loop);
  });

  onBeforeUnmount(() => {
    if (rafId) cancelAnimationFrame(rafId);
    window.removeEventListener("resize", resize);
    window.removeEventListener("pointermove", handlePointerMove);
    window.removeEventListener("pointerdown", handlePointerDown);
    document.removeEventListener("mouseleave", handlePointerLeave);
  });
}
