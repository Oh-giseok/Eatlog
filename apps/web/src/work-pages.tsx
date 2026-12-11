import { resizeEdges, useFloatingChatPosition } from './use-floating-chat-position';
import { PosGlyph } from './pos-ui';
import React from 'react';
import {
  Alert, Box, Button, Card, CardContent, Chip, CircularProgress, Dialog, DialogContent, DialogTitle, IconButton,
  Paper, Stack, TextField, Typography,
} from '@mui/material';
import { type CurrentUser, type StoreAccess } from './auth-client';
import { CrmPosPages } from './crm-pos-pages';
import { CrmBookingPages } from './crm-booking-pages';
import { CrmDashboard } from './crm-dashboard';
import { CrmReport } from './crm-report';
import { ThemeProvider } from '@mui/material/styles';
import { CrmStoreSettings } from './crm-store-settings';
import { settingsColors, settingsTheme } from './crm-settings-theme';
import { CrmPageHeading, crmPagePadding } from './crm-page-ui';
import { CrmWaiting } from './crm-waiting';
import { CrmCampaigns, CrmComplaints } from './crm-secondary-pages';
import { CrmReviews } from './crm-reviews';
import { CrmGlyph } from './crm-review-ui';
import { CustomerAccountPage } from './customer-account-page';
import { CustomerBookingFlow } from './customer-booking-flow';
import type { CustomerDiscoveryLocation } from './customer-booking-flow';
import { CustomerVisitHistory } from './customer-visit-history';
import { CustomerEmptyState } from './customer-empty-state';
import { AiChat } from './ai-chat';
import { aiSessionKey, deleteAiSession, listAiSessions } from './ai-chat-client';
import { AiNewConversationMenu } from './ai-chat-parts';
import { CustomerBottomNav, CustomerMainHeader } from './customer-bottom-nav';

export type WorkPage = 'search' | 'detail' | 'reservation' | 'reservation-form' | 'reservation-done' | 'waiting' | 'waiting-done' | 'booking-list' | 'history' | 'notifications' | 'coupons' | 'membership' | 'preferences' | 'support' | 'ai' | 'account' | 'store-select' | 'store-register';

