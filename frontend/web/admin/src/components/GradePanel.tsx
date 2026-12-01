// 결과 상세의 오른쪽 칸: 기대값(정답)과 채점 결과
// 왼쪽 중간 단계와 나란히 보면서 어느 단계에서 어긋났는지 찾을 수 있게 '최종'과 '중간' 항목을 나눠 보여줍니다.
import type { ReactNode } from 'react';
import { expectLabel, MARK_KO, VERDICT_KO, type CheckLine, type Expected, type ExpectedBinding, type Grade, type Verdict } from '../adapters/grade';
import '../styles/grade.css';

const MARK_ICON = { pass: '✓', fail: '✗', check: '?', na: '–' } as const;
const VERDICT_SHORT: Record<Verdict, string> = { pass: '정답', partial: '일부', fail: '오답', check: '확인' };

/** 쿼리 목록의 '채점' 칸 */
export function GradeBadge({ verdict }: { verdict: Verdict | null | undefined }) {
  if (!verdict) return <>-</>;
  return <i className={`gd-badge is-${verdict}`} title={VERDICT_KO[verdict]}>{VERDICT_SHORT[verdict]}</i>;
}

function tablesText(tables: string[]) {
  if (tables.length === 0) return '없음';
  if (tables.length === 1) return tables[0];
  return tables.length <= 3 ? `${tables.join(', ')} 중 하나` : `${tables.slice(0, 3).join(', ')} 외 ${tables.length - 3}개 중 하나`;
}

function bindingText(binding: ExpectedBinding) {
  return [binding.region && `지역 ${binding.region}`, binding.period && `시점 ${binding.period}`, binding.item && `항목 ‘${binding.item}’`].filter(Boolean).join(' · ');
}

function Line({ stage, title, expected, line, hint }: { stage: '최종' | '중간'; title: string; expected?: ReactNode; line: CheckLine; hint?: string }) {
  return (
    <li className={`gd-line is-${line.mark}`}>
      <span className="gd-mark" role="img" aria-label={MARK_KO[line.mark]} title={MARK_KO[line.mark]}>{MARK_ICON[line.mark]}</span>
      <div>
        <p className="gd-line-head"><span className="gd-stage">{stage}</span><b>{title}</b></p>
        {expected !== undefined && <p className="gd-text" title={hint}><span>기대</span>{expected}</p>}
        <p className="gd-text"><span>실제</span>{line.actual}</p>
      </div>
    </li>
  );
}

type Props = { expected: Expected | null | undefined; grade: Grade | null | undefined };

export function GradePanel({ expected, grade }: Props) {
  if (!expected) {
    return (
      <aside className="gd-panel is-empty" aria-label="기대값과 채점">
        <h3>기대값 · 채점</h3>
        <p>이 쿼리에는 기대값이 연결되어 있지 않습니다.</p>
        <p className="gd-small">쿼리 테스트에서 기대값이 들어 있는 파일(admin_questions.csv 또는 coverage_testset.jsonl)을 불러와 실행하면 여기에 기대값과 채점 결과가 나옵니다.</p>
      </aside>
    );
  }

  const multi = expected.parts.length > 1;
  return (
    <aside className="gd-panel" aria-label="기대값과 채점">
      <header className="gd-head">
        <h3>기대값 · 채점</h3>
        <span className={`gd-verdict${grade ? ` is-${grade.verdict}` : ''}`}>{grade ? VERDICT_KO[grade.verdict] : '채점 결과 없음'}</span>
      </header>
      {(expected.id || expected.type) && (
        <dl className="gd-meta">
          {expected.id && <div><dt>문항</dt><dd>{expected.id}</dd></div>}
          {expected.type && <div><dt>유형</dt><dd>{expected.type}</dd></div>}
        </dl>
      )}

      <ul className="gd-lines">
        {grade
          ? <Line stage="최종" title="기대 동작" expected={expectLabel(expected.expect)} line={grade.behavior} />
          : <li className="gd-line is-na"><span className="gd-mark">–</span><div><p className="gd-line-head"><span className="gd-stage">최종</span><b>기대 동작</b></p><p className="gd-text"><span>기대</span>{expectLabel(expected.expect)}</p></div></li>}
      </ul>

      {expected.parts.map((part, index) => {
        const result = grade?.parts[index];
        const hasValue = part.value !== null;
        return (
          <section key={index} className="gd-part" aria-label={multi ? `물음 ${index + 1}` : '기대값'}>
            <h4>
              {multi ? `물음 ${index + 1}` : '기대값'}
              <b className="gd-value">{part.value ?? (expected.expect === 'answer' ? '숫자 없음' : '숫자 없음 · 선택지를 내야 함')}</b>
            </h4>
            {result ? (
              <ul className="gd-lines">
                {hasValue && <Line stage="최종" title="답변 속 숫자" line={result.answer} />}
                <Line stage="최종" title="답변 · 계산에 쓴 통계표" expected={tablesText(part.tables)} hint={part.tables.join(', ')} line={result.table} />
                {hasValue && <Line stage="중간" title="모듈 3 계산 값" line={result.calc} />}
                <Line stage="중간" title="검색 후보에 정답 표가 있나" line={result.search} />
                {part.binding && result.binding && <Line stage="중간" title="지역 · 시점 · 항목" expected={bindingText(part.binding)} line={result.binding} />}
              </ul>
            ) : (
              <p className="gd-small">정답 통계표: {tablesText(part.tables)}{part.binding ? ` · ${bindingText(part.binding)}` : ''}</p>
            )}
            {part.reference && (
              <div className="gd-ref">
                <b>모범 답변 · 참고</b>
                <p>{part.reference}</p>
              </div>
            )}
          </section>
        );
      })}

      {grade?.note && <p className="gd-small">{grade.note}</p>}
      <p className="gd-small">종합 판정은 기대 동작과 최종 답변 속 숫자로 정합니다. 통계표 · 계산 값 · 검색 · 좌표는 어느 단계에서 어긋났는지 찾기 위한 참고입니다.</p>
    </aside>
  );
}

/** 결과 상세를 왼쪽(중간 단계)과 오른쪽(기대값 · 채점) 2단으로 나눕니다. side가 없으면 1단입니다. */
export function GradeSplit({ side, children }: { side?: ReactNode; children: ReactNode }) {
  return (
    <div className={`gd-split${side ? '' : ' is-single'}`}>
      <div className="gd-split-main">{children}</div>
      {side && <div className="gd-split-side">{side}</div>}
    </div>
  );
}
