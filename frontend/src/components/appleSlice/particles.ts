import * as THREE from 'three';
import { createSeededRng } from './config';

interface ParticlePath {
  vx: number;
  vy: number;
  vz: number;
  gravity: number;
  baseScale: number;
  rotSpeedX: number;
  rotSpeedY: number;
  delay: number;
}

interface AmbientSpec {
  baseX: number;
  baseY: number;
  baseZ: number;
  radius: number;
  driftX: number;
  driftY: number;
  rotSpeed: number;
  phaseOffset: number;
}

export interface SliceParticleSystem {
  group: THREE.Group;
  updateImpactBurst: (burstProgress: number) => void;
  updateAmbientParallax: (scrollProgress: number, accentBlend: number) => void;
  dispose: () => void;
}

/**
 * Deterministic InstancedMesh particle engine:
 * - Pre-computes all droplet/pulp impact paths and ambient bokeh positions once with a seeded RNG
 * - Reversing scroll scrubs burstProgress backward seamlessly from 1 -> 0 with identical arcs
 */
export function createSliceParticles(
  seed: number,
  dropletCount: number,
  pulpCount: number,
  ambientCount: number
): SliceParticleSystem {
  const rng = createSeededRng(seed + 409);
  const group = new THREE.Group();

  // 1. Refractive juice droplets (InstancedMesh)
  const dropletGeom = new THREE.SphereGeometry(0.024, 10, 10);
  const dropletMat = new THREE.MeshPhysicalMaterial({
    color: new THREE.Color('#fff1f2'),
    emissive: new THREE.Color('#e11d48'),
    emissiveIntensity: 0.08,
    roughness: 0.12,
    metalness: 0.02,
    transmission: 0.25,
    clearcoat: 0.9,
    clearcoatRoughness: 0.08,
    transparent: true,
    opacity: 0,
  });

  const dropletMesh = new THREE.InstancedMesh(dropletGeom, dropletMat, dropletCount);
  dropletMesh.instanceMatrix.setUsage(THREE.DynamicDrawUsage);

  const dropletPaths: ParticlePath[] = [];
  for (let i = 0; i < dropletCount; i++) {
    const angle = rng() * Math.PI * 2;
    const speed = 1.6 + rng() * 2.9;
    dropletPaths.push({
      vx: Math.cos(angle) * speed,
      vy: 0.6 + rng() * 2.4,
      vz: (rng() - 0.5) * 2.4,
      gravity: 4.4 + rng() * 1.6,
      baseScale: 0.45 + rng() * 1.15,
      rotSpeedX: (rng() - 0.5) * 4,
      rotSpeedY: (rng() - 0.5) * 4,
      delay: rng() * 0.14,
    });
  }

  // 2. Tiny crisp fruit pulp fragments (InstancedMesh)
  const pulpGeom = new THREE.DodecahedronGeometry(0.055, 0);
  const pulpMat = new THREE.MeshPhysicalMaterial({
    color: new THREE.Color('#fef3c7'),
    roughness: 0.35,
    clearcoat: 0.6,
    transparent: true,
    opacity: 0,
  });

  const pulpMesh = new THREE.InstancedMesh(pulpGeom, pulpMat, pulpCount);
  pulpMesh.instanceMatrix.setUsage(THREE.DynamicDrawUsage);

  const pulpPaths: ParticlePath[] = [];
  for (let i = 0; i < pulpCount; i++) {
    const angle = rng() * Math.PI * 2;
    const speed = 1.2 + rng() * 2.2;
    pulpPaths.push({
      vx: Math.cos(angle) * speed,
      vy: 0.4 + rng() * 1.8,
      vz: (rng() - 0.5) * 2.0,
      gravity: 5.0 + rng() * 1.5,
      baseScale: 0.5 + rng() * 0.9,
      rotSpeedX: (rng() - 0.5) * 8,
      rotSpeedY: (rng() - 0.5) * 8,
      delay: rng() * 0.12,
    });
  }

  // 3. Ambient depth parallax particles (blurred/bokeh leaves & micro-droplets behind/around stage)
  const ambientGeom = new THREE.IcosahedronGeometry(0.085, 1);
  const ambientMat = new THREE.MeshPhysicalMaterial({
    color: new THREE.Color('#fb7185'),
    roughness: 0.25,
    clearcoat: 0.75,
    transparent: true,
    opacity: 0,
  });

  const ambientMesh = new THREE.InstancedMesh(ambientGeom, ambientMat, ambientCount);
  ambientMesh.instanceMatrix.setUsage(THREE.DynamicDrawUsage);

  const ambientSpecs: AmbientSpec[] = [];
  for (let i = 0; i < ambientCount; i++) {
    const side = i % 2 === 0 ? -1 : 1;
    ambientSpecs.push({
      baseX: side * (1.8 + rng() * 2.1),
      baseY: (rng() - 0.5) * 3.8,
      baseZ: -1.6 - rng() * 2.4, // behind main plane for depth separation
      radius: 0.55 + rng() * 1.1,
      driftX: (rng() - 0.5) * 0.7,
      driftY: 1.1 + rng() * 1.3,
      rotSpeed: (rng() - 0.5) * 3.2,
      phaseOffset: rng() * Math.PI * 2,
    });
  }

  group.add(dropletMesh, pulpMesh, ambientMesh);

  const dummy = new THREE.Object3D();
  const appleAmbientColor = new THREE.Color('#fb7185');
  const orangeAmbientColor = new THREE.Color('#fb923c');
  const currentColor = new THREE.Color();

  const updateImpactBurst = (burstProgress: number) => {
    const clamped = THREE.MathUtils.clamp(burstProgress, 0, 1);
    if (clamped <= 0.005 || clamped >= 0.995) {
      dropletMat.opacity = 0;
      pulpMat.opacity = 0;
      dropletMesh.visible = false;
      pulpMesh.visible = false;
      return;
    }

    dropletMesh.visible = true;
    pulpMesh.visible = true;

    // Fade quickly in on impact, fade smoothly out as droplets settle
    const alphaEnv =
      clamped < 0.14
        ? THREE.MathUtils.smoothstep(clamped, 0, 0.14)
        : 1 - THREE.MathUtils.smoothstep(clamped, 0.62, 0.995);

    dropletMat.opacity = alphaEnv * 0.92;
    pulpMat.opacity = alphaEnv * 0.96;

    for (let i = 0; i < dropletCount; i++) {
      const p = dropletPaths[i];
      const t = Math.max(0, (clamped - p.delay) / (1 - p.delay));
      if (t <= 0) {
        dummy.scale.setScalar(0);
      } else {
        const px = p.vx * t;
        const py = p.vy * t - 0.5 * p.gravity * t * t - 0.1;
        const pz = p.vz * t;

        dummy.position.set(px, py, pz);
        // Velocity-aligned stretch for crisp motion-blur streak energy
        const stretch = 1 + Math.min(2.4, Math.hypot(p.vx, p.vy - p.gravity * t) * 0.42);
        dummy.rotation.set(t * p.rotSpeedX, t * p.rotSpeedY, Math.atan2(p.vy - p.gravity * t, p.vx));
        const scalePulse = p.baseScale * (1 - t * 0.45);
        dummy.scale.set(scalePulse * stretch, scalePulse, scalePulse);
      }
      dummy.updateMatrix();
      dropletMesh.setMatrixAt(i, dummy.matrix);
    }
    dropletMesh.instanceMatrix.needsUpdate = true;

    for (let i = 0; i < pulpCount; i++) {
      const p = pulpPaths[i];
      const t = Math.max(0, (clamped - p.delay) / (1 - p.delay));
      if (t <= 0) {
        dummy.scale.setScalar(0);
      } else {
        dummy.position.set(
          p.vx * t,
          p.vy * t - 0.5 * p.gravity * t * t - 0.08,
          p.vz * t
        );
        dummy.rotation.set(t * p.rotSpeedX, t * p.rotSpeedY, t * 2.1);
        dummy.scale.setScalar(p.baseScale * (1 - t * 0.35));
      }
      dummy.updateMatrix();
      pulpMesh.setMatrixAt(i, dummy.matrix);
    }
    pulpMesh.instanceMatrix.needsUpdate = true;
  };

  const updateAmbientParallax = (scrollProgress: number, accentBlend: number) => {
    const p = THREE.MathUtils.clamp(scrollProgress, 0, 1);
    const envelope =
      p < 0.06
        ? THREE.MathUtils.smoothstep(p, 0, 0.06)
        : 1 - THREE.MathUtils.smoothstep(p, 0.94, 1);

    ambientMat.opacity = envelope * 0.52;
    ambientMesh.visible = envelope > 0.01;
    if (!ambientMesh.visible) return;

    currentColor.copy(appleAmbientColor).lerp(orangeAmbientColor, accentBlend);
    ambientMat.color.copy(currentColor);

    for (let i = 0; i < ambientCount; i++) {
      const sp = ambientSpecs[i];
      const drift = p * Math.PI * 2 + sp.phaseOffset;
      dummy.position.set(
        sp.baseX + Math.sin(drift) * sp.driftX,
        sp.baseY + (p - 0.5) * sp.driftY * -2.2 + Math.cos(drift) * 0.25,
        sp.baseZ
      );
      dummy.rotation.set(drift * 0.6, p * sp.rotSpeed, drift * 0.4);
      dummy.scale.set(sp.radius, sp.radius * 0.72, sp.radius * 0.45);
      dummy.updateMatrix();
      ambientMesh.setMatrixAt(i, dummy.matrix);
    }
    ambientMesh.instanceMatrix.needsUpdate = true;
  };

  return {
    group,
    updateImpactBurst,
    updateAmbientParallax,
    dispose: () => {
      dropletGeom.dispose();
      dropletMat.dispose();
      pulpGeom.dispose();
      pulpMat.dispose();
      ambientGeom.dispose();
      ambientMat.dispose();
    },
  };
}
