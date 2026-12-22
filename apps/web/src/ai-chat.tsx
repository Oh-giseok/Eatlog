import React from 'react';
import { MerchantChoices, type Choice } from './merchant-choices';
import { Box, Button, Card, CardContent, Menu, MenuItem, Stack, Typography } from '@mui/material';
import { CrmPageHeading, crmPagePadding } from './crm-page-ui';
import { CrmGlyph } from './crm-review-ui';
import { AiApiError, aiSessionKey, type AiScreenContext, type AiMessage, type AiMode, type AiProgress, type AiSession, type AnswerMode, type StoreCard, createAiSession, listAiMessages, listAiSessions, readAiMerchantPage, streamAiMessage } from './ai-chat-client';
import { ReportArtifacts, ReportFormatChoice } from "./crm-report-artifacts";
import { MissingConditions } from './ai-entry-forms';
import { MerchantResults, Avatar, ChatMessage, ChatProgress, CustomerReadView, MerchantReadView, StoreResults, SuggestionIcon, WritePreviewView } from './ai-chat-parts';
import './ai-chat.css';
import { ChevronIcon } from './chevron-icon';


const suggestions = {
  customer: [
    ['음식점 찾기', '수원에서 파스타를 판매하는 매장을 알려주세요.'],
    ['예약', '제 예약 내역과 현재 상태를 알려주세요.'],
    ['웨이팅', '현재 제 웨이팅 순서와 호출 상태가 궁금해요.'],
    ['이용 기록', '최근에 방문한 음식점을 알려주세요.'],
  ],
  merchant: [
    ['매장 운영', '오늘 매장 운영 현황을 정리해 주세요.'],
    ['예약·웨이팅', '아직 입장하지 않은 예약 고객이 있나요?'],
    ['방문 관리', '오늘 방문 현황을 정리해 주세요.'],
    ['고객 관리', '고객 목록에서 방문 내역을 확인하고 싶어요.'],
    ['운영 분석', '최근 운영 보고서의 주요 내용을 알려주세요.'],
  ],
} satisfies Record<AiMode, string[][]>;

const merchantModes = {
  auto: ['자동 모드', '질문에 맞는 방식으로 답해요'],
  analysis: ['분석 모드', '매장 수치와 차이의 원인을 짚어요'],
  strategy: ['전략 모드', '비용과 인력을 고려해 실행 순서를 정해요'],
  creative: ['창의 모드', '새로운 아이디어와 시험 방법을 제안해요'],
} as const;
const modeIcons = { auto: 'sparkle', analysis: 'chart', strategy: 'target', creative: 'bulb' } as const;
type MerchantMode = keyof typeof merchantModes;

type BookingSelection = { kind: 'reservation' | 'waitlist'; id: string };
type Attempt = { queueList?: 'waiting' | 'called'; reportChoiceMessageId?: string; form?: import('./ai-chat-client').AiForm; sentAt?:string; selection?: AiScreenContext; customerRef?: string; booking?: BookingSelection; message: string; key: string; answerMode: AnswerMode };
function customerSelection(view: {kind: string}) {
  const record = view as {selected?: boolean; data?: {customer_ref?: unknown}; customer_ref?: unknown};
  const ref = view.kind === 'store_customer' && record.selected ? record.data?.customer_ref : record.customer_ref;
  return typeof ref === 'string' ? ref : null;
}
function RetryIcon() {
  return <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true"><path d="M20 11a8 8 0 1 0-2.5 6" /><path d="M20 4v7h-7" /></svg>;
}



const merchantPages = ['dashboard', 'crm_customers', 'crm_reservations', 'crm_waitlist', 'crm_visits', 'crm_sales', 'crm_settings', 'crm_complaints', 'crm_reviews', 'crm_staff', 'crm_campaigns', 'crm_pos'] as const;
type MerchantPage = typeof merchantPages[number];
const merchantCardPage: Record<string, MerchantPage> = {
  get_own_store_operations: 'crm_settings', store_current_policy: 'crm_settings', store_menu_settings: 'crm_settings',
  store_pos_menu: 'crm_settings', store_layout_overview: 'crm_settings', store_current_seats: 'crm_pos',
  store_today_operations: 'dashboard', store_visit_summary: 'crm_sales', store_customer_overview: 'crm_customers',
  store_customer_attributed_payments: 'crm_customers',
  store_reservations: 'crm_reservations', store_reservation: 'crm_reservations', store_operations_report: 'crm_sales',
  store_today_reservation_people: 'crm_reservations',
  store_booking_comparison: 'crm_sales', store_booking_status_list: 'crm_reservations', store_booking_name_candidates: 'crm_reservations',
  store_waitlist: 'crm_waitlist', store_waitlist_entry: 'crm_waitlist', store_current_waiting: 'crm_waitlist', store_active_waitlist: 'crm_waitlist',
  store_field_customer_candidates: 'crm_waitlist',
  store_visits: 'crm_visits', store_visit: 'crm_visits', store_customers: 'crm_customers', store_customer: 'crm_customers',
  store_current_visits: 'crm_visits',
  store_current_visitor_people: 'crm_visits',
  store_customer_name_candidates: 'crm_customers', store_repeat_visits: 'crm_customers',
  store_reviews: 'crm_reviews', store_review_report: 'crm_reviews', store_complaints: 'crm_complaints', store_complaint: 'crm_complaints', store_complaint_summary: 'crm_complaints',
  store_coupon_history:'crm_campaigns', store_pos_arrivals:'crm_pos', store_pos_tables:'crm_pos', store_staff_summary:'crm_staff', store_conversation_index:'crm_sales',
  store_phone_groups: 'crm_customers', store_anonymous_visits: 'crm_customers', store_pos_segments: 'crm_sales',
  store_pos_report: 'crm_sales', store_order_detail: 'crm_sales', store_recorded_payments: 'crm_sales',
  store_daily_report: 'crm_sales', store_sales_summary: 'crm_sales', store_visit_comparison: 'crm_sales',
  store_refunds: 'crm_sales', store_no_show_report: 'crm_sales',
  store_customer_visit_analysis: 'crm_customers', store_customer_booking_analysis: 'crm_customers', store_customer_payment_menu_analysis: 'crm_customers',
  store_selected_customer_membership: 'crm_customers',
};
const merchantPageLabels: Record<MerchantPage, string> = { dashboard: '대시보드', crm_customers: '고객 CRM', crm_reservations: '예약 관리', crm_waitlist: '웨이팅 관리', crm_visits: '방문 관리', crm_sales: '분석 리포트', crm_settings: '매장 설정', crm_complaints: '불편 접수', crm_reviews: '리뷰', crm_staff: '직원 관리', crm_campaigns: '이벤트·쿠폰', crm_pos: 'POS' };

