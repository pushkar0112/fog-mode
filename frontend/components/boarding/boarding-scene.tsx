"use client";

import { useEffect, useMemo, useRef } from "react";
import { Canvas, useFrame, useThree } from "@react-three/fiber";
import { OrbitControls } from "@react-three/drei";
import * as THREE from "three";
import type { BoardingBerth, BoardingLeg } from "@/types/api";

type ViewMode = "exterior" | "interior";
type OrbitControlsLike = { target: THREE.Vector3; update: () => void };

const VEHICLE_SPACING = 3.85;
const LEVEL_COLORS: Record<string, string> = {
  lower: "#5f8fd1",
  middle: "#40b6a5",
  upper: "#8873d8",
};

function textTexture(text: string, accent = "#f6b24a"): THREE.CanvasTexture | null {
  if (typeof document === "undefined") return null;
  const canvas = document.createElement("canvas");
  canvas.width = 1024;
  canvas.height = 160;
  const ctx = canvas.getContext("2d");
  if (!ctx) return null;
  ctx.clearRect(0, 0, canvas.width, canvas.height);
  ctx.fillStyle = "rgba(8, 18, 36, 0.88)";
  ctx.beginPath();
  ctx.roundRect(6, 12, 1012, 136, 36);
  ctx.fill();
  ctx.strokeStyle = accent;
  ctx.lineWidth = 5;
  ctx.stroke();
  ctx.fillStyle = "#f4f8ff";
  ctx.textAlign = "center";
  ctx.textBaseline = "middle";
  const fontFamily = "ui-monospace, SFMono-Regular, Menlo, monospace";
  let fontSize = 88;
  ctx.font = `700 ${fontSize}px ${fontFamily}`;
  const measured = ctx.measureText(text).width;
  if (measured > 940) {
    fontSize = Math.max(34, Math.floor((fontSize * 940) / measured));
    ctx.font = `700 ${fontSize}px ${fontFamily}`;
  }
  ctx.fillText(text, 512, 82);
  const texture = new THREE.CanvasTexture(canvas);
  texture.colorSpace = THREE.SRGBColorSpace;
  texture.needsUpdate = true;
  return texture;
}

function LabelSprite({
  text,
  position,
  accent = "#f6b24a",
  scale = [2.6, 0.4, 1],
}: {
  text: string;
  position: [number, number, number];
  accent?: string;
  scale?: [number, number, number];
}) {
  const texture = useMemo(() => textTexture(text, accent), [text, accent]);
  useEffect(() => () => texture?.dispose(), [texture]);
  if (!texture) return null;
  return (
    <sprite position={position} scale={scale} renderOrder={5}>
      <spriteMaterial map={texture} transparent depthTest={false} depthWrite={false} />
    </sprite>
  );
}

function Wheel({ position }: { position: [number, number, number] }) {
  return (
    <mesh position={position} rotation={[Math.PI / 2, 0, 0]}>
      <cylinderGeometry args={[0.24, 0.24, 0.14, 18]} />
      <meshStandardMaterial color="#0f172a" roughness={0.55} metalness={0.5} />
    </mesh>
  );
}

function Bogie({ x }: { x: number }) {
  return (
    <group position={[x, 0, 0]}>
      <mesh position={[0, 0.34, 0]}>
        <boxGeometry args={[1.25, 0.16, 1.02]} />
        <meshStandardMaterial color="#1d293d" roughness={0.7} metalness={0.3} />
      </mesh>
      {[-0.42, 0.42].map((dx) =>
        [-0.6, 0.6].map((dz) => (
          <Wheel key={`${dx}-${dz}`} position={[dx, 0.28, dz]} />
        )),
      )}
    </group>
  );
}

