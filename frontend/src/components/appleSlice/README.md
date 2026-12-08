# Scroll-Driven 3D Apple-Slice Showcase (`appleSlice`)

Isolated WebGL + GSAP ScrollTrigger + Lenis module mounted right between the VeggieMitra Hero and Popular Vegetables sections in [`HomePage.tsx`](../../pages/HomePage.tsx).

## Assets Used & Provenance
- **Procedural 3D Multi-Mesh Geometries (`geometry.ts`)**:
  - **Pre-Fractured Whole Apple (`createFracturedAppleRig`)**: Parametric 5-lobe apple profile sliced along 4 slightly asymmetric vertical wedge planes so all 4 meshes lock seamlessly into a whole apple at rest (`progress 0.00–0.48`), plus inner cut flesh planes, embedded glossy dark seeds, curved woody stem, and leaf.
  - **Chef's Knife (`createChefKnifeRig`)**: Extruded beveled stainless-steel blade (`blade edge pointing UP`, tilted ~7°), sweeping specular glint mesh, bolster collar, sculpted walnut handle, and brass rivets.
  - **Orange (`createWholeOrangeRig`)**: Slightly oblate citrus mesh with calyx star for the `0.72–1.00` transition scene.
- **Procedural 1024px PBR Textures (`textures.ts`)**:
  - Generated on-device via HTML5 Canvas (`appleSkinMap`/`Bump` with lenticels, `appleFleshMap`/`Bump` with core grain, `orangePeelMap`/`Bump` with citrus oil dimples, `bladeSteelMap`, `handleWoodMap`, `contactShadowMap`), lit via Three.js `RoomEnvironment` (`PMREMGenerator`) so zero external downloads or `.hdr` files are needed.
- **Seeded Instanced Particles (`particles.ts`)**:
  - Deterministic Mulberry32 PRNG (`seed = 20261207`) driving refractive juice droplets, tiny pulp fragments, and depth parallax bokeh particles (`InstancedMesh`) so forward & reverse scrubbing remain identical.

## How to Swap Fruits or Drop Custom `.glb` Models
Edit `APPLE_SLICE_CONFIG.fruits` in [`config.ts`](./config.ts):
- Update `name`, `tagline`, `subline`, `accentHex`, `glowHex`, and `bgHex` to customize titles and studio gradient interpolation colours.
- To swap a procedural fruit for an exported pre-fractured `.glb` asset later, set `modelPath: '/models/your-fruit.glb'` in `config.ts` and hook `GLTFLoader` + `DRACOLoader` into `geometry.ts` using the same 4-wedge `wedges[]` group contract.

## How to Adjust Scroll Speed & Timing
Edit `APPLE_SLICE_CONFIG` in [`config.ts`](./config.ts):
- Increase `scrollHeightVhDesktop` (default `600`) or `scrollHeightVhMobile` (default `450`) to slow down the sequence across more scroll distance.
- Adjust `scrubSmoothness` (default `1.25`) for tighter or floatier Lenis/ScrollTrigger lag.
- Individual phase ranges (`0` to `100` timeline units) are marked clearly inside [`timeline.ts`](./timeline.ts).

## Debugging Notes
- If `prefers-reduced-motion: reduce` is enabled in the OS, Lenis and WebGL motion loops are bypassed cleanly and a static accessible banner renders.
- Rendering automatically pauses via `IntersectionObserver` whenever `#slice-showcase` is scrolled off-screen, and all geometries, materials, textures, and composer buffers dispose on unmount.

## Fallbacks Chosen vs Spec
- Because no `.glb` 3D fruit models or HDRI files existed in the project, all fruits, 4 pre-fractured wedges, seeds, chef's knife, studio PBR maps, and `RoomEnvironment` lighting were generated procedurally in Three.js rather than falling back to flat 2D sprites or unverified external asset URLs.
- Desktop uses Three.js `EffectComposer` (`UnrealBloomPass` + custom Vignette/Film-Grain/Impact Chromatic Aberration shader + `OutputPass`); mobile viewports (`<768px`) reduce particle counts and skip heavy composer passes to hold 60fps.
