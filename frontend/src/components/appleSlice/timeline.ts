import gsap from 'gsap';
import { ScrollTrigger } from 'gsap/ScrollTrigger';
import * as THREE from 'three';
import { APPLE_SLICE_CONFIG, buildSeededWedgeTrajectories } from './config';
import { ChefKnifeRig, FracturedAppleRig, WholeOrangeRig } from './geometry';
import { SliceParticleSystem } from './particles';
import { PostPipeline } from './postprocessing';

gsap.registerPlugin(ScrollTrigger);

export interface TimelineOverlayRefs {
  canvasWrapEl: HTMLElement | null;
  backdropEl: HTMLElement | null;
  glowEl: HTMLElement | null;
  appleWordEl: HTMLElement | null;
  orangeWordEl: HTMLElement | null;
  appleCardEl: HTMLElement | null;
  orangeCardEl: HTMLElement | null;
  progressEl: HTMLElement | null;
  phaseLabelEl: HTMLElement | null;
}

export interface TimelineBuildInput {
  triggerEl: HTMLElement;
  camera: THREE.PerspectiveCamera;
  keyLight: THREE.DirectionalLight;
  rimLight: THREE.DirectionalLight;
  appleRig: FracturedAppleRig;
  knifeRig: ChefKnifeRig;
  orangeRig: WholeOrangeRig;
  floorShadowMesh: THREE.Mesh;
  particles: SliceParticleSystem;
  post: PostPipeline;
  overlay: TimelineOverlayRefs;
  onDirty: () => void;
}

export interface MasterSliceTimelineController {
  timeline: gsap.core.Timeline;
  scrollTrigger: ScrollTrigger;
  dispose: () => void;
}

/**
 * Builds ONE master paused GSAP timeline (duration = 100 units -> 0.00 to 1.00 scroll progress)
 * scrubbed by ScrollTrigger. Every object transform, camera motion, light/colour grade,
 * particle burst, and text transition lives strictly on this timeline so forward and reverse
 * scrubbing remain 100% deterministic and identical.
 */
