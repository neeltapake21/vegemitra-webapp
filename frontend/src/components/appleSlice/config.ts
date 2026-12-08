/**
 * Central configuration for the scroll-driven 3D Apple-Slice & Fruit Transition sequence.
 * Adjust fruits, accent colours, optional custom GLB paths, scroll distance, particle budgets,
 * easing curves, and deterministic PRNG seed here without digging into Three.js / timeline internals.
 */

export interface FruitSceneSpec {
  id: 'apple' | 'orange' | string;
  name: string;
  tagline: string;
  subline: string;
  /** Primary accent hue for highlights, particles & UI pills */
  accentHex: string;
  /** Soft radial studio backdrop glow colour */
  glowHex: string;
  /** Outer moody background colour interpolated smoothly during transition */
  bgHex: string;
  /** Optional custom pre-fractured .glb asset path (null = procedural multi-mesh Three.js geometry) */
  modelPath: string | null;
}

export interface WedgeTrajectory {
  /** Radial direction in radians around Y */
  azimuthOffset: number;
  /** Horizontal outward impulse distance */
  outwardX: number;
  /** Depth separation (+toward camera, -away) */
  outwardZ: number;
  /** Peak slight lift right on blade impact before dropping */
  popY: number;
  /** Final drop Y off bottom of frustum */
  fallY: number;
  /** Target Euler tumble rotations (radians) */
  rotX: number;
  rotY: number;
  rotZ: number;
  /** Timeline offset relative to split start (seconds on normalized 0..10 master timeline) */
  staggerOffset: number;
  /** Slight organic size scale */
  scaleBias: number;
}

export const APPLE_SLICE_CONFIG = {
  seed: 20261207,
  scrollHeightVhDesktop: 600,
  scrollHeightVhMobile: 450,
  scrubSmoothness: 1.25,
  splitPieceCount: 4,
  dprCap: 2,
  postProcessing: {
    bloomStrength: 0.08,
    impactBloomPeak: 0.22,
    bloomRadius: 0.25,
    bloomThreshold: 0.92,
    vignetteDarkness: 0.44,
    filmGrainIntensity: 0.025,
    impactChromaticAberration: 0.0055,
  },
  particles: {
    desktop: {
      dropletCount: 92,
      pulpCount: 30,
      ambientCount: 8,
    },
    mobile: {
      dropletCount: 34,
      pulpCount: 12,
      ambientCount: 5,
    },
  },
  easings: {
    fadeIn: 'power2.out',
    fall: 'power2.in',
    knife: 'power3.out',
    split: 'power3.out',
    fallAway: 'power2.in',
    fruitArrive: 'power2.out',
    colorShift: 'power1.inOut',
    text: 'power3.out',
  },
  fruits: [
    {
      id: 'apple',
      name: 'APPLE',
      tagline: 'Crisp Orchard Red • Clean-Sliced to Order',
      subline: 'Zero surface wax, RO triple-washed, precision cut only when your kitchen confirms.',
      accentHex: '#e11d48',
      glowHex: '#5c0c1f',
      bgHex: '#0a0e0c',
      modelPath: null,
    },
    {
      id: 'orange',
      name: 'ORANGE',
      tagline: 'Sun-Ripened Citrus • Segment & Bowl Ready',
      subline: 'Bright, juicy & freshly peeled — packed at 1°C–5°C for effortless morning prep.',
      accentHex: '#f97316',
      glowHex: '#632606',
      bgHex: '#120b07',
      modelPath: null,
    },
  ] as FruitSceneSpec[],
};

/**
 * Deterministic seeded PRNG (Mulberry32) so forward & reverse scroll scrubbing
 * always follow identical particle, wedge, and shake trajectories.
 */
export function createSeededRng(seed: number): () => number {
  let a = seed >>> 0;
  return () => {
    a |= 0;
    a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

/**
 * Pre-computed deterministic 4-piece trajectories (asymmetric wedge offsets & staggered delays)
 */
export function buildSeededWedgeTrajectories(seed = APPLE_SLICE_CONFIG.seed): WedgeTrajectory[] {
  const rng = createSeededRng(seed + 101);
  // Base quadrants: Left-Front, Left-Back, Right-Back, Right-Front split across knife axis
  const baseVectors = [
    { x: -1.85, z: 0.72 },
    { x: -1.45, z: -0.68 },
    { x: 1.55, z: -0.62 },
    { x: 1.92, z: 0.78 },
  ];

  return baseVectors.map((vec, idx) => ({
    azimuthOffset: (rng() - 0.5) * 0.25,
    outwardX: vec.x * (0.92 + rng() * 0.24),
    outwardZ: vec.z * (0.85 + rng() * 0.35),
    popY: 0.22 + rng() * 0.26,
    fallY: -4.8 - rng() * 1.1,
    rotX: (rng() > 0.5 ? 1 : -1) * (1.2 + rng() * 1.8),
    rotY: (rng() > 0.5 ? 1 : -1) * (1.4 + rng() * 2.1),
    rotZ: (vec.x < 0 ? 1 : -1) * (1.6 + rng() * 1.6),
    staggerOffset: idx * 0.045 + rng() * 0.02, // staggered 20-60ms timeline equivalent
    scaleBias: 0.96 + rng() * 0.08,
  }));
}