// Keep native mouse selection active while the pointer rests at the edge of the log.
function trackTextDrag(log: HTMLDivElement) {
  let frame = 0;
  let x = 0, y = 0;
  const stop = () => {
    cancelAnimationFrame(frame);
    frame = 0;
    log.classList.remove('is-selecting');
    window.removeEventListener('mousemove', move);
    window.removeEventListener('mouseup', stop);
    window.removeEventListener('blur', stop);
  };
  const scroll = () => {
    frame = 0;
    const selection = window.getSelection();
    if (!selection || selection.isCollapsed || !log.contains(selection.anchorNode)) return;
    const box = log.getBoundingClientRect();
    const edge = Math.min(36, box.height / 4);
    const distance = y - Math.max(box.top + edge, Math.min(y, box.bottom - edge));
    if (!distance) return;
    const before = log.scrollTop;
    log.scrollTop += Math.sign(distance) * Math.min(10, Math.ceil(Math.abs(distance) / 4));
    if (before === log.scrollTop) return;
    const caret = document.caretPositionFromPoint?.(
      Math.max(box.left + 6, Math.min(x, box.right - 12)),
      Math.max(box.top + 4, Math.min(y, box.bottom - 4)),
    );
    if (caret && log.contains(caret.offsetNode)) selection.extend(caret.offsetNode, caret.offset);
    frame = requestAnimationFrame(scroll);
  };
  const move = (event: MouseEvent) => {
    if (!(event.buttons & 1)) return stop();
    x = event.clientX;
    y = event.clientY;
    if (!frame) frame = requestAnimationFrame(scroll);
  };
  const start = (event: MouseEvent) => {
    if (event.button !== 0 || (event.target instanceof Element && event.target.closest('button, input, textarea, select, a, [draggable=true]'))) return;
    log.classList.add('is-selecting');
    window.addEventListener('mousemove', move);
    window.addEventListener('mouseup', stop);
    window.addEventListener('blur', stop);
  };
  log.addEventListener('mousedown', start);
  return () => {
    stop();
    log.removeEventListener('mousedown', start);
  };
}

