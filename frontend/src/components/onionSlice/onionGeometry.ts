import * as THREE from 'three';
import { OnionTextureSet } from './onionTextures';

function sampleOnionSurface(theta: number, v: number, scale = 0.96): THREE.Vector3 {
  const phi = (1 - v) * Math.PI;
  const sinP = Math.sin(phi);

  const neckPinch = v > 0.72 ? Math.pow(1 - (v - 0.72) / 0.28, 0.7) : 1;
  const bellyBoost = 1 + 0.14 * Math.sin(Math.pow(1 - v, 1.35) * Math.PI);
  const rib = 1 + 0.018 * Math.cos(12 * theta);
  const r = scale * sinP * bellyBoost * neckPinch * rib;

  const tipStretch = v > 0.78 ? Math.pow((v - 0.78) / 0.22, 1.6) * 0.42 : 0;
  const y = scale * (-Math.cos(phi) * 0.84 + tipStretch);

  return new THREE.Vector3(r * Math.cos(theta), y, r * Math.sin(theta));
}

function sampleOnionAxisY(v: number, scale = 0.96): number {
  const phi = (1 - v) * Math.PI;
  const tipStretch = v > 0.78 ? Math.pow((v - 0.78) / 0.22, 1.6) * 0.42 : 0;
  return scale * (-Math.cos(phi) * 0.84 + tipStretch);
}

function buildOnionWedgeGeometry(
  thetaStart: number,
  thetaEnd: number,
  uSegs = 16,
  vSegs = 28
): THREE.BufferGeometry {
  const positions: number[] = [];
  const uvs: number[] = [];
  const indices: number[] = [];

  const stride = uSegs + 1;
  for (let j = 0; j <= vSegs; j++) {
    const v = j / vSegs;
    for (let i = 0; i <= uSegs; i++) {
      const uFrac = i / uSegs;
      const theta = thetaStart + uFrac * (thetaEnd - thetaStart);
      const pt = sampleOnionSurface(theta, v);
      positions.push(pt.x, pt.y, pt.z);
      uvs.push(theta / (Math.PI * 2), 1 - v);
    }
  }

  let skinCount = 0;
  for (let j = 0; j < vSegs; j++) {
    for (let i = 0; i < uSegs; i++) {
      const a = j * stride + i;
      const b = a + 1;
      const c = a + stride;
      const d = c + 1;
      indices.push(a, b, d, a, d, c);
      skinCount += 6;
    }
  }

  let fleshCount = 0;
  const addCutFace = (theta: number, flip: boolean) => {
    const base = positions.length / 3;
    for (let j = 0; j <= vSegs; j++) {
      const v = j / vSegs;
      const cy = sampleOnionAxisY(v);
      const outer = sampleOnionSurface(theta, v);
      positions.push(0, cy, 0);
      uvs.push(0, 1 - v);
      positions.push(outer.x, outer.y, outer.z);
      uvs.push(1, 1 - v);
    }
    for (let j = 0; j < vSegs; j++) {
      const i0 = base + j * 2;
      const o0 = i0 + 1;
      const i1 = i0 + 2;
      const o1 = i0 + 3;
      if (flip) {
        indices.push(i0, i1, o1, i0, o1, o0);
      } else {
        indices.push(i0, o1, i1, i0, o0, o1);
      }
      fleshCount += 6;
    }
  };

  addCutFace(thetaStart, true);
  addCutFace(thetaEnd, false);

  const geom = new THREE.BufferGeometry();
  geom.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3));
  geom.setAttribute('uv', new THREE.Float32BufferAttribute(uvs, 2));
  geom.setIndex(indices);
  geom.clearGroups();
  geom.addGroup(0, skinCount, 0);
  geom.addGroup(skinCount, fleshCount, 1);
  geom.computeVertexNormals();
  return geom;
}

export interface FracturedOnionRig {
  root: THREE.Group;
  wedges: THREE.Group[];
  rings: THREE.Mesh[];
  materials: THREE.Material[];
  geometries: THREE.BufferGeometry[];
  setOnionOpacity: (alpha: number) => void;
  setRingsOpacity: (alpha: number) => void;
}

