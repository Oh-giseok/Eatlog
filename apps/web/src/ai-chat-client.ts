import type { ReviewEvidence } from './customer-review-write';
import type { Plan } from './reservation-floor-plan';

export type AiForm = {action:'create_campaign';title:string;start_date:string;end_date:string;description:string;
  coupon?:{name:string;discount_amount:number;minimum_payment_amount:number}} |
  ({action:'create_review';visit_id:string} & ReviewEvidence) |
  {action:'create_phone_reservation'; store_id:string;contact_name:string;contact_phone:string;scheduled_start:string;party_size:number;table_id:string};
export type SlotList = { slots:{scheduled_start:string;available_table_count:number}[]; timezone:string };
export type PhoneLookup = (date:string,party:number,start?:string)=>Promise<SlotList | Plan | null>;
export function phoneLookup(sessionId:string,storeId:string):PhoneLookup {
  return (date,party,start)=>{
    const params=new URLSearchParams({store_id:storeId,service_date:date,party_size:String(party)});
    if(start)params.set('scheduled_start',start);
    return aiRequest('/sessions/'+encodeURIComponent(sessionId)+'/phone-availability?'+params.toString());
  };
}
export type AiMode = 'customer' | 'merchant';
export type AnswerMode = 'auto' | 'realistic' | 'balanced' | 'data' | 'analysis' | 'strategy' | 'creative';
export type AiSession = { id: string; mode: AiMode; store_id: string | null; created_at: string; title?: string | null; custom_title?: string | null };
export type StoreCard = { id: string; name: string; address: string; source?: 'kakao' | 'eatlog'; booking_supported?: boolean; category?: string | null; place_url?: string | null; phone?: string | null; latitude?: number | null; longitude?: number | null; image_url: string | null; menu: { name: string; price: string; currency: string; menu_kind?: string; menu_group?: string; is_best?: boolean; is_representative?: boolean; image_url?: string | null }[] };
export type AiReadView = { kind: string; display_metrics?: string[]; data?: Record<string, unknown> | Record<string, unknown>[]; shown?: number; more_results?: boolean; source_may_be_truncated?: boolean; scope?: string; current?: { start: string; end_exclusive: string; guest_count: number; visit_count: number }; previous?: { start: string; end_exclusive: string; guest_count: number; visit_count: number }; guest_difference?: number; guest_change_percent?: number | null; period_days?: number; visit_count?: number; start?: string; end?: string; customer_count?: number; date?: string; reservation_count?: number; not_admitted_reservations?: number; waiting_teams?: number; called_teams?: number; guest_count?: number; as_of?: string; status?: string; registered_count?: number; active_count?: number; inactive_count?: number; matched_count?: number; menus?: { name: string; description: string | null; price: string; currency: string; is_active: boolean }[]; policy?: Record<string, unknown>; plan_status?: string; plan_version?: number; max_capacity_without_parent_duplicates?: number; tables?: { name: string; min_capacity: number; max_capacity: number; is_active?: boolean; state?: string }[]; tables_more_results?: boolean; placements?: { name: string; x: string; y: string; width: string; height: string; rotation: string; shape_code: string }[]; placements_more_results?: boolean; active_placed_count?: number; counts?: Record<string, number>; paid_totals_by_currency?: { currency: string; paid_amount: string }[] };
export type AiUiAction = { action: 'open_page' | 'set_filter'; page: string; filter_name?: string; filter_value?: string; store_id?: string };
export type AiScreenContext = { page: string; reservation_step?: 'conditions' | 'choose_seat' | 'select_table' | 'edit_conditions'; reservation_start?: string; party_size?: number; selected_table_id?: string; selected_store_id?: string; selected_customer_ref?: string; selected_booking_ref?: string; selected_booking_kind?: 'reservation' | 'waitlist'; period_start?: string; period_end?: string };
export type AiWritePreview = { message?: string; timezone?: string; action: string; title?: string; before?: Record<string, unknown>; after?: Record<string, unknown>; confirmation_id: string | null; execution_available: boolean; state?: 'pending' | 'expired' | 'completed' | 'cancelled' | 'changed' | 'failed'; expires_at?: string; receipt?: Record<string, unknown>; availability_is_snapshot?: boolean };
export type ManualAnswerMode = 'realistic' | 'balanced' | 'data' | 'analysis' | 'strategy' | 'creative';
export type ReportLookup = { match_report?:string; format?:string|null; query?:string; download?:boolean; day?:string|null; current_only?:boolean };
export type ReportCard = { kind: "choose" } | ({kind:"list"} & ReportLookup) | { kind: "saved"; formats?: ("pdf" | "docx" | "json")[]; record_id?:string; report_id: string; format: "pdf" | "docx" | "json" };
export type AiMessage = { report_card?: ReportCard | null; applied_answer_mode?: ManualAnswerMode | null; id: string; sequence: number; role: 'user' | 'assistant'; content: string; created_at?: string; display_at?: string | null; store_cards?: StoreCard[] | null; read_views?: AiReadView[] | null; confirmations?: AiWritePreview[] | null; ui_actions?: AiUiAction[] | null };
export type AiAnswer = { answer: string; session_id: string; turn_id: string; tools_used: string[]; reservation_execution_available: false; store_cards?: StoreCard[]; read_views?: AiReadView[]; confirmations?: AiWritePreview[]; ui_actions?: AiUiAction[] };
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
export const decideAiConfirmation = (sessionId: string, turnId: string, decision: 'confirm' | 'cancel', storeId?: string | null) =>
  aiRequest<AiWritePreview>(`/sessions/${encodeURIComponent(sessionId)}/confirmations/${encodeURIComponent(turnId)}`, {
    method: 'POST', body: JSON.stringify({ decision, store_id: storeId }),
  });
