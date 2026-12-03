// 날짜별 오류·경고 비율 콤보차트.
// 막대: 그날 실행한 쿼리 수를 100%로 놓고 오류(빨강)·경고(주황)·나머지(회색)를 아래부터 쌓습니다.
// 꺾은선: 같은 % 눈금 위에 오류+경고 비율(막대의 빨강+주황 높이)을 날짜끼리 잇습니다. 쿼리를 안 돌린 날은 점을 찍지 않고 건너뜁니다.
import { useRef, useState, type KeyboardEvent } from 'react';
import type { DayStat, ReportFilters } from '../adapters/report';

const WEEK = ['일', '월', '화', '수', '목', '금', '토'];
const TICKS = [0, 25, 50, 75, 100];
const n = (value: number) => value.toLocaleString();
const shortDate = (date: Date) => `${date.getMonth() + 1}.${String(date.getDate()).padStart(2, '0')}`;
const longDate = (date: Date) => `${date.getMonth() + 1}월 ${date.getDate()}일 (${WEEK[date.getDay()]})`;
/** 꺾은선 점 높이 (정확한 비율) */
const ratio = (day: DayStat) => ((day.queries - day.clean) / day.queries) * 100;

type Kind = { tone: string; label: string; pick: (day: DayStat) => number };
const ERROR: Kind = { tone: 'is-error', label: '오류', pick: (day) => day.errors };
const WARN: Kind = { tone: 'is-warn', label: '경고', pick: (day) => day.warnings };

/** 심각도 필터에 맞는 구분 (나머지는 항상 마지막). 필터를 고르면 나머지는 '문제 없음'이 아니라 '그 외'입니다. */
function kindsOf(filters: ReportFilters): Kind[] {
  const rest: Kind = { tone: 'is-rest', label: filters.severity === 'all' && filters.module === 'all' ? '문제 없음' : '그 외', pick: (day) => day.clean };
  if (filters.severity === 'error') return [ERROR, rest];
  if (filters.severity === 'warning') return [WARN, rest];
  return [ERROR, WARN, rest];
}

/** 정수 %로 바꾸되 합이 꼭 100이 되게, 버린 소수점이 큰 쪽부터 1씩 더합니다. */
function percents(counts: number[]) {
  const total = counts.reduce((sum, count) => sum + count, 0);
  if (total === 0) return counts.map(() => 0);
  const raw = counts.map((count) => (count / total) * 100);
  const result = raw.map((value) => Math.floor(value));
  let left = 100 - result.reduce((sum, value) => sum + value, 0);
  const order = raw.map((_, index) => index).sort((a, b) => (raw[b] - result[b]) - (raw[a] - result[a]));
  for (const index of order) {
    if (left <= 0) break;
    result[index] += 1;
    left -= 1;
  }
  return result;
}

type Props = { days: DayStat[]; filters: ReportFilters };

