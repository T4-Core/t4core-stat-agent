// 메인 화면 캐릭터 주변에 떠다니는 작은 차트 카드 (만들 수 있는 차트 종류를 보여 주는 장식)
import type { ReactNode } from 'react';

const C1 = '#7BA39D';
const C2 = '#B8D1CC';
const C3 = '#3F6661';
const A = '#E9A57B';
const L = '#DCE9E6';

type Mini = { w: number; h: number; body: ReactNode };

const MINI: Record<string, Mini> = {
  line: {
    w: 40, h: 26, body: (
      <>
        <polyline points="3,21 11,15 18,18 26,8 37,4" fill="none" stroke={C1} strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round" />
        <circle cx="37" cy="4" r="2.4" fill={A} />
      </>
    ),
  },
  bar: {
    w: 34, h: 26, body: [[2, 10], [10, 16], [18, 12], [26, 23]].map(([x, h], i) => (
      <rect key={x} x={x} y={25 - h} width="6" height={h} rx="1.6" fill={i === 3 ? C1 : C2} />
    )),
  },
  donut: {
    w: 28, h: 28, body: (
      <>
        <circle cx="14" cy="14" r="9" fill="none" stroke={C2} strokeWidth="5.5" />
        <circle cx="14" cy="14" r="9" fill="none" stroke={C1} strokeWidth="5.5" strokeDasharray="30 56.5" transform="rotate(-90 14 14)" />
        <circle cx="14" cy="14" r="9" fill="none" stroke={A} strokeWidth="5.5" strokeDasharray="11 56.5" strokeDashoffset="-30" transform="rotate(-90 14 14)" />
      </>
    ),
  },
  pyramid: {
    w: 30, h: 26, body: (
      <>
        <line x1="15" y1="1" x2="15" y2="25" stroke={L} strokeWidth="1" />
        {[[2, 3, 4], [6.5, 6, 7], [11, 9, 8], [15.5, 11, 12], [20, 12, 10]].map(([y, w, w2]) => (
          <g key={y}>
            <rect x={14 - w} y={y} width={w} height="3" rx="1" fill={C1} />
            <rect x="16" y={y} width={w2} height="3" rx="1" fill={A} />
          </g>
        ))}
      </>
    ),
  },
  map: {
    w: 30, h: 28, body: ([[11, 6, C2], [18, 6, C1], [7.5, 12, C1], [14.5, 12, C3], [21.5, 12, C2], [11, 18, C2], [18, 18, C1], [14.5, 24, L]] as const).map(([x, y, c]) => (
      <path key={`${x}-${y}`} d={`M${x} ${y - 4}l3.5 2v4l-3.5 2l-3.5-2v-4z`} fill={c} />
    )),
  },
  stack: {
    w: 32, h: 26, body: [[2, 6, 6], [10, 9, 7], [18, 8, 10], [26, 12, 9]].map(([x, a, b]) => (
      <g key={x}>
        <rect x={x} y={25 - a} width="6" height={a} fill={C3} />
        <rect x={x} y={25 - a - b} width="6" height={b} rx="1.5" fill={C2} />
      </g>
    )),
  },
  bubble: {
    w: 32, h: 24, body: (
      <>
        <circle cx="8" cy="15" r="5" fill={C2} />
        <circle cx="19" cy="9" r="7" fill={C1} opacity=".85" />
        <circle cx="27" cy="18" r="3.5" fill={A} />
      </>
    ),
  },
  heat: {
    w: 30, h: 22, body: [L, C2, C1, C2, C2, C1, C3, C1, C1, C3, A, C2].map((c, i) => (
      <rect key={i} x={1 + (i % 4) * 7.4} y={1 + Math.floor(i / 4) * 7} width="6" height="6" rx="1.4" fill={c} />
    )),
  },
};

// 종류, 왼쪽, 위, 기울기, 크기 배율, 흐림(멀리 있는 느낌), 한 번 오르내리는 시간(초)
const CARDS: [string, number, number, number, number, number, number][] = [
  ['line', 500, 132, -8, 1, 1, 5.2],
  ['bar', 556, 238, 6, 0.9, 1, 4.6],
  ['donut', 438, 214, 0, 0.8, 0.75, 6],
  ['bubble', 372, 276, -4, 0.75, 0.75, 5.6],
  ['pyramid', 858, 108, 7, 0.9, 1, 4.8],
  ['map', 990, 168, -6, 0.95, 1, 5.4],
  ['stack', 958, 262, 5, 0.8, 0.8, 4.4],
  ['heat', 1062, 230, 4, 0.85, 0.85, 5.8],
];

const DOTS: [number, number, number, string][] = [
  [470, 182, 6, C2], [604, 150, 5, A], [944, 136, 6, C2], [1094, 150, 5, C1], [528, 292, 4, C1], [904, 296, 4, A],
];

/** className: [NEW 12-08] 메인 페이지에서만 등장 효과(enter-float)를 붙입니다. /chat 첫 화면은 붙이지 않습니다. */
export function FloatingCharts({ className }: { className?: string }) {
  return (
    <div className={className ? `float-charts ${className}` : 'float-charts'} aria-hidden="true">
      {CARDS.map(([kind, left, top, rot, k, opacity, sec], i) => {
        const { w, h, body } = MINI[kind];
        return (
          <div key={kind} className="float-slot" style={{ left, top, opacity, transform: `rotate(${rot}deg)` }}>
            <div
              className="float-card"
              style={{ width: Math.round((w + 20) * k), height: Math.round((h + 18) * k), animationDuration: `${sec}s`, animationDelay: `${-i * 0.7}s` }}
            >
              <svg width={Math.round(w * k)} height={Math.round(h * k)} viewBox={`0 0 ${w} ${h}`} fill="none">{body}</svg>
            </div>
          </div>
        );
      })}
      {DOTS.map(([left, top, size, background], i) => (
        <span key={i} className="float-dot" style={{ left, top, width: size, height: size, background, animationDelay: `${-i * 0.9}s` }} />
      ))}
    </div>
  );
}
