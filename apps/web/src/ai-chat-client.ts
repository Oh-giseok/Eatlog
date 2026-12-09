export type AiMode = 'customer' | 'merchant';
export type AnswerMode = 'auto' | 'realistic' | 'balanced' | 'creative';
export type AiSession = { id: string; mode: AiMode; store_id: string | null; created_at: string };
export type StoreCard = { id: string; name: string; address: string; image_url: string | null; menu: { name: string; price: string; currency: string; image_url?: string | null }[] };
export type AiReadView = { kind: string; display_metrics?: string[]; data?: Record<string, unknown> | Record<string, unknown>[]; shown?: number; more_results?: boolean; source_may_be_truncated?: boolean; scope?: string; current?: { start: string; end_exclusive: string; guest_count: number; visit_count: number }; previous?: { start: string; end_exclusive: string; guest_count: number; visit_count: number }; guest_difference?: number; guest_change_percent?: number | null; period_days?: number; visit_count?: number; start?: string; end?: string; customer_count?: number; date?: string; reservation_count?: number; not_admitted_reservations?: number; waiting_teams?: number; called_teams?: number; guest_count?: number; as_of?: string };
export type AiWritePreview = { action: string; title?: string; before?: Record<string, unknown>; after?: Record<string, unknown>; confirmation_id: null; execution_available: false; availability_is_snapshot?: boolean };
export type AiMessage = { id: string; sequence: number; role: 'user' | 'assistant'; content: string; created_at?: string; store_cards?: StoreCard[] | null; read_views?: AiReadView[] | null; confirmations?: AiWritePreview[] | null };
export type AiAnswer = { answer: string; session_id: string; turn_id: string; tools_used: string[]; reservation_execution_available: false; store_cards?: StoreCard[]; read_views?: AiReadView[]; confirmations?: AiWritePreview[] };
export type AiProgress = { stage: 'started' | 'completed' | 'failed'; tool: string; message: string };

export class AiApiError extends Error {
  constructor(public status: number, public code: string) {
    super(status === 401 ? '로그인이 만료되었습니다. 다시 로그인해 주세요.'
      : status === 403 || status === 404 ? '이 대화나 매장에 접근할 권한이 없습니다.'
      : status === 409 ? '이전 요청을 처리 중입니다. 잠시 후 다시 확인해 주세요.'
      : status === 0 ? '네트워크 연결을 확인한 뒤 다시 시도해 주세요.'
      : '요청을 처리하는 중 문제가 발생했어요. 다시 시도해 주세요.');
  }
}

async function aiRequest<T>(path: string, init: RequestInit = {}): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`/api/ai${path}`, { ...init, credentials: 'include', headers: { 'Content-Type': 'application/json', ...init.headers } });
  } catch { throw new AiApiError(0, 'NETWORK_ERROR'); }
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    throw new AiApiError(response.status, body?.error?.code || body?.detail?.code || `HTTP_${response.status}`);
  }
  if (response.status === 204) return undefined as T;
  return response.json() as Promise<T>;
}

export const listAiSessions = (signal?: AbortSignal) => aiRequest<AiSession[]>('/sessions', { signal });
export const createAiSession = (mode: AiMode, storeId: string | null, requestKey: string) =>
  aiRequest<AiSession>('/sessions', { method: 'POST', body: JSON.stringify({ request_key: requestKey, mode, store_id: storeId }) });
export const listAiMessages = (sessionId: string, signal?: AbortSignal) =>
  aiRequest<{ session: AiSession; messages: AiMessage[] }>(`/sessions/${encodeURIComponent(sessionId)}/messages`, { signal });
export const deleteAiSession = (sessionId: string) =>
  aiRequest<void>(`/sessions/${encodeURIComponent(sessionId)}`, { method: 'DELETE' });
export const sendAiMessage = (sessionId: string, message: string, requestKey: string, answerMode: AnswerMode) =>
  aiRequest<AiAnswer>(`/sessions/${encodeURIComponent(sessionId)}/messages`, {
    method: 'POST', body: JSON.stringify({ request_key: requestKey, message, answer_mode: answerMode }),
  });

export async function streamAiMessage(sessionId: string, message: string, requestKey: string, answerMode: AnswerMode,
  onProgress: (event: AiProgress) => void, signal?: AbortSignal): Promise<AiAnswer> {
  let response: Response;
  try {
    response = await fetch(`/api/ai/sessions/${encodeURIComponent(sessionId)}/messages/stream`, {
      method: 'POST', credentials: 'include', headers: { 'Content-Type': 'application/json' }, signal,
      body: JSON.stringify({ request_key: requestKey, message, answer_mode: answerMode }),
    });
  } catch { throw new AiApiError(0, 'NETWORK_ERROR'); }
  if (!response.ok || !response.body) throw new AiApiError(response.status, `HTTP_${response.status}`);
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = '';
  try {
    while (true) {
      const { done, value } = await reader.read();
      buffer = (buffer + decoder.decode(value || new Uint8Array(), { stream: !done })).replace(/\r\n/g, '\n');
      let boundary = buffer.indexOf('\n\n');
      while (boundary !== -1) {
        const block = buffer.slice(0, boundary);
        buffer = buffer.slice(boundary + 2);
        const kind = block.match(/^event: (.+)$/m)?.[1];
        const data = block.match(/^data: (.+)$/m)?.[1];
        if (data && kind) {
          const parsed = JSON.parse(data);
          if (kind === 'progress') onProgress(parsed as AiProgress);
          if (kind === 'error') throw new AiApiError(parsed.status, parsed.code);
          if (kind === 'result') return parsed as AiAnswer;
        }
        boundary = buffer.indexOf('\n\n');
      }
      if (done) throw new AiApiError(0, 'STREAM_INTERRUPTED');
    }
  } finally { reader.releaseLock(); }
}

export const aiSessionKey = (accountId: string, mode: AiMode, storeId: string | null) =>
  `eatlog-ai:${accountId}:${mode}:${storeId ?? 'customer'}`;

export function clearAiSessionOnLogout(accountId: string) {
  for (const key of Object.keys(sessionStorage)) {
    if (key.startsWith(`eatlog-ai:${accountId}:`) || key.startsWith(`eatlog-ai-pending:eatlog-ai:${accountId}:`)) sessionStorage.removeItem(key);
  }
  sessionStorage.setItem(`eatlog-ai-new:${accountId}`, '1');
}
