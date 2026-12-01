// 질문 파일에서 질문과 기대값(정답)을 함께 읽습니다.
//   CSV  : admin_questions.csv 형식 — 질문 · id · 유형 · 정답 표 · 기대값 · 모범 답변 · 기대 동작 칸
//          (기대값 칸이 없는 CSV는 예전처럼 첫 번째 칸만 질문으로 읽습니다)
//   JSONL: coverage_testset.jsonl 형식 — question · qid · tier · expect · required_tables · expected[{value, reference, binding}]
//          retrieval_golden.jsonl 처럼 정답 표(required)만 있어도 읽습니다.
import { queryKey } from '../adapters/queryKey';
import { toBinding, type Expected, type ExpectedPart } from '../adapters/grade';
import { parseCsvRows, parseQuestions, QUESTION_HEADERS } from './csv';

export type LoadedQuestions = {
  questions: string[];
  /** 질문(띄어쓰기 · 대소문자 무시) → 기대값 */
  expected: Map<string, Expected>;
};

type Dict = Record<string, unknown>;

const asDict = (value: unknown): Dict | null => (typeof value === 'object' && value !== null && !Array.isArray(value) ? value as Dict : null);
const asList = (value: unknown): unknown[] => (Array.isArray(value) ? value : []);
const str = (value: unknown) => (typeof value === 'string' ? value.trim() : typeof value === 'number' ? String(value) : '');
const cleanQuestion = (value: string) => value.replace(/\s+/g, ' ').trim();

export function readQuestionFile(source: string, fileName: string): LoadedQuestions {
  const content = source.replace(/^﻿/, '');
  if (/\.jsonl?$/i.test(fileName) || content.trimStart().startsWith('{')) return fromJsonl(content);
  return fromCsv(content);
}

// ── CSV ──

function fromCsv(content: string): LoadedQuestions {
  const rows = parseCsvRows(content);
  const head = (rows[0] ?? []).map((cell) => cell.trim().toLowerCase());
  const column = (...names: string[]) => head.findIndex((cell) => names.includes(cell));
  const question = head.findIndex((cell) => QUESTION_HEADERS.has(cell));
  if (question < 0) return { questions: parseQuestions(content), expected: new Map() };

  const columns = {
    id: column('id', 'qid'),
    type: column('유형', 'type', 'tier'),
    tables: column('정답 표', '정답표'),
    value: column('기대값'),
    reference: column('모범 답변', '모범답변'),
    expect: column('기대 동작', '기대동작', 'expect'),
  };
  const hasExpected = columns.tables >= 0 || columns.value >= 0 || columns.expect >= 0;
  const questions: string[] = [];
  const expected = new Map<string, Expected>();
  for (const row of rows.slice(1)) {
    const text = cleanQuestion(row[question] ?? '');
    if (!text) continue;
    questions.push(text);
    const item = hasExpected ? csvExpected(row, columns) : null;
    if (item) expected.set(queryKey(text), item);
  }
  return { questions, expected };
}

function csvExpected(row: string[], columns: Record<'id' | 'type' | 'tables' | 'value' | 'reference' | 'expect', number>): Expected | null {
  const cell = (index: number) => (index >= 0 ? (row[index] ?? '').trim() : '');
  // 정답 표: ' | ' 는 물음 구분, ' / ' 는 '이 중 하나'
  const groups = cell(columns.tables).split('|').map((group) => group.split('/').map((table) => table.trim()).filter(Boolean)).filter((group) => group.length > 0);
  const valueText = cell(columns.value);
  const values = groups.length > 1 ? valueText.split('/').map((value) => value.trim()) : [valueText];
  const expect = cell(columns.expect);
  if (!valueText && groups.length === 0 && !expect) return null;
  const count = Math.max(groups.length, values.length, 1);
  const reference = cell(columns.reference);
  const parts: ExpectedPart[] = Array.from({ length: count }, (_, index) => ({
    value: values[index] || null,
    tables: groups[index] ?? groups[0] ?? [],
    reference: count === 1 ? reference : '',
    binding: null,
  }));
  return { id: cell(columns.id), type: cell(columns.type), expect: expect || 'answer', parts };
}

// ── JSONL ──

function fromJsonl(content: string): LoadedQuestions {
  const questions: string[] = [];
  const expected = new Map<string, Expected>();
  for (const line of content.split(/\r?\n/)) {
    if (!line.trim()) continue;
    let row: Dict | null = null;
    try {
      row = asDict(JSON.parse(line));
    } catch {
      continue;
    }
    const text = cleanQuestion(str(row?.question ?? row?.query ?? row?.['질문']));
    if (!row || !text) continue;
    questions.push(text);
    const item = jsonExpected(row);
    if (item) expected.set(queryKey(text), item);
  }
  return { questions, expected };
}

function jsonExpected(row: Dict): Expected | null {
  const groups = asList(row.required_tables ?? row.required).map((group) => asList(group).map(str).filter(Boolean)).filter((group) => group.length > 0);
  const answers = asList(row.expected).map(asDict).filter((item): item is Dict => Boolean(item));
  const expect = str(row.expect);
  if (answers.length === 0 && groups.length === 0 && !expect) return null;
  const parts: ExpectedPart[] = answers.length > 0
    ? answers.map((item, index) => ({
      value: str(item.value) || null,
      tables: groups[index] ?? groups[0] ?? [],
      reference: str(item.reference),
      binding: toBinding(item.binding),
    }))
    : groups.map((tables) => ({ value: null, tables, reference: '', binding: null }));
  return { id: str(row.qid ?? row.id), type: str(row.tier ?? row.type ?? row.variant), expect: expect || 'answer', parts };
}
