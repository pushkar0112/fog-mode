"use client";

import { Component, Suspense, useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { Canvas, useFrame, useLoader, useThree } from "@react-three/fiber";
import { useGLTF } from "@react-three/drei";
import * as THREE from "three";
import { RGBELoader } from "three/examples/jsm/loaders/RGBELoader.js";
import type { QualityTier } from "@/components/flights/capabilities";
import { FlightSceneFallback } from "@/components/flights/flight-fallback";

export interface FlightSceneProps {
  qualityTier: QualityTier;
  reducedMotion: boolean;
  tabVisible: boolean;
}

const AIRCRAFT_ASSET = "/flights/airliner.glb";
const SKY_ASSET = "/flights/sky-kloofendal-2k.hdr";

const MODEL_MATERIAL_KEYS = [
  "shell",
  "wing",
  "steel",
  "dark",
  "alloy",
  "glass",
  "trim",
  "navRed",
  "navGreen",
  "navWhite",
  "instr",
] as const;

type ModelMaterialKey = (typeof MODEL_MATERIAL_KEYS)[number];

function createModelMaterials(): Record<ModelMaterialKey, THREE.Material> {
  return {
    shell: new THREE.MeshPhysicalMaterial({
      color: "#eef1f5",
      metalness: 0.1,
      roughness: 0.26,
      clearcoat: 1,
      clearcoatRoughness: 0.08,
      envMapIntensity: 1.45,
    }),
    wing: new THREE.MeshPhysicalMaterial({
      color: "#dfe4ea",
      metalness: 0.16,
      roughness: 0.3,
      clearcoat: 0.5,
      clearcoatRoughness: 0.18,
      envMapIntensity: 1.2,
    }),
    steel: new THREE.MeshStandardMaterial({
      color: "#87909b",
      metalness: 0.85,
      roughness: 0.28,
      envMapIntensity: 1.3,
    }),
    dark: new THREE.MeshStandardMaterial({
      color: "#0a1522",
      metalness: 0.35,
      roughness: 0.34,
      envMapIntensity: 1.05,
    }),
    alloy: new THREE.MeshStandardMaterial({
      color: "#c3c9d1",
      metalness: 0.92,
      roughness: 0.17,
      envMapIntensity: 1.45,
    }),
    glass: new THREE.MeshPhysicalMaterial({
      color: "#06131f",
      metalness: 0.2,
      roughness: 0.05,
      clearcoat: 1,
      clearcoatRoughness: 0.02,
      transparent: true,
      opacity: 0.86,
      envMapIntensity: 2,
    }),
    trim: new THREE.MeshPhysicalMaterial({
      color: "#0d3f79",
      metalness: 0.28,
      roughness: 0.26,
      clearcoat: 0.8,
      clearcoatRoughness: 0.1,
      envMapIntensity: 1.3,
    }),
    navRed: new THREE.MeshStandardMaterial({
      color: "#e2463a",
      emissive: "#e2362b",
      emissiveIntensity: 2.4,
      roughness: 0.3,
    }),
    navGreen: new THREE.MeshStandardMaterial({
      color: "#38d56f",
      emissive: "#1fc75b",
      emissiveIntensity: 2.4,
      roughness: 0.3,
    }),
    navWhite: new THREE.MeshStandardMaterial({
      color: "#fffaf0",
      emissive: "#fff4dc",
      emissiveIntensity: 2.2,
      roughness: 0.3,
    }),
    instr: new THREE.MeshStandardMaterial({
      color: "#1a2b33",
      metalness: 0.55,
      roughness: 0.32,
    }),
  };
}

function materialFor(originalName: string | undefined): ModelMaterialKey {
  switch (originalName) {
    case "shell":
      return "shell";
    case "concrete":
      return "wing";
    case "steel":
      return "steel";
    case "dark":
      return "dark";
    case "alloy":
      return "alloy";
    case "glass":
      return "glass";
    case "trim":
      return "trim";
    case "navRed":
      return "navRed";
    case "navGreen":
      return "navGreen";
    case "navWhite":
      return "navWhite";
    case "instr":
      return "instr";
    default:
      return "shell";
  }
}

function usePreparedAircraft(qualityTier: QualityTier) {
  const { scene } = useGLTF(AIRCRAFT_ASSET);

  const prepared = useMemo(() => {
    const root = scene.clone(true);
    const materials = createModelMaterials();
    const hiddenPrefixes = ["gear-", "bay-"];
    const highQuality = qualityTier === "high";

    root.traverse((object) => {
      if (!(object instanceof THREE.Mesh)) return;
      const nodeContext = `${object.name} ${object.parent?.name ?? ""}`;
      if (
        object.name === "narrowbody-twinjet_11" ||
        hiddenPrefixes.some((prefix) => nodeContext.includes(prefix))
      ) {
        object.visible = false;
        return;
      }

      const originalMaterial = Array.isArray(object.material)
        ? object.material[0]
        : object.material;
      const key = materialFor(originalMaterial?.name);
      object.material = materials[key];
      object.castShadow = highQuality;
      object.receiveShadow = highQuality;
    });

    root.updateMatrixWorld(true);
    const box = new THREE.Box3();
    root.traverse((object) => {
      if (!(object instanceof THREE.Mesh) || !object.visible) return;
      object.geometry.computeBoundingBox();
      if (!object.geometry.boundingBox) return;
      box.union(object.geometry.boundingBox.clone().applyMatrix4(object.matrixWorld));
    });
    const center = box.getCenter(new THREE.Vector3());

    return { root, materials, center };
  }, [scene, qualityTier]);

  useEffect(() => {
    return () => {
      for (const key of MODEL_MATERIAL_KEYS) {
        prepared.materials[key].dispose();
      }
    };
  }, [prepared]);

  return prepared;
}

function EngineFans({
  animate,
  qualityTier,
}: {
  animate: boolean;
  qualityTier: QualityTier;
}) {
  const leftFan = useRef<THREE.Group>(null);
  const rightFan = useRef<THREE.Group>(null);
  const bladeCount = qualityTier === "low" ? 10 : qualityTier === "medium" ? 16 : 22;
  const rawPositions = [
    { x: 5.6, y: 1.47, z: 5.82 },
    { x: -5.6, y: 1.47, z: 5.82 },
  ];

  const bladeGeometry = useMemo(() => new THREE.BoxGeometry(0.085, 0.78, 0.022), []);
  const spinnerGeometry = useMemo(() => new THREE.ConeGeometry(0.16, 0.28, 20), []);
  const lipGeometry = useMemo(() => new THREE.TorusGeometry(0.94, 0.075, 12, 48), []);
  const intakeGeometry = useMemo(() => new THREE.CircleGeometry(0.95, 48), []);
  const bladeMaterial = useMemo(
    () =>
      new THREE.MeshStandardMaterial({
        color: "#2d3742",
        metalness: 0.9,
        roughness: 0.24,
        envMapIntensity: 1.3,
      }),
    [],
  );
  const spinnerMaterial = useMemo(
    () =>
      new THREE.MeshStandardMaterial({
        color: "#aeb6c0",
        metalness: 0.95,
        roughness: 0.18,
        envMapIntensity: 1.4,
      }),
    [],
  );
  const lipMaterial = useMemo(
    () =>
      new THREE.MeshStandardMaterial({
        color: "#aab2bc",
        metalness: 0.92,
        roughness: 0.2,
        envMapIntensity: 1.35,
      }),
    [],
  );
  const intakeMaterial = useMemo(
    () =>
      new THREE.MeshStandardMaterial({
        color: "#0b1118",
        metalness: 0.1,
        roughness: 0.92,
      }),
    [],
  );

  useEffect(() => {
    return () => {
      bladeGeometry.dispose();
      spinnerGeometry.dispose();
      lipGeometry.dispose();
      intakeGeometry.dispose();
      bladeMaterial.dispose();
      spinnerMaterial.dispose();
      lipMaterial.dispose();
      intakeMaterial.dispose();
    };
  }, [
    bladeGeometry,
    spinnerGeometry,
    lipGeometry,
    intakeGeometry,
    bladeMaterial,
    spinnerMaterial,
    lipMaterial,
    intakeMaterial,
  ]);

  useFrame((_, delta) => {
    if (!animate) return;
    const speed = qualityTier === "low" ? 10 : 18;
    if (leftFan.current) leftFan.current.rotation.z -= delta * speed;
    if (rightFan.current) rightFan.current.rotation.z -= delta * speed;
  });

  return (
    <>
      {rawPositions.map((raw, index) => (
        <group key={raw.x} position={[raw.x, raw.y, raw.z]}>
          <mesh
            geometry={intakeGeometry}
            material={intakeMaterial}
            position={[0, 0, -0.09]}
          />
          <mesh geometry={lipGeometry} material={lipMaterial} />
          <mesh
            geometry={spinnerGeometry}
            material={spinnerMaterial}
            rotation={[Math.PI / 2, 0, 0]}
            position={[0, 0, 0.05]}
          />
          <group ref={index === 0 ? leftFan : rightFan} position={[0, 0, 0.025]}>
            {Array.from({ length: bladeCount }, (_, bladeIndex) => {
              const angle = (bladeIndex / bladeCount) * Math.PI * 2;
              return (
                <group key={bladeIndex} rotation={[0, 0, angle]}>
                  <mesh
                    geometry={bladeGeometry}
                    material={bladeMaterial}
                    position={[0, 0.45, 0]}
                    rotation={[0, 0.42, 0]}
                  />
                </group>
              );
            })}
          </group>
        </group>
      ))}
    </>
  );
}

function CommercialAircraft({
  animate,
  qualityTier,
}: {
  animate: boolean;
  qualityTier: QualityTier;
}) {
  const groupRef = useRef<THREE.Group>(null);
  const { root, center } = usePreparedAircraft(qualityTier);

  useFrame(({ clock }) => {
    if (!animate || !groupRef.current) return;
    const t = clock.getElapsedTime();
    groupRef.current.position.y = Math.sin(t * 0.42) * 0.24;
    groupRef.current.position.z = Math.sin(t * 0.2) * 0.3;
    groupRef.current.rotation.z = Math.sin(t * 0.27) * 0.035;
    groupRef.current.rotation.x = Math.cos(t * 0.21) * 0.012;
    groupRef.current.rotation.y = Math.sin(t * 0.16) * 0.012;
  });

  return (
    <group ref={groupRef}>
      <group position={[-center.x, -center.y, -center.z]}>
        <primitive object={root} />
        <EngineFans animate={animate} qualityTier={qualityTier} />
      </group>
    </group>
  );
}

const CLOUD_VERTEX_SHADER = `
  varying vec3 vWorldPosition;
  void main() {
    vec4 worldPosition = modelMatrix * vec4(position, 1.0);
    vWorldPosition = worldPosition.xyz;
    gl_Position = projectionMatrix * viewMatrix * worldPosition;
  }
`;

const CLOUD_FRAGMENT_SHADER = `
  uniform float uTime;
  uniform float uScale;
  uniform float uOpacity;
  uniform float uOctaves;
  uniform vec2 uSeed;
  uniform vec3 uSunColor;
  uniform vec3 uShadowColor;
  uniform vec3 uHazeColor;
  varying vec3 vWorldPosition;

  float hash(vec2 p) {
    p = fract(p * vec2(123.34, 456.21));
    p += dot(p, p + 45.32);
    return fract(p.x * p.y);
  }

  float noise(vec2 p) {
    vec2 i = floor(p);
    vec2 f = fract(p);
    vec2 u = f * f * (3.0 - 2.0 * f);
    return mix(
      mix(hash(i), hash(i + vec2(1.0, 0.0)), u.x),
      mix(hash(i + vec2(0.0, 1.0)), hash(i + vec2(1.0, 1.0)), u.x),
      u.y
    );
  }

  float fbm(vec2 p, float octaves) {
    float value = 0.0;
    float amplitude = 0.5;
    mat2 rotation = mat2(0.8, -0.6, 0.6, 0.8);
    for (int i = 0; i < 5; i++) {
      if (float(i) >= octaves) break;
      value += amplitude * noise(p);
      p = rotation * p * 2.03 + vec2(11.7, 3.1);
      amplitude *= 0.5;
    }
    return value;
  }

  void main() {
    vec2 p = vWorldPosition.xz * uScale + uSeed;
    // Slow drift makes the cloud deck move past the aircraft.
    p += vec2(uTime * 0.018, uTime * 0.075);

    vec2 warp = vec2(
      fbm(p * 0.55, 3.0),
      fbm(p * 0.55 + vec2(5.2, 1.3), 3.0)
    );

    float base = fbm(p + 1.6 * warp + vec2(0.0, uTime * 0.008), uOctaves);
    float detail = fbm(
      p * 2.8 + warp * 1.4 + vec2(uTime * 0.012, 0.0),
      max(2.0, uOctaves - 1.0)
    );
    float densityField = base * 0.88 + detail * 0.12;
    float density = smoothstep(0.39, 0.67, densityField);

    float nextField = fbm(p + vec2(0.85, 0.55) + 1.6 * warp, uOctaves);
    float light = clamp(0.36 + (nextField - base) * 2.6 + detail * 0.12, 0.0, 1.0);
    vec3 color = mix(uShadowColor, uSunColor, light);

    float distanceToCamera = length(vWorldPosition.xz - cameraPosition.xz);
    float nearFade = smoothstep(18.0, 70.0, distanceToCamera);
    float hazeMix = smoothstep(50.0, 330.0, distanceToCamera);
    color = mix(color, uHazeColor, hazeMix * 0.82);
    float alpha = (0.18 + density * 0.82) * nearFade * uOpacity;
    if (alpha < 0.004) discard;

    gl_FragColor = vec4(color, alpha);
    #include <tonemapping_fragment>
    #include <colorspace_fragment>
  }
`;

function CloudDeck({
  y,
  size,
  scale,
  speed,
  opacity,
  octaves,
  seed,
  sunColor,
  shadowColor,
  hazeColor,
  animate,
}: {
  y: number;
  size: number;
  scale: number;
  speed: number;
  opacity: number;
  octaves: number;
  seed: [number, number];
  sunColor: string;
  shadowColor: string;
  hazeColor: string;
  animate: boolean;
}) {
  const materialRef = useRef<THREE.ShaderMaterial>(null);
  const uniforms = useMemo(
    () => ({
      uTime: { value: 0 },
      uScale: { value: scale },
      uOpacity: { value: opacity },
      uOctaves: { value: octaves },
      uSeed: { value: new THREE.Vector2(seed[0], seed[1]) },
      uSunColor: { value: new THREE.Color(sunColor) },
      uShadowColor: { value: new THREE.Color(shadowColor) },
      uHazeColor: { value: new THREE.Color(hazeColor) },
    }),
    [scale, opacity, octaves, seed, sunColor, shadowColor, hazeColor],
  );

  useFrame((_, delta) => {
    if (!animate || !materialRef.current) return;
    materialRef.current.uniforms.uTime.value += delta * speed;
  });

  return (
    <mesh rotation={[-Math.PI / 2, 0, 0]} position={[0, y, 0]} scale={[size, size, 1]}>
      <planeGeometry args={[1, 1]} />
      <shaderMaterial
        ref={materialRef}
        uniforms={uniforms}
        vertexShader={CLOUD_VERTEX_SHADER}
        fragmentShader={CLOUD_FRAGMENT_SHADER}
        transparent
        depthWrite={false}
        side={THREE.DoubleSide}
        toneMapped
      />
    </mesh>
  );
}

function TrackingCamera({
  animate,
  reducedMotion,
}: {
  animate: boolean;
  reducedMotion: boolean;
}) {
  const { camera, size, invalidate } = useThree();
  const desiredPosition = useMemo(() => new THREE.Vector3(), []);
  const desiredTarget = useMemo(() => new THREE.Vector3(), []);
  const initialized = useRef(false);

  const computeTargets = useCallback(
    (elapsed: number) => {
      const aspect = size.width / Math.max(size.height, 1);
      const portraitFactor = THREE.MathUtils.clamp(1.2 / Math.max(aspect, 0.45), 1, 2.2);
      const distance = 64 * portraitFactor;
      const drift = animate ? 1 : 0;
      const azimuth = 0.43 + Math.sin(elapsed * 0.11) * 0.018 * drift;
      const elevation = -0.19 + Math.sin(elapsed * 0.15) * 0.006 * drift;

      desiredPosition.set(
        Math.sin(azimuth) * Math.cos(elevation) * distance,
        Math.sin(elevation) * distance,
        Math.cos(azimuth) * Math.cos(elevation) * distance,
      );
      desiredTarget.set(
        Math.sin(elapsed * 0.1) * 0.35 * drift,
        aspect < 0.9 ? -5.2 : -2.4,
        Math.sin(elapsed * 0.13) * 0.35 * drift,
      );
    },
    [animate, desiredPosition, desiredTarget, size.height, size.width],
  );

  useLayoutEffect(() => {
    computeTargets(0);
    camera.position.copy(desiredPosition);
    camera.lookAt(desiredTarget);
    camera.updateProjectionMatrix();
    initialized.current = true;
    invalidate();
  }, [camera, computeTargets, desiredPosition, desiredTarget, invalidate]);

  useEffect(() => {
    if (!reducedMotion) return;
    computeTargets(0);
    camera.position.copy(desiredPosition);
    camera.lookAt(desiredTarget);
    invalidate();
  }, [reducedMotion, camera, computeTargets, desiredPosition, desiredTarget, invalidate]);

  useFrame((state, delta) => {
    if (!animate || !initialized.current) return;
    computeTargets(state.clock.getElapsedTime());
    const smooth = 1 - Math.exp(-delta * 1.5);
    state.camera.position.lerp(desiredPosition, smooth);
    state.camera.lookAt(desiredTarget);
  });

  return null;
}

function configureSkyEnvironment(
  gl: THREE.WebGLRenderer,
  scene: THREE.Scene,
  texture: THREE.Texture,
) {
  texture.mapping = THREE.EquirectangularReflectionMapping;
  const pmrem = new THREE.PMREMGenerator(gl);
  const environment = pmrem.fromEquirectangular(texture).texture;
  scene.background = texture;
  scene.backgroundIntensity = 0.95;
  scene.backgroundRotation.set(0, 0.7, 0);
  scene.environment = environment;
  scene.environmentIntensity = 0.95;
  scene.environmentRotation.set(0, 0.7, 0);

  return () => {
    if (scene.background === texture) scene.background = null;
    if (scene.environment === environment) scene.environment = null;
    environment.dispose();
    pmrem.dispose();
  };
}

function SkyEnvironment() {
  const texture = useLoader(RGBELoader, SKY_ASSET);
  const { gl, scene } = useThree();

  useEffect(() => configureSkyEnvironment(gl, scene, texture), [gl, scene, texture]);

  return null;
}

function SceneReady({ onReady }: { onReady: () => void }) {
  useEffect(() => {
    onReady();
  }, [onReady]);
  return null;
}

class FlightSceneErrorBoundary extends Component<
  { children: ReactNode },
  { hasError: boolean }
> {
  state = { hasError: false };

  static getDerivedStateFromError() {
    return { hasError: true };
  }

  render() {
    if (this.state.hasError) {
      return (
        <FlightSceneFallback reason="The 3D aircraft could not be loaded; displaying the lightweight 2D flight deck." />
      );
    }
    return this.props.children;
  }
}

export default function FlightScene({
  qualityTier,
  reducedMotion,
  tabVisible,
}: FlightSceneProps) {
  const animate = !reducedMotion && tabVisible;
  const [ready, setReady] = useState(false);
  const handleReady = useCallback(() => setReady(true), []);
  const dpr: [number, number] =
    qualityTier === "high" ? [1, 2] : qualityTier === "medium" ? [1, 1.5] : [1, 1];
  const cloudOctaves = qualityTier === "high" ? 5 : qualityTier === "medium" ? 4 : 3;

  return (
    <FlightSceneErrorBoundary>
      <div className="relative h-full w-full">
        <Canvas
          shadows={qualityTier === "high"}
          dpr={dpr}
          camera={{ position: [34, 9, 49], fov: 34, near: 0.5, far: 1200 }}
          frameloop={animate ? "always" : "demand"}
          gl={{
            antialias: true,
            powerPreference: "high-performance",
            alpha: false,
          }}
          onCreated={({ gl }) => {
            gl.shadowMap.enabled = qualityTier === "high";
            gl.shadowMap.type = THREE.PCFShadowMap;
            gl.toneMapping = THREE.ACESFilmicToneMapping;
            gl.toneMappingExposure = 0.95;
          }}
          className="h-full w-full"
        >
          <fog attach="fog" args={["#b6d3e8", 90, 430]} />
          <Suspense fallback={null}>
            <SkyEnvironment />

            <hemisphereLight args={["#dcecff", "#6f8ca7", 0.22]} />
            <directionalLight
              position={[42, 48, 30]}
              intensity={1.7}
              color="#fff5e2"
              castShadow={qualityTier === "high"}
              shadow-mapSize={[1024, 1024]}
              shadow-bias={-0.0004}
              shadow-radius={4}
              shadow-camera-near={1}
              shadow-camera-far={150}
              shadow-camera-left={-30}
              shadow-camera-right={30}
              shadow-camera-top={30}
              shadow-camera-bottom={-30}
            />

            <CommercialAircraft animate={animate} qualityTier={qualityTier} />

            <CloudDeck
              y={-31}
              size={2400}
              scale={0.014}
              speed={1}
              opacity={0.86}
              octaves={cloudOctaves}
              seed={[0, 0]}
              sunColor="#f2f9ff"
              shadowColor="#b7cbdc"
              hazeColor="#c5d8e5"
              animate={animate}
            />
            <CloudDeck
              y={-23}
              size={1900}
              scale={0.024}
              speed={1.45}
              opacity={0.28}
              octaves={Math.max(3, cloudOctaves - 1)}
              seed={[23.4, 11.8]}
              sunColor="#fffdf8"
              shadowColor="#bccfde"
              hazeColor="#cbdce8"
              animate={animate}
            />

            <TrackingCamera animate={animate} reducedMotion={reducedMotion} />
            <SceneReady onReady={handleReady} />
          </Suspense>
        </Canvas>

        <div
          data-testid="flight-scene-loading"
          aria-hidden
          className={`pointer-events-none absolute inset-0 flex items-center justify-center bg-[#12365d] transition-opacity duration-700 ${
            ready ? "opacity-0" : "opacity-100"
          }`}
        >
          <div className="h-8 w-8 animate-spin rounded-full border-2 border-sky-100/30 border-t-sky-100" />
        </div>
      </div>
    </FlightSceneErrorBoundary>
  );
}