export function buildMasterAppleSliceTimeline(input: TimelineBuildInput): MasterSliceTimelineController {
  const {
    triggerEl,
    camera,
    keyLight,
    rimLight,
    appleRig,
    knifeRig,
    orangeRig,
    floorShadowMesh,
    particles,
    post,
    overlay,
    onDirty,
  } = input;

  const wedges = buildSeededWedgeTrajectories(APPLE_SLICE_CONFIG.seed);

  // Single timeline-controlled state object (deterministic at any scrub position)
  const state = {
    canvasOpacity: 0,
    appleOpacity: 0,
    knifeOpacity: 0,
    knifeGlint: 0,
    orangeOpacity: 0,
    impactBurst: 0,
    accentBlend: 0, // 0 = apple ruby glow, 1 = orange warm citrus glow
    dimFactor: 1, // <1 slightly dims key light around knife tension
    bloomStrength: APPLE_SLICE_CONFIG.postProcessing.bloomStrength,
    aberration: 0,
    camZ: 8.6,
    camShakeX: 0,
    camShakeY: 0,
    shadowScale: 0.15,
    shadowAlpha: 0,
    appleWordOpacity: 0,
    appleWordY: 40,
    orangeWordOpacity: 0,
    orangeWordY: 48,
    appleCardOpacity: 0,
    appleCardY: 28,
    orangeCardOpacity: 0,
    orangeCardY: 28,
  };

  const appleGlowColor = new THREE.Color(APPLE_SLICE_CONFIG.fruits[0].glowHex);
  const orangeGlowColor = new THREE.Color(APPLE_SLICE_CONFIG.fruits[1].glowHex);
  const appleBgColor = new THREE.Color(APPLE_SLICE_CONFIG.fruits[0].bgHex);
  const orangeBgColor = new THREE.Color(APPLE_SLICE_CONFIG.fruits[1].bgHex);
  const appleRimColor = new THREE.Color('#ff5470');
  const orangeRimColor = new THREE.Color('#fb923c');
  const workColorA = new THREE.Color();
  const workColorB = new THREE.Color();

  // Initialize deterministic zero-progress poses cleanly
  appleRig.root.position.set(0, 2.75, -0.3);
  appleRig.root.rotation.set(0.08, -0.7, 0.05);
  appleRig.root.scale.setScalar(0.001);
  appleRig.setOpacity(0);

  appleRig.wedges.forEach((w) => {
    w.position.set(0, 0, 0);
    w.rotation.set(0, 0, 0);
    w.scale.setScalar(1);
  });

  knifeRig.root.position.set(3.8, -0.78, 0);
  knifeRig.root.rotation.set(0.06, -0.05, 0.12); // ~7 deg tilt, sharp edge facing UP
  knifeRig.setOpacity(0);
  knifeRig.setGlintProgress(0);

  orangeRig.root.position.set(0, 3.6, -0.2);
  orangeRig.root.rotation.set(0.15, -0.5, 0);
  orangeRig.root.scale.setScalar(0.65);
  orangeRig.setOpacity(0);

  const floorShadowMat = floorShadowMesh.material as THREE.MeshBasicMaterial;

  const syncSceneFromState = (progress: number) => {
    appleRig.setOpacity(state.appleOpacity);
    knifeRig.setOpacity(state.knifeOpacity);
    knifeRig.setGlintProgress(state.knifeGlint);
    orangeRig.setOpacity(state.orangeOpacity);

    particles.updateImpactBurst(state.impactBurst);
    particles.updateAmbientParallax(progress, state.accentBlend);

    camera.position.set(state.camShakeX, state.camShakeY, state.camZ);
    camera.lookAt(0, 0, 0);

    keyLight.intensity = 1.35 * state.dimFactor;
    rimLight.color.copy(appleRimColor).lerp(orangeRimColor, state.accentBlend);

    floorShadowMesh.scale.set(state.shadowScale, 1, state.shadowScale);
    floorShadowMat.opacity = state.shadowAlpha;
    floorShadowMesh.visible = state.shadowAlpha > 0.01;

    post.setImpactEffects(state.bloomStrength, state.aberration);

    // Sync DOM backdrop colours, giant behind-canvas word, and foreground callout cards
    if (overlay.canvasWrapEl) {
      overlay.canvasWrapEl.style.opacity = String(state.canvasOpacity);
    }
    if (overlay.backdropEl) {
      workColorA.copy(appleBgColor).lerp(orangeBgColor, state.accentBlend);
      overlay.backdropEl.style.backgroundColor = `#${workColorA.getHexString()}`;
    }
    if (overlay.glowEl) {
      workColorB.copy(appleGlowColor).lerp(orangeGlowColor, state.accentBlend);
      const glowHex = `#${workColorB.getHexString()}`;
      overlay.glowEl.style.background = `radial-gradient(ellipse 64% 58% at 50% 48%, ${glowHex}, transparent 72%)`;
    }
    if (overlay.appleWordEl) {
      overlay.appleWordEl.style.opacity = String(state.appleWordOpacity);
      overlay.appleWordEl.style.transform = `translate3d(0, ${state.appleWordY}px, 0)`;
    }
    if (overlay.orangeWordEl) {
      overlay.orangeWordEl.style.opacity = String(state.orangeWordOpacity);
      overlay.orangeWordEl.style.transform = `translate3d(0, ${state.orangeWordY}px, 0)`;
    }
    if (overlay.appleCardEl) {
      overlay.appleCardEl.style.opacity = String(state.appleCardOpacity);
      overlay.appleCardEl.style.transform = `translate3d(0, ${state.appleCardY}px, 0)`;
    }
    if (overlay.orangeCardEl) {
      overlay.orangeCardEl.style.opacity = String(state.orangeCardOpacity);
      overlay.orangeCardEl.style.transform = `translate3d(0, ${state.orangeCardY}px, 0)`;
    }
    if (overlay.progressEl) {
      overlay.progressEl.style.transform = `scaleX(${Math.max(0.02, progress)})`;
    }
    if (overlay.phaseLabelEl) {
      if (progress < 0.08) {
        overlay.phaseLabelEl.textContent = '01 • Orchard Harvest Entry';
      } else if (progress < 0.4) {
        overlay.phaseLabelEl.textContent = '02 • Gravity Descent';
      } else if (progress < 0.48) {
        overlay.phaseLabelEl.textContent = '03 • Blade Alignment';
      } else if (progress < 0.62) {
        overlay.phaseLabelEl.textContent = '04 • Precision Split (4 Wedges)';
      } else if (progress < 0.74) {
        overlay.phaseLabelEl.textContent = '05 • Dispersion';
      } else {
        overlay.phaseLabelEl.textContent = '06 • Citrus Transition (Orange)';
      }
    }

    onDirty();
  };

  // ONE single paused master timeline covering 0..100 timeline units (= 0.00..1.00 scroll progress)
  const tl = gsap.timeline({
    paused: true,
    onUpdate: () => syncSceneFromState(tl.progress()),
  });

  // Ensure exact 100-unit timeline span
  tl.set(state, { canvasOpacity: 0 }, 0);
  tl.to({}, { duration: 100 }, 0);

  // =========================================================================
  // PHASE 0 (0.00 -> 0.05): Canvas enters cleanly after Hero (zero apple at y=0)
  // =========================================================================
  tl.to(state, { canvasOpacity: 1, duration: 5, ease: APPLE_SLICE_CONFIG.easings.fadeIn }, 0);

  // =========================================================================
  // PHASE 1 (0.00 -> 0.08): Whole intact Apple fades & scales IN at top-center
  // =========================================================================
  tl.to(state, { appleOpacity: 1, duration: 7.5, ease: APPLE_SLICE_CONFIG.easings.fadeIn }, 0.5);
  tl.to(
    appleRig.root.scale,
    { x: 0.94, y: 0.94, z: 0.94, duration: 8, ease: 'back.out(1.2)' },
    0
  );
  tl.to(
    appleRig.root.position,
    { y: 2.15, duration: 8, ease: APPLE_SLICE_CONFIG.easings.fadeIn },
    0
  );
  tl.to(appleRig.root.rotation, { y: 0.25, duration: 8, ease: 'power1.out' }, 0);

  // =========================================================================
  // PHASE 2 (0.08 -> 0.40): Slow Gravity Fall with 2-axis tumble & sway
  // =========================================================================
  tl.to(
    appleRig.root.position,
    { y: 0.34, z: 0.28, duration: 32, ease: APPLE_SLICE_CONFIG.easings.fall },
    8
  );
  // Subtle lateral sway
  tl.to(appleRig.root.position, { x: 0.16, duration: 11, ease: 'sine.inOut' }, 8)
    .to(appleRig.root.position, { x: -0.1, duration: 12, ease: 'sine.inOut' }, 19)
    .to(appleRig.root.position, { x: 0, duration: 9, ease: 'sine.inOut' }, 31);

  tl.to(
    appleRig.root.rotation,
    { x: 0.42, y: 1.9, z: -0.06, duration: 32, ease: 'none' },
    8
  );
  tl.to(
    appleRig.root.scale,
    { x: 1.04, y: 1.04, z: 1.04, duration: 32, ease: 'power1.out' },
    8
  );
  tl.to(
    state,
    { shadowScale: 1.05, shadowAlpha: 0.54, duration: 32, ease: 'power2.in' },
    8
  );

  // Background "APPLE" word & foreground callout glide in
  tl.to(
    state,
    { appleWordOpacity: 0.16, appleWordY: 0, appleCardOpacity: 1, appleCardY: 0, duration: 16, ease: APPLE_SLICE_CONFIG.easings.text },
    14
  );

  // =========================================================================
  // PHASE 3 (0.40 -> 0.48): Chef's Knife enters (edge facing UP) + metallic glint + camera push
  // =========================================================================
  tl.to(
    state,
    { knifeOpacity: 1, dimFactor: 0.78, camZ: 7.75, duration: 8, ease: APPLE_SLICE_CONFIG.easings.knife },
    40
  );
  tl.to(
    knifeRig.root.position,
    { x: 0.15, y: -0.34, duration: 8, ease: APPLE_SLICE_CONFIG.easings.knife },
    40
  );
  tl.to(state, { knifeGlint: 1, duration: 7.5, ease: 'power1.inOut' }, 40.5);

  // =========================================================================
  // PHASE 4 (0.48 -> 0.52): Impact Money Shot (stretched slow-mo contact, shake, bloom, CA, droplets)
  // =========================================================================
  tl.to(
    appleRig.root.position,
    { y: 0.04, duration: 4, ease: 'power2.in' },
    48
  );
  // Deterministic 3-pulse micro camera shake at impact only
  tl.to(state, { camShakeX: -0.075, camShakeY: 0.055, duration: 1.1, ease: 'power2.out' }, 48.8)
    .to(state, { camShakeX: 0.065, camShakeY: -0.048, duration: 1.2, ease: 'power2.inOut' }, 49.9)
    .to(state, { camShakeX: 0, camShakeY: 0, duration: 1.4, ease: 'power2.out' }, 51.1);

  // Impact bloom flash + chromatic aberration pulse
  tl.to(
    state,
    {
      bloomStrength: APPLE_SLICE_CONFIG.postProcessing.impactBloomPeak,
      aberration: APPLE_SLICE_CONFIG.postProcessing.impactChromaticAberration,
      dimFactor: 1.15,
      duration: 1.8,
      ease: 'power2.out',
    },
    48.6
  ).to(
    state,
    {
      bloomStrength: APPLE_SLICE_CONFIG.postProcessing.bloomStrength,
      aberration: 0,
      dimFactor: 1.0,
      duration: 3.2,
      ease: 'power2.out',
    },
    50.4
  );

  // Seeded juice droplets & pulp fragments burst outward
  tl.to(state, { impactBurst: 0.38, duration: 4, ease: 'power1.out' }, 48.8);

  // =========================================================================
  // PHASE 5 (0.52 -> 0.62): Split into 4 Asymmetric Pre-Fractured Wedges
  // =========================================================================
  appleRig.wedges.forEach((wedge, idx) => {
    const traj = wedges[idx];
    const startAt = 51.5 + traj.staggerOffset * 20; // staggered 20-60ms feel

    // Initial upward impact hop then split outward
    tl.to(
      wedge.position,
      {
        x: traj.outwardX * 0.58,
        y: traj.popY,
        z: traj.outwardZ * 0.58,
        duration: 4.5,
        ease: APPLE_SLICE_CONFIG.easings.split,
      },
      startAt
    );

    tl.to(
      wedge.rotation,
      {
        x: traj.rotX * 0.45,
        y: traj.rotY * 0.45,
        z: traj.rotZ * 0.45,
        duration: 9.5,
        ease: 'power2.out',
      },
      startAt
    );

    // Phase 6 continuation (0.62 -> 0.78): Fall downward & spin off bottom
    tl.to(
      wedge.position,
      {
        x: traj.outwardX * 1.45,
        y: traj.fallY,
        z: traj.outwardZ * 1.4,
        duration: 17,
        ease: APPLE_SLICE_CONFIG.easings.fallAway,
      },
      startAt + 4.5
    );

    tl.to(
      wedge.rotation,
      {
        x: traj.rotX * 1.3,
        y: traj.rotY * 1.35,
        z: traj.rotZ * 1.25,
        duration: 17,
        ease: 'none',
      },
      startAt + 9.5
    );

    tl.to(
      wedge.scale,
      {
        x: 0.72 * traj.scaleBias,
        y: 0.72 * traj.scaleBias,
        z: 0.72 * traj.scaleBias,
        duration: 15,
        ease: 'power1.in',
      },
      61
    );
  });

  tl.to(state, { impactBurst: 1.0, duration: 19, ease: 'power1.out' }, 52.8);

  // =========================================================================
  // PHASE 6 (0.62 -> 0.78): Apple pieces fade away, Knife exits, Shadow vanishes
  // =========================================================================
  tl.to(state, { appleOpacity: 0, shadowAlpha: 0, duration: 9, ease: 'power2.in' }, 67);
  tl.to(
    knifeRig.root.position,
    { y: -2.9, x: 0.9, duration: 11, ease: 'power2.in' },
    63
  );
  tl.to(state, { knifeOpacity: 0, duration: 9, ease: 'power2.in' }, 64);

  // Fade out APPLE text before ORANGE morphs in
  tl.to(
    state,
    { appleWordOpacity: 0, appleWordY: -36, appleCardOpacity: 0, appleCardY: -22, duration: 9, ease: 'power2.in' },
    64
  );

  // =========================================================================
  // PHASE 7 (0.72 -> 0.90): Next Fruit (ORANGE) arrives + Colour Transition + Morph Text
  // =========================================================================
  tl.to(
    state,
    { accentBlend: 1, camZ: 8.2, duration: 16, ease: APPLE_SLICE_CONFIG.easings.colorShift },
    72
  );
  tl.to(state, { orangeOpacity: 1, duration: 8, ease: 'power2.out' }, 73);
  tl.to(
    orangeRig.root.position,
    { y: 0.14, z: 0.15, duration: 16, ease: APPLE_SLICE_CONFIG.easings.fruitArrive },
    73
  );
  tl.to(
    orangeRig.root.scale,
    { x: 1.05, y: 1.05, z: 1.05, duration: 16, ease: 'back.out(1.15)' },
    73
  );
  tl.to(
    orangeRig.root.rotation,
    { x: 0.18, y: 2.2, duration: 17, ease: 'power1.out' },
    73
  );

  tl.to(
    state,
    { orangeWordOpacity: 0.16, orangeWordY: 0, orangeCardOpacity: 1, orangeCardY: 0, duration: 14, ease: APPLE_SLICE_CONFIG.easings.text },
    76
  );

  // =========================================================================
  // PHASE 8 (0.90 -> 1.00): Orange settles into crisp showcase pose before page continues
  // =========================================================================
  tl.to(
    orangeRig.root.position,
    { y: 0.02, z: 0.25, duration: 10, ease: 'power1.inOut' },
    89
  );
  tl.to(
    orangeRig.root.rotation,
    { y: 2.95, x: 0.12, duration: 10, ease: 'none' },
    89
  );
  tl.to(
    state,
    { shadowScale: 0.95, shadowAlpha: 0.42, duration: 10, ease: 'power2.out' },
    89
  );

  // Bind ScrollTrigger scrub directly to the ONE paused timeline
  const scrollTrigger = ScrollTrigger.create({
    trigger: triggerEl,
    start: 'top top',
    end: 'bottom bottom',
    scrub: APPLE_SLICE_CONFIG.scrubSmoothness,
    invalidateOnRefresh: true,
    onUpdate: (self) => {
      tl.progress(self.progress);
    },
    onRefresh: (self) => {
      tl.progress(self.progress);
      syncSceneFromState(self.progress);
    },
  });

  // Initialize exact progress immediately (handles mid-page refresh & anchor jumps cleanly)
  tl.progress(scrollTrigger.progress);
  syncSceneFromState(scrollTrigger.progress);

  return {
    timeline: tl,
    scrollTrigger,
    dispose: () => {
      scrollTrigger.kill();
      tl.kill();
    },
  };
}