function CustomerContent({ page, go, onAiStoreNavigate, initialSearchQuery, location, onChooseRegion, user, stores, onEnterStore, onSelectStore, onRegisterStore, onLogout }: { page: WorkPage; go: (page: string) => void; onAiStoreNavigate: (id: string, page: 'detail' | 'reservation') => void; initialSearchQuery: string; location: CustomerDiscoveryLocation | null; onChooseRegion: () => void; user: CurrentUser | null; stores: StoreAccess[]; onEnterStore: () => Promise<void>; onSelectStore: (storeId: string) => Promise<void>; onRegisterStore: (name: string, address: string, key: string) => Promise<void>; onLogout: () => Promise<void> }) {
  const [notice, setNotice] = React.useState('');
  const [newChatRequest, setNewChatRequest] = React.useState(0);
  const [customerChatRequest, setCustomerChatRequest] = React.useState<{ id: string }>();
  const [customerChatState, setCustomerChatState] = React.useState<{ accountId: string; id: string | null; title: string | null; messageCount: number; busy: boolean; loading: boolean } | null>(null);
  const [deletingCustomerChat, setDeletingCustomerChat] = React.useState(false);
  const [chatRecoveryError, setChatRecoveryError] = React.useState(false);
  const activeCustomerAccount = React.useRef(user?.account.id);
  activeCustomerAccount.current = user?.account.id;
  React.useEffect(() => { setCustomerChatRequest(undefined); setCustomerChatState(null); setChatRecoveryError(false); }, [user?.account.id]);
  const currentCustomerChat = customerChatState?.accountId === user?.account.id ? customerChatState : null;
  const deleteCustomerChat = async (id: string) => {
    if (!user || !currentCustomerChat || currentCustomerChat.id !== id || currentCustomerChat.busy || currentCustomerChat.loading || deletingCustomerChat) throw new Error('대화 상태가 변경되었습니다. 다시 확인해 주세요.');
    setDeletingCustomerChat(true);
    try {
      await deleteAiSession(id);
      if (activeCustomerAccount.current !== user.account.id) return;
      sessionStorage.removeItem(aiSessionKey(user.account.id, 'customer', null));
      setCustomerChatState(null);
      setCustomerChatRequest(undefined);
      setChatRecoveryError(false);
      try {
        const remaining = (await listAiSessions()).filter(item => item.mode === 'customer' && item.store_id === null);
        if (activeCustomerAccount.current !== user.account.id) return;
        if (remaining.length) setCustomerChatRequest({ id: remaining[0].id });
        else setNewChatRequest(value => value + 1);
      } catch {
        if (activeCustomerAccount.current === user.account.id) {
          setChatRecoveryError(true);
          setNewChatRequest(value => value + 1);
        }
      }
    } finally { setDeletingCustomerChat(false); }
  };
  const [registering, setRegistering] = React.useState(false);
  const registrationAttempt = React.useRef<{ name: string; address: string; key: string } | null>(null);
  const submitRegistration = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (registering) return;
    const data = new FormData(event.currentTarget);
    const name = String(data.get('store_name') || '').trim();
    const address = String(data.get('address') || '').trim();
    if (!name || !address || name.length > 120) { setNotice('매장명(120자 이내)과 주소를 입력해 주세요.'); return; }
    const old = registrationAttempt.current;
    const key = old?.name === name && old.address === address ? old.key : crypto.randomUUID();
    registrationAttempt.current = { name, address, key };
    setNotice(''); setRegistering(true);
    try { await onRegisterStore(name, address, key); }
    catch (error) { setNotice(error instanceof Error ? error.message : '매장 등록을 완료하지 못했습니다. 다시 시도해 주세요.'); }
    finally { setRegistering(false); }
  };
  if (['search', 'detail', 'reservation', 'reservation-form', 'reservation-done', 'waiting', 'waiting-done', 'booking-list'].includes(page)) {
    return <CustomerBookingFlow page={page} go={go} initialSearchQuery={initialSearchQuery} location={location} onChooseRegion={onChooseRegion} onStoreOpen={(id) => onAiStoreNavigate(id, 'detail')} />;
  }
  if (page === 'ai') return <Box className="customer-screen" sx={{ height: '100dvh', maxWidth: 480, mx: 'auto', display: 'flex', flexDirection: 'column', bgcolor: '#fff' }}>
    <Stack component="header" direction="row" alignItems="center" sx={{ minHeight: 58, borderBottom: '1px solid #e7ecf1', px: 1.5, position: 'relative' }}>
      <IconButton aria-label="뒤로 가기" onClick={() => go('home')} sx={{ color: '#102841', zIndex: 1, width: 36, height: 36, p: 0 }}><svg width="23" height="23" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true"><path d="m15 4-8 8 8 8" /></svg></IconButton>
      <Typography fontWeight={800} sx={{ position: 'absolute', left: 0, right: 0, textAlign: 'center', pointerEvents: 'none', color: '#102841' }}>EatLog AI</Typography>
      <Box sx={{ ml: 'auto', zIndex: 2 }}><AiNewConversationMenu key={user?.account.id ?? 'anonymous'} accountId={user?.account.id} currentSessionId={currentCustomerChat?.id} currentSessionMessageCount={currentCustomerChat?.messageCount} currentSessionTitle={currentCustomerChat?.title} currentSessionBusy={Boolean(currentCustomerChat?.busy || currentCustomerChat?.loading || deletingCustomerChat)} onDeleteCurrent={deleteCustomerChat} onLoad={id => { setChatRecoveryError(false); setCustomerChatRequest({ id }); }} onConfirm={() => { setChatRecoveryError(false); setCustomerChatRequest(undefined); setNewChatRequest(value => value + 1); }} /></Box>
    </Stack>
    {chatRecoveryError && <Alert severity="warning">대화는 삭제됐지만 남은 기록을 불러오지 못했어요. 대화 기록에서 다시 선택해 주세요.</Alert>}
    {user ? <AiChat key={user.account.id} accountId={user.account.id} newChatRequest={newChatRequest} sessionRequest={customerChatRequest} mode="customer" externalBusy={deletingCustomerChat} onSessionStateChange={setCustomerChatState} onStoreNavigate={onAiStoreNavigate} onCustomerNavigate={go} onLogin={() => go('login')} /> : <Box sx={{ p: 3 }}><Alert severity="info">로그인 후 AI 챗봇을 사용할 수 있습니다.</Alert><Button onClick={() => go('login')}>로그인</Button></Box>}
  </Box>;
  const title: Record<WorkPage, string> = { search: '음식점 검색', detail: '매장 상세', reservation: '좌석 예약하기', 'reservation-form': '예약 정보 입력', 'reservation-done': '예약 접수 완료', waiting: '웨이팅 신청', 'waiting-done': '웨이팅 신청 완료', 'booking-list': '예약·웨이팅 내역', history: '이용 기록', notifications: '알림함', coupons: '이벤트 · 쿠폰', membership: '매장 멤버십', preferences: '관심사 · 홍보 수신', support: '불편 접수 · 처리 결과', ai: 'EatLog AI 어시스턴트', account: '마이페이지', 'store-select': '매장 선택', 'store-register': '매장 등록' };
  const subtitle: Partial<Record<WorkPage, string>> = { history: '방문이 확인된 매장과 이용 내역을 모아봤어요.', account: '계정과 EatLog 이용 정보를 관리하세요.', notifications: '예약·웨이팅과 매장 소식을 모아 보여드려요.', coupons: '매장에서 받은 이벤트와 쿠폰을 확인하세요.', membership: '매장별 회원 혜택과 적립 내역을 확인하세요.', preferences: '관심 음식과 방문 시간을 고르면 맞춤 소식을 받을 수 있어요.', support: '매장 이용 중 불편했던 점을 알려주세요.' };
  const section = (heading: string, content: React.ReactNode) => <Box sx={{ mb: 2.5 }}><Typography variant="h6" fontWeight={800} sx={{ mb: 1.25 }}>{heading}</Typography>{content}</Box>;
  const formField = (label: string, placeholder: string, multiline = false) => <TextField fullWidth label={label} placeholder={placeholder} multiline={multiline} minRows={multiline ? 3 : undefined} size="small" sx={{ mb: 1.5 }} />;
  return <Box className="customer-screen" sx={{ minHeight: '100dvh', maxWidth: 480, mx: 'auto', position: 'relative', bgcolor: 'background.paper' }}><CustomerMainHeader onNavigate={go} /><Box sx={{ pt: '76px', pb: 11, px: 2, maxWidth: 480, mx: 'auto' }}>
    <Typography variant="h5" fontWeight={800} letterSpacing="-0.045em" sx={{ mb: page === 'account' ? 1.5 : .6 }}>{title[page]}</Typography>{page !== 'account' && subtitle[page] && <Typography variant="body2" color="text.secondary" sx={{ mb: 2.5 }}>{subtitle[page]}</Typography>}
    {page === 'history' && <CustomerVisitHistory onStoreOpen={(id) => onAiStoreNavigate(id, 'detail')} />}
    {page === 'notifications' && <CustomerNotifications />}
    {page === 'coupons' && <Alert severity="info">이벤트·쿠폰 조회는 아직 연결되지 않았습니다.</Alert>}
    {page === 'membership' && <>{formField('휴대폰 번호', '010-0000-0000')}<Button variant="contained" onClick={() => setNotice('인증 절차는 본인확인 API 연결 후 진행됩니다.')}>멤버십 조회·연결</Button>{notice && <Alert severity="info" sx={{ mt: 1.5 }}>{notice}</Alert>}</>}
    {page === 'preferences' && <CustomerPreferences />}
    {page === 'support' && <CustomerSupport />}
    {page === 'account' && <CustomerAccountPage user={user} stores={stores} go={go} onEnterStore={onEnterStore} onLogout={onLogout} />}
    {page === 'store-select' && <>{section('접근 가능한 매장', <Alert severity="info">로그인한 계정의 현재 소속 매장입니다. 이용할 매장을 직접 선택해 주세요.</Alert>)}{stores.map((store) => <Card key={store.store_id} variant="outlined" sx={{ mb: 1 }}><CardContent><Stack direction="row" justifyContent="space-between" alignItems="center"><Box><Typography fontWeight={800}>{store.name}</Typography><Typography variant="body2" color="text.secondary">역할: {store.role_code}</Typography></Box><Button variant="contained" onClick={() => void onSelectStore(store.store_id)}>이 매장 열기</Button></Stack></CardContent></Card>)}</>}
    {page === 'store-register' && <>{section('매장 등록', <Alert severity="info">가상 매장을 등록하면 소유자 권한으로 CRM에 들어갑니다. 등록 직후 고객 화면에는 공개되지 않습니다.</Alert>)}<Box component="form" onSubmit={(event: React.FormEvent<HTMLFormElement>) => void submitRegistration(event)}><TextField required fullWidth name="store_name" label="매장명" placeholder="예: 우리 매장" inputProps={{ maxLength: 120 }} sx={{ mb: 1.5 }} /><TextField required fullWidth name="address" label="주소" placeholder="도로명 주소를 입력하세요" sx={{ mb: 1.5 }} />{notice && <Alert severity="error" sx={{ mb: 1.5 }}>{notice}</Alert>}<Button fullWidth type="submit" variant="contained" disabled={registering}>{registering ? '등록 중…' : '매장 등록하고 CRM 열기'}</Button></Box></>}
  </Box><CustomerBottomNav page={page} onNavigate={go} /></Box>;
}