function Locomotive({ position }: { position: [number, number, number] }) {
  return (
    <group position={position}>
      <Bogie x={-1.05} />
      <Bogie x={1.05} />
      <mesh position={[0, 1.03, 0]}>
        <boxGeometry args={[1.9, 0.22, 1.36]} />
        <meshStandardMaterial color="#1b2435" roughness={0.8} />
      </mesh>
      <mesh position={[0.12, 1.42, 0]}>
        <boxGeometry args={[3.15, 1.3, 1.48]} />
        <meshStandardMaterial color="#c9483a" roughness={0.45} metalness={0.25} />
      </mesh>
      <mesh position={[0.32, 2.12, 0]}>
        <boxGeometry args={[2.7, 0.14, 1.34]} />
        <meshStandardMaterial color="#e8edf5" roughness={0.5} />
      </mesh>
      <mesh position={[1.78, 1.5, 0]}>
        <boxGeometry args={[0.26, 1.45, 1.4]} />
        <meshStandardMaterial color="#a8352a" roughness={0.45} metalness={0.25} />
      </mesh>
      <mesh position={[1.92, 1.72, 0]}>
        <boxGeometry args={[0.06, 0.48, 1.15]} />
        <meshStandardMaterial
          color="#7dd3fc"
          emissive="#38bdf8"
          emissiveIntensity={0.45}
          roughness={0.2}
        />
      </mesh>
      {[-0.38, 0.38].map((z) => (
        <mesh key={z} position={[1.94, 1.0, z]}>
          <sphereGeometry args={[0.075, 12, 12]} />
          <meshStandardMaterial color="#fff3c4" emissive="#ffd166" emissiveIntensity={1.5} />
        </mesh>
      ))}
      <mesh position={[-0.3, 2.26, 0]}>
        <boxGeometry args={[1.4, 0.06, 0.7]} />
        <meshStandardMaterial color="#d8dee9" />
      </mesh>
      {[-0.92, 0.32].map((x) => (
        <mesh key={x} position={[x, 2.46, 0]}>
          <boxGeometry args={[0.04, 0.36, 0.04]} />
          <meshStandardMaterial color="#cbd5e1" />
        </mesh>
      ))}
      <mesh position={[-0.3, 2.66, 0]}>
        <boxGeometry args={[1.3, 0.04, 0.04]} />
        <meshStandardMaterial color="#cbd5e1" />
      </mesh>
    </group>
  );
}

function Coach({
  position,
  label,
  supported,
  highlighted,
  travelClass,
}: {
  position: [number, number, number];
  label: string;
  supported: boolean;
  highlighted: boolean;
  travelClass: string | null;
}) {
  const bodyColor = highlighted
    ? "#eef4fc"
    : travelClass === "3A"
      ? "#c8d8ea"
      : travelClass === "2A"
        ? "#b7d6cb"
        : "#9ba9bb";
  const accent = highlighted ? "#f6b24a" : "#334a67";
  return (
    <group position={position}>
      <Bogie x={-1.0} />
      <Bogie x={1.0} />
      <mesh position={[0, 1.0, 0]}>
        <boxGeometry args={[3.1, 0.2, 1.28]} />
        <meshStandardMaterial color="#1b2435" roughness={0.8} />
      </mesh>
      <mesh position={[0, 1.42, 0]}>
        <boxGeometry args={[3.2, 1.14, 1.42]} />
        <meshStandardMaterial
          color={bodyColor}
          roughness={0.4}
          metalness={0.22}
          emissive={highlighted ? "#f6b24a" : "#000000"}
          emissiveIntensity={highlighted ? 0.22 : 0}
        />
      </mesh>
      <mesh position={[0, 2.03, 0]}>
        <boxGeometry args={[3.12, 0.12, 1.3]} />
        <meshStandardMaterial color="#e6edf6" roughness={0.55} />
      </mesh>
      {[-1.24, -0.74, -0.24, 0.26, 0.76, 1.24].map((x) =>
        supported ? (
          [-0.72, 0.72].map((z) => (
            <mesh key={`${x}-${z}`} position={[x, 1.56, z]}>
              <boxGeometry args={[0.34, 0.32, 0.03]} />
              <meshStandardMaterial
                color="#13243d"
                emissive={highlighted ? "#ffe1a3" : "#5aa7e8"}
                emissiveIntensity={highlighted ? 0.8 : 0.35}
                roughness={0.2}
              />
            </mesh>
          ))
        ) : (
          <mesh key={x} position={[x, 1.56, 0.72]}>
            <boxGeometry args={[0.34, 0.32, 0.03]} />
            <meshStandardMaterial color="#13243d" roughness={0.3} />
          </mesh>
        ),
      )}
      {[-1.44, 1.44].map((x) =>
        [-0.72, 0.72].map((z) => (
          <mesh key={`${x}-${z}`} position={[x, 1.26, z]}>
            <boxGeometry args={[0.16, 0.82, 0.035]} />
            <meshStandardMaterial
              color={highlighted ? "#f6b24a" : "#d97742"}
              emissive={highlighted ? "#f6b24a" : "#000000"}
              emissiveIntensity={highlighted ? 0.35 : 0}
              roughness={0.5}
            />
          </mesh>
        )),
      )}
      <mesh position={[0, 1.28, 0]}>
        <boxGeometry args={[3.26, 0.05, 1.34]} />
        <meshStandardMaterial color={accent} roughness={0.5} />
      </mesh>
      {highlighted ? (
        <mesh position={[0, 1.44, 0]} scale={[1.035, 1.07, 1.05]}>
          <boxGeometry args={[3.2, 1.14, 1.42]} />
          <meshBasicMaterial color="#f6b24a" transparent opacity={0.13} />
        </mesh>
      ) : null}
      <LabelSprite
        text={highlighted ? `${label} · YOUR COACH` : label}
        position={[0, 2.62, 0]}
        accent={highlighted ? "#f6b24a" : "#7aa7d9"}
        scale={highlighted ? [4.2, 0.66, 1] : [2.2, 0.34, 1]}
      />
    </group>
  );
}

