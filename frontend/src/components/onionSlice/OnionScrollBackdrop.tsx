import React, { useEffect, useRef, useState } from 'react';
import Lenis from 'lenis';
import gsap from 'gsap';
import { ScrollTrigger } from 'gsap/ScrollTrigger';
import { createSeededRng } from '../appleSlice/config';
import { CutoutSprite, OnionPhotoAtlas, loadOnionPhotoAtlas } from './photoCutout';

gsap.registerPlugin(ScrollTrigger);

interface OnionScrollBackdropProps {
  layoutReady: boolean;
}

interface Droplet {
  vx: number;
  vy: number;
  size: number;
  color: string;
  delay: number;
}

/**
 * Silky 60+ FPS scroll-scrubbed photorealistic Red Onion Falling & Chef-Knife Chop backdrop.
 * Scrubbed deterministically from #hero-section (top top) to #final-cta (bottom bottom),
 * automatically reversing every fall, chop, ring burst, and reassembly when scrolling up.
 */
export const OnionScrollBackdrop: React.FC<OnionScrollBackdropProps> = ({ layoutReady }) => {
  const wrapRef = useRef<HTMLDivElement | null>(null);
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const [reducedMotion, setReducedMotion] = useState(false);

  useEffect(() => {
    const mq = window.matchMedia('(prefers-reduced-motion: reduce)');
    setReducedMotion(mq.matches);
    const onChange = (e: MediaQueryListEvent) => setReducedMotion(e.matches);
    mq.addEventListener('change', onChange);
    return () => mq.removeEventListener('change', onChange);
  }, []);

  useEffect(() => {
    if (reducedMotion) return;

    const lenis = new Lenis({
      duration: 1.05,
      easing: (t) => Math.min(1, 1.001 - Math.pow(2, -10 * t)),
      smoothWheel: true,
    });

    const onScroll = () => ScrollTrigger.update();
    lenis.on('scroll', onScroll);

    const tick = (time: number) => {
      lenis.raf(time * 1000);
    };
    gsap.ticker.add(tick);
    gsap.ticker.lagSmoothing(0);

    const onAnchorClick = (e: MouseEvent) => {
      const anchor = (e.target as HTMLElement | null)?.closest('a[href^="#"]') as HTMLAnchorElement | null;
      if (!anchor) return;
      const hash = anchor.getAttribute('href');
      if (!hash || hash.length < 2) return;
      const target = document.querySelector(hash);
      if (target) {
        e.preventDefault();
        lenis.scrollTo(target as HTMLElement, { immediate: true });
        ScrollTrigger.refresh();
      }
    };
    document.addEventListener('click', onAnchorClick);

    return () => {
      document.removeEventListener('click', onAnchorClick);
      gsap.ticker.remove(tick);
      lenis.off('scroll', onScroll);
      lenis.destroy();
    };
  }, [reducedMotion]);

  useEffect(() => {
    if (reducedMotion) return;

    const wrap = wrapRef.current;
    const canvas = canvasRef.current;
    const startEl = document.getElementById('hero-section');
    const endEl = document.getElementById('final-cta');
    if (!wrap || !canvas || !startEl || !endEl) return;

    let disposed = false;
    let rafId = 0;
    let atlas: OnionPhotoAtlas | null = null;
    let scrollTrigger: ScrollTrigger | null = null;
    let tl: gsap.core.Timeline | null = null;

    let targetProgress = 0;
    let smoothProgress = 0;
    let fallVelocity = 0;

    const rng = createSeededRng(20261209);
    const droplets: Droplet[] = Array.from({ length: 34 }, () => {
      const angle = rng() * Math.PI * 2;
      const speed = 155 + rng() * 280;
      return {
        vx: Math.cos(angle) * speed,
        vy: Math.sin(angle) * speed - 85,
        size: 2.2 + rng() * 4.5,
        color: rng() > 0.45 ? 'rgba(131, 24, 67, 0.56)' : 'rgba(255, 255, 255, 0.78)',
        delay: rng() * 0.1,
      };
    });

    const st = {
      sceneOpacity: 1,
      wholeXFrac: 0.73,
      wholeYFrac: 0.2,
      wholeScale: 0.88,
      wholeRot: -0.22,
      wholeOpacity: 1,

      knifeXFrac: 1.28,
      knifeYFrac: 0.22,
      knifeRot: 0.34,
      knifeOpacity: 0,

      cutBeamAlpha: 0,

      halvesSpread: 0.04,
      halvesYFrac: 0.54,
      halvesRot: 0,
      halvesScale: 0.94,
      halvesOpacity: 0,

      ringsSpread: 0.08,
      ringsDrop: 0,
      ringsRot: 0,
      ringsOpacity: 0,

      burstT: 0,
      flashOpacity: 0,
      camPush: 1,
      shakeX: 0,
      shakeY: 0,
    };

    let targetMouseX = 0;
    let targetMouseY = 0;
    let smoothMouseX = 0;
    let smoothMouseY = 0;

    const onPointerMove = (e: MouseEvent) => {
      if (window.innerWidth < 768) return;
      targetMouseX = (e.clientX / window.innerWidth - 0.5) * 2;
      targetMouseY = (e.clientY / window.innerHeight - 0.5) * 2;
    };
    window.addEventListener('mousemove', onPointerMove, { passive: true });

    const drawSprite = (
      ctx: CanvasRenderingContext2D,
      sprite: CutoutSprite,
      cx: number,
      cy: number,
      targetMaxDim: number,
      rotRad: number,
      alpha: number,
      flipY = false
    ) => {
      if (alpha <= 0.005) return;
      const fitScale = targetMaxDim / Math.max(sprite.width, sprite.height);
      const dw = sprite.width * fitScale;
      const dh = sprite.height * fitScale;
      ctx.save();
      ctx.globalAlpha = alpha;
      ctx.translate(cx, cy);
      ctx.rotate(rotRad);
      if (flipY) ctx.scale(1, -1);
      ctx.drawImage(sprite.canvas, -dw / 2, -dh / 2, dw, dh);
      ctx.restore();
    };

    const renderFrame = (timeSec: number) => {
      if (!atlas) return;
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      const vw = window.innerWidth;
      const vh = window.innerHeight;
      const targetW = Math.round(vw * dpr);
      const targetH = Math.round(vh * dpr);
      if (canvas.width !== targetW || canvas.height !== targetH) {
        canvas.width = targetW;
        canvas.height = targetH;
      }

      const ctx = canvas.getContext('2d');
      if (!ctx) return;
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      ctx.clearRect(0, 0, vw, vh);

      if (st.sceneOpacity <= 0.005) return;
      const isMobile = vw < 768;
      const baseSize = (isMobile ? Math.min(vw * 0.52, 230) : Math.min(vw * 0.23, 320)) * st.camPush;

      // Subtle living air float so onion & slices feel suspended & physical even between scrolls
      const floatY = Math.sin(timeSec * 1.9) * 5;
      const floatRot = Math.cos(timeSec * 1.3) * 0.025;

      const px = smoothMouseX * 10 + st.shakeX;
      const py = smoothMouseY * 7 + st.shakeY;
      const readBalance = smoothProgress > 0.14 ? 0.88 : 1.0;

      // 1. Falling Whole Red Onion (+ faint speed trail ghost during rapid scroll fall)
      if (st.wholeOpacity > 0.005) {
        const ox = vw * st.wholeXFrac + px;
        const oy = vh * st.wholeYFrac + py + floatY;

        const ghostAlpha = Math.min(0.24, Math.abs(fallVelocity) * 14) * st.wholeOpacity * st.sceneOpacity;
        if (ghostAlpha > 0.015) {
          drawSprite(
            ctx,
            atlas.whole,
            ox,
            oy - Math.sign(fallVelocity) * 26,
            baseSize * st.wholeScale * 0.97,
            st.wholeRot + floatRot,
            ghostAlpha
          );
        }

        drawSprite(
          ctx,
          atlas.whole,
          ox,
          oy,
          baseSize * st.wholeScale,
          st.wholeRot + floatRot,
          st.wholeOpacity * st.sceneOpacity * readBalance
        );
      }

      // 2. Sliced Concentric Onion Halves separating on either side of the chopping knife
      if (st.halvesOpacity > 0.005) {
        const halfSize = baseSize * 0.82 * st.halvesScale;
        const centerX = vw * 0.5 + px;
        const centerY = vh * st.halvesYFrac + py + floatY * 0.7;
        const spreadPx = st.halvesSpread * (isMobile ? 114 : Math.min(vw * 0.25, 315));

        drawSprite(
          ctx,
          atlas.halfLeft,
          centerX - spreadPx,
          centerY,
          halfSize,
          -st.halvesRot + floatRot,
          st.halvesOpacity * st.sceneOpacity * readBalance
        );
        drawSprite(
          ctx,
          atlas.halfRight,
          centerX + spreadPx,
          centerY,
          halfSize,
          st.halvesRot - floatRot,
          st.halvesOpacity * st.sceneOpacity * readBalance
        );
      }

      // 3. Chef Knife chopping diagonally DOWNWARD straight through the center axis (edge flipped DOWN!)
      if (st.knifeOpacity > 0.005) {
        const knifeSize = (isMobile ? vw * 0.84 : Math.min(vw * 0.42, 560)) * st.camPush;
        drawSprite(
          ctx,
          atlas.knife,
          vw * st.knifeXFrac + px * 0.85,
          vh * st.knifeYFrac + py * 0.85,
          knifeSize,
          st.knifeRot,
          st.knifeOpacity * st.sceneOpacity,
          true // flips sharp cutting edge DOWNWARD for a true overhead chef's chop
        );
      }

      // 4. Crisp vertical slice energy beam right down the center seam at chop moment
      if (st.cutBeamAlpha > 0.01) {
        const bx = vw * 0.5 + px;
        const byTop = vh * 0.28 + py;
        const byBot = vh * 0.74 + py;
        const beamG = ctx.createLinearGradient(bx, byTop, bx, byBot);
        beamG.addColorStop(0, 'rgba(255,255,255,0)');
        beamG.addColorStop(0.5, `rgba(255,255,255,${st.cutBeamAlpha})`);
        beamG.addColorStop(1, 'rgba(219,39,119,0)');
        ctx.save();
        ctx.strokeStyle = beamG;
        ctx.lineWidth = 3.5;
        ctx.beginPath();
        ctx.moveTo(bx, byTop);
        ctx.lineTo(bx, byBot);
        ctx.stroke();
        ctx.restore();
      }

      // 5. Loose Photorealistic Translucent Onion Rings cascading outward across mid/lower scroll
      if (st.ringsOpacity > 0.005) {
        const cx = vw * 0.5 + px * 1.25;
        const cy = vh * (0.48 + st.ringsDrop) + py * 1.2 + floatY;
        const spreadR = st.ringsSpread * (isMobile ? 128 : Math.min(vw * 0.25, 310));
        const alpha = st.ringsOpacity * st.sceneOpacity * readBalance;

        drawSprite(
          ctx,
          atlas.ringDisc,
          cx - spreadR * 1.15,
          cy - spreadR * 0.14,
          baseSize * 0.48,
          -st.ringsRot * 0.85 + floatRot,
          alpha
        );
        drawSprite(
          ctx,
          atlas.ringArcLeft,
          cx + spreadR * 1.16,
          cy + spreadR * 0.22,
          baseSize * 0.46,
          st.ringsRot * 1.15 - floatRot,
          alpha
        );
        drawSprite(
          ctx,
          atlas.ringArcRight,
          cx - spreadR * 0.2,
          cy + spreadR * 0.58,
          baseSize * 0.42,
          -st.ringsRot * 1.35 + floatRot,
          alpha * 0.94
        );
      }

      // 6. Seeded Radial Juice Mist Burst
      if (st.burstT > 0.01 && st.burstT < 0.99) {
        const bx = vw * 0.5 + px;
        const by = vh * 0.52 + py;
        const env = st.burstT < 0.2 ? st.burstT / 0.2 : 1 - (st.burstT - 0.2) / 0.8;
        ctx.save();
        ctx.globalAlpha = env * st.sceneOpacity;
        for (const d of droplets) {
          const lt = Math.max(0, (st.burstT - d.delay) / (1 - d.delay));
          if (lt <= 0) continue;
          const dx = bx + d.vx * lt;
          const dy = by + d.vy * lt + 200 * lt * lt;
          ctx.fillStyle = d.color;
          ctx.beginPath();
          ctx.arc(dx, dy, d.size * (1 - lt * 0.4), 0, Math.PI * 2);
          ctx.fill();
        }
        ctx.restore();
      }

      // 7. Subtle Impact Highlight Flash
      if (st.flashOpacity > 0.005) {
        const g = ctx.createRadialGradient(vw * 0.5, vh * 0.52, 8, vw * 0.5, vh * 0.52, vw * 0.28);
        g.addColorStop(0, `rgba(255, 255, 255, ${st.flashOpacity})`);
        g.addColorStop(1, 'rgba(255, 255, 255, 0)');
        ctx.fillStyle = g;
        ctx.fillRect(0, 0, vw, vh);
      }
    };

    const buildTimeline = () => {
      const mobile = window.innerWidth < 768;
      st.wholeXFrac = mobile ? 0.5 : 0.74;
      st.wholeYFrac = mobile ? 0.2 : 0.22;
      st.wholeScale = 0.86;
      st.wholeRot = -0.22;
      st.wholeOpacity = 1;

      tl = gsap.timeline({ paused: true });
      tl.to({}, { duration: 100 }, 0);

      // Phase 1 (0 -> 42): Distinct Visible Fall from upper viewport (y=0.20) down to center chop zone (y=0.55)
      tl.to(
        st,
        {
          wholeXFrac: 0.5,
          wholeYFrac: 0.55,
          wholeScale: 1.12,
          wholeRot: 0.14,
          duration: 42,
          ease: 'power2.inOut',
        },
        0
      );

      // Phase 2 (30 -> 43): Chef Knife enters overhead right-center angled ready for downward chop
      tl.to(
        st,
        {
          knifeXFrac: 0.57,
          knifeYFrac: 0.26,
          knifeRot: 0.28,
          knifeOpacity: 1,
          duration: 13,
          ease: 'power3.out',
        },
        30
      );

      // Phase 3 (42 -> 50): PROPER DOWNWARD CHEF CHOP — knife slashes straight down through onion!
      tl.to(
        st,
        {
          knifeXFrac: 0.51,
          knifeYFrac: 0.59,
          knifeRot: -0.14,
          camPush: 1.04,
          duration: 7.5,
          ease: 'power3.in',
        },
        42.5
      );

      // Crisp slice flash & vertical cut beam right as blade bisects the bulb (46.5 -> 51)
      tl.to(st, { cutBeamAlpha: 0.85, flashOpacity: 0.36, duration: 1.4, ease: 'power2.out' }, 46.8)
        .to(st, { cutBeamAlpha: 0, flashOpacity: 0, duration: 3.4, ease: 'power2.out' }, 48.2);
      tl.to(st, { shakeX: -3, shakeY: 3, duration: 0.9 }, 47.0)
        .to(st, { shakeX: 3, shakeY: -2, duration: 0.9 }, 47.9)
        .to(st, { shakeX: 0, shakeY: 0, duration: 1.2 }, 48.8);

      // Whole onion bisects cleanly into Left + Right Halves & pops Rings + Drops
      tl.to(st, { wholeOpacity: 0, duration: 1.0, ease: 'none' }, 47.0);
      tl.to(st, { halvesOpacity: 1, ringsOpacity: 1, duration: 1.2, ease: 'power2.out' }, 47.1);
      tl.to(st, { burstT: 1, duration: 25, ease: 'power1.out' }, 47.2);

      // Phase 4 (47.2 -> 90): Left & Right halves peel open around the blade, rings orbit & tumble cleanly
      tl.to(
        st,
        {
          halvesSpread: 1,
          halvesYFrac: 0.6,
          halvesRot: 0.32,
          halvesScale: 0.88,
          duration: 42,
          ease: 'power2.out',
        },
        47.2
      );
      tl.to(
        st,
        {
          ringsSpread: 1,
          ringsDrop: 0.16,
          ringsRot: 1.35,
          duration: 44,
          ease: 'power1.inOut',
        },
        47.4
      );

      // Knife settles down and slides off bottom cleanly once cut opens up (55 -> 66)
      tl.to(
        st,
        { knifeYFrac: 1.16, knifeXFrac: 0.56, knifeOpacity: 0, camPush: 1, duration: 11, ease: 'power2.in' },
        55
      );

      // Phase 5 (88 -> 100): Clean smooth fade at Picture 2 (#final-cta)
      tl.to(
        st,
        { halvesOpacity: 0, ringsOpacity: 0, sceneOpacity: 0, duration: 12, ease: 'power2.in' },
        88
      );

      scrollTrigger = ScrollTrigger.create({
        trigger: startEl,
        start: 'top top',
        endTrigger: endEl,
        end: 'bottom bottom',
        scrub: false,
        invalidateOnRefresh: true,
        onUpdate: (self) => {
          targetProgress = self.progress;
        },
        onRefresh: (self) => {
          targetProgress = self.progress;
          smoothProgress = self.progress;
          tl?.progress(smoothProgress);
          renderFrame(performance.now() * 0.001);
        },
      });

      targetProgress = scrollTrigger.progress;
      smoothProgress = scrollTrigger.progress;
      tl.progress(smoothProgress);
      renderFrame(performance.now() * 0.001);
    };

    loadOnionPhotoAtlas()
      .then((loaded) => {
        if (disposed) return;
        atlas = loaded;
        buildTimeline();
      })
      .catch(() => {});

    const onResize = () => {
      ScrollTrigger.refresh();
    };
    window.addEventListener('resize', onResize);

    const startMs = performance.now();
    const loop = (now: number) => {
      if (disposed) return;
      rafId = window.requestAnimationFrame(loop);
      if (!atlas || !tl) return;

      const dp = targetProgress - smoothProgress;
      fallVelocity = dp;
      if (Math.abs(dp) > 0.00018) {
        smoothProgress += dp * 0.14;
        tl.progress(smoothProgress);
      }

      const dx = targetMouseX - smoothMouseX;
      const dy = targetMouseY - smoothMouseY;
      if (Math.abs(dx) > 0.002 || Math.abs(dy) > 0.002) {
        smoothMouseX += dx * 0.08;
        smoothMouseY += dy * 0.08;
      }

      // Render continuously at 60fps when visible so gentle air-float motion feels alive
      if (st.sceneOpacity > 0.005) {
        renderFrame((now - startMs) * 0.001);
      }
    };
    rafId = window.requestAnimationFrame(loop);

    return () => {
      disposed = true;
      window.removeEventListener('mousemove', onPointerMove);
      window.removeEventListener('resize', onResize);
      if (rafId) window.cancelAnimationFrame(rafId);
      scrollTrigger?.kill();
      tl?.kill();
    };
  }, [reducedMotion, layoutReady]);

  if (reducedMotion) return null;

  return (
    <div
      ref={wrapRef}
      aria-hidden="true"
      className="fixed inset-0 z-0 pointer-events-none"
    >
      <canvas ref={canvasRef} className="w-full h-full block" />
    </div>
  );
};