type CustomerNotification = { id: string; store_id: string; store_name: string; source_type: string; source_id: string; event_type: string; created_at: string; read_at: string | null };
function CustomerNotifications() {
  const [notifications, setNotifications] = React.useState<CustomerNotification[]>([]);
  const [unreadCount, setUnreadCount] = React.useState(0);
  const [loading, setLoading] = React.useState(true);
  const [error, setError] = React.useState('');
  const [busyId, setBusyId] = React.useState('');
  const [refresh, setRefresh] = React.useState(0);
  React.useEffect(() => {
    const controller = new AbortController(); setLoading(true); setError('');
    fetch('/api/customer/me/notifications', { credentials: 'include', signal: controller.signal })
      .then(async (response) => { const body = await response.json().catch(() => ({})); if (!response.ok) throw new Error(body?.detail?.message || body?.error?.message || '알림을 불러오지 못했습니다.'); return body as { notifications: CustomerNotification[]; unread_count: number }; })
      .then((body) => { if (!controller.signal.aborted) { setNotifications(body.notifications ?? []); setUnreadCount(body.unread_count ?? 0); } })
      .catch(() => { if (!controller.signal.aborted) { setNotifications([]); setUnreadCount(0); setError(''); } })
      .finally(() => { if (!controller.signal.aborted) setLoading(false); });
    return () => controller.abort();
  }, [refresh]);
  const markRead = async (notification: CustomerNotification) => {
    if (busyId) return; setBusyId(notification.id); setError('');
    try {
      const response = await fetch(`/api/customer/me/notifications/${encodeURIComponent(notification.id)}/read`, { method: 'PATCH', credentials: 'include', headers: { 'Content-Type': 'application/json' } });
      if (!response.ok) throw new Error('알림을 읽음 처리하지 못했습니다.');
      const result = await response.json() as { id: string; read_at: string };
      setNotifications((items) => items.map((item) => item.id === notification.id ? { ...item, read_at: result.read_at } : item));
      setUnreadCount((count) => Math.max(0, count - 1));
    } catch (cause) { setError(cause instanceof Error ? cause.message : '알림을 읽음 처리하지 못했습니다.'); }
    finally { setBusyId(''); }
  };
  const label = (event: string) => ({ reservation_confirmed: '예약이 확정되었어요', reservation_cancelled: '예약이 취소되었어요', waitlist_called: '웨이팅 순서가 되었어요', complaint_replied: '문의에 답변이 등록되었어요' }[event] || '매장 알림');
  if (loading) return <Paper variant="outlined" role="status" sx={{ minHeight: 150, display: 'grid', placeItems: 'center', borderRadius: 2.5 }}><Stack direction="row" alignItems="center" spacing={1.25}><CircularProgress size={19} /><Typography variant="body2" color="text.secondary">알림을 불러오고 있어요.</Typography></Stack></Paper>;
  return <Stack spacing={1.25}>
    <Stack direction="row" justifyContent="space-between" alignItems="center"><Typography variant="body2" color="text.secondary">읽지 않은 알림 <b>{unreadCount}</b></Typography><Button size="small" onClick={() => setRefresh((value) => value + 1)}>새로고침</Button></Stack>
    {error && <Alert severity="error">{error}</Alert>}
    {!error && !notifications.length ? <CustomerEmptyState title="받은 알림이 없어요" description="예약과 매장 이용 소식을 이곳에서 확인할 수 있어요." /> : notifications.map((item) => <Paper key={item.id} variant="outlined" sx={{ p: 1.5, borderRadius: 2.5, bgcolor: item.read_at ? '#fff' : '#F4F8FC' }}>
      <Stack direction="row" justifyContent="space-between" alignItems="flex-start" gap={1}><Box sx={{ minWidth: 0 }}><Stack direction="row" alignItems="center" gap={.75}><Typography fontWeight={800}>{label(item.event_type)}</Typography>{!item.read_at && <Chip size="small" color="primary" label="새 알림" />}</Stack><Typography variant="body2" color="text.secondary" sx={{ mt: .5 }}>{item.store_name}</Typography><Typography variant="caption" color="text.secondary">{new Date(item.created_at).toLocaleString('ko-KR')}</Typography></Box>{!item.read_at && <Button size="small" disabled={busyId === item.id} onClick={() => void markRead(item)}>{busyId === item.id ? '처리 중…' : '읽음'}</Button>}</Stack>
    </Paper>)}
  </Stack>;
}


