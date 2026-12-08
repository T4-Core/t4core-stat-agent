// [MOVED] pages/MainPage.tsx 의 첫 화면 본체 — 메인(/)과 멀티턴 첫 화면(/chat)이 함께 쓴다 (KOS-70)
// 제출 후 이동(단일 턴 실행 · 대화 API)과 아래 섹션(최근 질문)만 쓰는 쪽이 정한다
import { useState, type FormEvent, type ReactNode } from 'react';
import { USE_MOCK } from '../../api/client';
import bars from '../../assets/figma/bars.svg';
import bubble from '../../assets/figma/bubble.svg';
import calendarActive from '../../assets/figma/calendar-active.svg';
import calendar from '../../assets/figma/calendar.svg';
import chevron from '../../assets/figma/chevron-down.svg';
import pinActive from '../../assets/figma/pin-active.svg';
import pin from '../../assets/figma/pin.svg';
import send from '../../assets/figma/send-button.svg';
import userActive from '../../assets/figma/user-active.svg';
import user from '../../assets/figma/user.svg';
import { Character } from '../../character';
import { composeQuestion, EMPTY_FILTERS, formatRegion, formatTime, mergeConditions, tagsFromFilters } from '../../data/examples';
import type { Filters } from '../../data/types';
import { RegionPanel, TargetPanel, TimePanel } from '../FilterPanels';
import { FloatingCharts } from '../FloatingCharts';
import { TagChip } from '../Layout';

type PanelName = 'region' | 'time' | 'target' | null;

const RECOMMENDS = [
  { title: '1인 가구 수', desc: '인구총조사 · 가구원수별 가구', chartCount: 2 },
  { title: '1인 가구 비율', desc: '인구총조사 · 전체 일반가구 대비', chartCount: 3 },
  { title: '연령대별 1인 가구', desc: '인구총조사 · 성·연령별 1인 가구', chartCount: 4 },
];

/** question = 화면에 보일 질문, requestQuestion = 조건을 붙여 백엔드에 보낼 질문 */
export type HomeSubmit = { question: string; requestQuestion: string; tags: string[]; chartCount: number };

type ChipProps = {
  label: string;
  value: string;
  icon: string;
  activeIcon: string;
  onOpen: () => void;
  onClear: () => void;
};

function FilterChip({ label, value, icon, activeIcon, onOpen, onClear }: ChipProps) {
  if (value) {
    return (
      <span className="filter-chip active">
        <button type="button" className="chip-main" onClick={onOpen}>
          <img src={activeIcon} alt="" width={16} height={16} />
          <span>{value}</span>
        </button>
        <button type="button" className="chip-clear" aria-label={`${label} 선택 해제`} onClick={onClear}>×</button>
      </span>
    );
  }
  return (
    <button type="button" className="filter-chip" onClick={onOpen}>
      <img src={icon} alt="" width={16} height={16} />
      <b>{label}</b>
      <span>선택</span>
      <img src={chevron} alt="" width={13} height={13.5} />
    </button>
  );
}

type Props = {
  onSubmit: (input: HomeSubmit) => void;
  /** 추천 통계가 없을 때 입력창 아래에 둘 섹션 (메인: 최근 질문) */
  recent?: ReactNode;
  disabled?: boolean;
  /** [NEW 12-08] 화면 움직임(등장 효과 · 검색창 강조)을 켭니다 (styles/motion.css). 메인(/)만 켜고 /chat 첫 화면은 끈 채 그대로 둡니다. */
  animated?: boolean;
};

