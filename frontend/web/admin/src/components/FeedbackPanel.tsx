// 결과 상세 오른쪽 칸의 기대값 아래: 사람이 남기는 피드백 (글 + 무엇이 문제였는지 체크리스트)
// 저장하면 팀 DB에 남아 팀원 누구나 보고 고칠 수 있습니다. 마지막으로 저장한 사람이 표시됩니다.
import { useState } from 'react';
import { CHECK_GROUPS, formatSavedAt, hasFeedback, type Feedback } from '../adapters/feedback';
import { moduleStyle } from '../adapters/moduleColors';
import { saveRunFeedback } from '../supabase/feedback';
import '../styles/grade.css';

type Draft = { note: string; checks: string[] };

// 저장하지 않고 상세를 접었다 다시 열어도 쓰던 내용이 남도록 실행마다 잠시 보관합니다 (새로고침하면 사라짐).
const drafts = new Map<string, Draft>();

const MAX_NOTE = 5000;
const sameChecks = (a: string[], b: string[]) => [...a].sort().join('\u001f') === [...b].sort().join('\u001f');

type Props = {
  /** 팀 DB에 저장된 실행 id. 없으면 피드백을 남길 수 없습니다. */
  runId?: string;
  feedback: Feedback | null | undefined;
  onSaved: (feedback: Feedback | null) => void;
};

export function FeedbackPanel({ runId, feedback, onSaved }: Props) {
  const saved: Draft = { note: feedback?.note ?? '', checks: feedback?.checks ?? [] };
  const [draft, setDraft] = useState<Draft>(() => (runId ? drafts.get(runId) : undefined) ?? saved);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');
  const dirty = draft.note.trim() !== saved.note.trim() || !sameChecks(draft.checks, saved.checks);
  const locked = !runId || saving;

  const change = (next: Draft) => {
    setDraft(next);
    setError('');
    if (runId) drafts.set(runId, next);
  };
  const toggle = (code: string) => change({ ...draft, checks: draft.checks.includes(code) ? draft.checks.filter((item) => item !== code) : [...draft.checks, code] });

  const save = async () => {
    if (!runId || saving || !dirty) return;
    setSaving(true);
    try {
      const result = await saveRunFeedback(runId, draft.note, draft.checks);
      drafts.delete(runId);
      onSaved(result);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : '피드백을 저장하지 못했습니다.');
    } finally {
      setSaving(false);
    }
  };

  const status = error || (saving ? '저장 중…' : dirty ? '저장하지 않은 변경이 있습니다' : hasFeedback(feedback) ? '저장됨' : '아직 피드백이 없습니다');

  return (
    <section className="gd-panel fb-panel" aria-label="사람 피드백">
      <header className="gd-head">
        <h3>사람 피드백</h3>
        {hasFeedback(feedback) && feedback?.updatedAt && <span className="gd-small fb-meta">마지막 저장 {feedback.updatedBy} · {formatSavedAt(feedback.updatedAt)}</span>}
      </header>
      {!runId && <p className="gd-small">팀 DB에 저장되지 않은 실행이라 피드백을 남길 수 없습니다.</p>}

      <fieldset className="fb-checks" disabled={locked}>
        <legend>무엇이 문제였나요? (여러 개 고를 수 있음)</legend>
        {CHECK_GROUPS.map((group) => (
          <div key={group.key} className="fb-group">
            {group.key === 'etc' ? <b>{group.label}</b> : <b className="adm-mod" style={moduleStyle(group.key)}>{group.label}</b>}
            <div>
              {group.items.map((item) => (
                <label key={item.code} className="fb-check">
                  <input type="checkbox" checked={draft.checks.includes(item.code)} onChange={() => toggle(item.code)} />
                  <span>{item.label}</span>
                </label>
              ))}
            </div>
          </div>
        ))}
      </fieldset>

      <label className="fb-note">
        <span>피드백</span>
        <textarea
          value={draft.note}
          maxLength={MAX_NOTE}
          rows={4}
          disabled={locked}
          placeholder="무엇이 문제였는지, 기대와 어떻게 달랐는지 적어 주세요. (Ctrl+Enter로 저장)"
          onChange={(event) => change({ ...draft, note: event.target.value })}
          onKeyDown={(event) => {
            if (event.key === 'Enter' && (event.ctrlKey || event.metaKey)) {
              event.preventDefault();
              void save();
            }
          }}
        />
      </label>

      <footer className="fb-actions">
        <span className={`gd-small${error ? ' fb-error' : ''}`} role={error ? 'alert' : 'status'}>{status}</span>
        <button type="button" className="adm-button is-compact" disabled={locked || !dirty} onClick={() => void save()}>피드백 저장</button>
      </footer>
    </section>
  );
}
