// 왼쪽 모듈 목록과 오른쪽 문제 목록. 문제는 쿼리 하나당 한 줄씩 모두 보여주고, 길면 목록 안에서 스크롤합니다.
// 같은 유형(같은 문제 문장)의 줄은 붙어서 나옵니다. 해결 체크는 유형 단위로 저장되므로, 한 줄을 체크하면 같은 유형의 줄이 함께 체크됩니다.
import { useState } from 'react';
import { formatWhen, type ModuleStat, type ReportGroup, type ReportQuery } from '../adapters/report';
import type { ModuleKey } from '../adapters/issues';
import { moduleStyle } from '../adapters/moduleColors';

type View = 'all' | 'open' | 'resolved';
const VIEWS: [View, string][] = [['all', '전체'], ['open', '미해결'], ['resolved', '해결']];

type RowProps = { group: ReportGroup; item: ReportQuery; saving: boolean; onToggle: (group: ReportGroup) => void };

/** 문제 한 줄 = 쿼리 하나에서 나온 한 유형의 문제 (그 쿼리를 가장 최근에 실행한 결과 기준) */
function IssueRowItem({ group, item, saving, onToggle }: RowProps) {
  const [open, setOpen] = useState(false);
  const together = `같은 유형 ${group.count.toLocaleString()}건을 함께 해결 체크합니다.`;

  return (
    <li className={group.isResolved ? 'is-resolved' : ''}>
      <div className="adm-issue-row">
        <label className="adm-check" title={together}>
          <input type="checkbox" checked={group.isResolved} disabled={saving} aria-label={`${group.message} 해결 체크. ${together}`} onChange={() => onToggle(group)} />
          <span aria-hidden="true" />
        </label>
        <span className={`adm-badge is-${group.severity === 'error' ? 'error' : 'warn'}`}>{group.severity === 'error' ? '오류' : '경고'}</span>
        <button type="button" className="adm-issue-main" aria-expanded={open} onClick={() => setOpen(!open)}>
          <span className="adm-issue-message">
            {group.message}
            {group.reoccurred && <em>재발생</em>}
            {item.occurrences > 1 && <small>{item.occurrences.toLocaleString()}건</small>}
          </span>
          <span className="adm-issue-query" title={item.query}>“ {item.query} ”</span>
        </button>
        <span className="adm-issue-cell" title={item.owner}>{item.owner}</span>
        <span className="adm-issue-cell is-time">{formatWhen(item.createdAt)}</span>
        <span className="adm-issue-cell is-resolver">{group.isResolved ? group.resolved_by_login ?? '-' : '-'}</span>
      </div>
      {open && (
        <div className="adm-issue-more">
          <dl>
            <div><dt>검사 지점</dt><dd>{group.point || '-'}{group.kind ? ` · ${group.kind}` : ''}</dd></div>
            {group.path_pattern && <div><dt>위치</dt><dd>{group.path_pattern}</dd></div>}
            <div><dt>같은 유형</dt><dd>{group.count.toLocaleString()}건 (쿼리 {group.queries.length.toLocaleString()}개)</dd></div>
            {item.runCount > 1 && <div><dt>실행</dt><dd>이 쿼리를 {item.runCount}번 실행했고, 가장 최근 결과를 보여줍니다.</dd></div>}
            {group.reoccurred && <div><dt>재발생</dt><dd>{group.resolved_by_login ?? '팀원'}님이 해결 체크한 뒤 실행 {group.runs_after_resolved}회에서 다시 나왔습니다.</dd></div>}
          </dl>
        </div>
      )}
    </li>
  );
}

type Props = {
  modules: ModuleStat[];
  groups: ReportGroup[];
  selected: ModuleKey | null;
  saving: Set<string>;
  onSelect: (key: ModuleKey) => void;
  onToggle: (group: ReportGroup) => void;
};

export function IssueBrowser({ modules, groups, selected, saving, onSelect, onToggle }: Props) {
  const [view, setView] = useState<View>('all');
  const current = modules.find((item) => item.key === selected) ?? modules[0];
  const list = groups
    .filter((group) => group.module === current?.key)
    .filter((group) => (view === 'all' ? true : view === 'open' ? !group.isResolved : group.isResolved));
  // 유형마다 쿼리별로 한 줄씩 펼칩니다. 유형 순서는 그대로, 유형 안에서는 최근 실행 순입니다.
  const rows = list.flatMap((group) => group.queries.map((item) => ({ group, item })));

  return (
    <div className="adm-browser">
      <nav className="adm-module-list" aria-label="모듈 선택">
        <header><h2>모듈</h2><span>미해결</span></header>
        {modules.map((item) => (
          <button key={item.key} type="button" className={item.key === current?.key ? 'is-on' : ''} aria-current={item.key === current?.key ? 'true' : undefined} onClick={() => onSelect(item.key)}>
            <span><b className="adm-mod" style={moduleStyle(item.key)}>{item.label}</b><small>전체 {item.total.toLocaleString()} · 해결 {item.resolved.toLocaleString()}</small></span>
            <i>{item.open.toLocaleString()}</i>
          </button>
        ))}
      </nav>
      <section className="adm-issue-panel" aria-label={`${current?.label ?? ''} 문제 목록`}>
        <header>
          <h2 className={current ? 'adm-mod' : undefined} style={current ? moduleStyle(current.key) : undefined}>{current?.label}</h2>
          <span>전체 {(current?.total ?? 0).toLocaleString()} · 미해결 {(current?.open ?? 0).toLocaleString()} · 해결 {(current?.resolved ?? 0).toLocaleString()} · {current?.types ?? 0}개 유형</span>
          <span className="adm-grow" />
          <div className="adm-tabs" role="group" aria-label="해결 상태">
            {VIEWS.map(([key, label]) => <button key={key} type="button" className={view === key ? 'is-on' : ''} aria-pressed={view === key} onClick={() => setView(key)}>{label}</button>)}
          </div>
        </header>
        <div className="adm-issue-scroll">
          <div className="adm-issue-columns"><span>해결</span><span>심각도</span><span>문제</span><span>실행자</span><span>시간</span><span>해결자</span></div>
          {rows.length > 0
            ? <ul className="adm-issue-list">{rows.map(({ group, item }) => <IssueRowItem key={`${group.id}:${item.runId}`} group={group} item={item} saving={saving.has(group.id)} onToggle={onToggle} />)}</ul>
            : <p className="adm-issue-empty">{view === 'resolved' ? '해결 체크한 문제가 없습니다.' : view === 'open' ? '남은 문제가 없습니다.' : '이 모듈에서 발견된 문제가 없습니다.'}</p>}
        </div>
      </section>
    </div>
  );
}
