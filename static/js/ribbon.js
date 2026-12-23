/* Silky 3D twisted ribbon wave animation rendered on high-DPI Canvas 2D.
   Palette harmonizes luminous sky blue, pearl off-white, and warm peach-gold. */
(function () {
  const canvas = document.getElementById("aiRibbonCanvas");
  if (!canvas) return;
  const ctx = canvas.getContext("2d");
  if (!ctx) return;

  const prefersReduced =
    window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  let width = 0;
  let height = 0;
  let dpr = 1;
  let pointerX = 0.5;
  let pointerY = 0.5;
  let smoothPX = 0.5;
  let smoothPY = 0.5;
  let rafId = null;

  function resize() {
    const rect = canvas.getBoundingClientRect();
    width = Math.max(320, rect.width);
    height = Math.max(180, rect.height);
    dpr = Math.min(window.devicePixelRatio || 1, 2);
    canvas.width = Math.round(width * dpr);
    canvas.height = Math.round(height * dpr);
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  }

  // Smooth RGB lerp helper
  function lerp(a, b, t) {
    return a + (b - a) * t;
  }

  function mixColor(c1, c2, t) {
    const k = Math.max(0, Math.min(1, t));
    return [
      Math.round(lerp(c1[0], c2[0], k)),
      Math.round(lerp(c1[1], c2[1], k)),
      Math.round(lerp(c1[2], c2[2], k)),
    ];
  }

  // Palette stops: vivid sky blue -> luminous ice blue -> pearl white -> warm champagne peach
  const C_BLUE_DEEP = [38, 132, 246];
  const C_BLUE_SKY = [104, 184, 250];
  const C_PEARL = [250, 248, 242];
  const C_PEACH_LIGHT = [249, 224, 174];
  const C_PEACH_WARM = [238, 194, 126];

  function ribbonColor(phase, depth, verticalBlend) {
    // phase oscillates blue <-> gold across the twisted ribbon length
    const wave = 0.5 + 0.5 * Math.sin(phase);
    // Blend from blue to warm peach-gold depending on twist orientation & position
    let base;
    if (wave < 0.48) {
      base = mixColor(C_BLUE_DEEP, C_BLUE_SKY, wave / 0.48);
    } else if (wave < 0.56) {
      base = mixColor(C_BLUE_SKY, C_PEARL, (wave - 0.48) / 0.08);
    } else {
      base = mixColor(C_PEACH_LIGHT, C_PEACH_WARM, (wave - 0.56) / 0.44);
    }

    // Soft glossy pearl rim across the ribbon width (creates silky folded volume)
    const sheen = Math.pow(Math.sin(Math.max(0, Math.min(1, verticalBlend)) * Math.PI), 0.72);
    const edgePearl = mixColor(C_PEARL, base, 0.35 + 0.65 * sheen);

    // Subtle front/back twist contrast
    const lit = depth >= 0 ? edgePearl : mixColor(edgePearl, C_PEARL, 0.22);
    return lit;
  }

  function drawRibbonLayer(time, opts) {
    const steps = Math.max(180, Math.round(width / 4.2));
    const dx = width / steps;
    const centerY = height * opts.centerRatio;
    const ampY = height * opts.ampRatio;
    const maxHalfW = height * opts.widthRatio;

    // Gentle pointer influence
    const pShift = (smoothPX - 0.5) * 0.9;
    const pLift = (smoothPY - 0.5) * 18;

    for (let i = 0; i < steps; i++) {
      const u0 = i / steps;
      const u1 = (i + 1) / steps;
      const x0 = i * dx;
      const x1 = x0 + dx + 0.9; // slight overlap eliminates anti-alias hairlines

      // Centerline undulating wave
      const evalCenter = (u) => {
        const w1 = Math.sin(u * Math.PI * opts.freq1 + time * opts.speed1 + opts.phase);
        const w2 = Math.sin(u * Math.PI * opts.freq2 - time * opts.speed2 + opts.phase * 0.7);
        const env = 0.78 + 0.22 * Math.sin(u * Math.PI);
        return centerY + (w1 * 0.72 + w2 * 0.28) * ampY * env + pLift * Math.sin(u * Math.PI);
      };

      // Twist angle creates smooth pinches where the front and back surfaces trade places
      const evalTwist = (u) =>
        u * Math.PI * opts.twistFreq + time * opts.twistSpeed + opts.twistPhase + pShift;

      const c0 = evalCenter(u0);
      const c1 = evalCenter(u1);
      const t0 = evalTwist(u0);
      const t1 = evalTwist(u1);

      const s0 = Math.sin(t0);
      const s1 = Math.sin(t1);
      const d0 = Math.cos(t0);

      // Slight organic bulge envelope so ends stay graceful
      const taper0 = 0.62 + 0.38 * Math.sin(u0 * Math.PI * 0.92 + 0.12);
      const taper1 = 0.62 + 0.38 * Math.sin(u1 * Math.PI * 0.92 + 0.12);

      const yTop0 = c0 - maxHalfW * s0 * taper0;
      const yBot0 = c0 + maxHalfW * s0 * taper0;
      const yTop1 = c1 - maxHalfW * s1 * taper1;
      const yBot1 = c1 + maxHalfW * s1 * taper1;

      // Vertical gradient per slice creates the signature glossy silk blue -> pearl -> gold twist
      const gradTop = Math.min(yTop0, yBot0);
      const gradBot = Math.max(yTop0, yBot0);
      const colTop = ribbonColor(
        u0 * Math.PI * opts.colorFreq + time * opts.colorSpeed + opts.colorPhase + (s0 >= 0 ? 0.2 : 2.9),
        d0,
        0.18
      );
      const colMid = ribbonColor(
        u0 * Math.PI * opts.colorFreq + time * opts.colorSpeed + opts.colorPhase + (s0 >= 0 ? 1.15 : 1.75),
        d0,
        0.55
      );
      const colBot = ribbonColor(
        u0 * Math.PI * opts.colorFreq + time * opts.colorSpeed + opts.colorPhase + (s0 >= 0 ? 2.85 : 0.15),
        d0,
        0.88
      );

      // Smooth fade at extreme left/right edges only softly
      const edgeFade = Math.min(1, Math.min(u0, 1 - u0) * 14);
      const alpha = opts.opacity * (0.28 + 0.72 * edgeFade);

      const g = ctx.createLinearGradient(x0, gradTop, x0, Math.max(gradTop + 1, gradBot));
      g.addColorStop(0, `rgba(${colTop[0]}, ${colTop[1]}, ${colTop[2]}, ${alpha})`);
      g.addColorStop(0.5, `rgba(${colMid[0]}, ${colMid[1]}, ${colMid[2]}, ${alpha})`);
      g.addColorStop(1, `rgba(${colBot[0]}, ${colBot[1]}, ${colBot[2]}, ${alpha})`);

      ctx.fillStyle = g;
      ctx.beginPath();
      ctx.moveTo(x0, yTop0);
      ctx.lineTo(x1, yTop1);
      ctx.lineTo(x1, yBot1);
      ctx.lineTo(x0, yBot0);
      ctx.closePath();
      ctx.fill();
    }
  }

  function renderFrame(ts) {
    const time = ts * 0.001;
    smoothPX += (pointerX - smoothPX) * 0.04;
    smoothPY += (pointerY - smoothPY) * 0.04;

    ctx.clearRect(0, 0, width, height);

    // Back translucent silk veil for depth
    drawRibbonLayer(time, {
      centerRatio: 0.52,
      ampRatio: 0.24,
      widthRatio: 0.20,
      freq1: 3.1,
      freq2: 1.7,
      speed1: 0.42,
      speed2: 0.31,
      phase: 1.15,
      twistFreq: 4.3,
      twistSpeed: 0.36,
      twistPhase: 1.25,
      colorFreq: 2.8,
      colorSpeed: 0.28,
      colorPhase: 1.8,
      opacity: 0.38,
    });

    // Primary luminous twisted silk ribbon
    drawRibbonLayer(time, {
      centerRatio: 0.5,
      ampRatio: 0.23,
      widthRatio: 0.22,
      freq1: 3.4,
      freq2: 1.9,
      speed1: 0.52,
      speed2: 0.38,
      phase: 0.25,
      twistFreq: 4.6,
      twistSpeed: 0.44,
      twistPhase: 0.35,
      colorFreq: 2.75,
      colorSpeed: 0.32,
      colorPhase: 0.4,
      opacity: 0.94,
    });

    if (!prefersReduced) {
      rafId = window.requestAnimationFrame(renderFrame);
    }
  }

  window.addEventListener("resize", () => {
    resize();
    if (prefersReduced) renderFrame(2400);
  });

  window.addEventListener(
    "pointermove",
    (e) => {
      if (!width) return;
      pointerX = Math.max(0, Math.min(1, e.clientX / window.innerWidth));
      pointerY = Math.max(0, Math.min(1, e.clientY / window.innerHeight));
    },
    { passive: true }
  );

  resize();
  if (prefersReduced) {
    renderFrame(2400);
  } else {
    rafId = window.requestAnimationFrame(renderFrame);
  }

  window.addEventListener("beforeunload", () => {
    if (rafId) window.cancelAnimationFrame(rafId);
  });
})();