export const deleteAiSession = (sessionId: string) =>
  aiRequest<void>(`/sessions/${encodeURIComponent(sessionId)}`, { method: 'DELETE' });
export type MerchantPageOptions = { scope?: string; name?: string; query?: string; booking_kind?: 'reservation' | 'waitlist'; status?: string; start_date?: string; end_date?: string };
export const readAiMerchantPage = (sessionId: string, kind: string, offset: number, options: MerchantPageOptions = {}) =>
  aiRequest<AiReadView>(`/sessions/${encodeURIComponent(sessionId)}/read-page`, {
    method: 'POST', body: JSON.stringify({ kind, offset, ...options }),
  });
export const sendAiMessage = (sessionId: string, message: string, requestKey: string, answerMode: AnswerMode, screenContext?: AiScreenContext) =>
  aiRequest<AiAnswer>(`/sessions/${encodeURIComponent(sessionId)}/messages`, {
    method: 'POST', body: JSON.stringify({ request_key: requestKey, message, answer_mode: answerMode, screen_context: screenContext }),
  });

export async function streamAiMessage(sessionId: string, message: string, requestKey: string, answerMode: AnswerMode,
  onProgress: (event: AiProgress) => void, signal?: AbortSignal, screenContext?: AiScreenContext, form?: AiForm, reportChoiceMessageId?: string, queueList?: 'waiting' | 'called'): Promise<AiAnswer> {
  let response: Response;
  try {
    response = await fetch(`/api/ai/sessions/${encodeURIComponent(sessionId)}/messages/stream`, {
      method: 'POST', credentials: 'include', headers: { 'Content-Type': 'application/json' }, signal,
      body: JSON.stringify({ request_key: requestKey, message, answer_mode: answerMode, screen_context: screenContext, form, report_choice_message_id:reportChoiceMessageId, queue_list:queueList }),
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
  // Only the local pointer is sensitive. The server keeps the conversation for
  // the same authenticated account to recover after another login or device.
  sessionStorage.removeItem(`eatlog-ai-new:${accountId}`);
}
