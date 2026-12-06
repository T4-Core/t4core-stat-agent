// 팀 리포트 숫자를 선택한 필터에 맞게 계산합니다. 같은 쿼리를 여러 번 돌려도 한 번으로 셉니다.
import type { GroupRow, IssueRow, ReportData, RunRow } from '../supabase/report';
import { MODULES, type ModuleKey } from './issues';
import { queryKey } from './queryKey';

export type ReportFilters = { owner: string; severity: 'all' | 'error' | 'warning'; module: 'all' | ModuleKey };

export type ReportQuery = IssueRow & { runCount: number };

export type ReportGroup = GroupRow & {
  count: number;
  isResolved: boolean;
  reoccurred: boolean;
  owners: string[];
  queries: ReportQuery[];
};

export type ModuleStat = { key: ModuleKey; label: string; total: number; resolved: number; open: number; errors: number; warnings: number; types: number };

export type Report = {
  groups: ReportGroup[];
  modules: ModuleStat[];
  runs: number;
  executions: number;
  people: number;
  total: number;
  errors: number;
  warnings: number;
  resolved: number;
  open: number;
  rate: number;
  backendFailures: number;
};

/** 모듈 6 '답변할 계산 결과가 없음' 문장. 같은 종류(answer_fallback)의 'HCX 답변 대신 규칙 문장으로 대체됨'과는 문장으로 구분합니다. */
const NO_RESULT_TO_ANSWER = '답변할 계산 결과가 없음';

/**
 * 이 화면에서 세지 않는 경고입니다. DB에는 그대로 남아 있습니다.
 * - 스키마에 없는 키 (형식 경고)
 * - 모듈 3 계산 보류
 * - 모듈 6 답변할 계산 결과가 없음
 */
const isHidden = (group: GroupRow) => group.severity === 'warning'
  && (group.kind === 'extra'
    || (group.module === 'm3' && group.kind === 'withheld')
    || (group.module === 'm6' && group.kind === 'answer_fallback' && group.message === NO_RESULT_TO_ANSWER));

/** 이 화면에 보이고 심각도·모듈 필터에도 맞는 묶음인지 */
const shown = (group: GroupRow, filters: ReportFilters) => !isHidden(group)
  && (filters.severity === 'all' || group.severity === filters.severity)
  && (filters.module === 'all' || group.module === filters.module);

const byOwner = <T extends { owner: string }>(rows: T[], owner: string) => (owner === 'all' ? rows : rows.filter((row) => row.owner === owner));

/** 같은 쿼리에서 나온 같은 문제는 가장 최근 실행의 건수만 남깁니다. */
function latestByQuery(rows: IssueRow[]): ReportQuery[] {
  const latest = new Map<string, ReportQuery>();
  for (const row of rows) {
    const key = queryKey(row.query);
    const current = latest.get(key);
    if (!current) latest.set(key, { ...row, runCount: 1 });
    else if (row.createdAt > current.createdAt) latest.set(key, { ...row, runCount: current.runCount + 1 });
    else current.runCount += 1;
  }
  return [...latest.values()].sort((a, b) => b.createdAt.localeCompare(a.createdAt));
}

/** 쿼리별 최신 실행만 남깁니다. 백엔드 실패 뒤 다시 성공하면 실패로 세지 않습니다. */
function latestRuns(runs: RunRow[]) {
  const latest = new Map<string, RunRow>();
  for (const run of runs) {
    const key = queryKey(run.query);
    const current = latest.get(key);
    if (!current || run.createdAt > current.createdAt) latest.set(key, run);
  }
  return [...latest.values()];
}

export function buildReport(data: ReportData, filters: ReportFilters): Report {
  const issues = byOwner(data.issues, filters.owner);
  const runs = byOwner(data.runs, filters.owner);
  const uniqueRuns = latestRuns(runs);
  const byGroup = new Map<string, IssueRow[]>();
  for (const issue of issues) {
    const list = byGroup.get(issue.groupId);
    if (list) list.push(issue);
    else byGroup.set(issue.groupId, [issue]);
  }

  const groups = data.groups.flatMap((group): ReportGroup[] => {
    const rows = byGroup.get(group.id);
    if (!rows || !shown(group, filters)) return [];
    const queries = latestByQuery(rows);
    // 해결 체크 뒤에 같은 문제가 다시 나오면 미해결로 되돌려 보여줍니다.
    const reoccurred = group.resolved && group.runs_after_resolved > 0;
    return [{
      ...group,
      count: queries.reduce((total, item) => total + item.occurrences, 0),
      isResolved: group.resolved && !reoccurred,
      reoccurred,
      owners: [...new Set([...rows].sort((a, b) => b.createdAt.localeCompare(a.createdAt)).map((item) => item.owner))],
      queries,
    }];
  }).sort((a, b) => Number(a.isResolved) - Number(b.isResolved)
    || Number(b.severity === 'error') - Number(a.severity === 'error')
    || b.count - a.count
    || a.message.localeCompare(b.message));

  const modules = MODULES
    .filter(({ key }) => filters.module === 'all' || key === filters.module)
    .map(({ key, label }): ModuleStat => {
      const items = groups.filter((group) => group.module === key);
      const sum = (pick: (group: ReportGroup) => boolean) => items.filter(pick).reduce((total, group) => total + group.count, 0);
      const total = sum(() => true);
      const resolved = sum((group) => group.isResolved);
      return { key, label, total, resolved, open: total - resolved, errors: sum((group) => group.severity === 'error'), warnings: sum((group) => group.severity === 'warning'), types: items.length };
    });

  const total = modules.reduce((value, item) => value + item.total, 0);
  const resolved = modules.reduce((value, item) => value + item.resolved, 0);
  return {
    groups,
    modules,
    runs: uniqueRuns.length,
    executions: runs.length,
    people: new Set(runs.map((run) => run.owner)).size,
    total,
    errors: modules.reduce((value, item) => value + item.errors, 0),
    warnings: modules.reduce((value, item) => value + item.warnings, 0),
    resolved,
    open: total - resolved,
    rate: total > 0 ? Math.round((resolved / total) * 100) : 0,
    backendFailures: uniqueRuns.filter((run) => run.status === 'error').length,
  };
}

