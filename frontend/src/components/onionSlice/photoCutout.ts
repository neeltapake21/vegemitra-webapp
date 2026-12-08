export interface CropRectFrac {
  x: number;
  y: number;
  w: number;
  h: number;
}

export interface CutoutSprite {
  canvas: HTMLCanvasElement;
  width: number;
  height: number;
}

export interface OnionPhotoAtlas {
  whole: CutoutSprite;
  halfLeft: CutoutSprite;
  halfRight: CutoutSprite;
  ringDisc: CutoutSprite;
  ringArcLeft: CutoutSprite;
  ringArcRight: CutoutSprite;
  knife: CutoutSprite;
}

function loadImage(src: string): Promise<HTMLImageElement> {
  return new Promise((resolve, reject) => {
    const img = new Image();
    img.decoding = 'async';
    img.onload = () => resolve(img);
    img.onerror = () => reject(new Error(`Failed to load ${src}`));
    img.src = src;
  });
}

/**
 * Isolates studio photography from white/off-white backgrounds using 4-border BFS flood fill
 * with clean anti-aliased edge feathering, then pre-bakes a soft studio shadow ONCE so runtime
 * canvas drawImage loops run at locked 60+ FPS with zero per-frame shadowBlur overhead.
 */
function buildCutoutFromImage(
  img: HTMLImageElement,
  crop: CropRectFrac = { x: 0, y: 0, w: 1, h: 1 },
  maxSide = 740,
  shadowOffsetY = 10
): CutoutSprite {
  const srcX = Math.floor(img.naturalWidth * crop.x);
  const srcY = Math.floor(img.naturalHeight * crop.y);
  const srcW = Math.max(1, Math.floor(img.naturalWidth * crop.w));
  const srcH = Math.max(1, Math.floor(img.naturalHeight * crop.h));

  const scale = Math.min(1, maxSide / Math.max(srcW, srcH));
  const w = Math.max(1, Math.round(srcW * scale));
  const h = Math.max(1, Math.round(srcH * scale));

  const work = document.createElement('canvas');
  work.width = w;
  work.height = h;
  const ctx = work.getContext('2d', { willReadFrequently: true });
  if (!ctx) return { canvas: work, width: w, height: h };

  ctx.drawImage(img, srcX, srcY, srcW, srcH, 0, 0, w, h);
  const imgData = ctx.getImageData(0, 0, w, h);
  const data = imgData.data;
  const total = w * h;
  const visited = new Uint8Array(total);
  const bgMask = new Uint8Array(total);
  const queue = new Int32Array(total);
  let head = 0;
  let tail = 0;

  // Catches pure #FFFFFF and faint off-white studio shadow halos without entering enclosed flesh
  const isExteriorBg = (idx: number): boolean => {
    const off = idx * 4;
    const r = data[off];
    const g = data[off + 1];
    const b = data[off + 2];
    const maxC = Math.max(r, g, b);
    const minC = Math.min(r, g, b);
    return minC >= 205 && maxC - minC <= 26;
  };

  const enqueue = (idx: number) => {
    if (visited[idx]) return;
    visited[idx] = 1;
    if (isExteriorBg(idx)) {
      bgMask[idx] = 1;
      queue[tail++] = idx;
    }
  };

  for (let x = 0; x < w; x++) {
    enqueue(x);
    enqueue((h - 1) * w + x);
  }
  for (let y = 1; y < h - 1; y++) {
    enqueue(y * w);
    enqueue(y * w + (w - 1));
  }

  while (head < tail) {
    const cur = queue[head++];
    const cx = cur % w;
    const cy = (cur - cx) / w;
    if (cx > 0) enqueue(cur - 1);
    if (cx < w - 1) enqueue(cur + 1);
    if (cy > 0) enqueue(cur - w);
    if (cy < h - 1) enqueue(cur + w);
  }

  let minX = w;
  let minY = h;
  let maxX = 0;
  let maxY = 0;

  for (let i = 0; i < total; i++) {
    if (bgMask[i]) {
      data[i * 4 + 3] = 0;
      continue;
    }
    const cx = i % w;
    const cy = (i - cx) / w;
    const touchesBg =
      (cx > 0 && bgMask[i - 1]) ||
      (cx < w - 1 && bgMask[i + 1]) ||
      (cy > 0 && bgMask[i - w]) ||
      (cy < h - 1 && bgMask[i + w]);

    if (touchesBg) {
      const off = i * 4;
      const lum = (data[off] + data[off + 1] + data[off + 2]) / 3;
      if (lum > 165) {
        data[off + 3] = Math.round(data[off + 3] * Math.max(0.12, 1 - (lum - 165) / 80));
      }
    }

    if (data[i * 4 + 3] > 24) {
      if (cx < minX) minX = cx;
      if (cy < minY) minY = cy;
      if (cx > maxX) maxX = cx;
      if (cy > maxY) maxY = cy;
    }
  }

  ctx.putImageData(imgData, 0, 0);

  if (maxX <= minX || maxY <= minY) {
    return { canvas: work, width: w, height: h };
  }

  // Tight crop + generous transparent padding so pre-baked soft shadow never clips
  const trimW = maxX - minX + 1;
  const trimH = maxY - minY + 1;
  const margin = 24;
  const outW = trimW + margin * 2;
  const outH = trimH + margin * 2;

  const baked = document.createElement('canvas');
  baked.width = outW;
  baked.height = outH;
  const bCtx = baked.getContext('2d');
  if (bCtx) {
    bCtx.save();
    bCtx.shadowColor = 'rgba(26, 8, 18, 0.24)';
    bCtx.shadowBlur = 18;
    bCtx.shadowOffsetY = shadowOffsetY;
    bCtx.drawImage(work, minX, minY, trimW, trimH, margin, margin, trimW, trimH);
    bCtx.restore();
  }

  return { canvas: baked, width: outW, height: outH };
}

export async function loadOnionPhotoAtlas(): Promise<OnionPhotoAtlas> {
  const [wholeImg, halvesImg, ringsImg, knifeImg] = await Promise.all([
    loadImage('/onion-assets/onion-whole.jpg'),
    loadImage('/onion-assets/onion-halves.jpg'),
    loadImage('/onion-assets/onion-rings.jpg'),
    loadImage('/onion-assets/chef-knife.jpg'),
  ]);

  return {
    whole: buildCutoutFromImage(wholeImg, { x: 0.04, y: 0.04, w: 0.92, h: 0.92 }, 760, 12),
    halfLeft: buildCutoutFromImage(halvesImg, { x: 0.0, y: 0.02, w: 0.5, h: 0.96 }, 680, 12),
    halfRight: buildCutoutFromImage(halvesImg, { x: 0.5, y: 0.02, w: 0.5, h: 0.96 }, 680, 12),
    ringDisc: buildCutoutFromImage(ringsImg, { x: 0.01, y: 0.16, w: 0.39, h: 0.68 }, 520, 8),
    ringArcLeft: buildCutoutFromImage(ringsImg, { x: 0.39, y: 0.16, w: 0.28, h: 0.68 }, 520, 8),
    ringArcRight: buildCutoutFromImage(ringsImg, { x: 0.68, y: 0.16, w: 0.31, h: 0.68 }, 520, 8),
    knife: buildCutoutFromImage(knifeImg, { x: 0.01, y: 0.2, w: 0.98, h: 0.6 }, 980, 14),
  };
}