function ExteriorTrain({
  leg,
  bookedCoach,
}: {
  leg: BoardingLeg;
  bookedCoach: string | null;
}) {
  const vehicles = leg.formation.vehicles;
  const count = vehicles.length;
  const bookedIndex = vehicles.findIndex(
    (vehicle) => vehicle.kind === "coach" && vehicle.label === bookedCoach,
  );
  const bookedX = bookedIndex >= 0 ? (bookedIndex - (count - 1) / 2) * VEHICLE_SPACING : 0;
  const glow = useRef<THREE.PointLight>(null);
  useFrame((state) => {
    if (glow.current) {
      glow.current.intensity = 2.2 + Math.sin(state.clock.elapsedTime * 2.2) * 0.6;
    }
  });
  return (
    <group>
      {/* Track and platform (illustrative only; no real stopping position claimed) */}
      <mesh position={[0, -0.34, 0]}>
        <boxGeometry args={[44, 0.18, 4.2]} />
        <meshStandardMaterial color="#111c2e" roughness={0.95} />
      </mesh>
      {[-0.56, 0.56].map((z) => (
        <mesh key={z} position={[0, -0.12, z]}>
          <boxGeometry args={[44, 0.1, 0.09]} />
          <meshStandardMaterial color="#7c8ea6" roughness={0.35} metalness={0.7} />
        </mesh>
      ))}
      {Array.from({ length: 28 }, (_, index) => -18 + index * 1.35).map((x) => (
        <mesh key={x} position={[x, -0.21, 0]}>
          <boxGeometry args={[0.28, 0.06, 1.9]} />
          <meshStandardMaterial color="#334155" roughness={0.9} />
        </mesh>
      ))}
      <mesh position={[0, -0.14, 3.25]}>
        <boxGeometry args={[44, 0.34, 3.6]} />
        <meshStandardMaterial color="#24324a" roughness={0.85} />
      </mesh>
      <mesh position={[0, 0.04, 1.78]}>
        <boxGeometry args={[44, 0.03, 0.22]} />
        <meshStandardMaterial
          color="#f6c453"
          emissive="#f6c453"
          emissiveIntensity={0.35}
          roughness={0.6}
        />
      </mesh>
      {/* Station canopy posts in the background */}
      {[-14, -7, 0, 7, 14].map((x) => (
        <group key={x} position={[x, 0, 4.5]}>
          <mesh position={[0, 1.6, 0]}>
            <boxGeometry args={[0.18, 3.2, 0.18]} />
            <meshStandardMaterial color="#314563" roughness={0.6} />
          </mesh>
          <mesh position={[0, 3.28, -1]}>
            <boxGeometry args={[0.2, 0.12, 3.2]} />
            <meshStandardMaterial color="#3a506f" roughness={0.6} />
          </mesh>
          <mesh position={[0, 3.12, -1]}>
            <sphereGeometry args={[0.12, 12, 12]} />
            <meshStandardMaterial color="#ffe7b3" emissive="#ffd28a" emissiveIntensity={1.1} />
          </mesh>
        </group>
      ))}

      <group>
        {vehicles.map((vehicle, index) => {
          const x = (index - (count - 1) / 2) * VEHICLE_SPACING;
          if (vehicle.kind === "locomotive") {
            return <Locomotive key={vehicle.id} position={[x, 0, 0]} />;
          }
          const highlighted = vehicle.label === bookedCoach;
          return (
            <Coach
              key={vehicle.id}
              position={[x, 0, 0]}
              label={vehicle.label}
              supported={vehicle.supported}
              highlighted={highlighted}
              travelClass={vehicle.travel_class}
            />
          );
        })}
        {bookedIndex >= 0 ? (
          <pointLight
            ref={glow}
            position={[bookedX, 2.2, 2.3]}
            distance={7}
            color="#ffc56b"
            intensity={2.2}
          />
        ) : null}
      </group>
    </group>
  );
}

