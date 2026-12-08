import * as THREE from 'three';
import { EffectComposer } from 'three/examples/jsm/postprocessing/EffectComposer.js';
import { RenderPass } from 'three/examples/jsm/postprocessing/RenderPass.js';
import { UnrealBloomPass } from 'three/examples/jsm/postprocessing/UnrealBloomPass.js';
import { ShaderPass } from 'three/examples/jsm/postprocessing/ShaderPass.js';
import { OutputPass } from 'three/examples/jsm/postprocessing/OutputPass.js';
import { APPLE_SLICE_CONFIG } from './config';

const CinematicGradeShader = {
  uniforms: {
    tDiffuse: { value: null },
    uVignette: { value: APPLE_SLICE_CONFIG.postProcessing.vignetteDarkness },
    uGrain: { value: APPLE_SLICE_CONFIG.postProcessing.filmGrainIntensity },
    uAberration: { value: 0.0 },
    uTime: { value: 0.0 },
  },
  vertexShader: /* glsl */ `
    varying vec2 vUv;
    void main() {
      vUv = uv;
      gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
    }
  `,
  fragmentShader: /* glsl */ `
    uniform sampler2D tDiffuse;
    uniform float uVignette;
    uniform float uGrain;
    uniform float uAberration;
    uniform float uTime;
    varying vec2 vUv;

    float rand(vec2 co) {
      return fract(sin(dot(co.xy, vec2(12.9898, 78.233))) * 43758.5453);
    }

    void main() {
      vec2 center = vUv - 0.5;
      float dist = length(center);
      vec2 dir = dist > 0.0001 ? center / dist : vec2(0.0);

      // Subtle impact-only chromatic aberration along radial edge
      vec2 offset = dir * uAberration * dist * 1.4;
      float r = texture2D(tDiffuse, clamp(vUv + offset, 0.0, 1.0)).r;
      vec4 base = texture2D(tDiffuse, vUv);
      float b = texture2D(tDiffuse, clamp(vUv - offset, 0.0, 1.0)).b;
      vec3 col = vec3(r, base.g, b);

      // Soft warm highlights / cool shadow contrast grade
      col = mix(col, smoothstep(0.0, 1.0, col), 0.14);

      // Radial studio vignette
      float vig = smoothstep(0.32, 0.92, dist);
      col *= 1.0 - vig * uVignette;

      // Subtle film grain
      float n = (rand(vUv + fract(uTime)) - 0.5) * uGrain;
      col += n * base.a;

      gl_FragColor = vec4(col, base.a);
    }
  `,
};

export interface PostPipeline {
  render: (timeSec: number) => void;
  setSize: (width: number, height: number, dpr: number) => void;
  setImpactEffects: (bloomStrength: number, chromaticAberration: number) => void;
  dispose: () => void;
}

/**
 * Sets up Three.js EffectComposer (Bloom + Vignette + Film Grain + Impact Chromatic Aberration)
 * on desktop, cleanly bypassing heavy passes on mobile for smooth 60fps.
 */
export function createPostPipeline(
  renderer: THREE.WebGLRenderer,
  scene: THREE.Scene,
  camera: THREE.PerspectiveCamera,
  width: number,
  height: number,
  dpr: number,
  isMobile: boolean
): PostPipeline {
  if (isMobile) {
    return {
      render: () => {
        renderer.render(scene, camera);
      },
      setSize: (w, h, rDpr) => {
        renderer.setPixelRatio(rDpr);
        renderer.setSize(w, h, false);
      },
      setImpactEffects: () => {},
      dispose: () => {},
    };
  }

  const composer = new EffectComposer(renderer);
  composer.setPixelRatio(dpr);
  composer.setSize(width, height);

  const renderPass = new RenderPass(scene, camera);
  composer.addPass(renderPass);

  const bloomPass = new UnrealBloomPass(
    new THREE.Vector2(width, height),
    APPLE_SLICE_CONFIG.postProcessing.bloomStrength,
    APPLE_SLICE_CONFIG.postProcessing.bloomRadius,
    APPLE_SLICE_CONFIG.postProcessing.bloomThreshold
  );
  composer.addPass(bloomPass);

  const gradePass = new ShaderPass(CinematicGradeShader);
  composer.addPass(gradePass);

  const outputPass = new OutputPass();
  composer.addPass(outputPass);

  return {
    render: (timeSec: number) => {
      gradePass.uniforms.uTime.value = timeSec;
      composer.render();
    },
    setSize: (w, h, rDpr) => {
      renderer.setPixelRatio(rDpr);
      renderer.setSize(w, h, false);
      composer.setPixelRatio(rDpr);
      composer.setSize(w, h);
    },
    setImpactEffects: (bloomStrength: number, chromaticAberration: number) => {
      bloomPass.strength = bloomStrength;
      gradePass.uniforms.uAberration.value = chromaticAberration;
    },
    dispose: () => {
      bloomPass.dispose();
      composer.dispose();
    },
  };
}
