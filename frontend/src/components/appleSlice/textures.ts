import * as THREE from 'three';
import { createSeededRng } from './config';

export interface ProceduralTextureSet {
  appleSkinMap: THREE.CanvasTexture;
  appleSkinBump: THREE.CanvasTexture;
  appleFleshMap: THREE.CanvasTexture;
  appleFleshBump: THREE.CanvasTexture;
  orangePeelMap: THREE.CanvasTexture;
  orangePeelBump: THREE.CanvasTexture;
  bladeSteelMap: THREE.CanvasTexture;
  bladeSteelBump: THREE.CanvasTexture;
  handleWoodMap: THREE.CanvasTexture;
  contactShadowMap: THREE.CanvasTexture;
  dispose: () => void;
}

function makeCanvas(width: number, height: number): [HTMLCanvasElement, CanvasRenderingContext2D] {
  const canvas = document.createElement('canvas');
  canvas.width = width;
  canvas.height = height;
  const ctx = canvas.getContext('2d');
  if (!ctx) {
    throw new Error('2D context unavailable for procedural textures');
  }
  return [canvas, ctx];
}

function toTexture(
  canvas: HTMLCanvasElement,
  colorSpace: THREE.ColorSpace = THREE.NoColorSpace,
  repeatX = 1,
  repeatY = 1
): THREE.CanvasTexture {
  const tex = new THREE.CanvasTexture(canvas);
  tex.colorSpace = colorSpace;
  tex.wrapS = THREE.RepeatWrapping;
  tex.wrapT = THREE.ClampToEdgeWrapping;
  tex.repeat.set(repeatX, repeatY);
  tex.anisotropy = 4;
  tex.needsUpdate = true;
  return tex;
}