function PathDots({
  points,
  reducedMotion,
}: {
  points: THREE.Vector3[];
  reducedMotion: boolean;
}) {
  const group = useRef<THREE.Group>(null);
  const lengths = useMemo(() => {
    const result: number[] = [];
    let total = 0;
    for (let i = 1; i < points.length; i += 1) {
      total += points[i].distanceTo(points[i - 1]);
      result.push(total);
    }
    return { segments: result, total };
  }, [points]);

  useFrame((state) => {
    if (!group.current || lengths.total === 0) return;
    const dots = group.current.children;
    dots.forEach((dot, index) => {
      const t = reducedMotion
        ? (index + 1) / (dots.length + 1)
        : ((state.clock.elapsedTime * 0.18 + index / dots.length) % 1);
      const distance = t * lengths.total;
      let segment = 1;
      while (segment < lengths.segments.length && distance > lengths.segments[segment]) {
        segment += 1;
      }
      const startLen = segment === 1 ? 0 : lengths.segments[segment - 2];
      const endLen = lengths.segments[segment - 1];
      const local = endLen === startLen ? 0 : (distance - startLen) / (endLen - startLen);
      dot.position.lerpVectors(points[segment - 1], points[segment], local);
      dot.position.y = 0.14;
    });
  });

  return (
    <group ref={group}>
      {Array.from({ length: 6 }, (_, index) => (
        <mesh key={index}>
          <sphereGeometry args={[0.09, 10, 10]} />
          <meshStandardMaterial color="#7df9ff" emissive="#38e8ff" emissiveIntensity={1.8} />
        </mesh>
      ))}
    </group>
  );
}

function PathLine({ points }: { points: THREE.Vector3[] }) {
  return (
    <group>
      {points.slice(1).map((point, index) => {
        const previous = points[index];
        const dx = point.x - previous.x;
        const dz = point.z - previous.z;
        const length = Math.hypot(dx, dz);
        const angle = -Math.atan2(dz, dx);
        return (
          <mesh
            key={index}
            position={[(point.x + previous.x) / 2, 0.09, (point.z + previous.z) / 2]}
            rotation={[0, angle, 0]}
          >
            <boxGeometry args={[length, 0.025, 0.095]} />
            <meshStandardMaterial
              color="#49e9ff"
              emissive="#22d3ee"
              emissiveIntensity={0.9}
              transparent
              opacity={0.75}
            />
          </mesh>
        );
      })}
    </group>
  );
}

