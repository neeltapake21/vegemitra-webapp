import * as THREE from 'three';
import { ProceduralTextureSet } from './textures';

/**
 * Parametric organic apple profile with 5-lobe crown shoulders, stem-cavity dimple,
 * and indented base calyx so the 4 pre-fractured wedge meshes look realistic and organic.
 */
function sampleAppleSurface(theta: number, v: number, scale = 1.05): THREE.Vector3 {
  // v runs 0 (bottom calyx) -> 1 (top stem pit)
  const phi = (1 - v) * Math.PI; // PI -> 0
  const sinP = Math.sin(phi);
  const cosP = Math.cos(phi);

  // Broad upper shoulder, gently tapered lower cheeks
  const cheekTaper = 0.86 + 0.22 * v - 0.14 * Math.pow(v - 0.58, 2);
  const lobeVariation = 1 + 0.036 * Math.cos(5 * theta + 0.35) * Math.pow(sinP, 0.9);
  const r = scale * sinP * cheekTaper * lobeVariation;

  // Stem basin indent at top (v -> 1) and calyx indent at bottom (v -> 0)
  const topIndent = Math.exp(-Math.pow((1 - v) / 0.16, 2)) * 0.32;
  const bottomIndent = Math.exp(-Math.pow(v / 0.13, 2)) * 0.18;
  const y = scale * (-cosP * 0.94 - topIndent + bottomIndent);

  return new THREE.Vector3(r * Math.cos(theta), y, r * Math.sin(theta));
}

function sampleCoreAxisY(v: number, scale = 1.05): number {
  const phi = (1 - v) * Math.PI;
  const topIndent = Math.exp(-Math.pow((1 - v) / 0.16, 2)) * 0.32;
  const bottomIndent = Math.exp(-Math.pow(v / 0.13, 2)) * 0.18;
  return scale * (-Math.cos(phi) * 0.94 - topIndent + bottomIndent);
}

/**
 * Builds one closed 3D wedge mesh covering [thetaStart, thetaEnd] with:
 * - materialIndex 0: outer glossy peel
 * - materialIndex 1: two cut interior flesh planes + glossy embedded dark seeds
 */
function buildAppleWedgeGeometry(
  thetaStart: number,
  thetaEnd: number,
  uSegs = 16,
  vSegs = 28
): THREE.BufferGeometry {
  const positions: number[] = [];
  const uvs: number[] = [];
  const indices: number[] = [];

  // 1. Outer skin vertices grid
  const stride = uSegs + 1;
  for (let j = 0; j <= vSegs; j++) {
    const v = j / vSegs;
    for (let i = 0; i <= uSegs; i++) {
      const uFrac = i / uSegs;
      const theta = thetaStart + uFrac * (thetaEnd - thetaStart);
      const pt = sampleAppleSurface(theta, v);
      positions.push(pt.x, pt.y, pt.z);
      uvs.push(theta / (Math.PI * 2), 1 - v);
    }
  }

  let skinIndexCount = 0;
  for (let j = 0; j < vSegs; j++) {
    for (let i = 0; i < uSegs; i++) {
      const a = j * stride + i;
      const b = a + 1;
      const c = a + stride;
      const d = c + 1;
      indices.push(a, b, d, a, d, c);
      skinIndexCount += 6;
    }
  }

  // Helper to add a flat cut-flesh meridian face along either thetaStart (flip=false) or thetaEnd (flip=true)
  let fleshIndexCount = 0;
  const addCutPlane = (theta: number, flipWinding: boolean) => {
    const baseVertex = positions.length / 3;
    for (let j = 0; j <= vSegs; j++) {
      const v = j / vSegs;
      const coreY = sampleCoreAxisY(v);
      const outer = sampleAppleSurface(theta, v);
      // Inner core axis vertex (u = 0)
      positions.push(0, coreY, 0);
      uvs.push(0, 1 - v);
      // Outer rim vertex (u = 1)
      positions.push(outer.x, outer.y, outer.z);
      uvs.push(1, 1 - v);
    }

    for (let j = 0; j < vSegs; j++) {
      const i0 = baseVertex + j * 2;
      const o0 = i0 + 1;
      const i1 = i0 + 2;
      const o1 = i0 + 3;
      if (flipWinding) {
        indices.push(i0, i1, o1, i0, o1, o0);
      } else {
        indices.push(i0, o1, i1, i0, o0, o1);
      }
      fleshIndexCount += 6;
    }
  };

  // Start plane faces -tangent, End plane faces +tangent
  addCutPlane(thetaStart, true);
  addCutPlane(thetaEnd, false);

  const geom = new THREE.BufferGeometry();
  geom.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3));
  geom.setAttribute('uv', new THREE.Float32BufferAttribute(uvs, 2));
  geom.setIndex(indices);
  geom.clearGroups();
  geom.addGroup(0, skinIndexCount, 0);
  geom.addGroup(skinIndexCount, fleshIndexCount, 1);
  geom.computeVertexNormals();
  return geom;
}