export function createProceduralTextures(seed: number): ProceduralTextureSet {
  const rng = createSeededRng(seed + 7);

  // 1. Glossy Red-Gold Apple Skin + Lenticels (1024x1024)
  const [skinCanvas, skinCtx] = makeCanvas(1024, 1024);
  const [skinBumpCanvas, skinBumpCtx] = makeCanvas(1024, 1024);

  const skinGrad = skinCtx.createLinearGradient(0, 0, 0, 1024);
  skinGrad.addColorStop(0.0, '#7f1d1d'); // top cavity deep red
  skinGrad.addColorStop(0.18, '#dc2626');
  skinGrad.addColorStop(0.55, '#b91c1c');
  skinGrad.addColorStop(0.85, '#991b1b');
  skinGrad.addColorStop(1.0, '#6b3b1f'); // bottom calyx russet
  skinCtx.fillStyle = skinGrad;
  skinCtx.fillRect(0, 0, 1024, 1024);

  // Honeycrisp warm golden cheek blush
  const blushGrad = skinCtx.createRadialGradient(340, 340, 20, 340, 340, 310);
  blushGrad.addColorStop(0, 'rgba(251, 191, 36, 0.72)');
  blushGrad.addColorStop(0.55, 'rgba(245, 158, 11, 0.25)');
  blushGrad.addColorStop(1, 'rgba(245, 158, 11, 0)');
  skinCtx.fillStyle = blushGrad;
  skinCtx.fillRect(0, 0, 1024, 1024);

  // Subtle green shoulder tint near stem basin
  const greenTint = skinCtx.createRadialGradient(512, 55, 10, 512, 55, 150);
  greenTint.addColorStop(0, 'rgba(132, 204, 22, 0.55)');
  greenTint.addColorStop(1, 'rgba(132, 204, 22, 0)');
  skinCtx.fillStyle = greenTint;
  skinCtx.fillRect(0, 0, 1024, 260);

  // Vertical natural skin striations
  skinBumpCtx.fillStyle = '#808080';
  skinBumpCtx.fillRect(0, 0, 1024, 1024);
  for (let i = 0; i < 420; i++) {
    const x = rng() * 1024;
    const w = 1 + rng() * 3.5;
    const alpha = 0.04 + rng() * 0.1;
    skinCtx.fillStyle = rng() > 0.4 ? `rgba(127, 29, 29, ${alpha})` : `rgba(254, 215, 170, ${alpha * 0.7})`;
    skinCtx.fillRect(x, 0, w, 1024);

    const bVal = Math.floor(120 + (rng() - 0.5) * 26);
    skinBumpCtx.fillStyle = `rgb(${bVal},${bVal},${bVal})`;
    skinBumpCtx.fillRect(x, 0, w, 1024);
  }

  // Tiny pale lenticel speckles on peel
  for (let i = 0; i < 950; i++) {
    const x = rng() * 1024;
    const y = 70 + rng() * 880;
    const r = 0.7 + rng() * 1.4;
    skinCtx.fillStyle = `rgba(254, 243, 199, ${0.22 + rng() * 0.34})`;
    skinCtx.beginPath();
    skinCtx.arc(x, y, r, 0, Math.PI * 2);
    skinCtx.fill();

    skinBumpCtx.fillStyle = '#9e9e9e';
    skinBumpCtx.beginPath();
    skinBumpCtx.arc(x, y, r, 0, Math.PI * 2);
    skinBumpCtx.fill();
  }

  // 2. Cut Inner Flesh + Core Fiber Map (1024x1024)
  // u = 0 sits along the vertical center axis (core), u = 1 meets the red outer skin rim
  const [fleshCanvas, fleshCtx] = makeCanvas(1024, 1024);
  const [fleshBumpCanvas, fleshBumpCtx] = makeCanvas(1024, 1024);

  const fleshGrad = fleshCtx.createLinearGradient(0, 0, 1024, 0);
  fleshGrad.addColorStop(0.0, '#f3e5ab'); // center fibrous core
  fleshGrad.addColorStop(0.16, '#fef9e7'); // bright juicy cream
  fleshGrad.addColorStop(0.84, '#fef3c7');
  fleshGrad.addColorStop(0.97, '#fde68a');
  fleshGrad.addColorStop(1.0, '#dc2626'); // razor-thin inner red peel lip
  fleshCtx.fillStyle = fleshGrad;
  fleshCtx.fillRect(0, 0, 1024, 1024);

  // Subtle vascular ring curve dividing core from outer crisp flesh
  fleshCtx.strokeStyle = 'rgba(217, 119, 6, 0.22)';
  fleshCtx.lineWidth = 10;
  fleshCtx.beginPath();
  fleshCtx.moveTo(0, 210);
  fleshCtx.bezierCurveTo(320, 320, 320, 704, 0, 814);
  fleshCtx.stroke();

  fleshBumpCtx.fillStyle = '#828282';
  fleshBumpCtx.fillRect(0, 0, 1024, 1024);
  for (let i = 0; i < 650; i++) {
    const y = rng() * 1024;
    const len = 40 + rng() * 340;
    const x = rng() * (1024 - len);
    const tone = Math.floor(118 + rng() * 26);
    fleshBumpCtx.strokeStyle = `rgb(${tone},${tone},${tone})`;
    fleshBumpCtx.lineWidth = 1 + rng() * 2;
    fleshBumpCtx.beginPath();
    fleshBumpCtx.moveTo(x, y);
    fleshBumpCtx.lineTo(x + len, y + (rng() - 0.5) * 18);
    fleshBumpCtx.stroke();
  }

  // 3. Dimpled Valencia Orange Skin + Oil Pores (1024x1024)
  const [orangeCanvas, orangeCtx] = makeCanvas(1024, 1024);
  const [orangeBumpCanvas, orangeBumpCtx] = makeCanvas(1024, 1024);

  const orangeGrad = orangeCtx.createLinearGradient(0, 0, 0, 1024);
  orangeGrad.addColorStop(0.0, '#ea580c');
  orangeGrad.addColorStop(0.45, '#f97316');
  orangeGrad.addColorStop(0.82, '#ea580c');
  orangeGrad.addColorStop(1.0, '#c2410c');
  orangeCtx.fillStyle = orangeGrad;
  orangeCtx.fillRect(0, 0, 1024, 1024);

  orangeBumpCtx.fillStyle = '#929292';
  orangeBumpCtx.fillRect(0, 0, 1024, 1024);

  for (let i = 0; i < 2400; i++) {
    const x = rng() * 1024;
    const y = rng() * 1024;
    const r = 1.6 + rng() * 2.8;
    orangeCtx.fillStyle = rng() > 0.5 ? 'rgba(194, 65, 12, 0.28)' : 'rgba(253, 186, 116, 0.16)';
    orangeCtx.beginPath();
    orangeCtx.arc(x, y, r, 0, Math.PI * 2);
    orangeCtx.fill();

    // Oil pore dimple in bump map
    const g = orangeBumpCtx.createRadialGradient(x, y, 0, x, y, r * 1.2);
    g.addColorStop(0, '#363636');
    g.addColorStop(0.7, '#7c7c7c');
    g.addColorStop(1, '#989898');
    orangeBumpCtx.fillStyle = g;
    orangeBumpCtx.beginPath();
    orangeBumpCtx.arc(x, y, r * 1.2, 0, Math.PI * 2);
    orangeBumpCtx.fill();
  }

  // 4. Brushed Stainless Steel Blade + Walnut Handle (512x512)
  const [steelCanvas, steelCtx] = makeCanvas(512, 512);
  const [steelBumpCanvas, steelBumpCtx] = makeCanvas(512, 512);

  const steelGrad = steelCtx.createLinearGradient(0, 0, 0, 512);
  steelGrad.addColorStop(0, '#eef2f6'); // top razor edge
  steelGrad.addColorStop(0.25, '#cbd5e1');
  steelGrad.addColorStop(0.75, '#94a3b8');
  steelGrad.addColorStop(1, '#64748b');
  steelCtx.fillStyle = steelGrad;
  steelCtx.fillRect(0, 0, 512, 512);

  steelBumpCtx.fillStyle = '#808080';
  steelBumpCtx.fillRect(0, 0, 512, 512);
  for (let i = 0; i < 360; i++) {
    const y = rng() * 512;
    const shade = Math.floor(195 + (rng() - 0.5) * 45);
    steelCtx.fillStyle = `rgba(${shade},${shade},${shade},0.16)`;
    steelCtx.fillRect(0, y, 512, 1);

    const b = Math.floor(128 + (rng() - 0.5) * 32);
    steelBumpCtx.fillStyle = `rgb(${b},${b},${b})`;
    steelBumpCtx.fillRect(0, y, 512, 1);
  }

  const [woodCanvas, woodCtx] = makeCanvas(512, 512);
  woodCtx.fillStyle = '#291c15';
  woodCtx.fillRect(0, 0, 512, 512);
  for (let i = 0; i < 160; i++) {
    const y = rng() * 512;
    woodCtx.fillStyle = rng() > 0.5 ? 'rgba(69, 43, 28, 0.45)' : 'rgba(20, 12, 8, 0.45)';
    woodCtx.fillRect(0, y, 512, 1 + rng() * 4);
  }

  // 5. Soft Ground Contact Shadow
  const [shadowCanvas, shadowCtx] = makeCanvas(256, 256);
  const shGrad = shadowCtx.createRadialGradient(128, 128, 8, 128, 128, 120);
  shGrad.addColorStop(0, 'rgba(0, 0, 0, 0.72)');
  shGrad.addColorStop(0.45, 'rgba(0, 0, 0, 0.34)');
  shGrad.addColorStop(1, 'rgba(0, 0, 0, 0)');
  shadowCtx.fillStyle = shGrad;
  shadowCtx.fillRect(0, 0, 256, 256);

  const appleSkinMap = toTexture(skinCanvas, THREE.SRGBColorSpace);
  const appleSkinBump = toTexture(skinBumpCanvas);
  const appleFleshMap = toTexture(fleshCanvas, THREE.SRGBColorSpace);
  const appleFleshBump = toTexture(fleshBumpCanvas);
  const orangePeelMap = toTexture(orangeCanvas, THREE.SRGBColorSpace);
  const orangePeelBump = toTexture(orangeBumpCanvas);
  const bladeSteelMap = toTexture(steelCanvas, THREE.SRGBColorSpace);
  const bladeSteelBump = toTexture(steelBumpCanvas);
  const handleWoodMap = toTexture(woodCanvas, THREE.SRGBColorSpace);
  const contactShadowMap = toTexture(shadowCanvas, THREE.SRGBColorSpace);

  const all = [
    appleSkinMap,
    appleSkinBump,
    appleFleshMap,
    appleFleshBump,
    orangePeelMap,
    orangePeelBump,
    bladeSteelMap,
    bladeSteelBump,
    handleWoodMap,
    contactShadowMap,
  ];

  return {
    appleSkinMap,
    appleSkinBump,
    appleFleshMap,
    appleFleshBump,
    orangePeelMap,
    orangePeelBump,
    bladeSteelMap,
    bladeSteelBump,
    handleWoodMap,
    contactShadowMap,
    dispose: () => {
      all.forEach((t) => t.dispose());
    },
  };
}
