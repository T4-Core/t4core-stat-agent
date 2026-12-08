// 1. Main: 질문 입력, 지역·시점·대상 선택, 최근 질문, 추천 통계
// [MOVED] 첫 화면 본체(입력창·조건 칩·추천·캐릭터)는 components/home/QuestionHome.tsx 로 옮겼다 (KOS-70) — 이 페이지는 단일 턴 실행과 최근 질문만 맡는다
import { useEffect, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { checkHealth, USE_MOCK } from '../api/client';
import { CONVERSATION_API } from '../api/conversation'; // [NEW] 멀티턴 바로가기 (KOS-63)
import clock from '../assets/figma/clock.svg';
import { QuestionHome, type HomeSubmit } from '../components/home/QuestionHome';
import { Frame } from '../components/Layout';
import { createRun, useRuns } from '../store/history';

export function MainPage() {
  const navigate = useNavigate();
  const runs = useRuns();
  const [backendDown, setBackendDown] = useState(false);

  useEffect(() => {
    if (USE_MOCK) return;
    let cancelled = false;
    void checkHealth().then((ok) => { if (!cancelled) setBackendDown(!ok); });
    return () => { cancelled = true; };
  }, []);

  const doneRuns = runs.filter((run) => run.status === 'done');
  const recent = [
    ...doneRuns.filter((run) => run.createdAt),
    ...['seed-2', 'seed-4'].flatMap((seedId) => doneRuns.filter((run) => run.id === seedId)),
  ].slice(0, 2);

  const start = ({ question, requestQuestion, tags, chartCount }: HomeSubmit) => {
    const run = createRun({ question, requestQuestion, tags, chartCount, needsSelection: question.includes('1인 가구') });
    navigate(`/generating/${run.id}`);
  };

  return (
    <Frame variant="main">
      {/* [NEW] 멀티턴 대화 페이지 바로가기 — VITE_CONVERSATION_API=true 일 때만 (KOS-63) */}
      {CONVERSATION_API && <Link className="chat-shortcut enter" to="/chat">대화형으로 묻기 ›</Link>}
      {backendDown && <p className="backend-alert enter" role="alert">백엔드에 연결하지 못했어요. FastAPI 서버가 켜져 있는지 확인해 주세요.</p>}
      {/* [CHANGED 12-08] animated: 메인 페이지에서만 등장 효과를 켭니다 (/chat 은 그대로) */}
      <QuestionHome animated onSubmit={start} recent={(
        <section className="recent enter" aria-label="최근 질문">
          <div className="recent-head">
            <span>최근에 물어본 질문</span>
            <Link to="/history">히스토리 전체 보기 ›</Link>
          </div>
          {recent.map((run) => (
            <Link className="recent-row" key={run.id} to={`/result/${run.id}`}>
              <img src={clock} alt="" width={18} height={18} />
              <span>{run.question}</span>
              <span className="row-arrow">›</span>
            </Link>
          ))}
        </section>
      )} />
    </Frame>
  );
}
