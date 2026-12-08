import React from 'react';
import { Box, Button, Card, CardContent, Stack, Typography } from '@mui/material';
import { CrmPageHeading, crmPagePadding } from './crm-page-ui';
import { CrmGlyph } from './crm-review-ui';
import { AiApiError, aiSessionKey, type AiMessage, type AiMode, type AiProgress, type AiSession, type AnswerMode, type StoreCard, createAiSession, listAiMessages, listAiSessions, streamAiMessage } from './ai-chat-client';
import { Markdown, MerchantReadView, StoreCardView, SuggestionIcon, WritePreviewView } from './ai-chat-parts';
import './ai-chat.css';

const avatar = '/images/eatlog-ai-avatar.png';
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
    ['고객 관리', '특정 고객의 방문 내역을 확인하고 싶어요.'],
    ['운영 분석', '최근 운영 보고서의 주요 내용을 알려주세요.'],
  ],
} satisfies Record<AiMode, string[][]>;

type Attempt = { message: string; key: string; answerMode: AnswerMode };

function Avatar() {
  return <img className="eatlog-ai-avatar" src={avatar} alt="" width="32" height="32" />;
}

function RetryIcon() {
  return <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true"><path d="M20 11a8 8 0 1 0-2.5 6" /><path d="M20 4v7h-7" /></svg>;
}