function InteriorCutaway({
  leg,
  bookedBerth,
  reducedMotion,
}: {
  leg: BoardingLeg;
  bookedBerth: BoardingBerth | null;
  reducedMotion: boolean;
}) {
  const layout = leg.layout;
  const highlight = useRef<THREE.Mesh>(null);
  useFrame((state) => {
    if (highlight.current && !reducedMotion) {
      highlight.current.scale.setScalar(1 + Math.sin(state.clock.elapsedTime * 3) * 0.04);
    }
  });
  const pathPoints = useMemo(() => {
    if (!layout || !bookedBerth) return [];
    return [
      new THREE.Vector3(layout.door.x, 0.14, layout.door.z),
      new THREE.Vector3(layout.door.x + 0.5, 0.14, 0),
      new THREE.Vector3(bookedBerth.position.x, 0.14, 0),
      new THREE.Vector3(
        bookedBerth.position.x,
        0.14,
        bookedBerth.position.z * 0.72,
      ),
    ];
  }, [layout, bookedBerth]);

  if (!layout) return null;
  const dims = layout.coach_dimensions;
  const halfLength = dims.length / 2;
  const halfWidth = dims.width / 2;
  const height = dims.height;

  return (
    <group>
      {/* Floor and aisle */}
      <mesh position={[0, 0, 0]}>
        <boxGeometry args={[dims.length, 0.08, dims.width]} />
        <meshStandardMaterial color="#25364f" roughness={0.8} />
      </mesh>
      <mesh position={[0, 0.055, 0]}>
        <boxGeometry args={[dims.length - 1.4, 0.015, 0.56]} />
        <meshStandardMaterial color="#3a557a" roughness={0.6} />
      </mesh>
      {/* Back wall with illuminated windows */}
      <mesh position={[0, height / 2, -halfWidth - 0.04]}>
        <boxGeometry args={[dims.length, height, 0.08]} />
        <meshStandardMaterial color="#16263f" roughness={0.75} />
      </mesh>
      {[-5.25, -3.75, -2.25, -0.75, 0.75, 2.25, 3.75, 5.25].map((x) => (
        <mesh key={x} position={[x, 1.72, -halfWidth + 0.005]}>
          <boxGeometry args={[0.95, 0.62, 0.03]} />
          <meshStandardMaterial
            color="#0f1c2e"
            emissive="#4f8fd8"
            emissiveIntensity={0.35}
            roughness={0.2}
          />
        </mesh>
      ))}
      {/* Leave the roof open so the aisle and highlighted berth stay visible. */}
      {[-1, 1].map((side) => (
        <mesh key={side} position={[0, height, side * (halfWidth - 0.09)]}>
          <boxGeometry args={[dims.length, 0.06, 0.09]} />
          <meshStandardMaterial color="#fff0cc" emissive="#ffd69a" emissiveIntensity={0.7} />
        </mesh>
      ))}
      {Array.from({ length: 9 }, (_, i) => (i - 4) * 1.5).map((x) => (
        <group key={x} position={[x, 0, 0]}>
          {[-1, 1].map((side) => (
            <mesh key={side} position={[0, 1.17, side * 0.97]}>
              <cylinderGeometry args={[0.024, 0.024, 2.34, 8]} />
              <meshStandardMaterial color="#aac9dc" metalness={0.45} roughness={0.33} />
            </mesh>
          ))}
        </group>
      ))}
      {[-halfLength, halfLength].map((x) => (
        <mesh key={x} position={[x, height / 2, 0]}>
          <boxGeometry args={[0.09, height, dims.width]} />
          <meshStandardMaterial color="#1a2b44" roughness={0.8} />
        </mesh>
      ))}
      {/* Cutaway: near side wall removed except end posts and top rail */}
      {[-halfLength + 1.3, halfLength - 1.3].map((x) => (
        <mesh key={x} position={[x, height / 2, halfWidth]}>
          <boxGeometry args={[2.0, height, 0.07]} />
          <meshStandardMaterial color="#1a2b44" roughness={0.8} />
        </mesh>
      ))}
      <mesh position={[0, height - 0.12, halfWidth]}>
        <boxGeometry args={[dims.length, 0.24, 0.08]} />
        <meshStandardMaterial color="#203654" roughness={0.7} />
      </mesh>
      {/* Entrance door marker */}
      <mesh position={[layout.door.x - 0.12, 1.15, 0]}>
        <boxGeometry args={[0.1, 2.1, 1.0]} />
        <meshStandardMaterial color="#38bdf8" emissive="#38bdf8" emissiveIntensity={0.5} />
      </mesh>
      <LabelSprite
        text="ENTRANCE · ILLUSTRATIVE"
        position={[layout.door.x + 3.0, 2.38, 0.3]}
        accent="#38bdf8"
        scale={[2.6, 0.42, 1]}
      />

      {/* Berth slabs from the data-driven layout */}
      {layout.berths.map((berth) => {
        const isBooked = bookedBerth?.number === berth.number;
        const width = berth.kind === "bay" ? 0.64 : 0.44;
        return (
          <mesh
            key={berth.number}
            ref={isBooked ? highlight : undefined}
            position={[berth.position.x, berth.position.y, berth.position.z]}
          >
            <mesh position={[-0.43, 0.084, 0]}>
              <boxGeometry args={[0.23, 0.08, width * 0.78]} />
              <meshStandardMaterial color={isBooked ? "#fff0bd" : "#dbeafe"} />
            </mesh>
            {/* A low support rail at the aisle-facing edge of upper berths. */}
            {berth.level !== "lower" && (
              <group position={[0, 0, -Math.sign(berth.position.z) * width * 0.47]}>
                <mesh position={[0.13, 0.17, 0]} rotation={[0, 0, Math.PI / 2]}>
                  <cylinderGeometry args={[0.018, 0.018, 0.78, 8]} />
                  <meshStandardMaterial color="#aac9dc" metalness={0.45} roughness={0.33} />
                </mesh>
                {[-0.24, 0.5].map((x) => (
                  <mesh key={x} position={[x, 0.09, 0]}>
                    <cylinderGeometry args={[0.016, 0.016, 0.16, 8]} />
                    <meshStandardMaterial color="#aac9dc" metalness={0.45} roughness={0.33} />
                  </mesh>
                ))}
              </group>
            )}
            <boxGeometry args={[1.16, 0.085, width]} />
            <meshStandardMaterial
              color={isBooked ? "#f6b24a" : LEVEL_COLORS[berth.level]}
              emissive={isBooked ? "#f6b24a" : LEVEL_COLORS[berth.level]}
              emissiveIntensity={isBooked ? 1.0 : 0.16}
              roughness={0.55}
              metalness={0.1}
            />
          </mesh>
        );
      })}
      {bookedBerth ? (
        <>
          <LabelSprite
            text={`${leg.booking?.coach ?? ""} · BERTH ${bookedBerth.number} · ${bookedBerth.level.toUpperCase()}`}
            position={[
              bookedBerth.position.x,
              Math.min(height - 0.2, bookedBerth.position.y + 0.85),
              bookedBerth.position.z,
            ]}
            accent="#f6b24a"
            scale={[3.6, 0.56, 1]}
          />
          <pointLight
            position={[bookedBerth.position.x, bookedBerth.position.y + 0.5, 1.5]}
            color="#ffd48a"
            intensity={2.2}
            distance={5}
          />
          <PathLine points={pathPoints} />
          <PathDots points={pathPoints} reducedMotion={reducedMotion} />
        </>
      ) : (
        <LabelSprite
          text="NO BERTH SELECTED"
          position={[0, 2.5, 0]}
          accent="#7aa7d9"
          scale={[3.4, 0.72, 1]}
        />
      )}
      <LabelSprite
        text={bookedBerth ? `BAY ${bookedBerth.bay} · FOLLOW THE AISLE` : "ILLUSTRATIVE CUTAWAY"}
        position={[bookedBerth?.position.x ?? 0, height + 0.52, -0.75]}
        accent="#6f89ad"
        scale={[5.2, 0.8, 1]}
      />
    </group>
  );
}

