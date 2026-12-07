// [NEW] 멀티턴 전송 중 턴: 생성 중 화면(GeneratingPage)과 같은 나무늘보·생각 풍선·4단계 진행 카드 (KOS-70)
// 단일 턴 화면은 시간 기준으로 단계를 넘기지만, 대화 API 는 서버 진행 정보를 주므로 실제 단계로 넘긴다
import active from '../../assets/figma/step-active.svg';
import check from '../../assets/figma/step-check.svg';
import pending from '../../assets/figma/step-pending.svg';
import type { ProgressStep } from '../../api/conversation';
import { Character } from '../../character';
import { ThinkingBubble } from '../../character/ThinkingBubble';

const STEPS = ['질문 이해하기', '알맞은 통계표 찾기', '데이터 불러오기', '차트와 답변 만들기'];
const TITLES = ['질문을 이해하고 있어요…', '알맞은 통계표를 찾고 있어요…', '통계표에서 숫자를 찾고 있어요…', '차트와 답변을 만들고 있어요…'];
// 서버 단계 키(backend/agent/conversation/progress.py LABELS) → 화면 4단계. 모르는 키는 단계를 올리지 않는다
const STAGE_OF: Record<string, number> = {
  classify: 0, analyze: 0, search: 1, chart_decision: 2, module3: 2, module5: 3, module6: 3, qa: 3, commit: 3,
};

export function stageOf(steps: ProgressStep[]) {
  return steps.reduce((stage, s) => Math.max(stage, STAGE_OF[s.key] ?? 0), 0);
}

export function GeneratingTurn({ steps }: { steps: ProgressStep[] }) {
  const step = stageOf(steps);
  return (
    <div className="chat-generating">
      <div className="chat-generating-sloth">
        <Character size="M" motion="thinking" />
        <ThinkingBubble className="chat-generating-bubble" step={step} />
      </div>
      <div className="chat-generating-body">
        <h2 className="chat-generating-title" aria-live="polite">{TITLES[step]}</h2>
        <ol className="progress-card chat-progress-card">
          {STEPS.map((label, index) => {
            const state = index < step ? 'done' : index === step ? 'active' : 'pending';
            return (
              <li className={`progress-step ${state}`} key={label} aria-current={state === 'active' ? 'step' : undefined}>
                {state === 'done' ? <span className="step-check"><img src={check} alt="" width={13} height={13} /></span> : <img src={state === 'active' ? active : pending} alt="" width={24} height={24} />}
                <span className="step-label">{label}</span>
              </li>
            );
          })}
        </ol>
      </div>
    </div>
  );
}
