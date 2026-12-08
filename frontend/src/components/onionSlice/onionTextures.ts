import * as THREE from 'three';
import { createSeededRng } from '../appleSlice/config';

export interface OnionTextureSet {
  onionSkinMap: THREE.CanvasTexture;
  onionSkinBump: THREE.CanvasTexture;
  onionRingsFleshMap: THREE.CanvasTexture;
  onionRingSliceMap: THREE.CanvasTexture;
  bladeSteelMap: THREE.CanvasTexture;
  bladeSteelBump: THREE.CanvasTexture;
  handleWoodMap: THREE.CanvasTexture;
  contactShadowMap: THREE.CanvasTexture;
  dispose: () => void;
}

function makeCanvas(w: number, h: number): [HTMLCanvasElement, CanvasRenderingContext2D] {
  const canvas = document.createElement('canvas');
  canvas.width = w;
  canvas.height = h;
  const ctx = canvas.getContext('2d');
  if (!ctx) throw new Error('2D context unavailable');
  return [canvas, ctx];
}

function wrapTex(
  canvas: HTMLCanvasElement,
  colorSpace: THREE.ColorSpace = THREE.NoColorSpace
): THREE.CanvasTexture {
  const tex = new THREE.CanvasTexture(canvas);
  tex.colorSpace = colorSpace;
  tex.wrapS = THREE.RepeatWrapping;
  tex.wrapT = THREE.ClampToEdgeWrapping;
  tex.anisotropy = 4;
  tex.needsUpdate = true;
  return tex;
}

