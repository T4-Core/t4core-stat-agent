// 기대값(정답)과 실제 실행 결과를 비교해 채점합니다.
// 기대값은 쿼리 테스트에서 불러온 파일(admin_questions.csv · coverage_testset.jsonl 형식)에서 옵니다.
// 백엔드 응답(/chat)에 이미 있는 값만 읽으며 HCX를 부르지 않습니다.
import type { RunOutcome } from '../runner/protocol';

/** 정답의 지역 · 시점 · 항목 (어려운 문항에만 있음) */
export type ExpectedBinding = { region?: string; period?: string; item?: string };

/** 물음 하나의 기대값. 두 가지를 묻는 질문은 물음마다 하나씩 있습니다. */
export type ExpectedPart = {
  /** 정답 숫자 원문 (예: "40명", "-2.0%"). 선택지를 내야 하는 문항처럼 숫자가 없으면 null */
  value: string | null;
  /** 정답 통계표 후보. 이 중 하나만 쓰면 맞습니다. */
  tables: string[];
  /** 모범 답변 또는 참고 메모 */
  reference: string;
  binding: ExpectedBinding | null;
};

export type Expected = {
  /** 문항 id (예: SG-456ab73620b5-P) */
  id: string;
  /** 문항 유형 (예: LOOKUP, HARD_vague) */
  type: string;
  /** 기대 동작: answer(답변) · needs_selection(선택지 제시) */
  expect: string;
  parts: ExpectedPart[];
};

/** 한 항목의 판정: 맞음 · 다름 · 사람이 확인 · 해당 없음 */
export type Mark = 'pass' | 'fail' | 'check' | 'na';
/** 쿼리 전체 판정: 정답 · 일부 정답 · 오답 · 확인 필요 */
export type Verdict = 'pass' | 'partial' | 'fail' | 'check';
/** actual: 실제 결과를 사람이 읽을 수 있게 적은 글 */
export type CheckLine = { mark: Mark; actual: string };
export type PartGrade = {
  /** 최종: 답변 문장 속 숫자 */
  answer: CheckLine;
  /** 최종: 답변 · 계산에 쓴 통계표 */
  table: CheckLine;
  /** 중간: 모듈 3 계산 값 */
  calc: CheckLine;
  /** 중간: 검색 후보 순위 */
  search: CheckLine;
  /** 중간: 지역 · 시점 · 항목 (기대 좌표가 있을 때만) */
  binding: CheckLine | null;
};
export type Grade = { version: 1; verdict: Verdict; behavior: CheckLine; parts: PartGrade[]; note: string };

export const VERDICT_KO: Record<Verdict, string> = { pass: '정답', partial: '일부 정답', fail: '오답', check: '확인 필요' };
export const MARK_KO: Record<Mark, string> = { pass: '맞음', fail: '다름', check: '확인 필요', na: '해당 없음' };
const EXPECT_KO: Record<string, string> = { answer: '답변', needs_selection: '표 선택 요청 (선택지 제시)', needs_clarification: '되묻기' };
export const expectLabel = (expect: string) => EXPECT_KO[expect] ?? expect;

type Dict = Record<string, unknown>;

const asDict = (value: unknown): Dict | null => (typeof value === 'object' && value !== null && !Array.isArray(value) ? value as Dict : null);
const asList = (value: unknown): unknown[] => (Array.isArray(value) ? value : []);
const str = (value: unknown) => (typeof value === 'string' ? value.trim() : typeof value === 'number' ? String(value) : '');
const unique = (values: string[]) => [...new Set(values.filter(Boolean))];
const clip = (value: string, length = 300) => (value.length > length ? `${value.slice(0, length)}…` : value);
const formatNumber = (value: number) => value.toLocaleString('ko-KR', { maximumFractionDigits: 4 });

// ── 통계표 ──

/** 'view::101_DT_1B040A3::Y::…' 같은 자료 id에서 통계표 id(DT_1B040A3)를 꺼냅니다. 상세 화면과 같은 규칙입니다. */
export function tableOf(id: unknown) {
  const text = String(id ?? '');
  const parts = text.split('::');
  if (parts.length < 2) return text.trim();
  const index = parts[1].indexOf('_');
  return index > 0 ? parts[1].slice(index + 1) : parts[1];
}

const sameTable = (a: string, b: string) => a.trim().toUpperCase() === b.trim().toUpperCase();