export function CustomerWorkPage({ page, onNavigate, onAiStoreNavigate, initialSearchQuery, location, onChooseRegion, user, stores, onEnterStore, onSelectStore, onRegisterStore, onLogout }: { page: WorkPage; onNavigate: (page: string) => void; onAiStoreNavigate: (id: string, page: 'detail' | 'reservation') => void; initialSearchQuery: string; location: CustomerDiscoveryLocation | null; onChooseRegion: () => void; user: CurrentUser | null; stores: StoreAccess[]; onEnterStore: () => Promise<void>; onSelectStore: (storeId: string) => Promise<void>; onRegisterStore: (name: string, address: string, key: string) => Promise<void>; onLogout: () => Promise<void> }) { return <CustomerContent page={page} go={onNavigate} onAiStoreNavigate={onAiStoreNavigate} initialSearchQuery={initialSearchQuery} location={location} onChooseRegion={onChooseRegion} user={user} stores={stores} onEnterStore={onEnterStore} onSelectStore={onSelectStore} onRegisterStore={onRegisterStore} onLogout={onLogout} />; }

const crmNav = ['대시보드', '예약·좌석', '웨이팅', '고객 CRM', '이벤트·쿠폰', '불편 접수', '리뷰', '분석 리포트', '매장 설정'];
const reviewMenus = new Map([
  ['waiting', '웨이팅'], ['customers', '고객 CRM'], ['campaigns', '이벤트·쿠폰'], ['complaints', '불편 접수'], ['reviews', '리뷰'], ['reports', '분석 리포트'], ['assistant', '분석 리포트'],
]);
const crmNavPaths = [
  'm2 11 10-9 10 9M5 10v11h5v-7h4v7h5V10', 'M3 5h18v16H3zM7 2v6m10-6v6M3 10h18',
  'M13 7a4 4 0 1 0-8 0 4 4 0 1 0 8 0ZM2 21v-3a5 5 0 0 1 5-5h4a5 5 0 0 1 4 2m4 0v6m-3-3h6',
  'M15 8a3 3 0 1 0-6 0 3 3 0 1 0 6 0ZM5 21v-2a5 5 0 0 1 5-5h4a5 5 0 0 1 5 5v2M5 6a3 3 0 0 0 0 6m14-6a3 3 0 0 1 0 6',
  'M3 5h18v5a2 2 0 0 0 0 4v5H3v-5a2 2 0 0 0 0-4ZM9 9h6m-6 6h6', 'M3 4h18v13H9l-5 4v-4H3zM7 9h10m-10 4h7',
  'm12 2 3 7 7 3-7 3-3 7-3-7-7-3 7-3z',
  'M3 14h4v7H3zm7-5h4v12h-4zm7-6h4v18h-4z',
  'M9 3h6l1 3 3 1 2 4-2 2v3l-3 3-3-1-3 3-4-2v-3l-3-2V9l3-2 2-1zM15 12a3 3 0 1 0-6 0 3 3 0 1 0 6 0Z',
];
export function CrmWorkspace({ store, accountId, onExit, onLogin }: { store: StoreAccess; accountId: string; onExit: () => void; onLogin: () => void }) {
  const [newChatRequest, setNewChatRequest] = React.useState(0);
  const [active, setActive] = React.useState(() => reviewMenus.get(new URLSearchParams(window.location.search).get('crm_menu') ?? '') ?? crmNav[0]);
  const [storeName, setStoreName] = React.useState(store.name);
  React.useEffect(() => setStoreName(store.name), [store.store_id, store.name]);
  const currentStore = React.useMemo(() => ({ ...store, name: storeName }), [store, storeName]);
  const [posOpen, setPosOpen] = React.useState(false);
  const [posFocusVisitId, setPosFocusVisitId] = React.useState<string | null>(null);
  const [reviewRefresh, setReviewRefresh] = React.useState(0);
  const [toast, setToast] = React.useState('');
  const [chatOpen, setChatOpen] = React.useState(false);
  const [chatRequest, setChatRequest] = React.useState<{ id: string; storeId: string; accountId: string }>();
  const currentChatRequest = chatRequest?.storeId === store.store_id && chatRequest.accountId === accountId ? chatRequest : undefined;
  const [chatState, setChatState] = React.useState<{ id: string | null; busy: boolean; accountId: string; storeId: string | null; title: string | null }>();
  const activeChat = chatState?.accountId === accountId && chatState.storeId === store.store_id ? chatState : undefined;
  const floating = useFloatingChatPosition(chatOpen);
  const headerTitle = 'EatLog 매장 AI';
  const refreshAiHistory = () => window.dispatchEvent(new Event('eatlog:ai-history-updated'));
  const selectChat = (id: string) => {
    if (!chatState?.busy && id !== chatState?.id) setChatRequest({ id, storeId: store.store_id, accountId });
  };
  const startChat = () => {
    if (chatState?.busy) return;
    sessionStorage.setItem('eatlog-ai-pending:' + aiSessionKey(accountId, 'merchant', store.store_id), '1');
    floating.expand();
    setChatState(undefined);
    setChatRequest(undefined);
    setNewChatRequest(value => value + 1);
  };
  const loadChatHistory = (id: string) => {
    if (chatState?.busy) return;
    floating.expand();
    selectChat(id);
    setChatOpen(true);
  };
  const forgetChatHistory = (id: string) => {
    const key = aiSessionKey(accountId, 'merchant', store.store_id);
    let wasStored = false;
    try {
      wasStored = sessionStorage.getItem(key) === id;
      if (wasStored) sessionStorage.removeItem(key);
    } catch { /* The deleted session is still removed from the server. */ }
    if (wasStored || currentChatRequest?.id === id) {
      setChatRequest(undefined);
      setNewChatRequest(value => value + 1);
      setChatOpen(false);
    }
  };
  const isDashboard = active === '대시보드';
  const isSettings = active === '매장 설정';
  const isReservations = active === '예약·좌석';
  const isWaiting = active === '웨이팅';
  const isReport = active === '분석 리포트';
  const isReviews = active === '리뷰';
  const hasSharedHeading = !isSettings && !isDashboard && !isReservations && !isWaiting && !isReport && !isReviews;
  React.useEffect(() => {
    if (!hasSharedHeading && !isWaiting && !isReviews) return;
    const previous = document.title;
    document.title = `${active} | EatLog Biz`;
    return () => { document.title = previous; };
  }, [active, hasSharedHeading, isWaiting, isReviews]);
  const [initialLayout, setInitialLayout] = React.useState(false);
  const [settingsStart, setSettingsStart] = React.useState<'1A' | '1B'>('1A');
  const settingsNavigation = React.useRef<((next: () => void) => void) | null>(null);
  const navigate = (next: () => void) => {
    if (isSettings && settingsNavigation.current) settingsNavigation.current(next);
    else next();
  };
  const openMenu = (label: string) => {
    if (label === active) return;
    navigate(() => {
      const url = new URL(window.location.href);
      const reviewMenu = [...reviewMenus].find(([, name]) => name === label)?.[0];
      if (reviewMenu) url.searchParams.set('crm_menu', reviewMenu);
      else url.searchParams.delete('crm_menu');
      if (url.href !== window.location.href) window.history.replaceState(window.history.state, '', url);
      setInitialLayout(false); setSettingsStart('1A'); setActive(label);
    });
  };
  const openAiPage = (page: 'dashboard' | 'crm_customers' | 'crm_reservations' | 'crm_waitlist' | 'crm_visits' | 'crm_sales' | 'crm_settings' | 'crm_complaints' | 'crm_reviews') => {
    const target = { dashboard: '대시보드', crm_customers: '고객 CRM', crm_reservations: '예약·좌석',
      crm_waitlist: '웨이팅', crm_visits: '고객 CRM', crm_sales: '분석 리포트',
      crm_settings: '매장 설정', crm_complaints: '불편 접수', crm_reviews: '리뷰' }[page];
    if (!crmNav.includes(target)) return;
    setChatOpen(false);
    openMenu(target);
  };
  const aiScreenPage = active === '고객 CRM' ? 'crm_customers' : active === '예약·좌석' ? 'crm_reservations'
    : active === '웨이팅' ? 'crm_waitlist' : active === '분석 리포트' ? 'crm_sales' : 'dashboard';
  const openPos = (visitId: string | null) => { setPosFocusVisitId(visitId); setPosOpen(true); };
  const exportNotice = () => setToast('내보내기 파일을 준비했습니다.');
  return (
    <Box className="crm-workspace" sx={{ minHeight: '100vh', bgcolor: settingsColors.background, display: 'flex' }}>
      <ThemeProvider theme={settingsTheme}>
      <Paper component="aside" square elevation={0} sx={{ width: 230, position: 'fixed', inset: '0 auto 0 0', p: 2, overflow: 'auto', display: { xs: 'none', md: 'flex' }, flexDirection: 'column', bgcolor: settingsColors.navy, color: '#fff' }}>
        <Box sx={{ mb: 3 }}>
          <Typography component="button" type="button" aria-label="EatLog Biz 대시보드" onClick={() => openMenu('대시보드')}
            fontSize={25} fontWeight={900}
            sx={{ display: 'block', p: 0, border: 0, bgcolor: 'transparent', color: 'inherit', cursor: 'pointer', textAlign: 'left' }}>EatLog Biz</Typography>
          <Typography variant="caption" sx={{ color: '#C4D2E0' }}>매장 운영</Typography>
        </Box>
        <Stack component="nav" aria-label="매장 CRM 메뉴" spacing={0.5}>{crmNav.map((label, index) => <Button key={label} aria-current={active === label ? 'page' : undefined} onClick={() => openMenu(label)} variant={active === label ? 'contained' : 'text'}
          startIcon={<svg aria-hidden width="23" height="23" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.65" strokeLinecap="round" strokeLinejoin="round"><path d={crmNavPaths[index]} /></svg>}
          sx={{ minHeight: 48, px: 2, fontSize: 16, justifyContent: 'flex-start', color: active === label ? settingsColors.navy : '#DCE6F0', bgcolor: active === label ? settingsColors.selected : 'transparent', '&:hover': { bgcolor: active === label ? settingsColors.selected : '#233C55' } }}>{label}</Button>)}</Stack>
        <Box sx={{ mt: 'auto', pt: 3 }}><Typography variant="caption" color="#C4D2E0">{storeName} · {store.role_code}</Typography></Box>
      </Paper>
      <Box className="crm-main" sx={{ ml: { md: '230px' }, flex: 1, minWidth: 0, color: 'text.primary' }}>
        <Stack component="nav" aria-label="매장 CRM 메뉴" direction="row" spacing={1} sx={{ display: { xs: 'flex', md: 'none' }, overflowX: 'auto', pb: 1.5, mb: 1.5 }}>
          {crmNav.map((label) => <Button key={label} size="small" variant={active === label ? 'contained' : 'outlined'} onClick={() => openMenu(label)} sx={{ flexShrink: 0, whiteSpace: 'nowrap' }}>{label}</Button>)}
        </Stack>
        <Stack component="header" direction="row" justifyContent="space-between" alignItems="center" gap={2} sx={{ px: crmPagePadding, minHeight: 56, py: 1, bgcolor: '#fff', borderBottom: 1, borderColor: 'divider' }}>
          <Typography fontWeight={800}>EatLog / 매장 CRM</Typography>
          <Button variant="outlined" size="small" sx={{ color: settingsColors.navy }} onClick={() => navigate(onExit)}>고객 화면 전환</Button>
        </Stack>
        {hasSharedHeading && !isReport && <Box sx={{ p: crmPagePadding, pb: 0 }}>
          <CrmPageHeading title={active} description={`${storeName} 운영과 고객관리를 한곳에서 확인하세요.`}>
            <Stack direction="row" gap={1} flexWrap="wrap">
              <Button variant="outlined" startIcon={<CrmGlyph name="refresh" />} disabled={active === '이벤트·쿠폰'} onClick={() => {
                if (active === '고객 CRM' || active === '불편 접수') setReviewRefresh((value) => value + 1);
                else setToast('최신 매장 정보를 불러왔습니다.');
              }}>새로고침</Button>
              <Button variant="contained" startIcon={<CrmGlyph name="download" />} onClick={exportNotice}>내보내기</Button>
            </Stack>
          </CrmPageHeading>
        </Box>}
        {isDashboard ? (
          <CrmDashboard storeId={store.store_id} storeName={storeName} onOpenPos={() => openPos(null)} onExport={exportNotice}
            onReservations={() => openMenu('예약·좌석')} onWaitlist={() => openMenu('웨이팅')} onTables={() => { setInitialLayout(true); setActive('예약·좌석'); }} />
        ) : isReservations ? (
          <CrmBookingPages store={currentStore} onOpenPos={openPos} onExport={exportNotice}
            initialLayout={initialLayout} onEditLayout={() => { setSettingsStart('1B'); setActive('매장 설정'); }} />
        ) : isWaiting ? (
          <CrmWaiting key={store.store_id} storeId={store.store_id} onOpenPos={openPos} onExport={exportNotice} />
        ) : active === '고객 CRM' ? (
          <Box sx={{ p: crmPagePadding }}><CrmPosPages active={active} store={currentStore} focusVisitId={posFocusVisitId} refresh={reviewRefresh} /></Box>
        ) : active === '이벤트·쿠폰' ? (
          <Box sx={{ p: crmPagePadding }}><CrmCampaigns /></Box>
        ) : active === '불편 접수' ? (
          <Box sx={{ p: crmPagePadding }}><CrmComplaints key={store.store_id} storeId={store.store_id} refresh={reviewRefresh} /></Box>
        ) : isReviews ? (
          <CrmReviews key={store.store_id} storeId={store.store_id} />
        ) : isReport ? (
          <CrmReport storeId={store.store_id} accountId={accountId} canManageFolders={store.role_code === 'owner'} onLoadAi={loadChatHistory} onDeleteAi={forgetChatHistory} onOpenAi={() => setChatOpen(true)} />
        ) : active === '매장 설정' ? (
          <CrmStoreSettings store={store} initialStep={settingsStart} onStoreNameChange={setStoreName} navigationGuard={settingsNavigation} onStart={() => setActive('대시보드')} />
        ) : null}
        {toast && <Alert className="site-message-toast" sx={{ position: 'fixed', pointerEvents: 'none', ...(isWaiting ? { top: 12, left: '50%', transform: 'translateX(-50%)', width: 'max-content', maxWidth: '90vw' } : { bottom: 20, right: 20 }), zIndex: 20 }}>{toast}</Alert>}
      </Box>
      </ThemeProvider>
      <ThemeProvider theme={settingsTheme}>
        <Dialog open={posOpen} onClose={() => setPosOpen(false)} maxWidth={false} fullWidth aria-labelledby="virtual-pos-title"
          PaperProps={{ sx: { m: { xs: 0, sm: 2 }, width: { xs: '100vw', sm: '95vw' }, height: { xs: '100dvh', sm: 'calc(100dvh - 32px)' }, maxHeight: 'none', borderRadius: { xs: 0, sm: '22px' }, bgcolor: '#F8FAFE' } }}>
          <DialogTitle id="virtual-pos-title" sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', px: 2.75, py: 1.5 }}>
            <Stack direction="row" alignItems="center" gap={1.5}><PosGlyph name="register" size={38} /><Typography component="span" fontSize={32} fontWeight={900}>가상 POS</Typography></Stack>
            <IconButton aria-label="POS 닫기" color="primary" onClick={() => setPosOpen(false)}><PosGlyph name="close" size={28} /></IconButton>
          </DialogTitle>
          <DialogContent sx={{ p: { xs: 1.5, sm: 2.75 }, pt: '0 !important' }}><CrmPosPages active="방문·주문" store={currentStore} focusVisitId={posFocusVisitId}
            onEditLayout={() => navigate(() => { setPosOpen(false); setSettingsStart('1B'); setActive('매장 설정'); })} /></DialogContent>
        </Dialog>
      </ThemeProvider>
      {(chatOpen || chatState?.busy) && <Paper ref={floating.panel} component="section" aria-label="EatLog 매장 챗봇" elevation={0} sx={{ position: 'fixed', zIndex: 30, left: { sm: 'var(--chat-x, auto)' }, top: { sm: 'var(--chat-y, auto)' }, right: { xs: 12, sm: 24 }, bottom: 160, width: { xs: 'calc(100vw - 24px)', sm: 'var(--chat-width, 460px)', lg: 'var(--chat-width, 500px)' }, maxWidth: { xs:'calc(100vw - 24px)', sm:'100vw' }, height: floating.minimized ? 60 : { xs: 'min(620px, calc(100dvh - 168px))', sm: 'var(--chat-height, min(660px, calc(100dvh - 168px)))', lg: 'var(--chat-height, min(700px, calc(100dvh - 168px)))' }, display: chatOpen ? 'flex' : 'none', flexDirection: 'column', overflow: floating.minimized ? 'visible' : 'hidden', '& > .eatlog-ai-chat': floating.minimized ? { display: 'none' } : {}, borderRadius: '12px', boxShadow: '0 10px 28px #10284121' }}>
        <Stack {...floating.header} direction="row" alignItems="center" justifyContent="space-between" sx={{ cursor: { sm: 'grab' }, touchAction: { sm: 'none' }, userSelect: 'none', px: 2, py: 1.25, minHeight: 60, boxSizing: 'border-box', flex: 'none', bgcolor: '#102841', color: '#fff', borderRadius: floating.minimized ? '12px' : undefined }}><Typography noWrap role="button" tabIndex={0} aria-expanded={!floating.minimized} aria-label={headerTitle + (floating.minimized ? ' 대화창 펼치기' : ' 대화창 최소화')} onKeyDown={event => { if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); if (!event.repeat) floating.toggle(); } }} title={headerTitle} fontWeight={800} sx={{ minWidth: 0, flex: 1 }}>{headerTitle}</Typography><Stack direction="row" alignItems="center" spacing={.5} sx={{ flexShrink: 0 }}><IconButton aria-label="기본 크기와 위치로 복원" title="기본 크기와 위치로 복원" onClick={floating.reset} sx={{ display:{xs:'none',sm:'inline-flex'},color:'inherit',width:32,height:32 }}><CrmGlyph name="refresh" size={16}/></IconButton><AiNewConversationMenu key={`${accountId}:${store.store_id}`} mode="merchant" accountId={accountId} storeId={store.store_id} currentSessionId={activeChat?.id} currentSessionTitle={activeChat?.title}
          onDeleteCurrent={async id => { await deleteAiSession(id); forgetChatHistory(id); refreshAiHistory(); }}
          onLoad={loadChatHistory} onConfirm={startChat} currentSessionBusy={Boolean(chatState?.busy)} /><IconButton aria-label="챗봇 닫기" onClick={() => setChatOpen(false)} sx={{ color: '#fff', fontSize: 22, width: 36, height: 36, p: 0, '&:hover': { bgcolor: '#ffffff1c' } }}>×</IconButton></Stack></Stack>
        <AiChat key={accountId + ':' + store.store_id} onSessionStateChange={setChatState} onTurnComplete={() => refreshAiHistory()} accountId={accountId} newChatRequest={newChatRequest} sessionRequest={currentChatRequest} mode="merchant" storeId={store.store_id} onLogin={onLogin} onMerchantNavigate={openAiPage} screenPage={aiScreenPage} />
        {!floating.minimized && resizeEdges.map(edge => <span key={edge} aria-hidden="true" data-edge={edge} className="eatlog-chat-resize" onPointerDown={event=>floating.begin(event,edge)} />)}
      </Paper>}
      <IconButton aria-label="가상 POS 열기" onClick={() => { setPosFocusVisitId(null); setPosOpen(true); }} sx={{ position: 'fixed', zIndex: 31, right: { xs: 16, sm: 28 }, bottom: 92, width: 56, height: 56, borderRadius: 2, bgcolor: '#fff', color: settingsColors.navy, border: '1px solid', borderColor: '#c6dad4', boxShadow: 4, '&:hover': { bgcolor: '#edf6f3' } }}>
        <Stack alignItems="center" spacing={0}><svg width="23" height="23" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><rect x="3" y="7" width="18" height="14" rx="2" /><path d="M6 7V4h12v3M6 11h12M7 16h3M14 16h3" /></svg><Typography component="span" fontSize={10} lineHeight={1} fontWeight={900}>POS</Typography></Stack>
      </IconButton>
      <IconButton aria-label={chatOpen ? '챗봇 닫기' : '매장 AI 챗봇 열기'} onClick={() => setChatOpen((open) => !open)} sx={{ position: 'fixed', zIndex: 31, right: { xs: 16, sm: 28 }, bottom: 24, width: 56, height: 56, borderRadius: '50%', bgcolor: '#102841', color: '#fff', boxShadow: 4, '&:hover': { bgcolor: '#102841' } }}>
        <svg width="26" height="26" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M20 11.5a7.5 7.5 0 0 1-7.5 7.5H6l-3 2v-5.2A7.5 7.5 0 1 1 20 11.5Z" /><path d="M8 11h.01M12 11h.01M16 11h.01" /></svg>
      </IconButton>
    </Box>
  );
}