export function DailyBars({ days, filters }: Props) {
  const [table, setTable] = useState(false);
  const [focused, setFocused] = useState(-1);
  const columns = useRef<(HTMLDivElement | null)[]>([]);
  const kinds = kindsOf(filters);
  const lineLabel = `${kinds.slice(0, -1).map((kind) => kind.label).join('+')} 비율`;
  const shares = (day: DayStat) => {
    const values = percents(kinds.map((kind) => kind.pick(day)));
    return kinds.map((kind, index) => ({ ...kind, count: kind.pick(day), share: values[index] }));
  };
  // 꺾은선 글자는 막대 칸들과 합이 맞도록 '100 - 나머지 %'로 씁니다.
  const lineShare = (day: DayStat) => 100 - shares(day)[kinds.length - 1].share;
  const describe = (day: DayStat) => (day.queries === 0
    ? `${longDate(day.date)}: 실행한 쿼리 없음`
    : `${longDate(day.date)}: 실행 쿼리 ${n(day.queries)}개 중 ${lineLabel} ${lineShare(day)}%, ${shares(day).map((row) => `${row.label} ${n(row.count)}개(${row.share}%)`).join(', ')}`);
  // 꺾은선: 가로는 막대 칸 가운데(0.5, 1.5, …), 세로는 % (위가 100)
  const points = days.flatMap((day, index) => (day.queries > 0 ? [{ x: index + 0.5, y: 100 - ratio(day) }] : []));
  const path = points.map((point, order) => `${order === 0 ? 'M' : 'L'}${point.x} ${point.y}`).join(' ');
  // 날짜 글자는 오늘부터 거꾸로 10개 안팎만 씁니다. 일주일 이하면 요일과 그날 쿼리 수도 씁니다 (쿼리가 적은 날의 비율은 크게 흔들립니다).
  const every = Math.ceil(days.length / 10);
  const withWeekday = days.length <= 7;
  // 키보드로 그래프에 들어오면 오늘(맨 오른쪽)부터 시작하고, 화살표로 날짜를 옮깁니다.
  const active = focused >= 0 && focused < days.length ? focused : days.length - 1;

  const move = (event: KeyboardEvent<HTMLDivElement>, index: number) => {
    const targets: Partial<Record<string, number>> = { ArrowLeft: index - 1, ArrowRight: index + 1, Home: 0, End: days.length - 1 };
    const next = targets[event.key];
    if (next === undefined || next < 0 || next >= days.length) return;
    event.preventDefault();
    setFocused(next);
    columns.current[next]?.focus();
  };

  return (
    <section className={`adm-chart adm-daily${withWeekday ? ' is-week' : ''}`} aria-label="날짜별 오류·경고 비율">
      <header>
        <h2>날짜별 오류·경고 비율</h2>
        <ul className="adm-legend">
          {kinds.map((kind) => <li key={kind.tone}><i className={kind.tone} />{kind.label}</li>)}
          <li><i className="is-line" />{lineLabel}</li>
        </ul>
        <span className="adm-grow" />
        <small>100% = 그날 실행한 쿼리 수 · 같은 쿼리는 그날 마지막 실행 1번만</small>
        <button type="button" className="adm-daily-switch" onClick={() => setTable((value) => !value)}>{table ? '그래프로 보기' : '표로 보기'}</button>
      </header>

      {table ? (
        <div className="adm-daily-table">
          <table>
            <thead>
              <tr>
                <th scope="col">날짜</th>
                <th scope="col">실행 쿼리</th>
                <th scope="col">{lineLabel}</th>
                {kinds.map((kind) => <th key={kind.tone} scope="col">{kind.label}</th>)}
              </tr>
            </thead>
            <tbody>
              {[...days].reverse().map((day) => (
                <tr key={day.key}>
                  <th scope="row">{longDate(day.date)}</th>
                  <td>{n(day.queries)}</td>
                  <td>{day.queries === 0 ? '-' : `${lineShare(day)}%`}</td>
                  {shares(day).map((row) => <td key={row.tone}>{day.queries === 0 ? '-' : `${row.share}% (${n(row.count)})`}</td>)}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <div className="adm-daily-chart">
          <div className="adm-daily-plot">
            {TICKS.map((tick) => (
              <span key={tick} className="adm-daily-tick" style={{ bottom: `${tick}%` }}><b>{tick}%</b></span>
            ))}
            <div className="adm-daily-cols" role="group" aria-label="날짜별 막대. 왼쪽·오른쪽 화살표로 날짜를 옮깁니다.">
              {days.map((day, index) => (
                <div
                  key={day.key}
                  ref={(node) => { columns.current[index] = node; }}
                  className="adm-daily-col"
                  role="img"
                  aria-label={describe(day)}
                  tabIndex={index === active ? 0 : -1}
                  onFocus={() => setFocused(index)}
                  onKeyDown={(event) => move(event, index)}
                >
                  {day.queries > 0 && (
                    <span className="adm-daily-stack">
                      {kinds.map((kind) => kind.pick(day) > 0 && <i key={kind.tone} className={kind.tone} style={{ flexGrow: kind.pick(day) }} />)}
                    </span>
                  )}
                  {day.queries > 0 && <span className="adm-daily-dot" style={{ bottom: `${ratio(day)}%` }} />}
                  {/* 설명 상자는 막대를 가리지 않게 옆에 띄웁니다. 왼쪽 절반은 오른쪽에, 오른쪽 절반은 왼쪽에 */}
                  <span className={`adm-daily-tip ${index < days.length / 2 ? 'is-right' : 'is-left'}`} aria-hidden="true">
                    <strong>{longDate(day.date)}</strong>
                    {day.queries === 0 ? <small>실행한 쿼리 없음</small> : (
                      <>
                        <small>실행 쿼리 {n(day.queries)}개 = 100%</small>
                        <span className="is-total"><i className="is-line" />{lineLabel}<b>{lineShare(day)}%</b><em>{n(day.queries - day.clean)}개</em></span>
                        {shares(day).map((row) => (
                          <span key={row.tone}><i className={row.tone} />{row.label}<b>{row.share}%</b><em>{n(row.count)}개</em></span>
                        ))}
                        {day.failed > 0 && <small>오류 중 백엔드 응답 실패 {n(day.failed)}개</small>}
                      </>
                    )}
                  </span>
                </div>
              ))}
            </div>
            {points.length > 1 && (
              <svg className="adm-daily-line" viewBox={`0 0 ${days.length} 100`} preserveAspectRatio="none" aria-hidden="true">
                <path className="is-casing" d={path} />
                <path d={path} />
              </svg>
            )}
            {days.every((day) => day.queries === 0) && <p className="adm-daily-empty">이 기간에 실행한 쿼리가 없습니다.</p>}
          </div>
          <div className="adm-daily-axis" aria-hidden="true">
            {days.map((day, index) => (
              <span key={day.key}>
                {(days.length - 1 - index) % every === 0 && <b>{shortDate(day.date)}{withWeekday ? ` ${WEEK[day.date.getDay()]}` : ''}</b>}
                {withWeekday && <small>{day.queries > 0 ? `쿼리 ${n(day.queries)}개` : '실행 없음'}</small>}
              </span>
            ))}
          </div>
        </div>
      )}
    </section>
  );
}