// ── 숫자 ──

type Num = { value: number; step: number; base: string; text: string; sentence: string };

// 앞 글자가 긴 것부터 찾습니다 (천만 → 천).
const SCALES: [string, number][] = [['천만', 1e7], ['백만', 1e6], ['십만', 1e5], ['억', 1e8], ['만', 1e4], ['천', 1e3]];

/** '천명' → 1000배 · '명'. '천명당'처럼 '당'으로 끝나는 비율은 배수로 보지 않습니다. */
function splitUnit(unit: string) {
  const text = unit.replace(/\s+/g, '');
  if (text.endsWith('당')) return { scale: 1, base: text };
  const hit = SCALES.find(([prefix]) => text.startsWith(prefix));
  return hit ? { scale: hit[1], base: text.slice(hit[0].length) } : { scale: 1, base: text };
}

const decimalsOf = (digits: string) => (digits.includes('.') ? digits.length - digits.indexOf('.') - 1 : 0);

/** 기대값 원문 → 숫자. 읽지 못하면 null */
export function parseExpectedNumber(text: string): Num | null {
  const match = text.trim().match(/^([-−+]?)\s*(\d[\d,]*(?:\.\d+)?)\s*(.*)$/);
  if (!match) return null;
  const digits = match[2].replace(/,/g, '');
  const { scale, base } = splitUnit(match[3]);
  const sign = match[1] === '-' || match[1] === '−' ? -1 : 1;
  const value = Number(digits) * scale * sign;
  if (!Number.isFinite(value)) return null;
  return { value, step: 10 ** -decimalsOf(digits) * scale, base, text: text.trim(), sentence: '' };
}

const NUMBER = /([-−]?)(\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)(\s*(?:천만|백만|십만|억|만|천))?(\s*(?:%p|%|명|건|가구|세대|호|개|곳|원|배|쌍|채|년|월|일|주|세|위|회|시간))?/g;

/** 답변 문장 속 숫자를 단위 · 배수(만 · 천)와 함께 읽습니다. */
function numbersIn(text: string): Num[] {
  const out: Num[] = [];
  for (const sentence of text.split(/\n+|(?<=[.!?。])\s+/)) {
    for (const match of sentence.matchAll(NUMBER)) {
      // '2023-2024'의 '-'는 부호가 아닙니다.
      const before = sentence[(match.index ?? 0) - 1] ?? '';
      const negative = Boolean(match[1]) && !/[0-9A-Za-z]/.test(before);
      const digits = match[2].replace(/,/g, '');
      const scale = SCALES.find(([word]) => word === (match[3] ?? '').trim())?.[1] ?? 1;
      out.push({
        value: Number(digits) * scale * (negative ? -1 : 1),
        step: 10 ** -decimalsOf(digits) * scale,
        base: (match[4] ?? '').trim(),
        text: match[0].trim(),
        sentence,
      });
    }
  }
  return out;
}

const sameUnit = (a: string, b: string) => !a || !b || a === b;

/** 표시 자릿수까지 같은지 봅니다. 둘 중 덜 정밀한 쪽의 반 칸까지 같다고 봅니다. */
function close(actual: number, expected: number, expectedStep: number, actualStep: number) {
  const tolerance = Math.max(expectedStep, actualStep) / 2 + Math.max(1, Math.abs(expected)) * 1e-9;
  return Math.abs(actual - expected) <= tolerance;
}

const DOWN = /감소|줄|하락|낮아|떨어|적어|마이너스/;

