// 실행 결과를 HTML 한 장으로 내려받습니다.
//   맨 위: 통계 (전체 쿼리 · 답변 · 그린 차트 · 채점 결과 · 사람 피드백 체크리스트 모듈별 · 항목별)
//   질문마다: 최종 결과(차트 · 답변 · 출처) 아래에 기대값 · 채점과 사람 피드백
// 차트는 화면과 같은 모양의 SVG 그림으로 넣어 인터넷 없이도 열립니다.
/* eslint-disable @typescript-eslint/no-explicit-any */
import { flushSync } from 'react-dom';
import { createRoot } from 'react-dom/client';
import type { PlotlyFigure } from '../../../src/api/types';
import { PlotlyChart } from '../../../src/components/PlotlyChart';
import { formatSavedAt, groupChecks, hasFeedback, type CheckGroup, type CheckStats } from '../adapters/feedback';
import { expectLabel, MARK_KO, VERDICT_KO, type CheckLine, type Verdict } from '../adapters/grade';
import { MODULE_COLORS } from '../adapters/moduleColors';
import { tablesOf, usedTables } from '../components/PipelineDashboard';
import { numberOf, percentOf, resultCounts } from '../components/runView';
import { decodeResponses } from './responseCodec';
import type { RunItem } from './useQueryRunner';

type D = Record<string, any>;

const CHART_WIDTH = 640;
const CHART_HEIGHT = 320;
const MAX_TABLE_ROWS = 40;

const list = (value: unknown): any[] => (Array.isArray(value) ? value : []);

