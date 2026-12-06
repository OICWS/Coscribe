import { useId, useState, type ReactNode } from "react";
import { decimal, Metrics, Presets, Slider } from "./InteractiveControls";
import { numberSetting, type Settings } from "./interactiveData";

type Matrix = [number, number, number, number];
type Vector = [number, number];

const radians = (degrees: number) => degrees * Math.PI / 180;
const rotation = (degrees: number): Matrix => {
  const angle = radians(degrees);
  return [Math.cos(angle), -Math.sin(angle), Math.sin(angle), Math.cos(angle)];
};
const transforms: Record<string, Matrix> = {
  Identity: [1, 0, 0, 1],
  "Rotate 45°": rotation(45),
  Stretch: [2, 0, 0, 0.65],
  Shear: [1, 1, 0, 1],
  Reflect: [-1, 0, 0, 1],
  Flatten: [1, 0, 0, 0],
};
const eigenMatrices: Record<string, Matrix> = {
  Symmetric: [1.4, 0.7, 0.7, 1.4],
  Stretch: [2, 0, 0, 0.65],
  Shear: [1, 1, 0, 1],
  Rotation: rotation(45),
};
const coefficients = ["a", "b", "c", "d"] as const;
const center = { x: 320, y: 130 };
const unit = 30;
const point = ([x, y]: Vector) => [center.x + x * unit, center.y - y * unit] as const;
const multiply = ([a, b, c, d]: Matrix, [x, y]: Vector): Vector => [a * x + b * y, c * x + d * y];

function Plane({ label, children }: { label: string; children: ReactNode }) {
  const grid = useId();
  return <svg className="visual-plane" viewBox="0 0 640 260" role="img" aria-label={label}>
    <defs><pattern id={grid} width={unit} height={unit} x={center.x} y={center.y} patternUnits="userSpaceOnUse">
      <path d={`M ${unit} 0 H 0 V ${unit}`} fill="none" className="visual-grid-line" />
    </pattern></defs>
    <rect width="640" height="260" fill={`url(#${grid})`} />
    <path d={`M 0 ${center.y} H 640 M ${center.x} 0 V 260`} className="visual-axis" />
    {children}
  </svg>;
}

function Arrow({ vector, secondary = false }: { vector: Vector; secondary?: boolean }) {
  const [x, y] = point(vector);
  return <g className={secondary ? "visual-secondary" : "visual-primary"}>
    <line x1={center.x} y1={center.y} x2={x} y2={y} stroke="currentColor" strokeWidth="3" />
    <circle cx={x} cy={y} r="4.5" fill="currentColor" />
  </g>;
}

function MatrixTransform({ settings }: { settings: Settings }) {
  const [matrix, setMatrix] = useState<Matrix>(() => [
    numberSetting(settings, "a", 1, -2, 2), numberSetting(settings, "b", 0, -2, 2),
    numberSetting(settings, "c", 0, -2, 2), numberSetting(settings, "d", 1, -2, 2),
  ]);
  const square: Vector[] = [[0, 0], [1, 0], [1, 1], [0, 1]];
  const polygon = (transform: Matrix) => square.map((v) => point(multiply(transform, v)).join(",")).join(" ");
  const [a, b, c, d] = matrix;
  const determinant = a * d - b * c;
  return <div className="visual-stack">
    <Presets values={Object.keys(transforms).map((value) => ({ value, label: value }))} onSelect={(preset) => setMatrix(transforms[preset])} />
    <Plane label="Original and transformed unit squares">
      <polygon points={polygon(transforms.Identity)} fill="none" className="visual-reference" />
      <polygon points={polygon(matrix)} className="visual-region" />
      <Arrow vector={[a, c]} /><Arrow vector={[b, d]} secondary />
    </Plane>
    <div className="visual-split-controls">
      {coefficients.map((name, i) => <Slider key={name} label={name} value={Math.round(matrix[i] * 100) / 100}
        min={-2} max={2} step={0.01} onChange={(value) => {
          setMatrix((previous) => {
            const next: Matrix = [...previous];
            next[i] = value;
            return next;
          });
        }} />)}
    </div>
    <Metrics entries={[["Determinant", decimal(determinant)], ["Area multiplier", decimal(Math.abs(determinant))]]} />
  </div>;
}