function checkAnswer(expected: Num | null, raw: string | null, answer: string): CheckLine {
  if (raw === null) return { mark: 'na', actual: '비교할 숫자가 없는 문항입니다' };
  if (!answer.trim()) return { mark: 'fail', actual: '답변이 없습니다' };
  if (!expected) {
    return answer.includes(raw)
      ? { mark: 'pass', actual: `‘${raw}’가 답변에 그대로 있습니다` }
      : { mark: 'check', actual: '기대값을 숫자로 읽지 못해 직접 확인이 필요합니다' };
  }
  const numbers = numbersIn(answer);
  let best: { score: number; line: CheckLine } | null = null;
  for (const num of numbers) {
    if (!sameUnit(expected.base, num.base)) continue;
    if (!close(Math.abs(num.value), Math.abs(expected.value), expected.step, num.step)) continue;
    const rounded = num.step > expected.step;
    // 감소는 '-614명' 또는 '614명 줄었습니다'처럼 쓸 수 있습니다.
    const signOk = expected.value < 0 ? num.value < 0 || DOWN.test(num.sentence) : num.value >= 0;
    const score = signOk ? (rounded ? 2 : 3) : 1;
    if (best && best.score >= score) continue;
    const line: CheckLine = signOk
      ? { mark: 'pass', actual: `‘${num.text}’ ${rounded ? '(반올림해 표시)' : '있음'}` }
      : { mark: 'check', actual: `‘${num.text}’ 있음 · ${expected.value < 0 ? '감소 표현이 없어' : '부호가 달라'} 확인 필요` };
    best = { score, line };
  }
  if (best) return best.line;
  const shown = numbers.filter((num) => num.base !== '년').slice(0, 8).map((num) => num.text);
  return { mark: 'fail', actual: shown.length ? `답변에서 기대값을 못 찾음 · 답변 숫자: ${shown.join(', ')}` : '답변에 숫자가 없습니다' };
}

/** 모듈 3 계산 결과의 숫자들. 값이 여러 개면 [{key, value}] 모양입니다. */
function calcValues(calcs: Dict[]) {
  const out: { value: number; label: string }[] = [];
  for (const calc of calcs) {
    const unit = str(calc.unit);
    const { scale } = splitUnit(unit);
    const op = str(calc.op) || '계산';
    const push = (value: unknown, key?: unknown) => {
      if (typeof value !== 'number' || !Number.isFinite(value)) return;
      const where = Object.values(asDict(key) ?? {}).map(str).filter(Boolean).join(' ');
      out.push({ value: value * scale, label: `${op}${where ? ` [${where}]` : ''} = ${formatNumber(value)}${unit}` });
    };
    if (Array.isArray(calc.value)) {
      for (const item of calc.value) push(asDict(item)?.value, asDict(item)?.key);
    } else push(calc.value);
  }
  return out;
}

function checkCalc(expected: Num | null, raw: string | null, calcs: Dict[]): CheckLine {
  if (raw === null) return { mark: 'na', actual: '비교할 숫자가 없는 문항입니다' };
  const values = calcValues(calcs);
  if (values.length === 0) return { mark: 'na', actual: '모듈 3 계산 결과가 없습니다 (표로만 답했거나 계산 전에 멈춤)' };
  if (!expected) return { mark: 'check', actual: '기대값을 숫자로 읽지 못했습니다' };
  const hit = values.find((item) => close(item.value, expected.value, expected.step, 0));
  if (hit) return { mark: 'pass', actual: hit.label };
  const flipped = values.find((item) => close(-item.value, expected.value, expected.step, 0));
  if (flipped) return { mark: 'check', actual: `${flipped.label} · 부호가 반대` };
  const more = values.length > 4 ? ` 외 ${values.length - 4}개` : '';
  return { mark: 'fail', actual: `다른 값 · ${values.slice(0, 4).map((item) => item.label).join(' / ')}${more}` };
}

// ── 응답에서 비교에 쓸 값 모으기 ──

type Context = {
  answer: string;
  calcs: Dict[];
  used: string[];
  usedLabel: string;
  candidates: { tbl: string; rank: number }[];
  views: string[];
  searched: boolean;
  periods: string[];
  regions: string[];
  labels: string[];
};

const REGION_COLUMN = /지역|행정구역|시도|시군구|읍면동/;