export interface FracturedAppleRig {
  /** Master whole-apple transform moved by scroll fall phase */
  root: THREE.Group;
  /** The 4 individual 3D wedge groups (rest cleanly at origin as one whole apple) */
  wedges: THREE.Group[];
  materials: THREE.Material[];
  geometries: THREE.BufferGeometry[];
  setOpacity: (alpha: number) => void;
}

export function createFracturedAppleRig(textures: ProceduralTextureSet): FracturedAppleRig {
  const root = new THREE.Group();

  const skinMaterial = new THREE.MeshPhysicalMaterial({
    map: textures.appleSkinMap,
    bumpMap: textures.appleSkinBump,
    bumpScale: 0.014,
    roughness: 0.26,
    metalness: 0.02,
    clearcoat: 0.78,
    clearcoatRoughness: 0.14,
    ior: 1.45,
    reflectivity: 0.7,
    envMapIntensity: 0.78,
    transparent: true,
    opacity: 1,
  });

  const fleshMaterial = new THREE.MeshPhysicalMaterial({
    map: textures.appleFleshMap,
    bumpMap: textures.appleFleshBump,
    bumpScale: 0.014,
    roughness: 0.34,
    metalness: 0.0,
    clearcoat: 0.45,
    clearcoatRoughness: 0.22,
    sheen: 0.25,
    sheenColor: new THREE.Color('#fff1c2'),
    envMapIntensity: 0.65,
    transparent: true,
    opacity: 1,
    side: THREE.DoubleSide,
  });

  const seedMaterial = new THREE.MeshPhysicalMaterial({
    color: new THREE.Color('#3b180c'),
    roughness: 0.24,
    metalness: 0.04,
    clearcoat: 0.8,
    transparent: true,
    opacity: 1,
  });

  const stemMaterial = new THREE.MeshStandardMaterial({
    color: new THREE.Color('#4a2c16'),
    roughness: 0.85,
    metalness: 0.05,
    transparent: true,
    opacity: 1,
  });

  const leafMaterial = new THREE.MeshPhysicalMaterial({
    color: new THREE.Color('#3f8f29'),
    roughness: 0.34,
    clearcoat: 0.45,
    side: THREE.DoubleSide,
    transparent: true,
    opacity: 1,
  });

  // Slightly asymmetric wedge split angles along Y-axis so the 4 quarters look naturally hand-cut
  const cutAngles = [
    -0.06,
    Math.PI * 0.5 + 0.11,
    Math.PI - 0.05,
    Math.PI * 1.5 + 0.08,
    Math.PI * 2 - 0.06,
  ];

  const geometries: THREE.BufferGeometry[] = [];
  const wedges: THREE.Group[] = [];

  const seedGeom = new THREE.SphereGeometry(0.045, 10, 10);
  seedGeom.scale(0.65, 1.45, 0.55);
  geometries.push(seedGeom);

  for (let q = 0; q < 4; q++) {
    const wedgeGroup = new THREE.Group();
    const wedgeGeom = buildAppleWedgeGeometry(cutAngles[q], cutAngles[q + 1]);
    geometries.push(wedgeGeom);

    const mesh = new THREE.Mesh(wedgeGeom, [skinMaterial, fleshMaterial]);
    mesh.castShadow = true;
    mesh.receiveShadow = true;
    wedgeGroup.add(mesh);

    // Embed 1-2 glossy dark apple seeds along each wedge's core pocket
    const midTheta = (cutAngles[q] + cutAngles[q + 1]) * 0.5;
    const seedMesh = new THREE.Mesh(seedGeom, seedMaterial);
    seedMesh.position.set(Math.cos(midTheta) * 0.11, -0.04 + (q % 2) * 0.09, Math.sin(midTheta) * 0.11);
    seedMesh.rotation.set(0.25, -midTheta, 0.18);
    wedgeGroup.add(seedMesh);

    // Attach woody stem & crisp leaf to Wedge 0 so they ride together on split
    if (q === 0) {
      const stemCurve = new THREE.CatmullRomCurve3([
        new THREE.Vector3(0, 0.72, 0),
        new THREE.Vector3(0.03, 0.96, 0.02),
        new THREE.Vector3(0.09, 1.18, 0.05),
        new THREE.Vector3(0.14, 1.32, 0.04),
      ]);
      const stemGeom = new THREE.TubeGeometry(stemCurve, 12, 0.036, 8, false);
      geometries.push(stemGeom);
      const stemMesh = new THREE.Mesh(stemGeom, stemMaterial);
      wedgeGroup.add(stemMesh);

      const leafShape = new THREE.Shape();
      leafShape.moveTo(0, 0);
      leafShape.bezierCurveTo(0.18, 0.16, 0.44, 0.14, 0.54, 0.02);
      leafShape.bezierCurveTo(0.4, -0.15, 0.14, -0.14, 0, 0);
      const leafGeom = new THREE.ShapeGeometry(leafShape, 14);
      // Slight gentle curve fold along leaf
      const posAttr = leafGeom.attributes.position;
      for (let i = 0; i < posAttr.count; i++) {
        const lx = posAttr.getX(i);
        const ly = posAttr.getY(i);
        posAttr.setZ(i, Math.sin(lx * 4) * 0.04 + Math.abs(ly) * 0.18);
      }
      leafGeom.computeVertexNormals();
      geometries.push(leafGeom);

      const leafMesh = new THREE.Mesh(leafGeom, leafMaterial);
      leafMesh.position.set(0.08, 1.14, 0.04);
      leafMesh.rotation.set(-0.35, 0.2, 0.42);
      wedgeGroup.add(leafMesh);
    }

    root.add(wedgeGroup);
    wedges.push(wedgeGroup);
  }

  const materials = [skinMaterial, fleshMaterial, seedMaterial, stemMaterial, leafMaterial];

  return {
    root,
    wedges,
    materials,
    geometries,
    setOpacity: (alpha: number) => {
      const clamped = THREE.MathUtils.clamp(alpha, 0, 1);
      materials.forEach((m) => {
        m.opacity = clamped;
      });
      root.visible = clamped > 0.005;
    },
  };
}