function Eigenvector({ settings }: { settings: Settings }) {
  const [preset, setPreset] = useState("Symmetric");
  const [angle, setAngle] = useState(Math.round(numberSetting(settings, "angle", 45, 0, 360)));
  const v: Vector = [Math.cos(radians(angle)), Math.sin(radians(angle))];
  const av = multiply(eigenMatrices[preset], v);
  const length = Math.hypot(...av);
  const factor = av[0] * v[0] + av[1] * v[1];
  const cross = av[0] * v[1] - av[1] * v[0];
  const eigen = Math.abs(cross) <= 1e-9;
  const difference = length > 1e-9 ? Math.acos(Math.max(-1, Math.min(1, factor / length))) * 180 / Math.PI : 0;
  return <div className="visual-stack">
    <Presets values={Object.keys(eigenMatrices).map((value) => ({ value, label: value }))} selected={preset} onSelect={setPreset} />
    <Plane label="Input vector v and transformed vector Av">
      <circle cx={center.x} cy={center.y} r={unit} fill="none" className="visual-reference" />
      <Arrow vector={av} secondary /><Arrow vector={v} />
    </Plane>
    <Slider label="Direction of v" value={angle} min={0} max={360} unit="°" onChange={setAngle} />
    <div className="visual-key"><span className="visual-primary">● v</span><span className="visual-secondary">● Av</span></div>
    <p className="visual-note">{eigen
      ? `v is an eigenvector with eigenvalue ${decimal(factor)}.`
      : `Av is ${decimal(difference, 1)}° away from v, so v is not an eigenvector.`}</p>
  </div>;
}

function Trajectory({ settings }: { settings: Settings }) {
  const [angle, setAngle] = useState(Math.round(numberSetting(settings, "angle", 30, 0, 90)));
  const speed = numberSetting(settings, "speed", 20, 1, 50);
  const gravity = 9.81;
  const vx = speed * Math.cos(radians(angle));
  const vy = speed * Math.sin(radians(angle));
  const duration = 2 * vy / gravity;
  const distance = vx * duration;
  const maximumRange = speed ** 2 / gravity;
  const line = (horizontal: number, vertical: number) => Array.from({ length: 61 }, (_, i) => {
    const time = 2 * vertical / gravity * i / 60;
    const x = horizontal * time;
    const y = vertical * time - gravity * time ** 2 / 2;
    return `${32 + 576 * x / maximumRange},${224 - 400 * y / maximumRange}`;
  }).join(" ");
  return <div className="visual-stack">
    <svg className="visual-plane" viewBox="0 0 640 252" role="img" aria-label="Ideal projectile trajectory with 45 degree reference">
      <line x1="24" y1="224" x2="620" y2="224" className="visual-axis" />
      <polyline points={line(speed / Math.SQRT2, speed / Math.SQRT2)} className="visual-reference" fill="none" />
      <polyline points={line(vx, vy)} className="visual-curve" />
      <circle cx={32 + 576 * distance / maximumRange} cy="224" r="4" className="visual-endpoint" />
    </svg>
    <div className="visual-actions">
      <Slider label="Launch angle" value={angle} min={0} max={90} unit="°" onChange={setAngle} />
      <button type="button" onClick={() => setAngle(90 - angle)}>Try complementary angle</button>
    </div>
    <Metrics entries={[
      ["Distance", `${decimal(distance, 1)} m`],
      ["Peak height", `${decimal(vy ** 2 / (2 * gravity), 1)} m`],
      ["Time in air", `${decimal(duration, 1)} s`],
    ]} />
    <p className="visual-note">Ideal trajectory · {decimal(speed)} m/s · no air resistance. Dashed line: 45°.</p>
  </div>;
}

export function GeometryVisual({ kind, settings }: { kind: string; settings: Settings }) {
  if (kind === "matrix") return <MatrixTransform settings={settings} />;
  if (kind === "eigenvector") return <Eigenvector settings={settings} />;
  if (kind === "trajectory") return <Trajectory settings={settings} />;
  return null;
}