export function QuestionHome({ onSubmit, recent, disabled = false, animated = false }: Props) {
  // animated 일 때만 효과 클래스를 덧붙입니다.
  const fx = (name: string, effect: string) => (animated ? `${name} ${effect}` : name);
  const [question, setQuestion] = useState('');
  const [filters, setFilters] = useState<Filters>(EMPTY_FILTERS);
  const [panel, setPanel] = useState<PanelName>(null);

  const regionText = formatRegion(filters);
  const timeText = formatTime(filters);
  const allSelected = Boolean(regionText && timeText && filters.target);
  const showRecommend = allSelected && panel === null;

  const start = (text: string, chartCount = 2) => {
    if (disabled) return;
    const finalQuestion = text.trim() || composeQuestion(filters);
    if (!finalQuestion) return;
    onSubmit({ question: finalQuestion, requestQuestion: mergeConditions(finalQuestion, filters), tags: tagsFromFilters(filters), chartCount });
  };

  const submit = (event: FormEvent) => {
    event.preventDefault();
    start(question);
  };

  const applyRegion = (patch: Partial<Filters>) => {
    setFilters((current) => ({ ...current, ...patch }));
    setPanel(filters.years.length > 0 ? null : 'time');
  };
  const applyTime = (patch: Partial<Filters>) => {
    setFilters((current) => ({ ...current, ...patch }));
    setPanel(filters.target ? null : 'target');
  };
  const applyTarget = (patch: Partial<Filters>) => {
    setFilters((current) => ({ ...current, ...patch }));
    setPanel(null);
  };

  const cancel = () => setPanel(null);
  const toggle = (name: Exclude<PanelName, null>) => setPanel((current) => (current === name ? null : name));
  const timeTag = timeText.replace('년', '');
  const recommends = USE_MOCK ? RECOMMENDS : [
    { title: `${filters.target} 수`, desc: '이 조건으로 바로 질문하기', chartCount: 2 },
    { title: `${filters.target} 비율`, desc: '이 조건으로 바로 질문하기', chartCount: 2 },
    { title: `연령대별 ${filters.target}`, desc: '이 조건으로 바로 질문하기', chartCount: 2 },
  ];

  return (
    <>
      <FloatingCharts className={animated ? 'enter-float' : undefined} />
      <Character className={fx('main-sloth', 'enter')} size="M" motion="wave" />
      <div className={fx('main-bubble', 'enter-pop')}>
        <img className="bubble-shape" src={bubble} alt="" />
        <p>안녕하세요!<br />무엇을 도와드릴까요?</p>
      </div>

      <div className="main-content">
        <h1 className={fx('main-title', 'enter')}>어떤 통계가 궁금하세요?</h1>
        <p className={fx('main-sub', 'enter')}>질문을 직접 적거나, 아래에서 지역·시점·대상을 골라 찾아보세요.</p>

        <form className={fx('composer', 'enter composer-lift')} onSubmit={submit}>
          <div className="composer-input">
            <input value={question} placeholder="무엇이든 물어보세요 예) 2020년 서울 1인 가구는 몇 가구야?" aria-label="통계 질문" onChange={(event) => setQuestion(event.target.value)} />
            <button type="submit" aria-label="질문 보내기" disabled={disabled}><img src={send} alt="" width={44} height={44} /></button>
          </div>
          <div className="composer-filters">
            <span className="filter-label">조건으로 찾기</span>
            <FilterChip label="지역" value={regionText} icon={pin} activeIcon={pinActive} onOpen={() => toggle('region')} onClear={() => setFilters((c) => ({ ...c, regions: [], district: '전체' }))} />
            <FilterChip label="시점" value={timeText} icon={calendar} activeIcon={calendarActive} onOpen={() => toggle('time')} onClear={() => setFilters((c) => ({ ...c, years: [] }))} />
            <FilterChip label="대상" value={filters.target} icon={user} activeIcon={userActive} onOpen={() => toggle('target')} onClear={() => setFilters((c) => ({ ...c, target: '' }))} />
            <span className="filter-spacer" />
            {allSelected && (
              <button type="button" className="filter-reset" onClick={() => { setFilters(EMPTY_FILTERS); setPanel(null); }}>초기화</button>
            )}
          </div>
        </form>

        {showRecommend ? (
          <section className={fx('recommend', 'enter')} aria-label="추천 통계">
            <div className="recommend-head">
              <span>이 조건으로 볼 수 있는 통계 3개</span>
              <span className="medium">하나를 고르거나, 위에 질문을 더 적어도 돼요</span>
            </div>
            {recommends.map((item) => (
              <button type="button" key={item.title} className="recommend-row" onClick={() => start(composeQuestion(filters, item.title), item.chartCount)}>
                <span className="icon-box"><img src={bars} alt="" width={18} height={18} /></span>
                <span className="recommend-text"><b>{item.title}</b><small>{item.desc}</small></span>
                <TagChip label={regionText} size="M" />
                <TagChip label={timeTag} size="M" />
                <span className="row-arrow large">›</span>
              </button>
            ))}
          </section>
        ) : recent}
      </div>

      {panel === 'region' && <RegionPanel filters={filters} onCancel={cancel} onApply={applyRegion} />}
      {panel === 'time' && <TimePanel filters={filters} onCancel={cancel} onApply={applyTime} />}
      {panel === 'target' && <TargetPanel filters={filters} onCancel={cancel} onApply={applyTarget} />}
    </>
  );
}