function CameraRig({
  mode,
  focusSignal,
  bookedX,
  bookedBerth,
  reducedMotion,
}: {
  mode: ViewMode;
  focusSignal: number;
  bookedX: number;
  bookedBerth: BoardingBerth | null;
  reducedMotion: boolean;
}) {
  const controls = useThree((state) => state.controls) as unknown as OrbitControlsLike | null;
  const camera = useThree((state) => state.camera);
  const aspect = useThree((state) => state.size.width / Math.max(1,state.size.height));
  const desiredPosition = useMemo(() => {
    if (mode === "interior") {
      const x = bookedBerth?.position.x ?? 0;
      return new THREE.Vector3(x * 0.8 - 2.6, 5.4, Math.max(7.5, 10 / aspect));
    }
    if (focusSignal > 0) {
      return new THREE.Vector3(bookedX - 4.4, 3.6, 6.4);
    }
    return new THREE.Vector3(4, 10.5, Math.max(24, 51 / aspect));
  }, [mode, focusSignal, bookedX, bookedBerth, aspect]);
  const desiredTarget = useMemo(() => {
    if (mode === "interior") {
      const x = bookedBerth?.position.x ?? 0;
      return new THREE.Vector3(x * 0.65, 1.15, 0);
    }
    if (focusSignal > 0) {
      return new THREE.Vector3(bookedX, 1.15, 0);
    }
    return new THREE.Vector3(0, 0.5, 0);
  }, [mode, focusSignal, bookedX, bookedBerth]);
  const animation = useRef({
    active: true,
    elapsed: 0,
    fromPosition: new THREE.Vector3(),
    fromTarget: new THREE.Vector3(),
  });

  useEffect(() => {
    const state = animation.current;
    state.active = true;
    state.elapsed = reducedMotion ? 10 : 0;
    state.fromPosition.copy(camera.position);
    state.fromTarget.copy(controls?.target ?? new THREE.Vector3());
    if (reducedMotion && controls) {
      camera.position.copy(desiredPosition);
      controls.target.copy(desiredTarget);
      controls.update();
      state.active = false;
    }
  }, [mode, focusSignal, desiredPosition, desiredTarget, reducedMotion, camera, controls]);

  useFrame((_, delta) => {
    const state = animation.current;
    if (!state.active || !controls) return;
    state.elapsed += Math.min(delta, 0.05);
    const t = Math.min(1, state.elapsed / 1.1);
    const eased = t * t * (3 - 2 * t);
    camera.position.lerpVectors(state.fromPosition, desiredPosition, eased);
    controls.target.lerpVectors(state.fromTarget, desiredTarget, eased);
    controls.update();
    if (t >= 1) state.active = false;
  });

  return null;
}