export function AiChat({ mode, storeId = null, accountId, newChatRequest = 0, onLogin, onStoreNavigate, workspace = false }: { mode: AiMode; storeId?: string | null; accountId: string; newChatRequest?: number; onLogin?: () => void; onStoreNavigate?: (id: string, page: 'detail' | 'reservation') => void; workspace?: boolean }) {
  const [session, setSession] = React.useState<AiSession | null>(null);
  const [messages, setMessages] = React.useState<AiMessage[]>([]);
  const [input, setInput] = React.useState('');
  const [attempt, setAttempt] = React.useState<Attempt | null>(null);
  const [busy, setBusy] = React.useState(false);
  const busyRef = React.useRef(false);
  const [loading, setLoading] = React.useState(true);
  const [error, setError] = React.useState<AiApiError | null>(null);
  const [panelOpen, setPanelOpen] = React.useState(false);
  const [progress, setProgress] = React.useState<AiProgress[]>([]);
  const [selectedStore, setSelectedStore] = React.useState<StoreCard | null>(null);
  const [refresh, setRefresh] = React.useState(0);
  const bottomRef = React.useRef<HTMLDivElement>(null);
  const scrollRef = React.useRef<HTMLDivElement>(null);
  const nearBottom = React.useRef(true);
  const inputRef = React.useRef<HTMLTextAreaElement>(null);
  const generation = React.useRef(0);
  const abortRef = React.useRef<AbortController | null>(null);
  const sessionRequestKey = React.useRef(crypto.randomUUID());
  const previousNew = React.useRef(newChatRequest);
  const storageKey = aiSessionKey(accountId, mode, storeId);

  React.useEffect(() => {
    const currentGeneration = ++generation.current;
    const newConversation = previousNew.current !== newChatRequest;
    previousNew.current = newChatRequest;
    if (newConversation) { sessionStorage.removeItem(storageKey); sessionStorage.setItem(`eatlog-ai-pending:${storageKey}`, '1'); }
    abortRef.current?.abort(); abortRef.current = null;
    busyRef.current = false; setBusy(false); setProgress([]);
    sessionRequestKey.current = crypto.randomUUID();
    setSession(null); setMessages([]); setAttempt(null); setInput(''); setError(null); setSelectedStore(null);
    setLoading(true); setPanelOpen(false);
    nearBottom.current = true;
    (async () => {
      try {
        const afterLogout = sessionStorage.getItem(`eatlog-ai-new:${accountId}`) === '1' && !sessionStorage.getItem(storageKey);
        if (sessionStorage.getItem(`eatlog-ai-pending:${storageKey}`) === '1' || afterLogout) {
          sessionStorage.removeItem(storageKey);
          const created = await createAiSession(mode, storeId, sessionRequestKey.current);
          if (generation.current !== currentGeneration) return;
          sessionStorage.setItem(storageKey, created.id);
          sessionStorage.removeItem(`eatlog-ai-pending:${storageKey}`);
          setSession(created);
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
            setSession(selected); setMessages(history.messages);
          }
        }
      } catch (cause) { if (generation.current === currentGeneration) setError(cause instanceof AiApiError ? cause : new AiApiError(0, 'NETWORK_ERROR')); }
      finally { if (generation.current === currentGeneration) setLoading(false); }
    })();
    return () => { generation.current++; abortRef.current?.abort(); };
  }, [mode, storeId, accountId, newChatRequest, refresh, storageKey]);

  React.useLayoutEffect(() => { if (nearBottom.current) bottomRef.current?.scrollIntoView({ block: 'end', behavior: busy ? 'instant' : 'smooth' }); }, [messages, attempt, busy, progress, error]);
  React.useLayoutEffect(() => { if (inputRef.current) { inputRef.current.style.height = '48px'; const height = Math.min(Math.max(inputRef.current.scrollHeight, 48), 120); inputRef.current.style.height = `${height}px`; inputRef.current.style.overflowY = height >= 120 ? 'auto' : 'hidden'; } }, [input]);

  const send = async (pending: Attempt) => {
    if (busyRef.current || loading || (error?.status === 401 || error?.status === 403 || error?.status === 404)) return;
    const currentGeneration = generation.current;
    busyRef.current = true; setBusy(true); setError(null); setAttempt(pending); setPanelOpen(false); setProgress([]); nearBottom.current = true;
    const controller = new AbortController(); abortRef.current = controller;
    let posted = false;
    try {
      const current = session || await createAiSession(mode, storeId, sessionRequestKey.current);
      if (generation.current !== currentGeneration) return;
      if (current.mode !== mode || current.store_id !== storeId) throw new AiApiError(403, 'AI_SESSION_SCOPE');
      setSession(current);
      sessionStorage.setItem(storageKey, current.id);
      const result = await streamAiMessage(current.id, pending.message, pending.key, pending.answerMode, event => {
        if (generation.current === currentGeneration) setProgress(items => event.stage === 'started' ? [...items, event] : items.map(item => item.tool === event.tool && item.stage === 'started' ? event : item));
      }, controller.signal);
      posted = true;
      if (generation.current !== currentGeneration) return;
      const history = await listAiMessages(current.id);
      if (generation.current !== currentGeneration) return;
      if (result.session_id !== current.id || history.session.id !== current.id ||
        history.session.mode !== mode || history.session.store_id !== storeId) throw new AiApiError(403, 'AI_SESSION_SCOPE');
      setMessages(history.messages); setAttempt(null); setProgress([]);
    } catch (cause) {
      if (generation.current !== currentGeneration) return;
      const issue = cause instanceof AiApiError ? cause : new AiApiError(0, 'NETWORK_ERROR');
      setError(issue); setProgress([]);
      if ([401, 403, 404].includes(issue.status)) {
        setMessages([]); setSession(null); setAttempt(null); sessionStorage.removeItem(storageKey);
      }
      if (!posted && issue.status >= 500) setAttempt({ ...pending, key: crypto.randomUUID() });
    } finally { if (generation.current === currentGeneration) { busyRef.current = false; setBusy(false); abortRef.current = null; } }
  };

  const submit = (event: React.FormEvent) => {
    event.preventDefault();
    const message = input.trim();
    if (!message || message.length > 2000 || busyRef.current || loading || attempt) return;
    setInput('');
    void send({ message, key: crypto.randomUUID(), answerMode: 'auto' });
  };

  const chooseExample = (example: string) => {
    setInput(current => current.trim() ? `${current.trimEnd()}\n${example}` : example);
    setPanelOpen(false);
    requestAnimationFrame(() => inputRef.current?.focus());
  };
  const askStore = (card: StoreCard) => {
    setSelectedStore(card);
    setInput(current => current.trim() ? `${current.trimEnd()}\n${card.name} 매장에서 AI와 예약 조건을 확인하고 싶어요.` : `${card.name} 매장에서 예약하고 싶어요. 가능한 시간과 테이블을 확인해 주세요.`);
    requestAnimationFrame(() => inputRef.current?.focus());
  };
  const blocked = error && [401, 403, 404].includes(error.status);
  const intro = mode === 'customer'
    ? ['안녕하세요! 오늘은 어떤 음식점을 찾고 계신가요?', '음식점 검색부터 예약, 웨이팅까지 도와드릴게요.']
    : ['안녕하세요! 오늘의 매장 운영을 도와드릴게요.', '예약, 웨이팅, 고객관리에 필요한 정보를 편하게 물어보세요.'];

  const conversation = <section className="eatlog-ai-chat" data-ai-mode={mode} aria-label={mode === 'customer' ? '고객 AI 대화' : '매장 AI 대화'}>
    <div ref={scrollRef} className="eatlog-ai-messages" role="log" aria-label="AI 대화" aria-live="polite" onScroll={() => { const element = scrollRef.current; if (element) nearBottom.current = element.scrollHeight - element.scrollTop - element.clientHeight < 75; }}>
      {workspace && loading && <Typography role="status" color="text.secondary">대화를 불러오는 중입니다.</Typography>}
      {!loading && !messages.length && !attempt && !blocked && (!workspace || !error) && (workspace
        ? <Stack className="crm-ai-empty" alignItems="center" justifyContent="center" spacing={1.5} sx={{ minHeight: '100%', textAlign: 'center' }}>
          <Box sx={{ display: 'grid', placeItems: 'center', width: 104, height: 104, borderRadius: '50%', bgcolor: '#E5EEFC' }}><CrmGlyph name="bot" size={56} /></Box>
          <Typography component="h3" fontSize={24} fontWeight={900}>아직 대화가 없습니다.</Typography>
          <Typography color="text.secondary">질문을 입력하면 AI가 도와드립니다.</Typography>
        </Stack> : <div className="eatlog-ai-row eatlog-ai-row-assistant">
        <Avatar /><div className="eatlog-ai-response"><span className="eatlog-ai-name">EatLog AI</span><div className="eatlog-ai-bubble">{intro[0]}<br /><span className="eatlog-ai-subtext">{intro[1]}</span></div></div>
      </div>)}
      {messages.map(item => <div key={item.id} className={`eatlog-ai-row eatlog-ai-row-${item.role}`}>
        {item.role === 'assistant' && <Avatar />}
        <div className="eatlog-ai-response">{item.role === 'assistant' && <span className="eatlog-ai-name">EatLog AI</span>}
          <div className="eatlog-ai-bubble"><Markdown content={item.content} /></div>
          {item.role === 'assistant' && item.confirmations?.map((preview, i) => <WritePreviewView key={`${preview.action}-${i}`} preview={preview} mode={mode} />)}
          {mode === 'customer' && item.role === 'assistant' && item.store_cards?.map(card => <StoreCardView key={card.id} card={card} onNavigate={onStoreNavigate} onAsk={askStore} />)}
          {mode === 'merchant' && item.role === 'assistant' && item.read_views?.map((view, i) => <MerchantReadView key={`${view.kind}-${i}`} view={view} />)}
        </div>
      </div>)}
      {attempt && <div className="eatlog-ai-row eatlog-ai-row-user"><div className="eatlog-ai-response"><div className="eatlog-ai-bubble">{attempt.message}</div></div></div>}
      {busy && progress.length > 0 && <div className="eatlog-ai-row eatlog-ai-row-assistant" role="status"><Avatar /><div className="eatlog-ai-response"><span className="eatlog-ai-name">EatLog AI</span><div className="eatlog-ai-bubble eatlog-ai-progress">{progress.map((item, i) => <div key={`${item.tool}-${i}`} className={item.stage === 'completed' ? 'eatlog-ai-progress-done' : ''}><span aria-hidden="true">{item.stage === 'completed' ? '✓' : '·'}</span>{item.message}</div>)}</div></div></div>}
      {error && <div className="eatlog-ai-row eatlog-ai-row-assistant" role="alert"><Avatar /><div className="eatlog-ai-response"><span className="eatlog-ai-name">EatLog AI</span><div className="eatlog-ai-bubble eatlog-ai-error">
        <span>{error.status === 401 ? '다시 로그인이 필요해요.' : error.status === 404 ? '대화를 찾지 못했어요. 새 대화를 시작해 주세요.' : error.status === 403 ? (mode === 'customer' ? '해당 정보를 조회할 수 없어요.' : '해당 정보를 조회하거나 처리할 권한이 없어요.') : error.status === 0 ? '네트워크 연결을 확인해 주세요.' : error.status === 409 ? '이전 요청의 상태를 확인 중입니다. 잠시 후 다시 확인해 주세요.' : '요청을 처리하는 중 문제가 발생했어요.'}</span>
        {error.status === 401 && onLogin && <button type="button" className="eatlog-ai-error-action" onClick={onLogin}>로그인하기</button>}
        {error.status === 404 && <button type="button" className="eatlog-ai-error-action" onClick={() => setRefresh(n => n + 1)}>새 대화 시작</button>}
        {!blocked && <button type="button" className="eatlog-ai-error-action" disabled={busy} onClick={() => attempt ? void send(attempt) : setRefresh(n => n + 1)}><RetryIcon />다시 시도</button>}
      </div></div></div>}
      <div ref={bottomRef} />
    </div>

    <div className="eatlog-ai-composer-area">
      {selectedStore && <div className="eatlog-ai-reservation-note">{selectedStore.name}의 예약 조건을 물어볼 수 있어요. AI의 최종 예약 실행은 아직 지원되지 않습니다. <button type="button" onClick={() => onStoreNavigate?.(selectedStore.id, 'reservation')}>직접 예약하기</button><button type="button" aria-label="예약 안내 닫기" onClick={() => setSelectedStore(null)}>×</button></div>}
      {!workspace && !panelOpen && <button type="button" className="eatlog-ai-panel-hint" aria-expanded="false" aria-controls="eatlog-ai-suggestions" onClick={() => setPanelOpen(true)} disabled={Boolean(blocked)}>
        {mode === 'customer' ? '이런 것도 물어볼 수 있어요' : '이런 업무도 도와드릴 수 있어요'} <span aria-hidden="true">›</span>
      </button>}
      {panelOpen && <div id="eatlog-ai-suggestions" className="eatlog-ai-panel">
        <div className="eatlog-ai-panel-heading"><strong>{mode === 'customer' ? '무엇을 도와드릴까요?' : '어떤 업무가 필요하신가요?'}</strong><button type="button" aria-label="질문 예시 닫기" onClick={() => setPanelOpen(false)}><svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18" /></svg></button><small>아래 예시 외에도 자유롭게 질문하실 수 있어요.</small></div>
        <div className="eatlog-ai-panel-list">{suggestions[mode].map(([category, example]) => <button type="button" key={category} className="eatlog-ai-example-row" onClick={() => chooseExample(example)}><SuggestionIcon category={category} /><span><strong>{category}</strong><small>{example}</small></span><span aria-hidden="true">↗</span></button>)}</div>
      </div>}
      <form className="eatlog-ai-composer" onSubmit={submit}>
        {workspace ? <CrmGlyph name="message" /> : <button type="button" className={`eatlog-ai-plus ${panelOpen ? 'eatlog-ai-plus-open' : ''}`} aria-label={panelOpen ? '질문 예시 닫기' : '질문 예시 열기'} aria-expanded={panelOpen} aria-controls="eatlog-ai-suggestions" onClick={() => setPanelOpen(open => !open)} disabled={Boolean(blocked)}><svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden="true"><path d={panelOpen ? "M6 6l12 12M18 6L6 18" : "M12 5v14M5 12h14"} /></svg></button>}
        <textarea ref={inputRef} rows={1} maxLength={2000} aria-label="궁금한 내용 입력" placeholder="궁금한 내용을 입력하세요" value={input} onChange={event => setInput(event.target.value)} onKeyDown={event => { if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing && event.keyCode !== 229) { event.preventDefault(); if (!busyRef.current) event.currentTarget.form?.requestSubmit(); } }} disabled={loading || Boolean(blocked)} />
        <button type="submit" className="eatlog-ai-send" aria-label="전송" disabled={!input.trim() || busy || loading || Boolean(blocked) || Boolean(attempt)}>{workspace ? <CrmGlyph name="send" /> : <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M12 20V4m-6 6 6-6 6 6" /></svg>}</button>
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
                startIcon={<SuggestionIcon category={category} />} endIcon={<span aria-hidden>›</span>} onClick={() => chooseExample(example)}>{example}</Button>;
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
