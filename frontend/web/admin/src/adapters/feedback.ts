// 사람 피드백: 결과를 본 사람이 남기는 글과 '무엇이 문제였는지' 체크리스트
// 체크 항목은 코드(예: m6.duplicate)로 팀 DB에 저장하고, 화면 이름은 여기서 붙입니다.
// 항목을 바꿀 때 코드는 그대로 두세요. 코드를 바꾸면 예전에 남긴 체크가 '알 수 없는 항목'으로 보입니다.
import type { ModuleKey } from './issues';

export type Feedback = {
  note: string;
  checks: string[];
  /** 마지막으로 저장한 팀원 아이디와 시각 */
  updatedBy: string;
  updatedAt: string;
};

export type CheckGroup = { key: ModuleKey | 'etc'; label: string; items: { code: string; label: string }[] };

export const CHECK_GROUPS: CheckGroup[] = [
  {
    key: 'analysis',
    label: '질의 분석 · 질문 재작성',
    items: [
      { code: 'analysis.keyword_missing', label: '질문 재작성에서 키워드가 누락됨' },
      { code: 'analysis.slot_keyword_missing', label: '슬롯에 키워드가 누락됨' },
      { code: 'analysis.intent', label: '질문 의도를 잘못 이해함' },
      { code: 'analysis.slot', label: '시점 · 지역 · 대상을 잘못 해석함' },
      { code: 'analysis.clarify', label: '되묻기가 필요 없는데 했거나, 필요한데 안 함' },
    ],
  },
  {
    key: 'search',
    label: '검색 · View',
    items: [
      { code: 'search.wrong_view', label: '통계표를 잘못 찾아옴' },
      { code: 'search.view_build', label: '통계표는 맞으나 View를 잘못 만듦' },
      { code: 'search.rerank', label: 'View 리랭킹 순위가 적절하지 않음' },
      { code: 'search.missing_table', label: '정답 표가 검색 후보에 없음' },
      { code: 'search.selection', label: '표 선택(값 충돌) 판단이 이상함' },
    ],
  },
  {
    key: 'm2',
    label: '모듈 2 · 차트 계획',
    items: [
      { code: 'm2.unexpected_chart', label: '기대와 다른 차트를 그림' },
      { code: 'm2.chart_type', label: '차트 유형 판단이 적절하지 않음' },
      { code: 'm2.no_chart', label: '차트가 필요한데 계획하지 않음' },
    ],
  },
  {
    key: 'm3',
    label: '모듈 3 · 계산',
    items: [
      { code: 'm3.not_calculated', label: '값이 있으나 계산하지 못함' },
      { code: 'm3.filter', label: '필터링 문제 (행 · 항목을 잘못 고름)' },
      { code: 'm3.wrong_formula', label: '계산식을 잘못 가져옴' },
      { code: 'm3.unit', label: '단위 · 자릿수 처리가 틀림' },
    ],
  },
  {
    key: 'm5',
    label: '모듈 5 · 차트 그리기',
    items: [
      { code: 'm5.overlay_missing', label: 'overlay가 있으나 그리지 않음' },
      { code: 'm5.not_drawn', label: '그릴 수 있으나 못 그림' },
      { code: 'm5.looks_wrong', label: '축 · 범례 · 모양이 이상함' },
    ],
  },
  {
    key: 'm6',
    label: '모듈 6 · 답변 작성',
    items: [
      { code: 'm6.duplicate', label: '답변이 중복 작성됨' },
      { code: 'm6.inaccurate', label: '답변이 부정확함' },
      { code: 'm6.not_wanted', label: '사용자가 원하는 답변을 하지 않음' },
      { code: 'm6.wrong_evidence', label: '잘못된 근거를 제시함' },
      { code: 'm6.wrong_number', label: '수치가 정확하지 않음' },
    ],
  },
  {
    key: 'qa',
    label: 'QA 최종 검사',
    items: [
      { code: 'qa.false_alarm', label: '정상 결과를 막거나 경고함' },
      { code: 'qa.missed', label: '문제를 잡지 못함' },
    ],
  },
  {
    key: 'etc',
    label: '기타',
    items: [{ code: 'etc.other', label: '기타 (내용은 피드백 글에 적음)' }],
  },
];

