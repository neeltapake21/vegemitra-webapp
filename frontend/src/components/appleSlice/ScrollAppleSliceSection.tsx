import React, { useEffect, useRef, useState } from 'react';
import * as THREE from 'three';
import { RoomEnvironment } from 'three/examples/jsm/environments/RoomEnvironment.js';
import Lenis from 'lenis';
import gsap from 'gsap';
import { ScrollTrigger } from 'gsap/ScrollTrigger';
import { ArrowDown, Leaf, Scissors } from 'lucide-react';
import { APPLE_SLICE_CONFIG } from './config';
import { createProceduralTextures } from './textures';
import {
  createChefKnifeRig,
  createFracturedAppleRig,
  createWholeOrangeRig,
} from './geometry';
import { createSliceParticles } from './particles';
import { createPostPipeline } from './postprocessing';
import { buildMasterAppleSliceTimeline } from './timeline';

gsap.registerPlugin(ScrollTrigger);

/**
 * Isolated scroll-driven 3D Apple-Slice showcase component.
 * Integrates Lenis smooth scroll + GSAP ScrollTrigger scrub + Three.js WebGL scene
 * with a sticky full-viewport canvas inside a 600vh (desktop) / 450vh (mobile) scroll track.
 */
export const ScrollAppleSliceSection: React.FC = () => {
  const containerRef = useRef<HTMLElement | null>(null);
  const stickyRef = useRef<HTMLDivElement | null>(null);
  const canvasRef = useRef<HTMLCanvasElement | null>(null);

  const canvasWrapRef = useRef<HTMLDivElement | null>(null);
  const backdropRef = useRef<HTMLDivElement | null>(null);
  const glowRef = useRef<HTMLDivElement | null>(null);
  const appleWordRef = useRef<HTMLDivElement | null>(null);
  const orangeWordRef = useRef<HTMLDivElement | null>(null);
  const appleCardRef = useRef<HTMLDivElement | null>(null);
  const orangeCardRef = useRef<HTMLDivElement | null>(null);
  const progressRef = useRef<HTMLDivElement | null>(null);
  const phaseLabelRef = useRef<HTMLSpanElement | null>(null);

  const [loadProgress, setLoadProgress] = useState(0);
  const [sceneReady, setSceneReady] = useState(false);
  const [reducedMotion, setReducedMotion] = useState(false);
  const [isMobileLayout, setIsMobileLayout] = useState(false);

  useEffect(() => {
    const mqMotion = window.matchMedia('(prefers-reduced-motion: reduce)');
    const checkViewport = () => setIsMobileLayout(window.innerWidth < 768);
    setReducedMotion(mqMotion.matches);
    checkViewport();

    const onMotionChange = (e: MediaQueryListEvent) => setReducedMotion(e.matches);
    mqMotion.addEventListener('change', onMotionChange);
    window.addEventListener('resize', checkViewport);
    return () => {
      mqMotion.removeEventListener('change', onMotionChange);
      window.removeEventListener('resize', checkViewport);
    };
  }, []);

  // Lenis smooth scroll synced tightly with GSAP ScrollTrigger
  useEffect(() => {
    if (reducedMotion) return;

    const lenis = new Lenis({
      duration: 1.15,
      easing: (t) => Math.min(1, 1.001 - Math.pow(2, -10 * t)),
      smoothWheel: true,
    });

    const onLenisScroll = () => ScrollTrigger.update();
    lenis.on('scroll', onLenisScroll);

    const tick = (time: number) => {
      lenis.raf(time * 1000);
    };
    gsap.ticker.add(tick);
    gsap.ticker.lagSmoothing(0);

    // Handle hash anchor clicks so footer/catalogue/hero jumps settle cleanly via Lenis + ScrollTrigger
    const onHashClick = (e: MouseEvent) => {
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
    document.addEventListener('click', onHashClick);

    return () => {
      document.removeEventListener('click', onHashClick);
      gsap.ticker.remove(tick);
      lenis.off('scroll', onLenisScroll);
      lenis.destroy();
    };
  }, [reducedMotion]);

  // Lazy WebGL Three.js scene setup + timeline scrub + disposal + off-screen pause
  useEffect(() => {
    if (reducedMotion) {
      setLoadProgress(100);
      setSceneReady(true);
      return;
    }

    const container = containerRef.current;
    const stickyEl = stickyRef.current;
    const canvas = canvasRef.current;
    if (!container || !stickyEl || !canvas) return;

    let disposed = false;
    let rafId = 0;
    let isVisible = true;
    let needsRender = true;

    let renderer: THREE.WebGLRenderer | null = null;
    let pmremGenerator: THREE.PMREMGenerator | null = null;
    let envTexture: THREE.Texture | null = null;
    let floorGeom: THREE.PlaneGeometry | null = null;
    let floorMat: THREE.MeshBasicMaterial | null = null;
    let textures: ReturnType<typeof createProceduralTextures> | null = null;
    let appleRig: ReturnType<typeof createFracturedAppleRig> | null = null;
    let knifeRig: ReturnType<typeof createChefKnifeRig> | null = null;
    let orangeRig: ReturnType<typeof createWholeOrangeRig> | null = null;
    let particles: ReturnType<typeof createSliceParticles> | null = null;
    let post: ReturnType<typeof createPostPipeline> | null = null;
    let master: ReturnType<typeof buildMasterAppleSliceTimeline> | null = null;

    const timerId = window.setTimeout(() => {
      if (disposed) return;
      setLoadProgress(30);

      const width = stickyEl.clientWidth || window.innerWidth;
      const height = stickyEl.clientHeight || window.innerHeight;
      const isMobile = width < 768;
      const dpr = Math.min(window.devicePixelRatio || 1, APPLE_SLICE_CONFIG.dprCap);

      renderer = new THREE.WebGLRenderer({
        canvas,
        antialias: true,
        alpha: true,
        powerPreference: 'high-performance',
      });
      renderer.setPixelRatio(dpr);
      renderer.setSize(width, height, false);
      renderer.toneMapping = THREE.ACESFilmicToneMapping;
      renderer.toneMappingExposure = 0.94;
      renderer.outputColorSpace = THREE.SRGBColorSpace;

      const scene = new THREE.Scene();
      const camera = new THREE.PerspectiveCamera(isMobile ? 48 : 38, width / height, 0.1, 50);
      camera.position.set(0, 0, 8.6);

      // Studio HDRI-equivalent environment lighting via RoomEnvironment
      pmremGenerator = new THREE.PMREMGenerator(renderer);
      const roomEnv = new RoomEnvironment();
      envTexture = pmremGenerator.fromScene(roomEnv, 0.04).texture;
      scene.environment = envTexture;
      roomEnv.dispose();

      // Soft studio key + cool/accent rim + soft fill lighting
      const ambientLight = new THREE.AmbientLight('#e2e8f0', 0.35);
      const keyLight = new THREE.DirectionalLight('#fff7ed', 1.35);
      keyLight.position.set(3.2, 4.8, 4.5);

      const fillLight = new THREE.DirectionalLight('#93c5fd', 0.45);
      fillLight.position.set(-4.0, 1.2, 2.5);

      const rimLight = new THREE.DirectionalLight('#ff5470', 1.35);
      rimLight.position.set(0.4, 2.5, -4.2);

      scene.add(ambientLight, keyLight, fillLight, rimLight);

      setLoadProgress(65);
      textures = createProceduralTextures(APPLE_SLICE_CONFIG.seed);
      appleRig = createFracturedAppleRig(textures);
      knifeRig = createChefKnifeRig(textures);
      orangeRig = createWholeOrangeRig(textures);

      const particleBudget = isMobile
        ? APPLE_SLICE_CONFIG.particles.mobile
        : APPLE_SLICE_CONFIG.particles.desktop;
      particles = createSliceParticles(
        APPLE_SLICE_CONFIG.seed,
        particleBudget.dropletCount,
        particleBudget.pulpCount,
        particleBudget.ambientCount
      );

      floorGeom = new THREE.PlaneGeometry(3.4, 3.4);
      floorGeom.rotateX(-Math.PI / 2);
      floorMat = new THREE.MeshBasicMaterial({
        map: textures.contactShadowMap,
        transparent: true,
        opacity: 0,
        depthWrite: false,
      });
      const floorShadowMesh = new THREE.Mesh(floorGeom, floorMat);
      floorShadowMesh.position.set(0, -1.75, 0);

      scene.add(
        appleRig.root,
        knifeRig.root,
        orangeRig.root,
        particles.group,
        floorShadowMesh
      );

      post = createPostPipeline(renderer, scene, camera, width, height, dpr, isMobile);

      setLoadProgress(92);
      master = buildMasterAppleSliceTimeline({
        triggerEl: container,
        camera,
        keyLight,
        rimLight,
        appleRig,
        knifeRig,
        orangeRig,
        floorShadowMesh,
        particles,
        post,
        overlay: {
          canvasWrapEl: canvasWrapRef.current,
          backdropEl: backdropRef.current,
          glowEl: glowRef.current,
          appleWordEl: appleWordRef.current,
          orangeWordEl: orangeWordRef.current,
          appleCardEl: appleCardRef.current,
          orangeCardEl: orangeCardRef.current,
          progressEl: progressRef.current,
          phaseLabelEl: phaseLabelRef.current,
        },
        onDirty: () => {
          needsRender = true;
        },
      });

      setLoadProgress(100);
      setSceneReady(true);
      ScrollTrigger.refresh();

      // Pause GPU loop completely when section is scrolled off-screen
      const io = new IntersectionObserver(
        ([entry]) => {
          isVisible = entry.isIntersecting;
          if (isVisible) needsRender = true;
        },
        { threshold: 0.01 }
      );
      io.observe(container);

      const handleResize = () => {
        if (!stickyEl || !renderer || !post || !master) return;
        const w = stickyEl.clientWidth || window.innerWidth;
        const h = stickyEl.clientHeight || window.innerHeight;
        const nextMobile = w < 768;
        const nextDpr = Math.min(window.devicePixelRatio || 1, APPLE_SLICE_CONFIG.dprCap);
        camera.fov = nextMobile ? 48 : 38;
        camera.aspect = w / h;
        camera.updateProjectionMatrix();
        post.setSize(w, h, nextDpr);
        ScrollTrigger.refresh();
        needsRender = true;
      };
      window.addEventListener('resize', handleResize);

      const startTime = performance.now();
      const renderLoop = (now: number) => {
        if (disposed) return;
        rafId = window.requestAnimationFrame(renderLoop);
        if (!isVisible || !needsRender || !post) return;
        post.render((now - startTime) * 0.001);
        needsRender = false;
      };
      rafId = window.requestAnimationFrame(renderLoop);

      // Attach teardown callbacks
      (container as any).__vmCleanup = () => {
        window.removeEventListener('resize', handleResize);
        io.disconnect();
      };
    }, 40);

    return () => {
      disposed = true;
      window.clearTimeout(timerId);
      if (rafId) window.cancelAnimationFrame(rafId);
      (container as any).__vmCleanup?.();
      master?.dispose();
      post?.dispose();
      particles?.dispose();
      appleRig?.geometries.forEach((g) => g.dispose());
      appleRig?.materials.forEach((m) => m.dispose());
      knifeRig?.geometries.forEach((g) => g.dispose());
      knifeRig?.materials.forEach((m) => m.dispose());
      orangeRig?.geometries.forEach((g) => g.dispose());
      orangeRig?.materials.forEach((m) => m.dispose());
      floorGeom?.dispose();
      floorMat?.dispose();
      textures?.dispose();
      envTexture?.dispose();
      pmremGenerator?.dispose();
      renderer?.dispose();
    };
  }, [reducedMotion]);

  if (reducedMotion) {
    return (
      <section
        id="slice-showcase"
        className="relative bg-[#0a0e0c] text-white py-16 border-b border-white/10"
      >
        <div className="max-w-5xl mx-auto px-4 text-center space-y-3">
          <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-[#9AE633]/15 border border-[#9AE633]/40 text-[#9AE633] text-xs font-extrabold">
            <Scissors className="w-3.5 h-3.5" /> Clean-Cut Kitchen Prep
          </span>
          <h2 className="font-serif-display text-3xl sm:text-5xl">
            Fresh Orchard Cuts &amp; Citrus Prep on Command
          </h2>
          <p className="text-sm text-emerald-100/80 max-w-xl mx-auto">
            Every order is washed 3× in RO potable water and sliced fresh to order inside verified neighborhood kitchens.
          </p>
        </div>
      </section>
    );
  }

  const heightStyle: React.CSSProperties = {
    height: `${
      isMobileLayout
        ? APPLE_SLICE_CONFIG.scrollHeightVhMobile
        : APPLE_SLICE_CONFIG.scrollHeightVhDesktop
    }vh`,
  };

  return (
    <section
      ref={containerRef}
      id="slice-showcase"
      style={heightStyle}
      className="relative bg-[#0a0e0c] text-white border-b border-white/10"
    >
      {/* Sticky full-viewport stage */}
      <div
        ref={stickyRef}
        className="sticky top-0 h-screen w-full overflow-hidden flex flex-col justify-between"
      >
        {/* Dynamic colour backdrop & soft studio glow */}
        <div
          ref={backdropRef}
          className="pointer-events-none absolute inset-0 transition-none"
          style={{ backgroundColor: APPLE_SLICE_CONFIG.fruits[0].bgHex }}
        />
        <div
          ref={glowRef}
          className="pointer-events-none absolute inset-0"
          style={{
            background: `radial-gradient(ellipse 64% 58% at 50% 48%, ${APPLE_SLICE_CONFIG.fruits[0].glowHex}, transparent 72%)`,
          }}
        />

        {/* Giant background display words behind the 3D fruit */}
        <div className="pointer-events-none select-none absolute inset-0 flex items-center justify-center overflow-hidden">
          <div
            ref={appleWordRef}
            className="font-serif-display italic text-[22vw] sm:text-[18vw] leading-none tracking-tight text-white opacity-0"
          >
            {APPLE_SLICE_CONFIG.fruits[0].name}
          </div>
          <div
            ref={orangeWordRef}
            className="font-serif-display italic text-[20vw] sm:text-[16vw] leading-none tracking-tight text-amber-200 opacity-0 absolute"
          >
            {APPLE_SLICE_CONFIG.fruits[1].name}
          </div>
        </div>

        {/* Fixed pointer-events: none WebGL canvas */}
        <div
          ref={canvasWrapRef}
          className="pointer-events-none absolute inset-0 z-10"
          style={{ opacity: 0 }}
        >
          <canvas ref={canvasRef} className="w-full h-full block" />
        </div>

        {/* Top phase telemetry & minimal scroll progress bar */}
        <div className="relative z-20 max-w-7xl mx-auto w-full px-4 sm:px-6 lg:px-8 pt-28 sm:pt-28 flex items-center justify-between gap-4 pointer-events-none">
          <div className="inline-flex items-center gap-2 px-3.5 py-1.5 rounded-full bg-white/10 backdrop-blur-md border border-white/15 text-[11px] font-bold tracking-wider uppercase text-[#9AE633]">
            <Leaf className="w-3.5 h-3.5" />
            <span ref={phaseLabelRef}>01 • Orchard Harvest Entry</span>
          </div>

          <div className="hidden sm:flex items-center gap-3 text-[11px] font-semibold text-white/75">
            <span>Scroll ↓ to Slice • Scroll ↑ to Reverse</span>
            <div className="w-36 h-1 rounded-full bg-white/15 overflow-hidden">
              <div
                ref={progressRef}
                className="h-full w-full bg-[#9AE633] origin-left scale-x-[0.02] rounded-full"
              />
            </div>
          </div>
        </div>

        {/* Bottom foreground narrative cards synchronized with scroll progress */}
        <div className="relative z-20 max-w-7xl mx-auto w-full px-4 sm:px-6 lg:px-8 pb-8 sm:pb-12 flex items-end justify-between pointer-events-none">
          <div className="relative max-w-md min-h-[116px] w-full">
            {/* Apple narrative */}
            <div
              ref={appleCardRef}
              className="absolute bottom-0 left-0 space-y-1.5 opacity-0 bg-black/35 backdrop-blur-md border border-white/15 rounded-2xl p-4"
            >
              <span className="inline-flex items-center gap-1.5 text-[11px] font-extrabold uppercase tracking-wider text-rose-400">
                <Scissors className="w-3.5 h-3.5" /> Hand-Cut Showcase
              </span>
              <h2 className="font-serif-display text-2xl sm:text-3xl text-white leading-tight">
                {APPLE_SLICE_CONFIG.fruits[0].tagline}
              </h2>
              <p className="text-xs text-white/75 leading-relaxed">
                {APPLE_SLICE_CONFIG.fruits[0].subline}
              </p>
            </div>

            {/* Orange narrative */}
            <div
              ref={orangeCardRef}
              className="absolute bottom-0 left-0 space-y-1.5 opacity-0 bg-black/35 backdrop-blur-md border border-orange-400/25 rounded-2xl p-4"
            >
              <span className="inline-flex items-center gap-1.5 text-[11px] font-extrabold uppercase tracking-wider text-orange-400">
                <Scissors className="w-3.5 h-3.5" /> Next Fresh Arrival
              </span>
              <h2 className="font-serif-display text-2xl sm:text-3xl text-white leading-tight">
                {APPLE_SLICE_CONFIG.fruits[1].tagline}
              </h2>
              <p className="text-xs text-white/75 leading-relaxed">
                {APPLE_SLICE_CONFIG.fruits[1].subline}
              </p>
            </div>
          </div>

          <a
            href="#popular"
            className="pointer-events-auto hidden md:inline-flex items-center gap-2 px-4 py-2 rounded-full bg-[#9AE633] text-[#133224] text-xs font-extrabold shadow-lg hover:bg-[#8cd629] transition-colors"
          >
            Jump to Fresh Cuts <ArrowDown className="w-3.5 h-3.5" />
          </a>
        </div>

        {/* Non-blocking lazy asset progress badge */}
        {!sceneReady && (
          <div className="pointer-events-none absolute inset-0 z-30 flex items-center justify-center bg-[#0a0e0c]/90">
            <div className="text-center space-y-2">
              <div className="text-xs font-extrabold uppercase tracking-widest text-[#9AE633]">
                Preparing 3D Studio ({loadProgress}%)
              </div>
              <div className="w-40 h-1.5 rounded-full bg-white/15 overflow-hidden mx-auto">
                <div
                  className="h-full bg-[#9AE633] transition-all duration-150"
                  style={{ width: `${loadProgress}%` }}
                />
              </div>
            </div>
          </div>
        )}
      </div>
    </section>
  );
};