export function BoardingScene({
  leg,
  mode,
  focusSignal,
  reducedMotion,
}: {
  leg: BoardingLeg;
  mode: ViewMode;
  focusSignal: number;
  reducedMotion: boolean;
}) {
  const bookedCoach = leg.booking?.coach ?? null;
  const bookedBerth = leg.booking?.berth ?? null;
  const vehicles = leg.formation.vehicles;
  const bookedIndex = vehicles.findIndex(
    (vehicle) => vehicle.kind === "coach" && vehicle.label === bookedCoach,
  );
  const bookedX =
    bookedIndex >= 0 ? (bookedIndex - (vehicles.length - 1) / 2) * VEHICLE_SPACING : 0;

  return (
    <Canvas
      data-testid="boarding-canvas"
      dpr={[1, 1.5]}
      camera={{ position: [4, 10.5, 50], fov: 46, near: 0.1, far: 180 }}
      gl={{ antialias: true, powerPreference: "high-performance" }}
      onCreated={({ gl }) => {
        gl.toneMapping = THREE.ACESFilmicToneMapping;
        gl.toneMappingExposure = 1.05;
      }}
    >
      <color attach="background" args={["#081326"]} />
      <fog attach="fog" args={["#081326", 52, 145]} />
      <ambientLight intensity={0.55} color="#bcd4ff" />
      <directionalLight position={[8, 14, 10]} intensity={1.5} color="#fff0d4" />
      <directionalLight position={[-10, 6, -8]} intensity={0.55} color="#7aa7ff" />
      <hemisphereLight args={["#9dc4ff", "#0a1220", 0.5]} />

      {mode === "exterior" ? (
        <ExteriorTrain leg={leg} bookedCoach={bookedCoach} />
      ) : (
        <InteriorCutaway
          leg={leg}
          bookedBerth={bookedBerth}
          reducedMotion={reducedMotion}
        />
      )}

      <CameraRig
        mode={mode}
        focusSignal={focusSignal}
        bookedX={bookedX}
        bookedBerth={bookedBerth}
        reducedMotion={reducedMotion}
      />
      <OrbitControls
        makeDefault
        enableDamping
        dampingFactor={0.08}
        minDistance={mode === "interior" ? 3 : 4}
        maxDistance={mode === "interior" ? 22 : 112}
        maxPolarAngle={Math.PI / 2.08}
        target={[0, 1.2, 0]}
      />
    </Canvas>
  );
}

export default BoardingScene;