/**
 * 하루치 쿼리 상태. 쿼리 하나는 셋 중 한 곳에만 들어가므로 errors + warnings + clean = queries 입니다.
 * errors: 오류가 하나라도 있는 쿼리 (백엔드 응답 실패 포함) · warnings: 오류 없이 경고만 있는 쿼리 · failed: errors 중 백엔드 응답 실패
 */
export type DayStat = { key: string; date: Date; queries: number; errors: number; warnings: number; clean: number; failed: number };

const pad = (value: number) => String(value).padStart(2, '0');
/** 이 컴퓨터 시간 기준 날짜 (예: 2026-12-03) */
const dayKey = (value: string | Date) => {
  const date = new Date(value);
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`;
};

/**
 * 날짜별로 그날 실행한 쿼리를 오류 · 경고 · 문제 없음으로 나눕니다.
 * 같은 날 같은 쿼리는 한 번만 셉니다 (여러 번 돌렸으면 그날 마지막 실행 결과, 팀원이 달라도 같은 쿼리).
 */
export function buildDaily(data: ReportData, filters: ReportFilters): DayStat[] {
  const now = Date.now();
  const times = [...data.runs, ...data.issues].map((row) => Date.parse(row.createdAt)).filter(Number.isFinite);
  const first = data.since ? Date.parse(data.since) : times.reduce((min, time) => Math.min(min, time), now);
  const last = times.reduce((max, time) => Math.max(max, time), now);

  // 기간의 첫날부터 오늘까지 하루도 빼지 않고 칸을 만듭니다. 실행이 없던 날은 0입니다.
  const days = new Map<string, DayStat>();
  const cursor = new Date(first);
  cursor.setHours(0, 0, 0, 0);
  while (cursor.getTime() <= last) {
    const key = dayKey(cursor);
    days.set(key, { key, date: new Date(cursor), queries: 0, errors: 0, warnings: 0, clean: 0, failed: 0 });
    cursor.setDate(cursor.getDate() + 1);
  }

  // 그날 쿼리마다 마지막 실행 하나만 남깁니다.
  const latest = new Map<string, { day: string; run: RunRow }>();
  for (const run of byOwner(data.runs, filters.owner)) {
    const day = dayKey(run.createdAt);
    const key = `${day}\u001f${queryKey(run.query)}`;
    const current = latest.get(key);
    if (!current || run.createdAt > current.run.createdAt) latest.set(key, { day, run });
  }

  // 실행마다 나온 문제의 심각도 (숨김 규칙과 심각도·모듈 필터 적용)
  const groups = new Map(data.groups.filter((group) => shown(group, filters)).map((group) => [group.id, group]));
  const found = new Map<string, Set<GroupRow['severity']>>();
  for (const issue of data.issues) {
    const group = groups.get(issue.groupId);
    if (!group) continue;
    found.set(issue.runId, (found.get(issue.runId) ?? new Set<GroupRow['severity']>()).add(group.severity));
  }
  // 백엔드 응답 실패는 어느 모듈 문제인지 몰라, 모듈을 고르거나 경고만 볼 때는 오류로 세지 않습니다.
  const countFailures = filters.module === 'all' && filters.severity !== 'warning';

  for (const { day, run } of latest.values()) {
    const stat = days.get(day);
    if (!stat) continue;
    const severities = found.get(run.id);
    const failed = countFailures && run.status === 'error';
    stat.queries += 1;
    if (failed || severities?.has('error')) {
      stat.errors += 1;
      if (failed) stat.failed += 1;
    } else if (severities?.has('warning')) stat.warnings += 1;
    else stat.clean += 1;
  }
  return [...days.values()];
}

export function formatWhen(value: string) {
  const date = new Date(value);
  const today = new Date();
  const days = Math.round((new Date(today.toDateString()).getTime() - new Date(date.toDateString()).getTime()) / 86_400_000);
  if (days <= 0) return `${String(date.getHours()).padStart(2, '0')}:${String(date.getMinutes()).padStart(2, '0')}`;
  if (days === 1) return '어제';
  return `${date.getMonth() + 1}.${String(date.getDate()).padStart(2, '0')}`;
}