function contextOf(responses: unknown[]): Context {
  const answers: string[] = [];
  const calcs: Dict[] = [];
  const used: string[] = [];
  const passed: string[] = [];
  const candidates: Context['candidates'] = [];
  const views: string[] = [];
  const periods: string[] = [];
  const regions: string[] = [];
  const labels: string[] = [];
  let searched = false;

  const addKey = (key: unknown) => {
    for (const [column, raw] of Object.entries(asDict(key) ?? {})) {
      const value = str(raw);
      if (!value) continue;
      if (column.includes('시점')) periods.push(...(value.match(/\d{4}/g) ?? []));
      else if (REGION_COLUMN.test(column)) regions.push(value);
      labels.push(value);
    }
  };

  for (const response of responses.map(asDict)) {
    if (!response) continue;
    const modules = asDict(response.modules);
    const answer = asDict(modules?.answer);
    answers.push(str(answer?.answer) || str(asDict(response.result)?.answer));

    for (const calc of asList(asDict(modules?.module3)?.calc_results).map(asDict)) {
      if (!calc) continue;
      calcs.push(calc);
      used.push(...asList(calc.record_ids).map(tableOf));
      for (const input of asList(calc.inputs).map(asDict)) {
        if (!input) continue;
        used.push(tableOf(input.record_id));
        addKey(input.key);
        labels.push(str(input.item));
      }
      for (const point of asList(calc.value)) addKey(asDict(point)?.key);
    }
    for (const table of asList(answer?.tables)) used.push(...asList(asDict(table)?.record_ids).map(tableOf));
    passed.push(...asList(modules?.records).map((record) => tableOf(asDict(record)?.id)));

    const viewSet = asDict(response.views);
    if (viewSet) {
      searched = true;
      passed.push(...asList(viewSet.records).map((record) => tableOf(asDict(record)?.id)));
      for (const unit of asList(viewSet.units).map(asDict)) {
        for (const candidate of asList(unit?.candidates).map(asDict)) {
          const tbl = str(candidate?.tbl_id);
          if (tbl) candidates.push({ tbl, rank: typeof candidate?.rank === 'number' ? candidate.rank : 999 });
        }
        for (const view of asList(unit?.views)) views.push(str(asDict(view)?.tbl_id));
      }
    }

    // 질의 분석이 정한 시점 · 지역 (연도 · 지역이 빠진 질문에서 무엇으로 채웠는지)
    const analysis = asDict(response.analysis);
    const filters = asDict(asDict(analysis?.view_bundle)?.filters) ?? asDict(asDict(analysis?.bundle)?.filters);
    for (const value of asList(filters?.['시점'])) periods.push(...(str(value).match(/\d{4}/g) ?? []));
    for (const value of asList(filters?.['지역'])) regions.push(str(value));
  }

  const answer = answers.filter(Boolean).join('\n');
  for (const match of answer.matchAll(/(\d{4})\s*년/g)) periods.push(match[1]);
  const usedTables = unique(used);
  return {
    answer,
    calcs,
    used: usedTables.length > 0 ? usedTables : unique(passed),
    usedLabel: usedTables.length > 0 ? '쓴 표' : '답변에 넘긴 자료의 표',
    candidates,
    views: unique(views),
    searched,
    periods: unique(periods),
    regions: unique(regions),
    labels: unique(labels),
  };
}

// ── 통계표 · 검색 · 좌표 ──

function checkTable(group: string[], context: Context): CheckLine {
  if (group.length === 0) return { mark: 'na', actual: '정답 표가 없는 문항입니다' };
  if (context.used.length === 0) return { mark: 'fail', actual: '답변 · 계산에 쓴 표가 없습니다' };
  const hit = context.used.find((tbl) => group.some((want) => sameTable(want, tbl)));
  if (hit) return { mark: 'pass', actual: `${hit} 사용` };
  const more = context.used.length > 5 ? ` 외 ${context.used.length - 5}개` : '';
  return { mark: 'fail', actual: `다른 표 사용 · ${context.usedLabel}: ${context.used.slice(0, 5).join(', ')}${more}` };
}

function checkSearch(group: string[], context: Context): CheckLine {
  if (group.length === 0) return { mark: 'na', actual: '정답 표가 없는 문항입니다' };
  if (!context.searched) return { mark: 'fail', actual: '검색 단계까지 가지 않았습니다' };
  const hits = context.candidates.filter((candidate) => group.some((want) => sameTable(want, candidate.tbl))).sort((a, b) => a.rank - b.rank);
  if (hits.length > 0) {
    const best = hits[0];
    const viewMade = context.views.some((tbl) => sameTable(tbl, best.tbl));
    return { mark: 'pass', actual: `${best.tbl} 후보 ${best.rank}위${viewMade ? ' · View 만듦' : ' · View 안 만듦'}` };
  }
  const top = unique(context.candidates.filter((candidate) => candidate.rank === 1).map((candidate) => candidate.tbl));
  return { mark: 'fail', actual: `후보 ${context.candidates.length}개에 없음${top.length ? ` · 1위 ${top.join(', ')}` : ''}` };
}