export function createFracturedOnionRig(textures: OnionTextureSet): FracturedOnionRig {
  const root = new THREE.Group();

  const skinMat = new THREE.MeshPhysicalMaterial({
    map: textures.onionSkinMap,
    bumpMap: textures.onionSkinBump,
    bumpScale: 0.015,
    roughness: 0.42,
    metalness: 0.03,
    clearcoat: 0.45,
    clearcoatRoughness: 0.24,
    envMapIntensity: 0.65,
    transparent: true,
    opacity: 1,
  });

  const fleshMat = new THREE.MeshPhysicalMaterial({
    map: textures.onionRingsFleshMap,
    roughness: 0.28,
    metalness: 0.0,
    clearcoat: 0.62,
    clearcoatRoughness: 0.16,
    envMapIntensity: 0.55,
    side: THREE.DoubleSide,
    transparent: true,
    opacity: 1,
  });

  const ringMat = new THREE.MeshPhysicalMaterial({
    map: textures.onionRingSliceMap,
    roughness: 0.26,
    metalness: 0.02,
    clearcoat: 0.68,
    clearcoatRoughness: 0.15,
    envMapIntensity: 0.6,
    transparent: true,
    opacity: 0,
  });

  const rootletMat = new THREE.MeshStandardMaterial({
    color: new THREE.Color('#d6b98c'),
    roughness: 0.9,
    transparent: true,
    opacity: 1,
  });

  const cutAngles = [
    -0.05,
    Math.PI * 0.5 + 0.09,
    Math.PI - 0.04,
    Math.PI * 1.5 + 0.07,
    Math.PI * 2 - 0.05,
  ];

  const geometries: THREE.BufferGeometry[] = [];
  const wedges: THREE.Group[] = [];

  const rootTuftGeom = new THREE.ConeGeometry(0.11, 0.18, 10);
  rootTuftGeom.rotateX(Math.PI);
  geometries.push(rootTuftGeom);

  for (let q = 0; q < 4; q++) {
    const wedgeGroup = new THREE.Group();
    const geom = buildOnionWedgeGeometry(cutAngles[q], cutAngles[q + 1]);
    geometries.push(geom);

    const mesh = new THREE.Mesh(geom, [skinMat, fleshMat]);
    wedgeGroup.add(mesh);

    if (q === 0) {
      const tuft = new THREE.Mesh(rootTuftGeom, rootletMat);
      tuft.position.set(0, -0.84, 0);
      wedgeGroup.add(tuft);
    }

    root.add(wedgeGroup);
    wedges.push(wedgeGroup);
  }

  const ringGeom = new THREE.TorusGeometry(0.68, 0.11, 18, 42);
  geometries.push(ringGeom);
  const rings: THREE.Mesh[] = [];
  for (let r = 0; r < 4; r++) {
    const ringMesh = new THREE.Mesh(ringGeom, ringMat);
    ringMesh.visible = false;
    rings.push(ringMesh);
  }

  const materials = [skinMat, fleshMat, ringMat, rootletMat];

  return {
    root,
    wedges,
    rings,
    materials,
    geometries,
    setOnionOpacity: (alpha: number) => {
      const c = THREE.MathUtils.clamp(alpha, 0, 1);
      skinMat.opacity = c;
      fleshMat.opacity = c;
      rootletMat.opacity = c;
      root.visible = c > 0.005;
    },
    setRingsOpacity: (alpha: number) => {
      const c = THREE.MathUtils.clamp(alpha, 0, 1);
      ringMat.opacity = c;
      rings.forEach((rg) => {
        rg.visible = c > 0.005;
      });
    },
  };
}

export interface OnionKnifeRig {
  root: THREE.Group;
  glintMesh: THREE.Mesh;
  materials: THREE.Material[];
  geometries: THREE.BufferGeometry[];
  setOpacity: (alpha: number) => void;
  setGlintProgress: (t: number) => void;
}