export function AiChat({ mode, storeId = null, accountId, newChatRequest = 0, onLogin, onStoreNavigate, onCustomerNavigate, onMerchantNavigate, screenPage = 'dashboard', workspace = false, sessionRequest, onTurnComplete, onSessionStateChange, externalBusy = false }: { mode: AiMode; storeId?: string | null; accountId: string; newChatRequest?: number; onLogin?: () => void; onStoreNavigate?: (id: string, page: 'detail' | 'reservation') => void; onCustomerNavigate?: (page: 'history' | 'notifications' | 'support' | 'booking-list') => void; onMerchantNavigate?: (page: MerchantPage) => void; screenPage?: MerchantPage; workspace?: boolean; sessionRequest?: { id: string }; onSessionStateChange?: (state: { accountId: string; storeId: string | null; id: string | null; title: string | null; messageCount: number; busy: boolean; loading: boolean }) => void; onTurnComplete?: () => void; externalBusy?: boolean }) {
  const [session, setSession] = React.useState<AiSession | null>(null);
  const [messages, setMessages] = React.useState<AiMessage[]>([]);
  const [input, setInput] = React.useState('');
  const [attempt, setAttempt] = React.useState<Attempt | null>(null);
  const [busy, setBusy] = React.useState(false);
  const busyRef = React.useRef(false);
  const [loading, setLoading] = React.useState(true);
  const [error, setError] = React.useState<AiApiError | null>(null);
  const [panelOpen, setPanelOpen] = React.useState(false);
  const suggestionsRef = React.useRef<HTMLDivElement>(null);
  React.useEffect(() => {
    if (!panelOpen) return;
    const outside = (event: Event) => {
      if (event.target instanceof Element && event.target.closest('.eatlog-ai-plus')) return;
      const panel = suggestionsRef.current;
      if (!panel) return;
      if (!event.composedPath().includes(panel) ||
          (mode === 'merchant' && event.type === 'click' && event.target instanceof Element && !event.target.closest('button'))) {
        setPanelOpen(false);
      }
    };
    const escape = (event: KeyboardEvent) => { if (event.key === 'Escape') setPanelOpen(false); };
    document.addEventListener('pointerdown', outside, true);
    document.addEventListener('click', outside, true);
    document.addEventListener('keydown', escape);
    return () => {
      document.removeEventListener('pointerdown', outside, true);
      document.removeEventListener('click', outside, true);
      document.removeEventListener('keydown', escape);
    };
  }, [mode, panelOpen]);
  const [progress, setProgress] = React.useState<AiProgress[]>([]);
  const [selectedStore, setSelectedStore] = React.useState<StoreCard | null>(null);
  const [booking, setBooking] = React.useState<BookingSelection>();
  const [selectedCustomerRef, setSelectedCustomerRef] = React.useState<string | null>(null);
  const [refresh, setRefresh] = React.useState(0);
  const scrollRef = React.useRef<HTMLDivElement>(null);
  React.useEffect(() => {
    if (scrollRef.current) return trackTextDrag(scrollRef.current);
  }, [workspace, session?.id]);
  const nearBottom = React.useRef(true);
  const [showJump, setShowJump] = React.useState(false);
  const updateScrollPosition = React.useCallback(() => {
    const log = scrollRef.current;
    if (!log) return;
    nearBottom.current = log.scrollHeight - log.scrollTop - log.clientHeight < 75;
    setShowJump(!nearBottom.current);
  }, []);
  const jumpToLatest = () => {
    const log = scrollRef.current;
    if (!log) return;
    log.scrollTo({ top: log.scrollHeight, behavior: 'instant' });
    updateScrollPosition();
  };
  const inputRef = React.useRef<HTMLTextAreaElement>(null);
  const generation = React.useRef(0);
  const abortRef = React.useRef<AbortController | null>(null);
  const sessionRequestKey = React.useRef(crypto.randomUUID());
  const previousNew = React.useRef(newChatRequest);
  const storageKey = aiSessionKey(accountId, mode, storeId);
  const [selection, setSelection] = React.useState<{ scope: string; mode: MerchantMode }>();
  const [modeAnchor, setModeAnchor] = React.useState<HTMLButtonElement | null>(null);
  const selectedMode = mode === 'merchant' && selection?.scope === storageKey ? selection.mode : 'auto';
  const currentTitle = mode === 'merchant' ? session?.custom_title || null : session?.title || messages.find(message => message.role === 'user')?.content || null;
  React.useEffect(() => { onSessionStateChange?.({ accountId, storeId, id: session?.id ?? null, title: currentTitle, messageCount: messages.length, busy, loading }); }, [accountId, storeId, session?.id, currentTitle, messages.length, busy, loading, onSessionStateChange]);

  React.useEffect(() => {
    const currentGeneration = ++generation.current;
    const newConversation = previousNew.current !== newChatRequest;
    previousNew.current = newChatRequest;
    if (newConversation) { sessionStorage.removeItem(storageKey); sessionStorage.setItem(`eatlog-ai-pending:${storageKey}`, '1'); }
    abortRef.current?.abort(); abortRef.current = null;
    busyRef.current = false; setBusy(false); setProgress([]);
    sessionRequestKey.current = crypto.randomUUID();
    setSession(null); setMessages([]); setAttempt(null); setInput(''); setError(null); setSelectedStore(null); setSelectedCustomerRef(null); setBooking(undefined);
    setLoading(true); setPanelOpen(false);
    nearBottom.current = true;
    setShowJump(false);
    (async () => {
      try {
        if (sessionRequest) {
          const history = await listAiMessages(sessionRequest.id);
          if (generation.current !== currentGeneration) return;
          if (history.session.id !== sessionRequest.id || history.session.mode !== mode || history.session.store_id !== storeId) {
            throw new AiApiError(403, 'AI_SESSION_SCOPE');
          }
          sessionStorage.setItem(storageKey, history.session.id);
          sessionStorage.removeItem(`eatlog-ai-pending:${storageKey}`);
          setSession(history.session);
          setMessages(history.messages);
        } else if (sessionStorage.getItem(`eatlog-ai-pending:${storageKey}`) === '1') {
          sessionStorage.removeItem(storageKey);
          // A new conversation stays local until its first user message is sent.
        } else {
          const sessions = await listAiSessions();
          if (generation.current !== currentGeneration) return;
          const selected = sessions.find(item => item.id === sessionStorage.getItem(storageKey) && item.mode === mode && item.store_id === storeId)
            || sessions.find(item => item.mode === mode && item.store_id === storeId);
          if (selected) {
            const history = await listAiMessages(selected.id);
            if (generation.current !== currentGeneration) return;
            if (history.session.mode !== mode || history.session.store_id !== storeId) throw new AiApiError(403, 'AI_SESSION_SCOPE');
            sessionStorage.setItem(storageKey, selected.id);
            setSession(history.session); setMessages(history.messages);
            const prior = [...history.messages].reverse().flatMap(item => item.read_views ?? []).find(view =>
              ['store_customers','store_customer_name_candidates','store_customer','store_customer_visit_analysis',
               'store_customer_booking_analysis','store_customer_payment_menu_analysis'].includes(view.kind));
            if (prior) setSelectedCustomerRef(customerSelection(prior));
          } else {
            sessionStorage.removeItem(storageKey);
          }
        }
      } catch (cause) { if (generation.current === currentGeneration) setError(cause instanceof AiApiError ? cause : new AiApiError(0, 'NETWORK_ERROR')); }
      finally { if (generation.current === currentGeneration) setLoading(false); }
    })();
    return () => { generation.current++; abortRef.current?.abort(); };
  }, [mode, storeId, accountId, newChatRequest, refresh, storageKey, sessionRequest]);

  React.useLayoutEffect(() => {
    const log = scrollRef.current;
    if (log && nearBottom.current && !log.classList.contains('is-selecting')) log.scrollTo({ top: log.scrollHeight, behavior: busy ? 'instant' : 'smooth' });
  }, [messages, attempt, busy, progress, error]);
  React.useLayoutEffect(() => { if (inputRef.current) { inputRef.current.style.height = '48px'; const height = Math.min(Math.max(inputRef.current.scrollHeight, 48), 120); inputRef.current.style.height = `${height}px`; inputRef.current.style.overflowY = height >= 120 ? 'auto' : 'hidden'; } }, [input]);

  const ensureSession = async () => {
    const current = session || await createAiSession(mode, storeId, sessionRequestKey.current);
    if (current.mode !== mode || current.store_id !== storeId) throw new AiApiError(403, 'AI_SESSION_SCOPE');
    return current;
  };
  const send = async (pending: Attempt) => {
    if (busyRef.current || loading || externalBusy || (error?.status === 401 || error?.status === 403 || error?.status === 404)) return;
    const currentGeneration = generation.current;
    const sentAttempt = { ...pending, sentAt: pending.sentAt ?? new Date().toISOString() };
    busyRef.current = true; setBusy(true); setError(null); setAttempt(sentAttempt); setPanelOpen(false); setProgress([{ stage: 'started', tool: 'request', message: '답변을 준비하고 있어요...' }]); nearBottom.current = true;
    const controller = new AbortController(); abortRef.current = controller;
    let posted = false;
    try {
      const current = await ensureSession();
      if (generation.current !== currentGeneration) return;
      setSession(current);
      sessionStorage.setItem(storageKey, current.id);
      sessionStorage.removeItem(`eatlog-ai-pending:${storageKey}`);
      const result = await streamAiMessage(current.id, pending.message, pending.key, pending.answerMode, event => {
        if (generation.current === currentGeneration) setProgress(items => {
          const current = items.filter(item => item.tool !== 'request' && item.tool !== event.tool);
          return [...current, event];
        });
      }, controller.signal, mode === 'merchant' ? { page: merchantPages.includes(screenPage) && !['crm_settings', 'crm_complaints'].includes(screenPage) ? screenPage : 'dashboard', selected_store_id: storeId ?? undefined,
        selected_customer_ref: pending.customerRef ?? (pending.booking || pending.queueList ? undefined : selectedCustomerRef ?? undefined),
        selected_booking_ref: pending.booking?.id, selected_booking_kind: pending.booking?.kind } : pending.selection ?? (selectedStore ? { page: 'store_detail', selected_store_id: selectedStore.id } : undefined), pending.form, pending.reportChoiceMessageId, pending.queueList);
      posted = true;
      if (generation.current !== currentGeneration) return;
      const history = await listAiMessages(current.id);
      if (generation.current !== currentGeneration) return;
      if (result.session_id !== current.id || history.session.id !== current.id ||
        history.session.mode !== mode || history.session.store_id !== storeId) throw new AiApiError(403, 'AI_SESSION_SCOPE');
      const latest = history.messages[history.messages.length - 1]?.read_views ?? [];
      if (mode === 'merchant') {
        const selected = latest.find(view => ['store_customer','store_customer_visit_analysis',
          'store_customer_booking_analysis','store_customer_payment_menu_analysis'].includes(view.kind) && customerSelection(view));
        if (latest.some(view => ['store_customers','store_customer_name_candidates'].includes(view.kind))) setSelectedCustomerRef(null);
        else if (selected) setSelectedCustomerRef(customerSelection(selected));
      }
      setMessages(history.messages); setAttempt(null); setProgress([]); onTurnComplete?.();
      if (history.messages[history.messages.length-1]?.report_card?.kind === "saved") {
        window.dispatchEvent(new CustomEvent("eatlog:report-saved", {detail:current.id}));
      }
    } catch (cause) {
      if (generation.current !== currentGeneration) return;
      const issue = cause instanceof AiApiError ? cause : new AiApiError(0, 'NETWORK_ERROR');
      setError(issue); setProgress([]);
      if (!posted && issue.code === 'AI_CONTACT_CLARIFICATION_REQUIRED') {
        setAttempt(null);
        setInput(current => current || pending.message);
        return;
      }
      if ([401, 403, 404].includes(issue.status)) {
        setMessages([]); setSession(null); setAttempt(null); sessionStorage.removeItem(storageKey);
      }
      if (!posted && issue.status >= 500) setAttempt({ ...sentAttempt, key: crypto.randomUUID() });
    } finally { if (generation.current === currentGeneration) { busyRef.current = false; setBusy(false); abortRef.current = null; } }
  };

  const prepareForm = busy || loading || externalBusy ? undefined : (form: import('./ai-chat-client').AiForm) => {
    void send({form,message:form.action==='create_review'?'리뷰 작성 내용을 확인해 주세요.':form.action==='create_campaign'?'캠페인 생성 내용을 확인해 주세요.':'전화 예약 내용을 확인해 주세요.',
      key:crypto.randomUUID(),answerMode:mode==='customer'?'auto':selectedMode});
  };
  const submit = (event: React.FormEvent) => {
    event.preventDefault();
    const message = input.trim();
    if (!message || message.length > 2000 || busyRef.current || loading || externalBusy || attempt) return;
    setInput('');
    void send({ message, key: crypto.randomUUID(), answerMode: selectedMode, booking });
  };

  const chooseExample = (example: string) => {
    setInput(current => current.trim() ? `${current.trimEnd()}\n${example}` : example);
    setPanelOpen(false);
    requestAnimationFrame(() => inputRef.current?.focus());
  };
  const askStore = (card: StoreCard) => {
    if (busyRef.current || attempt || card.source === 'kakao' || !card.booking_supported) return;
    setSelectedStore(card);
    void send({ message: `${card.name} 매장에서 예약하고 싶어요.`, key: crypto.randomUUID(),
      answerMode: 'auto', selection: { page: 'store_detail', selected_store_id: card.id } });
  };
  const selectCustomer = (ref: string) => {
    if (busyRef.current || loading || externalBusy) return;
    if (clarify) setInput('');
    setBooking(undefined); setSelectedCustomerRef(ref);
    void send({ message: '선택한 고객 상세 보여줘', key: crypto.randomUUID(), answerMode: selectedMode, customerRef: ref });
  };
  const clarify = mode === 'merchant' && error?.code === 'AI_CONTACT_CLARIFICATION_REQUIRED';
  const blocked = error && [401, 403, 404].includes(error.status);
  const intro = mode === 'customer'
    ? ['안녕하세요! 오늘은 어떤 음식점을 찾고 계신가요?', '음식점 검색부터 예약, 웨이팅까지 도와드릴게요.']
    : ['안녕하세요! 오늘의 매장 운영을 도와드릴게요.', '예약, 웨이팅, 고객관리에 필요한 정보를 편하게 물어보세요.'];

  const conversation = <section className="eatlog-ai-chat" data-ai-mode={mode} aria-label={mode === 'customer' ? '고객 AI 대화' : '매장 AI 대화'}>
    <div ref={scrollRef} className="eatlog-ai-messages" role="log" aria-label="AI 대화" aria-live="polite" onScroll={updateScrollPosition}>
      {!loading && !messages.length && !attempt && !blocked && <div className="eatlog-ai-row eatlog-ai-row-assistant">
        <Avatar /><div className="eatlog-ai-response"><span className="eatlog-ai-name">EatLog AI</span><div className="eatlog-ai-bubble">{intro[0]}<br /><span className="eatlog-ai-subtext">{intro[1]}</span></div></div>
      </div>}
      {messages.map((item,index) => <ChatMessage key={item.id} role={item.role} content={item.content} displayAt={item.display_at}
        decision={mode==='merchant' && item.role==='assistant' && item.read_views?.some(v=>v.kind==='decision_options')}
        appliedMode={mode==='merchant' ? item.applied_answer_mode : undefined}>
          {mode === "merchant" && storeId && session && item.report_card && (item.report_card.kind === "choose"
            ? <ReportFormatChoice disabled={busy || externalBusy || loading || item !== messages[messages.length-1]}
                save={fmt => void send({message:fmt+"로 저장해 줘.",reportChoiceMessageId:item.id,key:crypto.randomUUID(),answerMode:selectedMode})}/>
            : <ReportArtifacts storeId={storeId} recordId={item.report_card.kind==="saved" ? item.report_card.record_id ?? session.id : session.id} lookup={item.report_card.kind==="list"?item.report_card:undefined} only={item.report_card.kind === "saved" ? item.report_card : undefined}/>)}
          {item.role === 'assistant' && item.confirmations?.map((preview, i) => <WritePreviewView key={`${preview.action}-${i}`} preview={preview} mode={mode} storeId={storeId} sessionId={session?.id}
            onCampaigns={onMerchantNavigate?()=>onMerchantNavigate("crm_campaigns"):undefined} blocked={busy || loading || Boolean(externalBusy)}
            onEdit={mode==='customer' && !busy && item===messages[messages.length-1] ? ()=>{
              const floor=messages.slice(-2).flatMap(m=>m.read_views??[]).find(v=>v.kind==='reservation_floor_plan') as Record<string,unknown>|undefined;
              void send({message:'확정 전 방문 조건을 다시 선택할게요.',key:crypto.randomUUID(),answerMode:'auto',
                selection:floor?.scheduled_start && floor.store_id && floor.party_size ? {page:'reservation',reservation_step:'conditions',
                  selected_store_id:String(floor.store_id),reservation_start:String(floor.scheduled_start),party_size:Number(floor.party_size)} : undefined});
            }:undefined}
            onDecision={async card => {
              const activeGeneration = generation.current;
              if (mode==='merchant' && card.state!=='pending') {
                setBooking(undefined); setSelectedCustomerRef(null);
              }
              if (session && card.state === 'completed') {
                const history = await listAiMessages(session.id);
                if (activeGeneration === generation.current && history.session.id === session.id) {
                  setMessages(current => current.some(message => message.id === item.id)
                    ? [...history.messages, ...current.filter(message => message.sequence > (history.messages[history.messages.length - 1]?.sequence ?? 0))]
                    : current);
                }
              } else {
                setMessages(current => current.map(message => message.id === item.id
                  ? { ...message, content: card.message ?? message.content,
                    confirmations: message.confirmations?.map(old => old.confirmation_id === card.confirmation_id ? card : old) }
                  : message));
              }
            }} />)}
          {mode === 'customer' && item.role === 'assistant' && (Boolean(item.store_cards?.length) || item.read_views?.some(v => ['place_search', 'search_external_places'].includes(v.kind))) && <StoreResults
            local={item.store_cards ?? []} limited={item.store_cards?.length === 20}
            lookup={item.read_views?.find(v => v.kind === 'place_search') as { query?: string; regions?: string[]; categories?: string[] } | undefined}
            legacy={item.read_views?.flatMap(v => v.kind === 'search_external_places' ? ((v as { places?: StoreCard[] }).places ?? []).map(p => ({ ...p, source: 'kakao' as const, menu: [], image_url: null })) : []) ?? []}
            onNavigate={onStoreNavigate} onAsk={askStore} />}
          {mode==='merchant' && item.role==='assistant' && index===messages.length-1 && item.read_views?.map((v,i) =>
            v.kind==='merchant_choices' ? <MerchantChoices key={i} choices={(v as unknown as {choices: Choice[]}).choices}
              disabled={busy || loading || Boolean(externalBusy || blocked || attempt)}
              submit={message => void send({message,key:crypto.randomUUID(),answerMode:selectedMode})}/> : null)}
          {item.role==='assistant' && index===messages.length-1 && !busy && item.read_views?.map((v,i)=>v.kind==='missing_conditions' ?
            <MissingConditions key={i} inputs={(v as Record<string,unknown>).inputs} fill={chooseExample}/> : null)}
          {mode === 'customer' && item.role === 'assistant' && item.read_views?.filter(v => !['missing_conditions','place_search', 'search_external_places'].includes(v.kind) && !(v.kind === 'search_public_menus_by_price' && item.store_cards?.length)).map((view, i) => <CustomerReadView formMessage={view.kind==='my_reviewable_visits' && messages[index-1]?.role==='user'?messages[index-1].content:undefined} onPrepareForm={prepareForm} key={`${view.kind}-${i}`} view={view} onSelection={busy || loading || externalBusy || (view.kind.startsWith("reservation_") && item !== messages[messages.length - 1]) ? undefined : (message, selection) => void send({ message, selection, key: crypto.randomUUID(), answerMode: 'auto' })} onStoreNavigate={onStoreNavigate} onCustomerNavigate={onCustomerNavigate} />)}
          {mode === 'merchant' && item.role === 'assistant' && item.read_views && <MerchantResults views={item.read_views.filter(v=>v.kind!=='missing_conditions' && v.kind!=='merchant_choices')} render={(view,i,views)=><React.Fragment key={i}>
            <MerchantReadView onQueueList={status => {
              if (busyRef.current || loading || externalBusy || attempt) return;
              setSelectedCustomerRef(null); setBooking(undefined);
              void send({message: status === 'waiting' ? '대기 목록 보기' : '호출 목록 보기',
                queueList: status, key: crypto.randomUUID(), answerMode: selectedMode});
            }} answer={item.content} formMessage={view.kind==='store_phone_booking_form' && messages[index-1]?.role==='user'?messages[index-1].content:undefined} sessionId={session?.id} onPrepareForm={index===messages.length-1 ? prepareForm : undefined} view={view} loadPage={session ? (kind, offset, options) => readAiMerchantPage(session.id, kind, offset, options) : undefined} onSelectCustomer={selectCustomer} onSelectBooking={(kind, id) => {
            if (busyRef.current || loading || externalBusy) return;
            if (clarify) setInput('');
            setSelectedCustomerRef(null); setBooking({ kind, id });
            void send({ message: `선택한 ${kind === 'reservation' ? '예약' : '웨이팅'} 상세 보여줘`, key: crypto.randomUUID(), answerMode: selectedMode, booking: { kind, id } });
          }} />{onMerchantNavigate && merchantCardPage[view.kind] && !views.slice(0, i).some(other => merchantCardPage[other.kind] === merchantCardPage[view.kind]) && <button type="button" className="eatlog-ai-read-link eatlog-ai-open-screen" onClick={() => onMerchantNavigate(merchantCardPage[view.kind])}>{merchantPageLabels[merchantCardPage[view.kind]]} 화면 열기</button>}</React.Fragment>} />}
          {mode === 'merchant' && item.role === 'assistant' && item.ui_actions?.filter((action, i, actions) =>
            action.action === 'open_page' && !action.store_id && merchantPages.includes(action.page as MerchantPage) &&
            !item.read_views?.some(view => merchantCardPage[view.kind] === action.page) &&
            actions.findIndex(other => other.action === 'open_page' && other.page === action.page) === i
          ).map(action => onMerchantNavigate && <button type="button" className="eatlog-ai-read-link eatlog-ai-open-screen" key={action.page} onClick={() => onMerchantNavigate(action.page as MerchantPage)}>{merchantPageLabels[action.page as MerchantPage]} 화면 열기</button>)}
      </ChatMessage>)}
      {attempt && <ChatMessage role="user" content={attempt.message} displayAt={attempt.sentAt}/>}
      {busy && progress.length > 0 && <ChatProgress progress={progress}/>}
      {clarify && session && <div className="eatlog-ai-row eatlog-ai-row-assistant">
        <Avatar /><div className="eatlog-ai-response">
          <div className="eatlog-ai-bubble" role="status">
            {messages.at(-1)?.read_views?.some(v => v.kind === 'store_active_waitlist' || v.kind === 'store_waitlist')
              ? '웨이팅은 자동으로 호출됩니다. 고객 이름 대신 대기번호로 상태를 확인해 주세요.'
              : messages.at(-1)?.read_views?.some(v => v.kind === 'store_today_reservation_people' || v.kind === 'store_reservations')
              ? '이름만으로 예약을 특정할 수 없어요. 위 목록에서 예약 시간과 인원을 확인하고 해당 예약을 선택해 주세요.'
              : '이름만으로 고객을 확인할 수 없어요. 고객 목록에서 연락처나 최근 방문을 확인한 뒤 선택해 주세요.'}
          </div>
        </div>
      </div>}
      {error && !clarify && <div className="eatlog-ai-row eatlog-ai-row-assistant" role="alert"><Avatar /><div className="eatlog-ai-response"><span className="eatlog-ai-name">EatLog AI</span><div className="eatlog-ai-bubble eatlog-ai-error">
        <span>{error.code==='AI_REPORT_RENDERER_OUTDATED' ? '최신 보고서 생성기로 전환 중입니다. 잠시 후 다시 저장해 주세요.' : error.code==='AI_REPORT_EMPTY' ? '분석할 대화 내용이 없습니다.' : error.code==='AI_REPORT_CHOICE_EXPIRED' ? '형식 선택이 만료되었습니다. 다시 저장을 요청해 주세요.' : error.code.startsWith('AI_REPORT_') ? '보고서를 저장하지 못했습니다. 다시 시도해 주세요.' : error.status === 401 ? '다시 로그인이 필요해요.' : error.status === 404 ? '대화를 찾지 못했어요. 새 대화를 시작해 주세요.' : error.status === 403 ? (mode === 'customer' ? '해당 정보를 조회할 수 없어요.' : '해당 정보를 조회하거나 처리할 권한이 없어요.') : error.status === 0 ? '네트워크 연결을 확인해 주세요.' : error.status === 409 ? '이전 요청의 상태를 확인 중입니다. 잠시 후 다시 확인해 주세요.' : '요청을 처리하는 중 문제가 발생했어요.'}</span>
        {error.status === 401 && onLogin && <button type="button" className="eatlog-ai-error-action" onClick={onLogin}>로그인하기</button>}
        {error.status === 404 && <button type="button" className="eatlog-ai-error-action" onClick={() => setRefresh(n => n + 1)}>새 대화 시작</button>}
        {!blocked && <button type="button" className="eatlog-ai-error-action" disabled={busy} onClick={() => attempt ? void send(attempt) : setRefresh(n => n + 1)}><RetryIcon />다시 시도</button>}
      </div></div></div>}
    </div>

    {showJump && <div className="eatlog-ai-jump-anchor">
      <button type="button" className="eatlog-ai-jump" aria-label="최신 메시지로 이동" title="최신 메시지로 이동"
        onClick={jumpToLatest}>
        <svg aria-hidden="true" width="22" height="22" viewBox="0 0 24 24" fill="none"
          stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
          <path d="M12 4v16m-7-7 7 7 7-7" />
        </svg>
      </button>
    </div>}
    <div className="eatlog-ai-composer-area">
      {!workspace && !panelOpen && <div className={mode === 'merchant' ? 'eatlog-ai-mode-row' : undefined}><button type="button" className="eatlog-ai-panel-hint" aria-expanded="false" aria-controls="eatlog-ai-suggestions" onClick={() => setPanelOpen(true)} disabled={Boolean(blocked)}>
        {mode === 'customer' ? '이런 것도 물어볼 수 있어요' : '이런 업무도 도와드릴 수 있어요'} <ChevronIcon size={13} />
      </button>
        {mode === 'merchant' && <>
          <button type="button" className="eatlog-ai-mode-button" aria-haspopup="menu" aria-expanded={Boolean(modeAnchor)} disabled={busy || loading || externalBusy} onClick={event => setModeAnchor(event.currentTarget)}>
            <CrmGlyph name={modeIcons[selectedMode]} size={14} />
            {merchantModes[selectedMode][0]} <svg width="12" height="12" viewBox="0 0 12 12" fill="none" stroke="currentColor" aria-hidden="true"><path d="m3 4.5 3 3 3-3" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round"/></svg>
          </button>
          <Menu anchorEl={modeAnchor} open={Boolean(modeAnchor) && !busy} onClose={() => setModeAnchor(null)} anchorOrigin={{ vertical: 'top', horizontal: 'right' }} transformOrigin={{ vertical: 'bottom', horizontal: 'right' }} slotProps={{ paper: { sx: { maxWidth: 'calc(100vw - 32px)', color: '#102841', border: '1px solid #dce4eb', borderRadius: 2, boxShadow: '0 4px 14px #10284118' } } }}>
            {(Object.keys(merchantModes) as MerchantMode[]).map(key => <MenuItem key={key} sx={{ gap: 1.25, py: .8, fontSize: 13 }} role="menuitemradio" aria-checked={key === selectedMode} selected={key === selectedMode} onClick={() => { if (!busyRef.current) setSelection({ scope: storageKey, mode: key }); setModeAnchor(null); }}>
              <CrmGlyph name={modeIcons[key]} size={17} /><span><strong>{merchantModes[key][0]}</strong><br/><small>{merchantModes[key][1]}</small></span><span aria-hidden="true" style={{ marginLeft: 'auto', paddingLeft: 12 }}>{key === selectedMode ? '✓' : ''}</span>
            </MenuItem>)}
          </Menu>
        </>}
      </div>}
      {panelOpen && <div ref={suggestionsRef} id="eatlog-ai-suggestions" className="eatlog-ai-panel">
        <div className="eatlog-ai-panel-heading"><strong>{mode === 'customer' ? '무엇을 도와드릴까요?' : '어떤 업무가 필요하신가요?'}</strong><button type="button" aria-label="질문 예시 닫기" onClick={() => setPanelOpen(false)}><svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18" /></svg></button><small>아래 예시 외에도 자유롭게 질문하실 수 있어요.</small></div>
        <div className="eatlog-ai-panel-list">{suggestions[mode].map(([category, example]) => <button type="button" key={category} className="eatlog-ai-example-row" onClick={() => chooseExample(example)}><SuggestionIcon category={category} /><span><strong>{category}</strong><small>{example}</small></span><span aria-hidden="true">↗</span></button>)}</div>
      </div>}
      <form className="eatlog-ai-composer" onSubmit={submit}>
        <button type="button" className={`eatlog-ai-plus ${panelOpen ? 'eatlog-ai-plus-open' : ''}`} aria-label={panelOpen ? '질문 예시 닫기' : '질문 예시 열기'} aria-expanded={panelOpen} aria-controls="eatlog-ai-suggestions" onClick={() => setPanelOpen(open => !open)} disabled={Boolean(blocked)}><svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden="true"><path d={panelOpen ? "M6 6l12 12M18 6L6 18" : "M12 5v14M5 12h14"} /></svg></button>
        <textarea ref={inputRef} rows={1} maxLength={2000} aria-label="궁금한 내용 입력" placeholder="궁금한 내용을 입력하세요" value={input} onChange={event => setInput(event.target.value)} onKeyDown={event => { if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing && event.keyCode !== 229) { event.preventDefault(); if (!busyRef.current) event.currentTarget.form?.requestSubmit(); } }} disabled={loading || externalBusy || Boolean(blocked)} />
        <button type="submit" className="eatlog-ai-send" aria-label="전송" disabled={!input.trim() || busy || loading || externalBusy || Boolean(blocked) || Boolean(attempt)}><svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M12 20V4m-6 6 6-6 6 6" /></svg></button>
      </form>
    </div>
  </section>;
  if (!workspace) return conversation;
  return <Stack spacing={2.5} sx={{ p: crmPagePadding }}>
    <CrmPageHeading title="AI 어시스턴트" description="매장 운영과 고객관리에 필요한 내용을 물어보세요.">
      <Stack direction="row" gap={1} flexWrap="wrap">
        <Button variant="outlined" startIcon={<CrmGlyph name="refresh" />} disabled={busy || loading} onClick={() => setRefresh(value => value + 1)}>새로고침</Button>
        <Button variant="contained" startIcon={<CrmGlyph name="download" />} disabled>내보내기</Button>
      </Stack>
    </CrmPageHeading>
    <Box className="crm-ai-workspace">
      <Stack spacing={2} sx={{ minWidth: 0 }}>
        <Card component="article" className="crm-ai-card"><CardContent>
          <Typography component="h2" variant="h6" fontWeight={900}>추천 질문</Typography>
          <Typography color="text.secondary" sx={{ mb: 2 }}>질문을 선택하면 입력창에 들어갑니다.</Typography>
          <Stack gap={1}>
            {[1, 3, 2, 4].map(index => {
              const [category, example] = suggestions.merchant[index];
              return <Button variant="outlined" key={category} className="crm-ai-question" disabled={loading || busy || Boolean(blocked) || Boolean(attempt)}
                startIcon={<SuggestionIcon category={category} />} endIcon={<ChevronIcon size={14} />} onClick={() => chooseExample(example)}>{example}</Button>;
            })}
          </Stack>
        </CardContent></Card>
        <Card component="article" className="crm-ai-card"><CardContent>
          <Typography component="h2" variant="h6" fontWeight={900}>사용 가능 기능</Typography>
          <Stack gap={1.5} sx={{ mt: 1.5 }}>
            {[
              ['예약·웨이팅 요약', '예약과 웨이팅의 처리 현황을 확인합니다.'],
              ['고객 기록 조회', '매장 고객의 방문 이력을 조회합니다.'],
              ['운영 데이터 요약', '방문과 결제 등 매장 운영 기록을 요약합니다.'],
            ].map(([label, detail]) => <Stack key={label} direction="row" gap={1} alignItems="flex-start">
              <Box sx={{ display: 'grid', placeItems: 'center', width: 30, height: 30, flexShrink: 0, bgcolor: '#E5EEFC', borderRadius: '50%' }}><CrmGlyph name="check" size={17} /></Box>
              <Box><Typography fontWeight={850}>{label}</Typography><Typography variant="body2" color="text.secondary">{detail}</Typography></Box>
            </Stack>)}
          </Stack>
        </CardContent></Card>
      </Stack>
      <Card component="article" className="crm-ai-card crm-ai-conversation">
        <Box className="crm-ai-conversation-heading">
          <Typography component="h2" variant="h6" fontWeight={900}>AI 대화</Typography>
          <Typography color="text.secondary">매장 운영, 방문 이력과 운영 지표를 자유롭게 질문하세요.</Typography>
        </Box>
        {conversation}
      </Card>
    </Box>
  </Stack>;
}