function escape(value: unknown) {
  return String(value ?? '').replace(/[&<>"']/g, (char) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[char] as string);
}

function cell(value: unknown) {
  if (value === null || value === undefined) return '';
  return escape(typeof value === 'object' ? JSON.stringify(value) : value);
}

/** 화면과 같은 차트를 보이지 않는 곳에 그린 뒤 SVG 그림 주소로 바꿉니다. */
async function chartImage(figure: PlotlyFigure, chartType?: string): Promise<string | null> {
  const host = document.createElement('div');
  host.style.cssText = `position:fixed;left:-10000px;top:0;width:${CHART_WIDTH}px;height:${CHART_HEIGHT}px;pointer-events:none;`;
  document.body.appendChild(host);
  const root = createRoot(host);
  try {
    flushSync(() => root.render(<PlotlyChart figure={figure} width={CHART_WIDTH} height={CHART_HEIGHT} chartType={chartType} />));
    // 차트 라이브러리를 불러와 그리는 데 시간이 걸려 최대 10초 기다립니다.
    for (let tries = 0; tries < 100; tries += 1) {
      if (host.querySelector('.chart-failed')) return null;
      const plot = host.querySelector<HTMLElement>('.plotly-chart');
      // [CHANGED 12-04] 다 그린 뒤에 뜹니다 (지도는 바탕 파일을 받는 동안 그림 틀만 먼저 생기고, 못 받으면 칸 지도로 다시 그립니다)
      // 이전: 그림 틀(.main-svg)이 생기자마자 떴습니다
      if (plot?.dataset.ready === 'true') {
        const { default: Plotly } = await import('plotly.js-dist-min');
        const toImage = (Plotly as unknown as { toImage: (element: HTMLElement, options: Record<string, unknown>) => Promise<string> }).toImage;
        return await toImage(plot, { format: 'svg', width: CHART_WIDTH, height: CHART_HEIGHT });
      }
      await new Promise((resolve) => window.setTimeout(resolve, 100));
    }
    return null;
  } catch {
    return null;
  } finally {
    root.unmount();
    host.remove();
  }
}

function tableHtml(table: D) {
  const columns = list(table.columns);
  if (columns.length === 0) return '';
  const rows = list(table.rows);
  const shown = rows.slice(0, MAX_TABLE_ROWS);
  const marked = new Set(list(table.highlight_rows));
  return `<div class="table-wrap"><b>${escape(table.title)}</b><table><thead><tr>${columns.map((head) => `<th>${cell(head)}</th>`).join('')}</tr></thead><tbody>${shown
    .map((row, index) => `<tr${marked.has(index) ? ' class="is-hl"' : ''}>${list(row).map((value) => `<td>${cell(value)}</td>`).join('')}</tr>`)
    .join('')}</tbody></table>${rows.length > shown.length ? `<p class="small">앞 ${shown.length}행만 표시 (전체 ${rows.length}행)</p>` : ''}</div>`;
}

function sourcesHtml(tbls: string[], tables: ReturnType<typeof tablesOf>) {
  if (tbls.length === 0) return '';
  const items = tbls.map((tbl) => {
    const info = tables[tbl] ?? {};
    const name = escape(info.name ?? tbl);
    const link = info.url ? `<a href="${escape(info.url)}" target="_blank" rel="noreferrer">${name} ↗</a>` : name;
    return `<li>${link}<small>${escape([info.survey, tbl].filter(Boolean).join(' · '))}</small></li>`;
  });
  return `<div class="sources"><b>KOSIS 통계표</b><ul>${items.join('')}</ul></div>`;
}

function caveatsHtml(caveats: string[]) {
  return caveats.length > 0 ? `<div class="caveats"><b>주의사항</b><ul>${caveats.map((caveat) => `<li>${escape(caveat)}</li>`).join('')}</ul></div>` : '';
}

function answerHtml(body: string, extra = '') {
  return `<div class="answer"><b>답변</b>${body ? `<div class="answer-text">${escape(body)}</div>` : '<p class="empty">답변이 생성되지 않았습니다.</p>'}${extra}</div>`;
}

/** 관리자 화면의 '최종 결과'와 같은 내용을 만듭니다. */
async function finalHtml(r: D, label?: string) {
  const m = r.modules;
  const answer = m?.answer;
  const body = String(answer?.answer ?? r.result?.answer ?? '');
  const charts = list(m?.drawn).filter((d) => d.status === 'drawn' && d.figure);
  const table = charts.length === 0 ? list(answer?.tables)[0] : null;
  const caveats = [...new Set(list(answer?.caveats ?? r.result?.caveats).map((c) => (typeof c === 'object' && c ? c.text : c)).filter(Boolean).map(String))];

  const figures: string[] = [];
  for (const d of charts) {
    const image = await chartImage(d.figure as PlotlyFigure, d.chart_type);
    const caption = d.title ? `<figcaption>${escape(d.title)}</figcaption>` : '';
    figures.push(`<figure>${caption}${image ? `<img src="${escape(image)}" alt="${escape(d.title ?? '통계 차트')}">` : '<p class="empty">차트를 그림으로 바꾸지 못했습니다.</p>'}</figure>`);
  }
  const visual = figures.join('') + (table ? tableHtml(table) : '');
  const extra = sourcesHtml(usedTables(r, charts), tablesOf(r)) + caveatsHtml(caveats);
  return `<div class="final${visual ? '' : ' is-single'}">${label ? `<h3>${escape(label)}</h3>` : ''}${visual ? `<div class="visual">${visual}</div>` : ''}${answerHtml(body, extra)}</div>`;
}

// ── 기대값 · 채점 (관리자 화면 오른쪽 칸과 같은 내용) ──

const MARK_ICON = { pass: '✓', fail: '✗', check: '?', na: '–' } as const;
type TableInfo = ReturnType<typeof tablesOf>;

function tableLink(tbl: string, tables: TableInfo) {
  const info = tables[tbl];
  return info?.url ? `<a href="${escape(info.url)}" target="_blank" rel="noreferrer">${escape(tbl)}</a>${info.name ? ` <small>${escape(info.name)}</small>` : ''}` : escape(tbl);
}

function lineHtml(stage: '최종' | '중간', title: string, line: CheckLine, expected?: string) {
  return `<li class="line is-${line.mark}"><span class="mark" title="${MARK_KO[line.mark]}">${MARK_ICON[line.mark]}</span><div>`
    + `<p class="line-head"><span class="stage">${stage}</span><b>${escape(title)}</b></p>`
    + `${expected !== undefined ? `<p class="kv"><span>기대</span><span>${expected}</span></p>` : ''}`
    + `<p class="kv"><span>실제</span><span>${escape(line.actual)}</span></p></div></li>`;
}

function gradeHtml(item: RunItem, tables: TableInfo) {
  const expected = item.expected;
  if (!expected) return '<div class="box grade"><h3>기대값 · 채점</h3><p class="empty">기대값이 연결되지 않은 쿼리입니다.</p></div>';
  const grade = item.result?.grade;
  const multi = expected.parts.length > 1;
  const meta = [expected.id && `문항 ${escape(expected.id)}`, expected.type && `유형 ${escape(expected.type)}`].filter(Boolean).join(' · ');
  const behavior = grade ? lineHtml('최종', '기대 동작', grade.behavior, escape(expectLabel(expected.expect))) : '';
  const parts = expected.parts.map((part, index) => {
    const result = grade?.parts[index];
    const tablesText = part.tables.length ? part.tables.map((tbl) => tableLink(tbl, tables)).join(', ') + (part.tables.length > 1 ? ' 중 하나' : '') : '없음';
    const binding = part.binding ? [part.binding.region && `지역 ${part.binding.region}`, part.binding.period && `시점 ${part.binding.period}`, part.binding.item && `항목 ‘${part.binding.item}’`].filter(Boolean).join(' · ') : '';
    const value = part.value ?? (expected.expect === 'answer' ? '숫자 없음' : '숫자 없음 · 선택지를 내야 함');
    const lines = result ? [
      part.value !== null ? lineHtml('최종', '답변 속 숫자', result.answer) : '',
      lineHtml('최종', '답변 · 계산에 쓴 통계표', result.table, tablesText),
      part.value !== null ? lineHtml('중간', '모듈 3 계산 값', result.calc) : '',
      lineHtml('중간', '검색 후보에 정답 표가 있나', result.search),
      part.binding && result.binding ? lineHtml('중간', '지역 · 시점 · 항목', result.binding, escape(binding)) : '',
    ].join('') : `<li class="small">정답 통계표: ${tablesText}${binding ? ` · ${escape(binding)}` : ''}</li>`;
    const reference = part.reference ? `<div class="ref"><b>모범 답변 · 참고</b><p>${escape(part.reference)}</p></div>` : '';
    return `<div class="part"><h4>${multi ? `물음 ${index + 1}` : '기대값'} <b class="value">${escape(value)}</b></h4><ul class="lines">${lines}</ul>${reference}</div>`;
  }).join('');
  const verdict = grade ? `<span class="verdict is-${grade.verdict}">${VERDICT_KO[grade.verdict]}</span>` : '<span class="verdict">채점 결과 없음</span>';
  return `<div class="box grade"><header><h3>기대값 · 채점</h3>${verdict}</header>${meta ? `<p class="small">${meta}</p>` : ''}`
    + `${behavior ? `<ul class="lines">${behavior}</ul>` : ''}${parts}${grade?.note ? `<p class="small">${escape(grade.note)}</p>` : ''}</div>`;
}

// ── 사람 피드백 ──

const groupColor = (key: CheckGroup['key']) => (key === 'etc' ? '#8a9794' : MODULE_COLORS[key]);
const dot = (key: CheckGroup['key']) => `<i class="dot" style="background:${groupColor(key)}"></i>`;

function feedbackHtml(item: RunItem) {
  const feedback = item.feedback;
  if (!feedback || !hasFeedback(feedback)) return '<div class="box feedback"><h3>사람 피드백</h3><p class="empty">피드백 없음</p></div>';
  const { known, unknown } = groupChecks(feedback.checks);
  const checks = [
    ...known.map(({ group, items }) => `<li>${dot(group.key)}<b>${escape(group.label)}</b><span>${items.map((entry) => escape(entry.label)).join(' · ')}</span></li>`),
    ...unknown.map((code) => `<li>${dot('etc')}<b>알 수 없는 항목</b><span>${escape(code)}</span></li>`),
  ].join('');
  const meta = feedback.updatedAt ? `<span class="small">${escape(feedback.updatedBy)} · ${escape(formatSavedAt(feedback.updatedAt))}</span>` : '';
  return `<div class="box feedback"><header><h3>사람 피드백</h3>${meta}</header>`
    + `${checks ? `<ul class="checks">${checks}</ul>` : '<p class="empty">체크한 항목 없음</p>'}`
    + `${feedback.note.trim() ? `<div class="note">${escape(feedback.note.trim())}</div>` : ''}</div>`;
}

// ── 맨 위 통계 ──

function tileHtml(label: string, value: number, note: string) {
  return `<div class="tile"><span>${escape(label)}</span><strong>${value.toLocaleString()}</strong><small>${escape(note)}</small></div>`;
}

function checkStatsHtml(stats: CheckStats) {
  if (stats.reviewed === 0) return '<div class="box"><h2>사람 피드백 체크리스트</h2><p class="empty">아직 사람 피드백이 없습니다.</p></div>';
  const groups = stats.groups.map((group) => `<tr><td>${dot(group.key)}${escape(group.label)}</td><td class="num">${group.checks}</td><td class="num">${group.runs}</td></tr>`).join('');
  const items = stats.items.map((entry) => `<tr><td>${dot(entry.groupKey)}${escape(entry.group)}</td><td>${escape(entry.label)}</td><td class="num">${entry.count}</td></tr>`).join('');
  return `<div class="box"><h2>사람 피드백 체크리스트</h2><p class="small">피드백 남긴 실행 ${stats.reviewed}개 · 체크한 실행 ${stats.checked}개 (같은 질문을 여러 번 실행했으면 실행마다 셉니다)</p>`
    + `<div class="stat-tables"><div><h4>모듈별</h4><table><thead><tr><th>모듈</th><th class="num">체크 수</th><th class="num">쿼리 수</th></tr></thead><tbody>${groups}</tbody></table></div>`
    + `<div><h4>항목별</h4>${items ? `<table><thead><tr><th>모듈</th><th>항목</th><th class="num">쿼리 수</th></tr></thead><tbody>${items}</tbody></table>` : '<p class="empty">체크한 항목 없음</p>'}</div></div></div>`;
}

function statsHtml(items: RunItem[], extraSkipped: number) {
  const s = resultCounts(items, extraSkipped);
  const tiles = [
    tileHtml('전체 쿼리', s.unique, s.skipped > 0 ? `${s.finished}개 완료 · ${s.skipped}개 건너뜀` : '실행 완료'),
    tileHtml('답변 생성', s.answered, `${s.finished}개 중 ${percentOf(s.answered, s.finished)}%`),
    tileHtml('그린 차트', s.charts, `${s.chartedQueries}개 쿼리`),
  ];
  if (s.hasExpected) tiles.push(tileHtml('정답', s.verdicts.pass, `채점 ${s.graded}개 중 ${percentOf(s.verdicts.pass, s.graded)}%`));
  const order: Verdict[] = ['pass', 'partial', 'fail', 'check'];
  const verdicts = s.hasExpected
    ? `<div class="box"><h2>채점 결과</h2><div class="verdicts">${order.map((key) => `<span class="verdict is-${key}">${VERDICT_KO[key]} ${s.verdicts[key]}</span>`).join('')}</div>`
      + `<p class="small">채점 ${s.graded}개 · 같은 질문을 여러 번 실행했으면 최신 실행 기준 · 종합 판정은 기대 동작과 최종 답변 속 숫자로 정함</p></div>`
    : '';
  return `<section class="stats"><div class="tiles">${tiles.join('')}</div>${verdicts}${checkStatsHtml(s.feedback)}</section>`;
}

async function itemHtml(item: RunItem, withGrade: boolean) {
  const head = `<header><span class="no">${numberOf(item.position)}</span><h2>${escape(item.question)}</h2></header>`;
  const result = item.result;
  let content: string;
  let tables: TableInfo = {};
  if (!result) {
    content = `<div class="final is-single">${answerHtml('', `<p class="small">${item.state === 'skipped' ? '실행하지 않은 쿼리입니다.' : '결과가 없습니다.'}</p>`)}</div>`;
  } else if (result.gz) {
    let responses: D[] | null = null;
    try {
      responses = (await decodeResponses(result.gz)) as unknown as D[];
    } catch {
      responses = null;
    }
    if (!responses || responses.length === 0) content = `<div class="final is-single">${answerHtml('', '<p class="small">저장된 결과를 열지 못했습니다.</p>')}</div>`;
    else {
      const parts: string[] = [];
      for (const [index, response] of responses.entries()) parts.push(await finalHtml(response, responses.length > 1 ? result.labels?.[index] ?? `응답 ${index + 1}` : undefined));
      content = parts.join('');
      // 기대값의 정답 표에 KOSIS 주소를 붙이려고 응답에 나온 표 정보를 모읍니다.
      tables = Object.assign({}, ...responses.map((response) => tablesOf(response)));
    }
  } else if (result.views.length > 0) {
    // 예전 형식 기록은 차트가 저장되어 있지 않아 답변만 보여줍니다.
    content = result.views
      .map((view) => `<div class="final is-single">${result.views.length > 1 ? `<h3>${escape(view.label)}</h3>` : ''}${answerHtml(view.answer, caveatsHtml(view.caveats))}</div>`)
      .join('');
  } else {
    content = `<div class="final is-single">${answerHtml('', result.message ? `<p class="small">${escape(result.message)}</p>` : '')}</div>`;
  }
  const review = `<div class="review${withGrade ? '' : ' is-single'}">${withGrade ? gradeHtml(item, tables) : ''}${feedbackHtml(item)}</div>`;
  return `<section class="query">${head}${content}${review}</section>`;
}

const STYLE = `
*{box-sizing:border-box}
body{margin:0;padding:32px 24px 48px;color:#1f2a27;background:#f3f7f6;font-family:'Pretendard Variable',Pretendard,system-ui,sans-serif;font-size:13px;line-height:1.55}
main{display:flex;flex-direction:column;gap:20px;max-width:1240px;margin:0 auto}
.top h1{margin:0;color:#1e2928;font-size:22px}
.top p{margin:4px 0 0;color:#6b7672}
.query{display:flex;flex-direction:column;gap:10px;break-inside:avoid}
.query>header{display:flex;align-items:baseline;gap:10px}
.query h2{margin:0;color:#1e2928;font-size:18px;font-weight:700;overflow-wrap:anywhere}
.no{color:#8a9794;font-size:13px;font-weight:700}
.final{display:grid;grid-template-columns:minmax(0,1.15fr) minmax(280px,.85fr);gap:12px 16px;padding:14px 16px 16px;background:#fff;border:1px solid #e2eae8;border-top:3px solid #6b998d;border-radius:12px}
.final.is-single{grid-template-columns:minmax(0,1fr)}
.final>h3{grid-column:1/-1;margin:0;color:#1e2928;font-size:14px}
.visual,.answer{display:flex;flex-direction:column;gap:10px;min-width:0}
figure{margin:0}
figcaption{margin-bottom:4px;font-weight:700}
figure img{display:block;width:100%;height:auto}
.answer>b{color:#1e2928}
.answer-text{padding:10px 12px;background:#fafcfb;border:1px solid #e2eae8;border-radius:8px;font-size:14.5px;white-space:pre-wrap;overflow-wrap:anywhere}
.sources,.caveats{padding:8px 10px;background:#f3f7f6;border-radius:8px;font-size:12.5px}
.sources ul,.caveats ul{margin:4px 0 0;padding:0;list-style:none;display:flex;flex-direction:column;gap:4px}
.caveats{color:#55625f;font-size:12px}
.caveats ul{padding-left:16px;list-style:disc;gap:0}
.sources li{display:flex;flex-direction:column;overflow-wrap:anywhere}
.sources small{color:#8a9794;font-size:11px}
a{color:#4e7a6e;font-weight:600;text-decoration:none}
a:hover{text-decoration:underline}
.table-wrap{overflow-x:auto}
table{width:100%;margin-top:4px;border-collapse:collapse;font-size:12px}
th,td{padding:4px 8px;text-align:left;border-bottom:1px solid #e2eae8;white-space:nowrap}
th{background:#f3f7f6}
tr.is-hl td{background:#e7f0ed;font-weight:600}
.small{margin:2px 0;color:#6b7672;font-size:12px}
.empty{margin:4px 0;color:#8a9794;font-style:italic}
.stats{display:flex;flex-direction:column;gap:12px}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:10px}
.tile{display:flex;flex-direction:column;gap:2px;padding:12px 16px;background:#fff;border:1px solid #e2eae8;border-radius:12px}
.tile span{color:#55625f;font-size:12px}
.tile strong{color:#1e2928;font-size:24px}
.tile small{color:#8a9794;font-size:11px}
.box{display:flex;flex-direction:column;gap:8px;min-width:0;padding:12px 16px;background:#fff;border:1px solid #e2eae8;border-radius:12px}
.box>header{display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:6px}
.box h2{margin:0;color:#1e2928;font-size:15px}
.box h3{margin:0;color:#1e2928;font-size:14px}
.box h4{margin:4px 0 2px;color:#55625f;font-size:12.5px}
.verdicts{display:flex;flex-wrap:wrap;gap:6px}
.verdict{padding:2px 12px;color:#55625f;background:#eef2f1;border-radius:999px;font-size:12.5px;font-weight:700}
.verdict.is-pass{color:#33584f;background:#dfece8}
.verdict.is-partial{color:#33584f;background:#fff;box-shadow:inset 0 0 0 1px #6b998d}
.verdict.is-fail{color:#c81e1e;background:#fee9e7}
.verdict.is-check{color:#55625f;background:#eef2f1;box-shadow:inset 0 0 0 1px #a9b5b2}
.stat-tables{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1.4fr);gap:16px}
.stat-tables th,.stat-tables td{white-space:normal}
.num{text-align:right}
.dot{display:inline-block;width:8px;height:8px;margin-right:6px;border-radius:50%;vertical-align:1px}
.review{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:12px}
.review.is-single{grid-template-columns:minmax(0,1fr)}
.grade{border-top:3px solid #55625f}
.feedback{border-top:3px solid #6b998d}
.part{display:flex;flex-direction:column;gap:6px;padding-top:8px;border-top:1px solid #e2eae8}
.part h4{display:flex;flex-wrap:wrap;align-items:baseline;gap:4px 10px;margin:0}
.value{color:#1e2928;font-size:17px}
.lines{display:flex;flex-direction:column;gap:6px;margin:0;padding:0;list-style:none}
.line{display:grid;grid-template-columns:22px minmax(0,1fr);gap:8px;padding:6px 8px;background:#fafcfb;border-radius:8px}
.line p{margin:0;overflow-wrap:anywhere}
.mark{display:grid;width:20px;height:20px;place-items:center;color:#55625f;background:#fff;border:1px solid #c9d3d1;border-radius:10px;font-size:11.5px;font-weight:700}
.line.is-pass .mark{color:#fff;background:#6b998d;border-color:#6b998d}
.line.is-fail .mark{color:#fff;background:#e02424;border-color:#e02424}
.line.is-check .mark{border-style:dashed;border-color:#8a9794}
.line.is-na{color:#8a9794}
.line-head{display:flex;flex-wrap:wrap;align-items:center;gap:6px;font-size:12.5px}
.stage{padding:0 6px;color:#55625f;background:#eef2f1;border-radius:4px;font-size:10.5px;font-weight:700}
.kv{display:grid;grid-template-columns:30px minmax(0,1fr);gap:6px;color:#55625f;font-size:12px}
.kv>span:first-child{color:#8a9794;font-weight:600}
.kv small{color:#8a9794}
.ref{padding:8px 10px;background:#f3f7f6;border-radius:8px;font-size:12px}
.ref p{margin:2px 0 0;white-space:pre-wrap;overflow-wrap:anywhere}
.checks{display:flex;flex-direction:column;gap:4px;margin:0;padding:0;list-style:none}
.checks li{display:flex;flex-wrap:wrap;align-items:baseline;gap:4px 8px;font-size:12.5px}
.checks li b{color:#1e2928}
.note{padding:8px 10px;background:#fafcfb;border:1px solid #e2eae8;border-radius:8px;white-space:pre-wrap;overflow-wrap:anywhere}
@media (max-width:900px){.final,.review,.stat-tables{grid-template-columns:minmax(0,1fr)}}
@media print{body{background:#fff;padding:0}}
`;

/** 보고서 HTML 글을 만듭니다. 맨 위 통계와 질문마다 최종 결과 · 기대값 · 사람 피드백을 담습니다. */
export async function buildHtmlReport(items: RunItem[], meta: string, extraSkipped = 0) {
  const withGrade = items.some((item) => item.expected);
  const sections: string[] = [];
  for (const item of items) sections.push(await itemHtml(item, withGrade));
  return `<!doctype html>
<html lang="ko">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>쿼리 테스트 답변 결과</title>
<style>${STYLE}</style>
</head>
<body>
<main>
<header class="top"><h1>쿼리 테스트 답변 결과</h1><p>${escape(meta)}</p></header>
${statsHtml(items, extraSkipped)}
${sections.join('\n')}
</main>
</body>
</html>
`;
}

/** 실행한 모든 쿼리를 HTML 파일로 내려받습니다. */
export async function downloadHtmlReport(fileName: string, items: RunItem[], meta: string, extraSkipped = 0) {
  const html = await buildHtmlReport(items, meta, extraSkipped);
  const url = URL.createObjectURL(new Blob([html], { type: 'text/html;charset=utf-8' }));
  const link = document.createElement('a');
  link.href = url;
  link.download = fileName;
  link.click();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}