const NATIONWIDE = ['전국', '계', '합계', '전체', '국내'];
const regionCore = (value: string) => value.replace(/\s+/g, '').replace(/(특별자치도|특별자치시|특별시|광역시|자치도|도|시|군|구)$/, '');
const loose = (value: string) => value.replace(/[\s()（）·,_-]/g, '').toLowerCase();

function checkBinding(binding: ExpectedBinding | null, context: Context): CheckLine | null {
  if (!binding) return null;
  const core: Mark[] = [];
  const notes: string[] = [];

  if (binding.region) {
    const nationwide = NATIONWIDE.includes(binding.region);
    const want = regionCore(binding.region);
    const seen = context.regions.map(regionCore);
    const inData = nationwide ? seen.some((value) => NATIONWIDE.includes(value)) : seen.includes(want);
    const inAnswer = nationwide ? /전국|우리나라|국내/.test(context.answer) : context.answer.includes(want);
    const mark: Mark = inData || inAnswer ? 'pass' : seen.length > 0 ? 'fail' : 'check';
    core.push(mark);
    notes.push(mark === 'pass' ? `지역 ${binding.region} 맞음` : mark === 'fail' ? `지역 ${binding.region} 다름 (실제 ${context.regions.slice(0, 4).join(', ')})` : `지역 ${binding.region} 확인 못 함`);
  }

  if (binding.period) {
    const want = binding.period.match(/\d{4}/)?.[0] ?? binding.period;
    const mark: Mark = context.periods.includes(want) ? 'pass' : context.periods.length > 0 ? 'fail' : 'check';
    core.push(mark);
    notes.push(mark === 'pass' ? `시점 ${want} 맞음` : mark === 'fail' ? `시점 ${want} 다름 (실제 ${context.periods.slice(0, 4).join(', ')})` : `시점 ${want} 확인 못 함`);
  }

  let itemMark: Mark | null = null;
  if (binding.item) {
    // 항목 이름은 표마다 달라 글자가 겹치는지만 봅니다. 맞지 않아도 '다름'이 아니라 '확인 필요'로 둡니다.
    const want = loose(binding.item);
    const pool = [...context.labels, context.answer].map(loose).filter((value) => value.length >= 2);
    itemMark = want && pool.some((value) => value.includes(want) || want.includes(value)) ? 'pass' : 'check';
    notes.push(`항목 ‘${binding.item}’ ${itemMark === 'pass' ? '맞음' : '확인 필요'}`);
  }

  if (notes.length === 0) return null;
  const marks = core.length > 0 ? core : itemMark ? [itemMark] : [];
  const mark: Mark = marks.includes('fail') ? 'fail' : marks.every((value) => value === 'pass') ? 'pass' : 'check';
  return { mark, actual: notes.join(' · ') };
}

// ── 기대 동작 · 종합 판정 ──

function checkBehavior(expect: string, outcome: RunOutcome, hasAnswer: boolean): CheckLine {
  const statuses = outcome.rounds.map((round) => round.status);
  const steps: string[] = [];
  if (statuses.includes('needs_clarification')) steps.push('되묻기');
  if (statuses.includes('needs_selection')) steps.push('표 선택');
  const final = outcome.status === 'ok' ? (hasAnswer ? '답변' : '답변 없음 (QA 중단 등)') : outcome.status === 'out_of_scope' ? '범위 밖' : '오류';
  const ok = expect === 'answer' ? outcome.status === 'ok' && hasAnswer : statuses.includes(expect);
  return { mark: ok ? 'pass' : 'fail', actual: [...steps, final].join(' → ') };
}

function verdictOf(expected: Expected, behavior: CheckLine, parts: PartGrade[]): Verdict {
  if (behavior.mark === 'fail') return 'fail';
  if (expected.expect !== 'answer') return 'pass';
  // 정답 숫자가 있으면 답변 속 숫자로, 없으면(통계표만 있는 셋) 쓴 표로 정합니다.
  const marks = parts.map((part, index) => (expected.parts[index]?.value !== null ? part.answer.mark : part.table.mark)).filter((mark) => mark !== 'na');
  if (marks.length === 0) return 'check';
  const passed = marks.filter((mark) => mark === 'pass').length;
  if (passed === marks.length) return 'pass';
  if (passed > 0) return 'partial';
  return marks.includes('check') ? 'check' : 'fail';
}