export function createOnionChefKnifeRig(textures: OnionTextureSet): OnionKnifeRig {
  const root = new THREE.Group();

  const bladeShape = new THREE.Shape();
  bladeShape.moveTo(-1.85, -0.04);
  bladeShape.quadraticCurveTo(-1.1, 0.24, 0.55, 0.22);
  bladeShape.lineTo(0.55, -0.26);
  bladeShape.quadraticCurveTo(-0.55, -0.22, -1.85, -0.04);

  const bladeGeom = new THREE.ExtrudeGeometry(bladeShape, {
    depth: 0.024,
    bevelEnabled: true,
    bevelThickness: 0.012,
    bevelSize: 0.012,
    bevelSegments: 2,
  });
  bladeGeom.center();

  const edgeGeom = new THREE.BoxGeometry(2.38, 0.015, 0.012);
  const glintGeom = new THREE.PlaneGeometry(0.45, 0.52);
  const bolsterGeom = new THREE.BoxGeometry(0.16, 0.34, 0.09);

  const handleShape = new THREE.Shape();
  handleShape.moveTo(0, 0.14);
  handleShape.lineTo(1.12, 0.16);
  handleShape.quadraticCurveTo(1.28, 0.02, 1.15, -0.14);
  handleShape.lineTo(0, -0.12);
  handleShape.closePath();

  const handleGeom = new THREE.ExtrudeGeometry(handleShape, {
    depth: 0.09,
    bevelEnabled: true,
    bevelThickness: 0.022,
    bevelSize: 0.02,
    bevelSegments: 3,
  });

  const rivetGeom = new THREE.CylinderGeometry(0.028, 0.028, 0.14, 12);
  rivetGeom.rotateX(Math.PI / 2);

  const bladeMat = new THREE.MeshPhysicalMaterial({
    map: textures.bladeSteelMap,
    bumpMap: textures.bladeSteelBump,
    bumpScale: 0.004,
    metalness: 0.92,
    roughness: 0.2,
    clearcoat: 0.4,
    envMapIntensity: 0.95,
    transparent: true,
    opacity: 0,
  });

  const edgeMat = new THREE.MeshStandardMaterial({
    color: new THREE.Color('#ffffff'),
    emissive: new THREE.Color('#cbd5e1'),
    emissiveIntensity: 0.22,
    metalness: 0.9,
    roughness: 0.1,
    transparent: true,
    opacity: 0,
  });

  const glintMat = new THREE.MeshBasicMaterial({
    color: new THREE.Color('#ffffff'),
    transparent: true,
    opacity: 0,
    blending: THREE.AdditiveBlending,
    depthWrite: false,
  });

  const handleMat = new THREE.MeshPhysicalMaterial({
    map: textures.handleWoodMap,
    roughness: 0.45,
    metalness: 0.05,
    clearcoat: 0.25,
    transparent: true,
    opacity: 0,
  });

  const rivetMat = new THREE.MeshStandardMaterial({
    color: new THREE.Color('#eab308'),
    metalness: 0.88,
    roughness: 0.24,
    transparent: true,
    opacity: 0,
  });

  const bladeMesh = new THREE.Mesh(bladeGeom, bladeMat);
  bladeMesh.position.set(-0.35, 0, 0);

  const edgeMesh = new THREE.Mesh(edgeGeom, edgeMat);
  edgeMesh.position.set(-0.35, 0.23, 0);
  edgeMesh.rotation.z = -0.02;

  const glintMesh = new THREE.Mesh(glintGeom, glintMat);
  glintMesh.position.set(-1.3, 0, 0.045);
  glintMesh.rotation.z = 0.45;

  const bolsterMesh = new THREE.Mesh(bolsterGeom, bladeMat);
  bolsterMesh.position.set(0.86, -0.04, 0);

  const handleMesh = new THREE.Mesh(handleGeom, handleMat);
  handleMesh.position.set(0.94, -0.04, -0.045);

  const rivets = [1.18, 1.54, 1.9].map((rx) => {
    const rv = new THREE.Mesh(rivetGeom, rivetMat);
    rv.position.set(rx, -0.03, 0);
    return rv;
  });

  root.add(bladeMesh, edgeMesh, glintMesh, bolsterMesh, handleMesh, ...rivets);

  const geometries = [bladeGeom, edgeGeom, glintGeom, bolsterGeom, handleGeom, rivetGeom];
  const materials = [bladeMat, edgeMat, glintMat, handleMat, rivetMat];

  return {
    root,
    glintMesh,
    materials,
    geometries,
    setOpacity: (alpha: number) => {
      const c = THREE.MathUtils.clamp(alpha, 0, 1);
      bladeMat.opacity = c;
      edgeMat.opacity = c;
      handleMat.opacity = c;
      rivetMat.opacity = c;
      root.visible = c > 0.005;
    },
    setGlintProgress: (t: number) => {
      const n = THREE.MathUtils.clamp(t, 0, 1);
      glintMesh.position.x = THREE.MathUtils.lerp(-1.6, 0.72, n);
      glintMat.opacity = Math.sin(n * Math.PI) * 0.42;
    },
  };
}
