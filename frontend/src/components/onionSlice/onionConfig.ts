import { createSeededRng } from '../appleSlice/config';

export interface OnionWedgePath {
  outwardX: number;
  outwardY: number;
  outwardZ: number;
  rotX: number;
  rotY: number;
  rotZ: number;
  staggerOffset: number;
}

export interface OnionRingPath {
  startX: number;
  startY: number;
  startZ: number;
  endX: number;
  endY: number;
  endZ: number;
  rotX: number;
  rotY: number;
  rotZ: number;
  scale: number;
  staggerOffset: number;
}

export const ONION_SCROLL_CONFIG = {
  seed: 20261208,
  scrubSmoothness: 1.1,
  dprCap: 2,
  particles: {
    desktop: { droplets: 64, pulp: 22, ambient: 7 },
    mobile: { droplets: 24, pulp: 10, ambient: 4 },
  },
};

export function buildOnionWedgePaths(seed = ONION_SCROLL_CONFIG.seed): OnionWedgePath[] {
  const rng = createSeededRng(seed + 17);
  const dirs = [
    { x: -1.65, z: 0.55 },
    { x: -1.15, z: -0.58 },
    { x: 1.25, z: -0.52 },
    { x: 1.75, z: 0.6 },
  ];
  return dirs.map((d, idx) => ({
    outwardX: d.x * (0.95 + rng() * 0.25),
    outwardY: -1.8 - rng() * 1.4,
    outwardZ: d.z * (0.9 + rng() * 0.3),
    rotX: (rng() > 0.5 ? 1 : -1) * (1.2 + rng() * 1.4),
    rotY: (rng() > 0.5 ? 1 : -1) * (1.5 + rng() * 1.7),
    rotZ: (d.x < 0 ? 1 : -1) * (1.4 + rng() * 1.3),
    staggerOffset: idx * 0.04,
  }));
}

export function buildOnionRingPaths(seed = ONION_SCROLL_CONFIG.seed): OnionRingPath[] {
  const rng = createSeededRng(seed + 83);
  return [
    {
      startX: -0.15,
      startY: 0.05,
      startZ: 0.15,
      endX: -2.15 - rng() * 0.4,
      endY: -0.95 - rng() * 0.5,
      endZ: 0.8 + rng() * 0.4,
      rotX: 0.8 + rng() * 1.4,
      rotY: -1.8 - rng() * 1.4,
      rotZ: 1.4 + rng() * 1.2,
      scale: 0.72,
      staggerOffset: 0.02,
    },
    {
      startX: 0.18,
      startY: 0.0,
      startZ: -0.1,
      endX: 2.25 + rng() * 0.35,
      endY: -0.65 - rng() * 0.4,
      endZ: 0.65 + rng() * 0.35,
      rotX: -0.9 - rng() * 1.2,
      rotY: 1.9 + rng() * 1.5,
      rotZ: -1.6 - rng() * 1.1,
      scale: 0.88,
      staggerOffset: 0.06,
    },
    {
      startX: -0.05,
      startY: -0.1,
      startZ: 0.2,
      endX: -1.35 - rng() * 0.4,
      endY: -1.75 - rng() * 0.5,
      endZ: 1.1 + rng() * 0.3,
      rotX: 1.6 + rng() * 1.1,
      rotY: 1.2 + rng() * 1.4,
      rotZ: 2.1 + rng() * 1.1,
      scale: 0.56,
      staggerOffset: 0.1,
    },
    {
      startX: 0.08,
      startY: 0.12,
      startZ: 0.05,
      endX: 1.48 + rng() * 0.35,
      endY: -1.55 - rng() * 0.5,
      endZ: 0.95 + rng() * 0.35,
      rotX: -1.4 - rng() * 1.2,
      rotY: -1.6 - rng() * 1.3,
      rotZ: -2.0 - rng() * 1.0,
      scale: 0.64,
      staggerOffset: 0.14,
    },
  ];
}