export function createOnionTextures(seed: number): OnionTextureSet {
  const rng = createSeededRng(seed + 19);

  // 1. Papery Magenta-Burgundy Red Onion Outer Peel (1024x1024)
  const [skinC, skinCtx] = makeCanvas(1024, 1024);
  const [skinBC, skinBCtx] = makeCanvas(1024, 1024);

  const skinGrad = skinCtx.createLinearGradient(0, 0, 0, 1024);
  skinGrad.addColorStop(0.0, '#6b3b2b');
  skinGrad.addColorStop(0.14, '#701a45');
  skinGrad.addColorStop(0.5, '#831843');
  skinGrad.addColorStop(0.84, '#9d174d');
  skinGrad.addColorStop(1.0, '#581c3a');
  skinCtx.fillStyle = skinGrad;
  skinCtx.fillRect(0, 0, 1024, 1024);

  skinBCtx.fillStyle = '#808080';
  skinBCtx.fillRect(0, 0, 1024, 1024);

  for (let i = 0; i < 64; i++) {
    const x = (i / 64) * 1024 + (rng() - 0.5) * 6;
    const w = 1.5 + rng() * 3.5;
    skinCtx.fillStyle = i % 2 === 0 ? 'rgba(80, 7, 36, 0.34)' : 'rgba(244, 114, 182, 0.16)';
    skinCtx.fillRect(x, 0, w, 1024);

    const tone = i % 2 === 0 ? 102 : 154;
    skinBCtx.fillStyle = `rgb(${tone},${tone},${tone})`;
    skinBCtx.fillRect(x, 0, w, 1024);
  }

  for (let i = 0; i < 360; i++) {
    const x = rng() * 1024;
    const y = rng() * 1024;
    skinCtx.fillStyle = `rgba(253, 230, 138, ${0.06 + rng() * 0.1})`;
    skinCtx.fillRect(x, y, 2 + rng() * 5, 1 + rng() * 2);
  }

  // 2. Cut Cross-Section Concentric Onion Rings
  const [fleshC, fleshCtx] = makeCanvas(1024, 1024);
  fleshCtx.fillStyle = '#faf8f5';
  fleshCtx.fillRect(0, 0, 1024, 1024);

  const bands = 7;
  for (let b = 0; b < bands; b++) {
    const xStart = (b / bands) * 1024;
    const bandW = 1024 / bands;
    const bandGrad = fleshCtx.createLinearGradient(xStart, 0, xStart + bandW, 0);
    bandGrad.addColorStop(0.0, '#f5d0fe');
    bandGrad.addColorStop(0.14, '#ffffff');
    bandGrad.addColorStop(0.76, '#f8fafc');
    bandGrad.addColorStop(0.92, '#c026d3');
    bandGrad.addColorStop(1.0, '#86198f');
    fleshCtx.fillStyle = bandGrad;
    fleshCtx.fillRect(xStart, 0, bandW + 1, 1024);
  }

  const heartGrad = fleshCtx.createLinearGradient(0, 0, 140, 0);
  heartGrad.addColorStop(0, '#fef08a');
  heartGrad.addColorStop(1, 'rgba(254, 240, 138, 0)');
  fleshCtx.fillStyle = heartGrad;
  fleshCtx.fillRect(0, 0, 140, 1024);

  // 3. Individual 3D Torus Onion Ring Texture
  const [ringC, ringCtx] = makeCanvas(256, 256);
  const ringGrad = ringCtx.createLinearGradient(0, 0, 0, 256);
  ringGrad.addColorStop(0.0, '#9d174d');
  ringGrad.addColorStop(0.2, '#e879f9');
  ringGrad.addColorStop(0.35, '#ffffff');
  ringGrad.addColorStop(0.75, '#f8fafc');
  ringGrad.addColorStop(0.92, '#c026d3');
  ringGrad.addColorStop(1.0, '#831843');
  ringCtx.fillStyle = ringGrad;
  ringCtx.fillRect(0, 0, 256, 256);

  // 4. Brushed Stainless Steel Blade + Walnut Handle
  const [steelC, steelCtx] = makeCanvas(512, 512);
  const [steelBC, steelBCtx] = makeCanvas(512, 512);
  const sGrad = steelCtx.createLinearGradient(0, 0, 0, 512);
  sGrad.addColorStop(0, '#f1f5f9');
  sGrad.addColorStop(0.3, '#cbd5e1');
  sGrad.addColorStop(0.8, '#94a3b8');
  sGrad.addColorStop(1, '#475569');
  steelCtx.fillStyle = sGrad;
  steelCtx.fillRect(0, 0, 512, 512);

  steelBCtx.fillStyle = '#808080';
  steelBCtx.fillRect(0, 0, 512, 512);
  for (let i = 0; i < 300; i++) {
    const y = rng() * 512;
    steelCtx.fillStyle = `rgba(255,255,255,${0.05 + rng() * 0.1})`;
    steelCtx.fillRect(0, y, 512, 1);
    const tone = Math.floor(116 + rng() * 24);
    steelBCtx.fillStyle = `rgb(${tone},${tone},${tone})`;
    steelBCtx.fillRect(0, y, 512, 1);
  }

  const [woodC, woodCtx] = makeCanvas(512, 512);
  woodCtx.fillStyle = '#291c15';
  woodCtx.fillRect(0, 0, 512, 512);
  for (let i = 0; i < 140; i++) {
    const y = rng() * 512;
    woodCtx.fillStyle = rng() > 0.5 ? 'rgba(69, 43, 28, 0.45)' : 'rgba(18, 10, 6, 0.45)';
    woodCtx.fillRect(0, y, 512, 1 + rng() * 3);
  }

  // 5. Soft Ground Contact Shadow
  const [shC, shCtx] = makeCanvas(256, 256);
  const shGrad = shCtx.createRadialGradient(128, 128, 8, 128, 128, 120);
  shGrad.addColorStop(0, 'rgba(19, 50, 36, 0.34)');
  shGrad.addColorStop(0.55, 'rgba(19, 50, 36, 0.14)');
  shGrad.addColorStop(1, 'rgba(19, 50, 36, 0)');
  shCtx.fillStyle = shGrad;
  shCtx.fillRect(0, 0, 256, 256);

  const onionSkinMap = wrapTex(skinC, THREE.SRGBColorSpace);
  const onionSkinBump = wrapTex(skinBC);
  const onionRingsFleshMap = wrapTex(fleshC, THREE.SRGBColorSpace);
  const onionRingSliceMap = wrapTex(ringC, THREE.SRGBColorSpace);
  const bladeSteelMap = wrapTex(steelC, THREE.SRGBColorSpace);
  const bladeSteelBump = wrapTex(steelBC);
  const handleWoodMap = wrapTex(woodC, THREE.SRGBColorSpace);
  const contactShadowMap = wrapTex(shC, THREE.SRGBColorSpace);

  const all = [
    onionSkinMap,
    onionSkinBump,
    onionRingsFleshMap,
    onionRingSliceMap,
    bladeSteelMap,
    bladeSteelBump,
    handleWoodMap,
    contactShadowMap,
  ];

  return {
    onionSkinMap,
    onionSkinBump,
    onionRingsFleshMap,
    onionRingSliceMap,
    bladeSteelMap,
    bladeSteelBump,
    handleWoodMap,
    contactShadowMap,
    dispose: () => all.forEach((t) => t.dispose()),
  };
}