const ITEM_BY_CODE = new Map(CHECK_GROUPS.flatMap((group) => group.items.map((item) => [item.code, { group, item }] as const)));

/** 항목 코드 → 모듈 이름과 항목 이름. 목록에 없는 예전 코드는 코드 그대로 보여줍니다. */
export function checkLabel(code: string) {
  const hit = ITEM_BY_CODE.get(code);
  return hit ? { group: hit.group.label, groupKey: hit.group.key, label: hit.item.label } : { group: '알 수 없는 항목', groupKey: 'etc' as const, label: code };
}

/** 체크한 항목을 모듈 순서대로 묶습니다. */
export function groupChecks(checks: string[]) {
  const picked = new Set(checks);
  const known = CHECK_GROUPS.map((group) => ({ group, items: group.items.filter((item) => picked.has(item.code)) })).filter((entry) => entry.items.length > 0);
  const unknown = checks.filter((code) => !ITEM_BY_CODE.has(code));
  return { known, unknown };
}

export const hasFeedback = (feedback: Feedback | null | undefined) => Boolean(feedback && (feedback.note.trim() || feedback.checks.length > 0));

/** 저장된 시각을 '12.01 14:03'처럼 줄여 씁니다. */
export function formatSavedAt(value: string) {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  const pad = (number: number) => String(number).padStart(2, '0');
  return `${date.getFullYear()}.${pad(date.getMonth() + 1)}.${pad(date.getDate())} ${pad(date.getHours())}:${pad(date.getMinutes())}`;
}

type Dict = Record<string, unknown>;

/** 팀 DB 한 줄(adm_run_feedback) → Feedback */
export function toFeedback(value: unknown): Feedback | null {
  const row = typeof value === 'object' && value !== null && !Array.isArray(value) ? value as Dict : null;
  if (!row) return null;
  const checks = Array.isArray(row.checks) ? row.checks.filter((item): item is string => typeof item === 'string') : [];
  const feedback = {
    note: typeof row.note === 'string' ? row.note : '',
    checks,
    updatedBy: typeof row.updated_by_login === 'string' ? row.updated_by_login : '',
    updatedAt: typeof row.updated_at === 'string' ? row.updated_at : '',
  };
  return hasFeedback(feedback) ? feedback : null;
}

// ── 통계 ──

export type CheckStats = {
  /** 피드백(글 또는 체크)을 남긴 실행 수 */
  reviewed: number;
  /** 체크를 하나 이상 한 실행 수 */
  checked: number;
  groups: { key: CheckGroup['key']; label: string; checks: number; runs: number }[];
  items: { code: string; group: string; groupKey: CheckGroup['key']; label: string; count: number }[];
};

/** 체크리스트 통계: 모듈별(체크 수 · 쿼리 수)과 항목별(체크한 쿼리 수). 실행 하나를 한 번씩 셉니다. */
export function checkStats(feedbacks: (Feedback | null | undefined)[]): CheckStats {
  const itemCount = new Map<string, number>();
  const groupRuns = new Map<string, number>();
  let reviewed = 0;
  let checked = 0;
  for (const feedback of feedbacks) {
    if (!hasFeedback(feedback) || !feedback) continue;
    reviewed += 1;
    const codes = [...new Set(feedback.checks)];
    if (codes.length > 0) checked += 1;
    const groupsHere = new Set<string>();
    for (const code of codes) {
      itemCount.set(code, (itemCount.get(code) ?? 0) + 1);
      groupsHere.add(checkLabel(code).groupKey);
    }
    for (const key of groupsHere) groupRuns.set(key, (groupRuns.get(key) ?? 0) + 1);
  }
  const groups = CHECK_GROUPS.map((group) => ({
    key: group.key,
    label: group.label,
    checks: group.items.reduce((total, item) => total + (itemCount.get(item.code) ?? 0), 0),
    runs: groupRuns.get(group.key) ?? 0,
  }));
  const items = [...itemCount.entries()]
    .map(([code, count]) => ({ code, count, ...checkLabel(code) }))
    .sort((a, b) => {
      const order = (key: string) => CHECK_GROUPS.findIndex((group) => group.key === key);
      return order(a.groupKey) - order(b.groupKey) || b.count - a.count;
    })
    .map(({ code, count, group, groupKey, label }) => ({ code, count, group, groupKey, label }));
  return { reviewed, checked, groups, items };
}
