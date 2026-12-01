// 사람 피드백을 팀 DB에 저장하고 읽습니다. 쓰기는 schema.sql 의 adm_save_run_feedback 함수로만 합니다.
import { toFeedback, type Feedback } from '../adapters/feedback';
import { supabase } from './client';

// 주소 길이 제한을 넘지 않도록 나눠 읽습니다.
const READ_CHUNK = 50;

function toMessage(error: { message?: string; code?: string }) {
  const message = error.message ?? '';
  // schema.sql 을 다시 실행하기 전에는 함수가 없습니다.
  if (error.code === 'PGRST202' || message.includes('adm_save_run_feedback')) return '팀 DB에 피드백 기능이 아직 없습니다. 담당자가 Supabase에서 schema.sql을 다시 실행해야 합니다.';
  if (message.includes('ADMIN_LOGIN_REQUIRED') || message.includes('JWT')) return '로그인이 만료되었습니다. 다시 로그인해 주세요.';
  if (message.includes('ADMIN_PROFILE_MISSING')) return '팀원 정보가 등록되지 않았습니다. 담당자에게 계정 확인을 요청해 주세요.';
  if (message.includes('ADMIN_RUN_NOT_FOUND')) return '이 실행 기록을 찾을 수 없습니다. 삭제되었을 수 있습니다.';
  if (message.includes('ADMIN_FEEDBACK_TOO_LONG')) return '피드백은 5,000자까지 쓸 수 있습니다.';
  return '피드백을 저장하지 못했습니다. 인터넷 연결을 확인하고 다시 시도해 주세요.';
}

/** 저장한 피드백을 돌려줍니다. 글과 체크가 모두 비어 있으면 지우고 null 을 돌려줍니다. */
export async function saveRunFeedback(runId: string, note: string, checks: string[]): Promise<Feedback | null> {
  if (!supabase) throw new Error('Supabase 설정이 필요합니다.');
  const { data, error } = await supabase.rpc('adm_save_run_feedback', { p_run_id: runId, p_note: note, p_checks: checks });
  if (error) throw new Error(toMessage(error));
  const row = (Array.isArray(data) ? data[0] : data) as { updated_by_login?: string; updated_at?: string } | undefined;
  if (!row) return null;
  return toFeedback({ note: note.trim(), checks: [...new Set(checks)].sort(), updated_by_login: row.updated_by_login, updated_at: row.updated_at });
}

/** 실행 id → 피드백. 피드백 표가 아직 없거나 읽지 못하면 빈 결과를 돌려줍니다 (결과 화면은 그대로 열립니다). */
export async function fetchRunFeedback(runIds: string[]) {
  const out = new Map<string, Feedback>();
  if (!supabase || runIds.length === 0) return out;
  for (let start = 0; start < runIds.length; start += READ_CHUNK) {
    const { data, error } = await supabase.from('adm_run_feedback')
      .select('run_id,note,checks,updated_by_login,updated_at')
      .in('run_id', runIds.slice(start, start + READ_CHUNK));
    if (error) return out;
    for (const row of data ?? []) {
      const feedback = toFeedback(row);
      if (feedback) out.set(String((row as { run_id: string }).run_id), feedback);
    }
  }
  return out;
}