export interface ChefKnifeRig {
  root: THREE.Group;
  glintMesh: THREE.Mesh;
  shadowMesh: THREE.Mesh;
  materials: THREE.Material[];
  geometries: THREE.BufferGeometry[];
  setOpacity: (alpha: number) => void;
  setGlintProgress: (t: number) => void;
}

/**
 * Builds a forged 3D Chef's Knife with blade edge facing UP (+Y) at center,
 * beveled edge highlight, sweeping metallic glint, bolster, walnut handle, and brass rivets.
 */
export function createChefKnifeRig(textures: ProceduralTextureSet): ChefKnifeRig {
  const root = new THREE.Group();

  // Blade silhouette in XY where +Y is the SHARP UPWARD-FACING CUTTING EDGE
  const bladeShape = new THREE.Shape();
  bladeShape.moveTo(-1.85, -0.04); // sharp tip
  bladeShape.quadraticCurveTo(-1.1, 0.24, 0.55, 0.22); // upward-facing cutting edge belly
  bladeShape.lineTo(0.55, -0.26); // heel
  bladeShape.quadraticCurveTo(-0.55, -0.22, -1.85, -0.04); // spine

  const bladeGeom = new THREE.ExtrudeGeometry(bladeShape, {
    depth: 0.024,
    bevelEnabled: true,
    bevelThickness: 0.012,
    bevelSize: 0.012,
    bevelSegments: 2,
  });
  bladeGeom.center();

  // Razor edge bright rim line on +Y
  const edgeGeom = new THREE.BoxGeometry(2.38, 0.016, 0.012);

  // Sweeping animated glint highlight
  const glintGeom = new THREE.PlaneGeometry(0.45, 0.52);

  // Bolster & Handle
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

  const shadowGeom = new THREE.PlaneGeometry(4.4, 1.1);
  shadowGeom.rotateX(-Math.PI / 2);

  const bladeMat = new THREE.MeshPhysicalMaterial({
    map: textures.bladeSteelMap,
    bumpMap: textures.bladeSteelBump,
    bumpScale: 0.004,
    metalness: 0.92,
    roughness: 0.2,
    clearcoat: 0.4,
    clearcoatRoughness: 0.14,
    envMapIntensity: 0.95,
    transparent: true,
    opacity: 1,
  });

  const edgeMat = new THREE.MeshStandardMaterial({
    color: new THREE.Color('#ffffff'),
    emissive: new THREE.Color('#cbd5e1'),
    emissiveIntensity: 0.35,
    metalness: 0.9,
    roughness: 0.08,
    transparent: true,
    opacity: 1,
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
    roughness: 0.42,
    metalness: 0.05,
    clearcoat: 0.3,
    transparent: true,
    opacity: 1,
  });

  const rivetMat = new THREE.MeshStandardMaterial({
    color: new THREE.Color('#eab308'),
    metalness: 0.9,
    roughness: 0.22,
    transparent: true,
    opacity: 1,
  });

  const shadowMat = new THREE.MeshBasicMaterial({
    map: textures.contactShadowMap,
    transparent: true,
    opacity: 0.55,
    depthWrite: false,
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

  const rivetPositions = [1.18, 1.54, 1.9];
  const rivets = rivetPositions.map((rx) => {
    const r = new THREE.Mesh(rivetGeom, rivetMat);
    r.position.set(rx, -0.03, 0);
    return r;
  });

  const shadowMesh = new THREE.Mesh(shadowGeom, shadowMat);
  shadowMesh.position.set(0, -0.45, 0);

  root.add(bladeMesh, edgeMesh, glintMesh, bolsterMesh, handleMesh, shadowMesh, ...rivets);

  const geometries = [bladeGeom, edgeGeom, glintGeom, bolsterGeom, handleGeom, rivetGeom, shadowGeom];
  const materials = [bladeMat, edgeMat, glintMat, handleMat, rivetMat, shadowMat];

  return {
    root,
    glintMesh,
    shadowMesh,
    materials,
    geometries,
    setOpacity: (alpha: number) => {
      const clamped = THREE.MathUtils.clamp(alpha, 0, 1);
      bladeMat.opacity = clamped;
      edgeMat.opacity = clamped;
      handleMat.opacity = clamped;
      rivetMat.opacity = clamped;
      shadowMat.opacity = clamped * 0.55;
      root.visible = clamped > 0.005;
    },
    setGlintProgress: (t: number) => {
      // Sweeps smoothly along blade x from -1.6 to +0.7
      const norm = THREE.MathUtils.clamp(t, 0, 1);
      glintMesh.position.x = THREE.MathUtils.lerp(-1.6, 0.72, norm);
      glintMat.opacity = Math.sin(norm * Math.PI) * 0.55;
    },
  };
}

export interface WholeOrangeRig {
  root: THREE.Group;
  materials: THREE.Material[];
  geometries: THREE.BufferGeometry[];
  setOpacity: (alpha: number) => void;
}

/**
 * Builds the second citrus fruit (Whole Glossy 3D Orange with oil-pore bump map and calyx star).
 */
export function createWholeOrangeRig(textures: ProceduralTextureSet): WholeOrangeRig {
  const root = new THREE.Group();

  const orangeGeom = new THREE.SphereGeometry(1.04, 48, 36);
  // Subtle oblate citrus shape & slight top calyx indent
  const pos = orangeGeom.attributes.position;
  for (let i = 0; i < pos.count; i++) {
    const x = pos.getX(i);
    const y = pos.getY(i) * 0.93;
    const z = pos.getZ(i);
    const angle = Math.atan2(z, x);
    const rib = 1 + 0.012 * Math.cos(10 * angle) * (1 - Math.abs(y));
    const topIndent = y > 0.75 ? (y - 0.75) * 0.25 : 0;
    pos.setXYZ(i, x * rib, y - topIndent, z * rib);
  }
  orangeGeom.computeVertexNormals();

  const orangeMat = new THREE.MeshPhysicalMaterial({
    map: textures.orangePeelMap,
    bumpMap: textures.orangePeelBump,
    bumpScale: 0.022,
    roughness: 0.28,
    metalness: 0.02,
    clearcoat: 0.85,
    clearcoatRoughness: 0.14,
    envMapIntensity: 1.35,
    transparent: true,
    opacity: 0,
  });

  const calyxGeom = new THREE.CylinderGeometry(0.14, 0.05, 0.08, 6);
  const calyxMat = new THREE.MeshStandardMaterial({
    color: new THREE.Color('#365314'),
    roughness: 0.75,
    transparent: true,
    opacity: 0,
  });

  const bodyMesh = new THREE.Mesh(orangeGeom, orangeMat);
  const calyxMesh = new THREE.Mesh(calyxGeom, calyxMat);
  calyxMesh.position.set(0, 0.92, 0);

  root.add(bodyMesh, calyxMesh);

  const geometries = [orangeGeom, calyxGeom];
  const materials = [orangeMat, calyxMat];

  return {
    root,
    materials,
    geometries,
    setOpacity: (alpha: number) => {
      const clamped = THREE.MathUtils.clamp(alpha, 0, 1);
      materials.forEach((m) => {
        m.opacity = clamped;
      });
      root.visible = clamped > 0.005;
    },
  };
}