/** 실행 1회를 채점합니다. 비교한 통계표가 여러 개라 응답이 여럿이면 합쳐서 봅니다. */
export function gradeRun(expected: Expected, outcome: RunOutcome, hasAnswer: boolean): Grade {
  const context = contextOf(outcome.responses);
  const behavior = checkBehavior(expected.expect, outcome, hasAnswer);
  const parts = expected.parts.map((part): PartGrade => {
    const number = part.value === null ? null : parseExpectedNumber(part.value);
    const lines = {
      answer: checkAnswer(number, part.value, context.answer),
      table: checkTable(part.tables, context),
      calc: checkCalc(number, part.value, context.calcs),
      search: checkSearch(part.tables, context),
    };
    const binding = checkBinding(part.binding, context);
    // 저장 용량을 넘지 않도록 글 길이를 줄입니다.
    const short = (line: CheckLine): CheckLine => ({ mark: line.mark, actual: clip(line.actual) });
    return { answer: short(lines.answer), table: short(lines.table), calc: short(lines.calc), search: short(lines.search), binding: binding ? short(binding) : null };
  });
  const note = outcome.responses.length > 1 ? `응답 ${outcome.responses.length}개(비교한 통계표)를 합쳐 채점했습니다.` : '';
  return { version: 1, verdict: verdictOf(expected, behavior, parts), behavior, parts, note };
}

// ── 저장 · 복원 ──

export function toBinding(value: unknown): ExpectedBinding | null {
  const dict = asDict(value);
  if (!dict) return null;
  const pick = (item: unknown) => str(Array.isArray(item) ? item[0] : item) || undefined;
  const binding: ExpectedBinding = { region: pick(dict.region), period: pick(dict.period), item: pick(dict.item) };
  return binding.region || binding.period || binding.item ? binding : null;
}

/** 팀 DB에 저장된 기대값을 다시 읽습니다. 모양이 맞지 않으면 null */
export function toExpected(value: unknown): Expected | null {
  const dict = asDict(value);
  const parts = asList(dict?.parts).map(asDict).filter((part): part is Dict => Boolean(part));
  if (!dict || parts.length === 0) return null;
  return {
    id: str(dict.id),
    type: str(dict.type),
    expect: str(dict.expect) || 'answer',
    parts: parts.map((part) => ({
      value: str(part.value) || null,
      tables: asList(part.tables).map(str).filter(Boolean),
      reference: str(part.reference),
      binding: toBinding(part.binding),
    })),
  };
}

export function toGrade(value: unknown): Grade | null {
  const dict = asDict(value);
  if (dict?.version !== 1 || !asDict(dict.behavior) || !Array.isArray(dict.parts)) return null;
  return dict as unknown as Grade;
}

/** 저장할 상세(detail)에 기대값과 채점 결과를 함께 넣습니다. 기대값이 없으면 그대로 둡니다. */
export function withGrading(detail: unknown, expected: Expected | null, grade: Grade | null | undefined) {
  const dict = asDict(detail);
  if (!expected || !dict) return detail;
  return { ...dict, expected, grade: grade ?? null };
}

/** 결과 CSV에 붙일 칸: 문항 id · 채점 · 기대 동작 · 기대값 · 답변 숫자 · 쓴 표 · 계산 값 · 검색 · 좌표 */
export const GRADE_CSV_HEADERS = ['문항 id', '채점', '기대 동작', '기대값', '답변 속 숫자', '쓴 통계표', '모듈 3 계산', '검색 후보', '지역·시점·항목'];

export function gradeCells(expected: Expected | null, grade: Grade | null | undefined): string[] {
  if (!expected) return GRADE_CSV_HEADERS.map(() => '');
  const line = (item: CheckLine | null | undefined) => (item ? `${MARK_KO[item.mark]} · ${item.actual}` : '');
  const join = (pick: (part: PartGrade) => CheckLine | null) => (grade ? grade.parts.map((part) => line(pick(part))).filter(Boolean).join(' | ') : '');
  return [
    expected.id,
    grade ? VERDICT_KO[grade.verdict] : '채점 안 됨',
    `${expectLabel(expected.expect)}${grade ? ` → ${line(grade.behavior)}` : ''}`,
    expected.parts.map((part) => part.value ?? '-').join(' / '),
    join((part) => part.answer),
    join((part) => part.table),
    join((part) => part.calc),
    join((part) => part.search),
    join((part) => part.binding),
  ];
}
