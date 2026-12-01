// 차트 팻말을 "짠!" 하고 들어 보이는 나무늘보 3D (원본: public/character/sloth-chart.html)
// 답변 결과 화면에서 씁니다. 모델은 타이핑·인사와 같은 기본 나무늘보입니다.
// 공통 부분(모델·뼈대·장면·정리)은 slothRig.ts 에 있고, 여기에는 팻말 소품과 동작만 있습니다.
import * as THREE from 'three';
import { useSloth, type ArmBone, type Rig, type SlothMotion } from './slothRig';

// ── 모션: 팻말 번쩍 들기(막대가 자람) → 살랑살랑 흔들며 끄덕끄덕 → 살짝 내렸다가 반복 ──
// 팔이 짧아 머리 위로는 못 들고, 얼굴을 가리지 않도록 턱 아래 가슴 앞에서 듭니다.
const CYCLE = 4.0;
const POP_END = 0.55, HOLD_END = 3.4;
const GRIP_UP = [0.3, -0.14, 0.45]; // 들었을 때 손 위치(모델 좌표, x 부호는 팔마다 자동)
const GRIP_DOWN = [0.3, -0.34, 0.45]; // 내렸을 때 손 위치
const POLE = [1, -0.6, -0.5]; // 팔꿈치가 향할 방향(바깥 아래 뒤)
const BAR_HEIGHTS = [0.12, 0.2, 0.16, 0.26]; // 팻말 위 막대 높이
const BAR_COLORS = ['#a9d8c8', '#7ba39d', '#a9d8c8', '#4e7a6e'];

const clamp01 = (t: number) => Math.min(Math.max(t, 0), 1);
const ease = (t: number) => t * t * (3 - 2 * t);
const easeBack = (t: number) => { const c = 1.9; return 1 + (c + 1) * (t - 1) ** 3 + c * (t - 1) ** 2; }; // 살짝 튕기며 도착
const qInv = new THREE.Quaternion();
const dir = new THREE.Vector3(), local = new THREE.Vector3();
const target = new THREE.Vector3(), pole = new THREE.Vector3(), elbow = new THREE.Vector3();
const n = new THREE.Vector3(), b = new THREE.Vector3(), goal = new THREE.Vector3();
const pawL = new THREE.Vector3(), pawR = new THREE.Vector3();

function roundedRect(w: number, h: number, r: number) {
  const s = new THREE.Shape();
  s.moveTo(-w / 2 + r, -h / 2);
  s.lineTo(w / 2 - r, -h / 2); s.quadraticCurveTo(w / 2, -h / 2, w / 2, -h / 2 + r);
  s.lineTo(w / 2, h / 2 - r); s.quadraticCurveTo(w / 2, h / 2, w / 2 - r, h / 2);
  s.lineTo(-w / 2 + r, h / 2); s.quadraticCurveTo(-w / 2, h / 2, -w / 2, h / 2 - r);
  s.lineTo(-w / 2, -h / 2 + r); s.quadraticCurveTo(-w / 2, -h / 2, -w / 2 + r, -h / 2);
  return s;
}

// 차트 팻말: 원점 = 팻말 윗변 가운데(손이 잡는 곳), 앞면이 +Z
function buildChartBoard() {
  const group = new THREE.Group();
  const W = 0.62, H = 0.38, R = 0.05;
  const frame = new THREE.Mesh(
    new THREE.ExtrudeGeometry(roundedRect(W, H, R), { depth: 0.03, bevelEnabled: true, bevelSize: 0.008, bevelThickness: 0.008, bevelSegments: 2 }),
    new THREE.MeshStandardMaterial({ color: '#7ba39d', roughness: 0.55 }));
  frame.position.set(0, -H / 2, -0.03);
  const face = new THREE.Mesh(new THREE.ShapeGeometry(roundedRect(W - 0.05, H - 0.05, R * 0.7)),
    new THREE.MeshStandardMaterial({ color: '#fbfcfa', roughness: 0.7 }));
  face.position.set(0, -H / 2, 0.009);
  // 바닥선과 막대
  const base = new THREE.Mesh(new THREE.BoxGeometry(W - 0.14, 0.008, 0.004), new THREE.MeshStandardMaterial({ color: '#c9d6d2' }));
  base.position.set(0, -H + 0.07, 0.012);
  group.add(frame, face, base);
  const bars = BAR_HEIGHTS.map((h, i) => {
    const geometry = new THREE.BoxGeometry(0.075, 1, 0.012);
    geometry.translate(0, 0.5, 0); // 바닥에서 위로 자라도록 기준점을 아래로
    const bar = new THREE.Mesh(geometry, new THREE.MeshStandardMaterial({ color: BAR_COLORS[i], roughness: 0.5 }));
    bar.position.set(-0.165 + i * 0.11, -H + 0.074, 0.016);
    bar.userData.h = h;
    group.add(bar);
    return bar;
  });
  group.userData.bars = bars;
  group.traverse((o) => { if (o instanceof THREE.Mesh) o.castShadow = true; });
  return group;
}

// 아래팔이 방향 world 를 가리키도록 팔꿈치 회전을 계산합니다.
function aimFore(arm: ArmBone, world: THREE.Vector3) {
  qInv.copy(arm.upper.quaternion).invert();
  local.copy(world).applyQuaternion(qInv);
  arm.fore.quaternion.setFromUnitVectors(arm.foreDir, local.normalize());
}

