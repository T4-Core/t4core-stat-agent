// [NEW 12-08] 차트를 넘길 때 옆으로 미끄러지는 효과 (화면 움직임 4단계)
// 보던 차트는 잠깐 남겨 두었다가 반대쪽으로 밀려 나가고, 새 차트가 들어옵니다. 다음 차트 = 오른쪽에서, 이전 차트 = 왼쪽에서
// 보던 차트를 새로 그리지 않고 그대로 밀어내도록, 차트마다 key 를 붙여 한 목록 안에서 '나가는 중'으로만 바꿉니다.
// 움직임은 styles/motion.css 의 chart-slide 가 맡습니다.
import { useEffect, useLayoutEffect, useRef, useState, type CSSProperties, type ReactNode } from 'react';

/** 밀려 나가는 차트를 남겨 두는 시간(ms): motion.css 의 0.4초 + 여유 */
const LEAVE_MS = 600;

type Props = {
  /** 차트마다 다른 값 (차트 id) */
  slideKey: string;
  /** 지금 차트의 순서: 커지면 다음(오른쪽에서 들어옴), 작아지면 이전(왼쪽에서 들어옴) */
  index: number;
  children: ReactNode;
};
type Leaving = { key: string; node: ReactNode; dir: number };

export function ChartSlide({ slideKey, index, children }: Props) {
  const [shown, setShown] = useState({ key: slideKey, index, dir: 0 });
  const [leaving, setLeaving] = useState<Leaving[]>([]);
  // 마지막으로 화면에 그린 차트의 모습 (넘길 때 이것을 그대로 밀어냅니다)
  const lastNode = useRef<ReactNode>(children);

  // 차트가 바뀌면: 보던 차트를 '나가는 중'에 넣고 새 차트가 들어오게 합니다. ('동작 줄이기'를 켰으면 바로 바꿈)
  if (shown.key !== slideKey) {
    const dir = index >= shown.index ? 1 : -1;
    const reduce = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    const previous = { key: shown.key, node: lastNode.current, dir };
    setLeaving((list) => (reduce ? [] : [...list.filter((item) => item.key !== slideKey && item.key !== previous.key), previous]));
    setShown({ key: slideKey, index, dir: reduce ? 0 : dir });
  }

  useLayoutEffect(() => {
    lastNode.current = children;
  });

  // 다 밀려 나간 차트는 치웁니다.
  useEffect(() => {
    if (leaving.length === 0) return;
    const timer = window.setTimeout(() => setLeaving([]), LEAVE_MS);
    return () => window.clearTimeout(timer);
  }, [leaving]);

  const items = [...leaving.map((item) => ({ ...item, out: true })), { key: shown.key, node: children, dir: shown.dir, out: false }];
  return (
    <div className={leaving.length > 0 ? 'chart-slide sliding' : 'chart-slide'}>
      {items.map((item) => (
        <div
          key={item.key}
          className={item.out ? 'chart-slide-item leave' : item.dir ? 'chart-slide-item come' : 'chart-slide-item'}
          style={{ '--slide-dir': item.dir } as CSSProperties}
          aria-hidden={item.out || undefined}
        >
          {item.node}
        </div>
      ))}
    </div>
  );
}