// 관심사 저장 API가 아직 없어 선택은 화면에서만 바뀐다. 저장된 것처럼 보이지 않게 저장 버튼을 막아 둔다.
function CustomerPreferences() {
  const [foods, setFoods] = React.useState<string[]>([]);
  const [times, setTimes] = React.useState<string[]>([]);
  const toggle = (setter: React.Dispatch<React.SetStateAction<string[]>>, value: string) => setter((list) => list.includes(value) ? list.filter((item) => item !== value) : [...list, value]);
  const chips = (options: string[], selected: string[], setter: React.Dispatch<React.SetStateAction<string[]>>) => <Stack direction="row" flexWrap="wrap" gap={1}>{options.map((option) => <Chip key={option} label={option} clickable color={selected.includes(option) ? 'primary' : 'default'} aria-pressed={selected.includes(option)} onClick={() => toggle(setter, option)} />)}</Stack>;
  return <>
    <Typography variant="subtitle1" fontWeight={800} sx={{ mb: 1 }}>관심 음식</Typography>
    <Box sx={{ mb: 2.5 }}>{chips(['한식', '중식', '일식', '양식', '카페', '분식', '디저트'], foods, setFoods)}</Box>
    <Typography variant="subtitle1" fontWeight={800} sx={{ mb: 1 }}>방문 선호 시간</Typography>
    <Box sx={{ mb: 2.5 }}>{chips(['점심', '저녁', '주말'], times, setTimes)}</Box>
    <Alert severity="info" sx={{ mb: 1.5 }}>관심사 저장은 아직 연결되지 않아 선택 내용이 저장되지 않아요.</Alert>
    <Button variant="contained" disabled>저장하기 (준비 중)</Button>
  </>;
}

// 불편 접수 API가 아직 없어 입력은 받되 접수 버튼은 막아 둔다.
function CustomerSupport() {
  return <>
    <TextField fullWidth label="문의 유형" placeholder="예약 · 웨이팅 · 매장 이용" size="small" sx={{ mb: 1.5 }} />
    <TextField fullWidth label="내용" placeholder="불편 사항을 입력해 주세요." multiline minRows={3} size="small" sx={{ mb: 1.5 }} />
    <Alert severity="info" sx={{ mb: 1.5 }}>불편 접수는 아직 연결되지 않아 내용이 저장되지 않아요.</Alert>
    <Button variant="contained" disabled sx={{ mb: 3 }}>접수하기 (준비 중)</Button>
    <Typography variant="subtitle1" fontWeight={800} sx={{ mb: 1 }}>접수 내역</Typography>
    <Alert severity="info">접수 내용과 매장 답변 상태가 여기에 표시됩니다.</Alert>
  </>;
}