// 손이 목표 위치에 오도록 위팔·아래팔 각도를 정합니다(두 관절 IK). 닿지 않으면 그 방향으로 쭉 뻗습니다.
function reach(arm: ArmBone, to: THREE.Vector3) {
  const L1 = arm.elbow.distanceTo(arm.shoulder);
  const L2 = arm.paw.distanceTo(arm.elbow);
  n.subVectors(to, arm.shoulder);
  const d = Math.min(Math.max(n.length(), Math.abs(L1 - L2) + 1e-3), L1 + L2 - 1e-3);
  n.normalize();
  pole.set(arm.s * POLE[0], POLE[1], POLE[2]);
  b.copy(pole).addScaledVector(n, -pole.dot(n)).normalize();
  const a = Math.acos(Math.min(Math.max((L1 * L1 + d * d - L2 * L2) / (2 * L1 * d), -1), 1));
  elbow.copy(arm.shoulder).addScaledVector(n, L1 * Math.cos(a)).addScaledVector(b, L1 * Math.sin(a));
  arm.upper.quaternion.setFromUnitVectors(arm.upperDir, dir.subVectors(elbow, arm.shoulder).normalize());
  target.copy(arm.shoulder).addScaledVector(n, d);
  aimFore(arm, dir.subVectors(target, elbow).normalize());
}

// 손(뼈 기준) 위치를 몸 좌표로
function pawIn(body: THREE.Object3D, arm: ArmBone, out: THREE.Vector3) {
  out.copy(arm.paw).sub(arm.elbow);
  arm.fore.localToWorld(out);
  return body.worldToLocal(out);
}

function pose(rig: Rig, time: number) {
  const t = time % CYCLE;
  // 들기 정도: 번쩍(튕김) → 유지 → 살짝 내림
  const lift = t < POP_END ? easeBack(t / POP_END)
    : t < HOLD_END ? 1
      : 1 - ease(clamp01((t - HOLD_END) / (CYCLE - HOLD_END)));
  const hold = t >= POP_END && t < HOLD_END ? 1 : 0;
  const sway = Math.sin((t - POP_END) * 2 * Math.PI / 1.4) * hold; // 좌우로 살랑

  for (const arm of rig.armBones) {
    goal.set(
      arm.s * THREE.MathUtils.lerp(GRIP_DOWN[0], GRIP_UP[0], lift) + 0.03 * sway,
      THREE.MathUtils.lerp(GRIP_DOWN[1], GRIP_UP[1], lift) + 0.02 * sway * arm.s,
      THREE.MathUtils.lerp(GRIP_DOWN[2], GRIP_UP[2], lift));
    reach(arm, goal);
  }

  // 고개: 뿌듯하게 끄덕끄덕 + 팻말 따라 살짝 갸웃
  const h = rig.headBone.rotation;
  h.x = -0.04 + 0.05 * Math.sin(time * 2 * Math.PI / 0.7) * hold - 0.2 * Math.max(0, lift - 1);
  h.z = -0.05 * sway;
  h.y = 0.04 * Math.sin(time * 2 * Math.PI / 5);
  // 몸: "짠!" 할 때 들썩 + 호흡
  const breath = Math.sin(time * 2 * Math.PI / 3.6) * 0.006;
  const hop = t < POP_END ? Math.sin(t / POP_END * Math.PI) : 0;
  rig.root.scale.set(1 - breath * 0.5, 1 + breath + 0.025 * hop, 1);

  // 팻말: 두 손 사이 가운데에 두고, 두 손 높이 차이만큼 기울임 (뼈를 움직인 뒤 위치를 다시 계산)
  const body = rig.skinned.parent;
  const board = body?.userData.board as THREE.Group | undefined;
  if (!body || !board) return;
  body.updateMatrixWorld(true);
  const left = rig.armBones.find((a) => a.s < 0)!, right = rig.armBones.find((a) => a.s > 0)!;
  pawIn(body, left, pawL);
  pawIn(body, right, pawR);
  board.position.copy(pawL).add(pawR).multiplyScalar(0.5);
  board.position.y += 0.03; // 손이 윗변을 잡은 것처럼
  board.position.z += 0.04; // 손 바로 앞
  board.rotation.set(-0.12, 0, Math.atan2(pawR.y - pawL.y, pawR.x - pawL.x));

  // 막대: 번쩍 들 때 차례로 쑥쑥 자라고, 내릴 때 줄어듦
  (board.userData.bars as THREE.Mesh[]).forEach((bar, i) => {
    const grow = t < HOLD_END ? ease(clamp01((t - 0.25 - i * 0.12) / 0.35)) : 1 - ease(clamp01((t - HOLD_END) / 0.4));
    bar.scale.y = Math.max(0.001, (bar.userData.h as number) * grow);
  });
}

const CHART: SlothMotion = {
  camera: [0.1, 1.55, 4.7],
  target: [0, 0.9, 0],
  turnY: 0, // 팻말이 정면을 보도록
  elbowBlend: 0.04, // 팔꿈치를 굽히므로 넓게 섞어 주름을 줄입니다.
  speed: 0.5, // 결과를 읽는 화면이라 원본의 "더 느리게"(0.65)보다 더 천천히
  reducedTime: 2.0, // 동작 줄이기: 팻말을 든 정지 자세
  decorate: (body) => {
    const board = buildChartBoard();
    body.userData.board = board;
    body.add(board);
  },
  pose,
};

type Props = { width: number; height: number; className?: string };

export function SlothChart({ width, height, className }: Props) {
  const stageRef = useSloth(CHART);
  return <div ref={stageRef} className={className} style={{ width, height }} aria-hidden="true" />;
}
