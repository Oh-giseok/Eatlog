import { PosGlyph } from './pos-ui';
import React from 'react';
import {
  Alert, Box, Button, Card, CardContent, Chip, Dialog, DialogContent, DialogTitle, IconButton,
  Paper, Stack, Tab, Tabs, TextField, Typography,
} from '@mui/material';
import { linkSocialLogin, type CurrentUser, type SocialProvider, type StoreAccess } from './auth-client';
import { CrmPosPages } from './crm-pos-pages';
import { CrmBookingPages } from './crm-booking-pages';
import { CrmDashboard } from './crm-dashboard';
import { ThemeProvider } from '@mui/material/styles';
import { CrmStoreSettings } from './crm-store-settings';
import { settingsColors, settingsTheme } from './crm-settings-theme';
import { CrmEmptyState, CrmPageHeading, crmFilterStyle, crmPagePadding, crmSearchAdornment, crmTabStyle } from './crm-page-ui';
import { CrmWaiting } from './crm-waiting';
import { CrmCampaigns, CrmComplaints } from './crm-secondary-pages';
import { CrmGlyph } from './crm-review-ui';
import { CustomerBookingFlow } from './customer-booking-flow';
import type { CustomerDiscoveryLocation } from './customer-booking-flow';
import { CustomerVisitHistory } from './customer-visit-history';
import { customerColors } from './theme';

export type WorkPage = 'search' | 'detail' | 'reservation' | 'reservation-form' | 'reservation-done' | 'waiting' | 'waiting-done' | 'booking-list' | 'history' | 'notifications' | 'coupons' | 'membership' | 'preferences' | 'support' | 'ai' | 'account' | 'store-select' | 'store-register';

const green = '#275f4f';
type FooterIcon = 'home' | 'search' | 'calendar' | 'history' | 'my';
function FooterGlyph({ name }: { name: FooterIcon }) {
  const paths: Record<FooterIcon, React.ReactNode> = {
    home: <path d="m3 10 9-7 9 7v10a1 1 0 0 1-1 1h-5v-7H9v7H4a1 1 0 0 1-1-1V10Z" />,
    search: <><circle cx="10.8" cy="10.8" r="6.8" /><path d="m16 16 4.2 4.2" /></>,
    calendar: <><rect x="3.5" y="5" width="17" height="16" rx="2" /><path d="M7.5 3v4M16.5 3v4M3.5 9.5h17" /></>,
    history: <><path d="M3 12a9 9 0 1 0 2.7-6.4L3 8" /><path d="M3 3v5h5M12 7v5l3 2" /></>,
    my: <><path d="M4 20.5C4 18 5.5 14 12 14C18.5 14 20 18 20 20.5" /><path d="M16 7C16 9.20914 14.2091 11 12 11C9.79086 11 8 9.20914 8 7C8 4.79086 9.79086 3 12 3C14.2091 3 16 4.79086 16 7Z" /></>,
  };
  return <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={name === 'my' ? 1.5 : 1.8} strokeLinecap={name === 'my' ? 'square' : 'round'} strokeLinejoin="round" aria-hidden="true">{paths[name]}</svg>;
}

function Header() {
  return <Paper component="header" square elevation={0} sx={{ position: 'fixed', zIndex: 10, top: 0, left: '50%', transform: 'translateX(-50%)', width: '100%', maxWidth: 480, borderBottom: `1px solid ${customerColors.border}`, bgcolor: 'background.paper' }}>
    <Stack direction="row" alignItems="center" justifyContent="space-between" sx={{ height: 56, px: 2 }}><Typography fontSize={22} fontWeight={900}>EatLog</Typography></Stack>
  </Paper>;
}

function CustomerContent({ page, go, initialSearchQuery, location, onChooseRegion, user, stores, onEnterStore, onSelectStore, onRegisterStore, onLogout }: { page: WorkPage; go: (page: string) => void; initialSearchQuery: string; location: CustomerDiscoveryLocation | null; onChooseRegion: () => void; user: CurrentUser | null; stores: StoreAccess[]; onEnterStore: () => Promise<void>; onSelectStore: (storeId: string) => Promise<void>; onRegisterStore: (name: string, address: string, key: string) => Promise<void>; onLogout: () => Promise<void> }) {
  const [notice, setNotice] = React.useState('');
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
    return <CustomerBookingFlow page={page} go={go} initialSearchQuery={initialSearchQuery} location={location} onChooseRegion={onChooseRegion} />;
  }
  const title: Record<WorkPage, string> = { search: '음식점 검색', detail: '매장 상세', reservation: '좌석 예약하기', 'reservation-form': '예약 정보 입력', 'reservation-done': '예약 접수 완료', waiting: '웨이팅 신청', 'waiting-done': '웨이팅 신청 완료', 'booking-list': '예약·웨이팅 내역', history: '이용 기록', notifications: '알림함', coupons: '이벤트 · 쿠폰', membership: '매장 멤버십', preferences: '관심사 · 홍보 수신', support: '불편 접수 · 처리 결과', ai: 'EatLog AI 어시스턴트', account: '마이페이지', 'store-select': '매장 선택', 'store-register': '매장 등록' };
  const section = (heading: string, content: React.ReactNode) => <Box sx={{ mb: 2.5 }}><Typography variant="h6" fontWeight={800} sx={{ mb: 1.25 }}>{heading}</Typography>{content}</Box>;
  const formField = (label: string, placeholder: string, multiline = false) => <TextField fullWidth label={label} placeholder={placeholder} multiline={multiline} minRows={multiline ? 3 : undefined} size="small" sx={{ mb: 1.5 }} />;
  return <Box className="customer-screen" sx={{ minHeight: '100dvh', maxWidth: 480, mx: 'auto', position: 'relative', bgcolor: 'background.paper' }}><Header /><Box sx={{ pt: '72px', pb: 11, px: 2, maxWidth: 480, mx: 'auto' }}>
    <Button onClick={() => go('home')} sx={{ mb: 1, color: 'text.secondary' }}>← 홈으로</Button><Typography variant="h5" fontWeight={900} sx={{ mb: .5 }}>{title[page]}</Typography><Typography variant="body2" color="text.secondary" sx={{ mb: 2.5 }}>EatLog에서 음식점 이용을 한곳에서 관리하세요.</Typography>
    {page === 'history' && <CustomerVisitHistory />}
    {page === 'notifications' && <Alert severity="info">알림함을 준비 중입니다. 알림 조회 기능이 연결되면 이곳에서 확인할 수 있어요.</Alert>}
    {page === 'coupons' && <Alert severity="info">이벤트·쿠폰 조회는 아직 연결되지 않았습니다.</Alert>}
    {page === 'membership' && <>{section('매장 멤버십', <><Typography color="text.secondary" sx={{ mb: 1 }}>매장별 회원 혜택과 적립 내역을 확인합니다.</Typography>{formField('휴대폰 번호', '010-0000-0000')}<Button variant="contained" onClick={() => setNotice('인증 절차는 본인확인 API 연결 후 진행됩니다.')}>멤버십 조회·연결</Button></>)}{notice && <Alert>{notice}</Alert>}</>}
    {page === 'preferences' && <>{section('관심 음식', <Stack direction="row" flexWrap="wrap" gap={1}>{['한식', '중식', '일식', '양식', '카페', '분식', '디저트'].map((x, i) => <Chip key={x} label={x} clickable color={i === 2 ? 'primary' : 'default'} />)}</Stack>)}{section('방문 선호 시간', <Stack direction="row" spacing={1}>{['점심', '저녁', '주말'].map(x => <Chip key={x} label={x} clickable />)}</Stack>)}<FormNotice text={notice} onChange={setNotice} /><Button variant="contained" onClick={() => setNotice('관심사 설정을 저장했습니다.')}>저장하기</Button>{notice && <Alert sx={{ mt: 1 }}>{notice}</Alert>}</>}
    {page === 'support' && <>{section('불편 접수', <>{formField('문의 유형', '예약 · 웨이팅 · 매장 이용')}{formField('내용', '불편 사항을 입력해 주세요.', true)}<Button variant="contained" onClick={() => setNotice('불편 접수 내용을 저장했습니다.')}>접수하기</Button></>)}{section('접수 내역', <Alert severity="info">접수 내용과 매장 답변 상태가 여기에 표시됩니다.</Alert>)}{notice && <Alert sx={{ mt: 1 }}>{notice}</Alert>}</>}
    {page === 'ai' && <><Alert severity="info" sx={{ mb: 2 }}>로그인 후 본인 예약·이용 기록을 조회할 수 있습니다.</Alert><Stack spacing={1}>{['지금 예약 가능한 맛집 알려줘', '지난 방문했던 매장 다시 알려줘', '사용할 수 있는 쿠폰이 있어?'].map(x => <Button key={x} variant="outlined" onClick={() => setNotice('추천 결과는 연결된 기록 API가 준비되면 표시됩니다.')}>{x}</Button>)}</Stack><TextField fullWidth placeholder="EatLog에게 물어보세요" sx={{ mt: 3 }} /><Button variant="contained" sx={{ mt: 1 }} onClick={() => setNotice('AI 대화 API 연결 후 답변을 표시합니다.')}>보내기</Button>{notice && <Alert sx={{ mt: 1 }}>{notice}</Alert>}</>}
    {page === 'account' && <>{section('내 계정', <Card variant="outlined"><CardContent><Typography fontWeight={800}>{user?.account.display_name || '로그인 정보 확인 중'}</Typography><Typography variant="body2" color="text.secondary">{user?.account.id || ''}</Typography><Button variant="outlined" sx={{ mt: 1 }} onClick={() => void onLogout()}>로그아웃</Button></CardContent></Card>)}{['매장 멤버십', '관심사 · 홍보 수신', '불편 접수 · 처리 결과', '계정 · 알림 설정'].map((x, i) => <Button key={x} fullWidth variant="outlined" sx={{ justifyContent: 'space-between', mb: 1 }} onClick={() => go(['membership', 'preferences', 'support', 'account'][i])}>{x}　›</Button>)}<Button fullWidth variant="outlined" sx={{ justifyContent: 'space-between', mb: 1 }} onClick={() => go('coupons')}>이벤트·쿠폰　›</Button><Button fullWidth variant="contained" sx={{ mt: 1 }} onClick={() => void onEnterStore()}>매장 CRM 전환　›</Button></>}
    {page === 'store-select' && <>{section('접근 가능한 매장', <Alert severity="info">로그인한 계정의 현재 소속 매장입니다. 이용할 매장을 직접 선택해 주세요.</Alert>)}{stores.map((store) => <Card key={store.store_id} variant="outlined" sx={{ mb: 1 }}><CardContent><Stack direction="row" justifyContent="space-between" alignItems="center"><Box><Typography fontWeight={800}>{store.name}</Typography><Typography variant="body2" color="text.secondary">역할: {store.role_code}</Typography></Box><Button variant="contained" onClick={() => void onSelectStore(store.store_id)}>이 매장 열기</Button></Stack></CardContent></Card>)}</>}
    {page === 'store-register' && <>{section('매장 등록', <Alert severity="info">가상 매장을 등록하면 소유자 권한으로 CRM에 들어갑니다. 등록 직후 고객 화면에는 공개되지 않습니다.</Alert>)}<Box component="form" onSubmit={(event: React.FormEvent<HTMLFormElement>) => void submitRegistration(event)}><TextField required fullWidth name="store_name" label="매장명" placeholder="예: 우리 매장" inputProps={{ maxLength: 120 }} sx={{ mb: 1.5 }} /><TextField required fullWidth name="address" label="주소" placeholder="도로명 주소를 입력하세요" sx={{ mb: 1.5 }} />{notice && <Alert severity="error" sx={{ mb: 1.5 }}>{notice}</Alert>}<Button fullWidth type="submit" variant="contained" disabled={registering}>{registering ? '등록 중…' : '매장 등록하고 CRM 열기'}</Button></Box></>}
    {page === 'account' && section('소셜 로그인 수단 연결', <Stack spacing={1}>{(['google', 'naver', 'kakao'] as SocialProvider[]).map((provider) => <Button key={provider} variant="outlined" onClick={() => linkSocialLogin(provider)}>{provider === 'google' ? '구글' : provider === 'naver' ? '네이버' : '카카오'} 계정 연결</Button>)}<Typography variant="caption" color="text.secondary">현재 계정에 로그인한 상태에서만 연결됩니다.</Typography></Stack>)}
  </Box><Paper component="nav" aria-label="고객 메뉴" square elevation={0} sx={{ position: 'fixed', bottom: 0, zIndex: 1200, left: '50%', transform: 'translateX(-50%)', width: '100%', maxWidth: 480, borderTop: `1px solid ${customerColors.border}`, bgcolor: 'background.paper' }}><Stack direction="row" justifyContent="space-around" sx={{ py: .75 }}>{[
    { label: '홈', icon: 'home' as const, page: 'home', active: page === 'detail' || page === 'reservation' || page.startsWith('waiting') ? 0 : -1 },
    { label: '검색', icon: 'search' as const, page: 'search', active: page === 'search' ? 1 : -1 },
    { label: '예약', icon: 'calendar' as const, page: 'booking-list', active: ['reservation', 'reservation-form', 'reservation-done', 'waiting', 'waiting-done', 'booking-list'].includes(page) ? 2 : -1 },
    { label: '이용 기록', icon: 'history' as const, page: 'history', active: page === 'history' ? 3 : -1 },
    { label: '마이', icon: 'my' as const, page: 'account', active: ['account', 'coupons', 'membership', 'preferences', 'support', 'ai'].includes(page) ? 4 : -1 },
  ].map((item, index) => <Button key={item.label} disableRipple onClick={() => go(item.page)} aria-current={item.active === index ? 'page' : undefined} sx={{ minWidth: 0, px: .75, color: item.active === index ? customerColors.navy : index === 4 ? 'text.primary' : 'text.secondary', display: 'flex', flexDirection: 'column', gap: .25, fontSize: 10, fontWeight: item.active === index ? 800 : 500, '&:hover,&:active,&:focus': { bgcolor: 'transparent' } }}><Box sx={{ width: 24, height: 24, display: 'grid', placeItems: 'center' }}><FooterGlyph name={item.icon} /></Box>{item.label}</Button>)}</Stack></Paper></Box>;
}

function FormNotice({ text, onChange }: { text: string; onChange: (x: string) => void }) { return <TextField fullWidth size="small" placeholder="요청 사항 (선택)" value={text} onChange={e => onChange(e.target.value)} sx={{ mb: 1.5 }} />; }

export function CustomerWorkPage({ page, onNavigate, initialSearchQuery, location, onChooseRegion, user, stores, onEnterStore, onSelectStore, onRegisterStore, onLogout }: { page: WorkPage; onNavigate: (page: string) => void; initialSearchQuery: string; location: CustomerDiscoveryLocation | null; onChooseRegion: () => void; user: CurrentUser | null; stores: StoreAccess[]; onEnterStore: () => Promise<void>; onSelectStore: (storeId: string) => Promise<void>; onRegisterStore: (name: string, address: string, key: string) => Promise<void>; onLogout: () => Promise<void> }) { return <CustomerContent page={page} go={onNavigate} initialSearchQuery={initialSearchQuery} location={location} onChooseRegion={onChooseRegion} user={user} stores={stores} onEnterStore={onEnterStore} onSelectStore={onSelectStore} onRegisterStore={onRegisterStore} onLogout={onLogout} />; }

const crmNav = ['대시보드', '예약·좌석', '웨이팅', '고객 CRM', '이벤트·쿠폰', '불편 접수', '분석 리포트', 'AI 어시스턴트', '매장 설정'];
const reviewMenus = new Map([
  ['waiting', '웨이팅'], ['customers', '고객 CRM'], ['campaigns', '이벤트·쿠폰'], ['complaints', '불편 접수'], ['reports', '분석 리포트'], ['assistant', 'AI 어시스턴트'],
]);
const crmNavPaths = [
  'm2 11 10-9 10 9M5 10v11h5v-7h4v7h5V10', 'M3 5h18v16H3zM7 2v6m10-6v6M3 10h18',
  'M13 7a4 4 0 1 0-8 0 4 4 0 1 0 8 0ZM2 21v-3a5 5 0 0 1 5-5h4a5 5 0 0 1 4 2m4 0v6m-3-3h6',
  'M15 8a3 3 0 1 0-6 0 3 3 0 1 0 6 0ZM5 21v-2a5 5 0 0 1 5-5h4a5 5 0 0 1 5 5v2M5 6a3 3 0 0 0 0 6m14-6a3 3 0 0 1 0 6',
  'M3 5h18v5a2 2 0 0 0 0 4v5H3v-5a2 2 0 0 0 0-4ZM9 9h6m-6 6h6', 'M3 4h18v13H9l-5 4v-4H3zM7 9h10m-10 4h7',
  'M3 14h4v7H3zm7-5h4v12h-4zm7-6h4v18h-4z', 'm12 2 3 7 7 3-7 3-3 7-3-7-7-3 7-3z',
  'M9 3h6l1 3 3 1 2 4-2 2v3l-3 3-3-1-3 3-4-2v-3l-3-2V9l3-2 2-1zM15 12a3 3 0 1 0-6 0 3 3 0 1 0 6 0Z',
];
export function CrmWorkspace({ store, onExit }: { store: StoreAccess; onExit: () => void }) {
  const [active, setActive] = React.useState(() => reviewMenus.get(new URLSearchParams(window.location.search).get('crm_menu') ?? '') ?? crmNav[0]);
  const [tab, setTab] = React.useState(0);
  const [storeName, setStoreName] = React.useState(store.name);
  React.useEffect(() => setStoreName(store.name), [store.store_id, store.name]);
  const currentStore = React.useMemo(() => ({ ...store, name: storeName }), [store, storeName]);
  const [posOpen, setPosOpen] = React.useState(false);
  const [posFocusVisitId, setPosFocusVisitId] = React.useState<string | null>(null);
  const [reviewRefresh, setReviewRefresh] = React.useState(0);
  const [toast, setToast] = React.useState('');
  const [chatOpen, setChatOpen] = React.useState(false);
  const [chatInput, setChatInput] = React.useState('');
  const [chatMessages] = React.useState<{ from: 'user' | 'assistant'; text: string }[]>([]);
  const isDashboard = active === '대시보드';
  const isSettings = active === '매장 설정';
  const isReservations = active === '예약·좌석';
  const isWaiting = active === '웨이팅';
  const isReport = active === '분석 리포트';
  const hasSharedHeading = !isSettings && !isDashboard && !isReservations && !isWaiting;
  React.useEffect(() => {
    if (!hasSharedHeading && !isWaiting) return;
    const previous = document.title;
    document.title = `${active} | EatLog Biz`;
    return () => { document.title = previous; };
  }, [active, hasSharedHeading, isWaiting]);
  const [initialLayout, setInitialLayout] = React.useState(false);
  const [settingsStart, setSettingsStart] = React.useState<'1A' | '1B'>('1A');
  const settingsNavigation = React.useRef<((next: () => void) => void) | null>(null);
  const navigate = (next: () => void) => {
    if (isSettings && settingsNavigation.current) settingsNavigation.current(next);
    else next();
  };
  const sendChat = (event: React.FormEvent<HTMLFormElement>) => { event.preventDefault(); };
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
  const openPos = (visitId: string | null) => { setPosFocusVisitId(visitId); setPosOpen(true); };
  const exportNotice = () => setToast('내보내기 파일을 준비했습니다.');
  return (
    <Box className="crm-workspace" sx={{ minHeight: '100vh', bgcolor: settingsColors.background, display: 'flex' }}>
      <ThemeProvider theme={settingsTheme}>
      <Paper component="aside" square elevation={0} sx={{ width: 230, position: 'fixed', inset: '0 auto 0 0', p: 2, overflow: 'auto', display: { xs: 'none', md: 'flex' }, flexDirection: 'column', bgcolor: settingsColors.navy, color: '#fff' }}>
        <Box sx={{ mb: 3 }}><Typography fontSize={25} fontWeight={900}>EatLog Biz</Typography><Typography variant="caption" sx={{ color: '#C4D2E0' }}>매장 운영</Typography></Box>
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
              <Button variant="outlined" startIcon={<CrmGlyph name="refresh" />} disabled={active === '이벤트·쿠폰' || active === 'AI 어시스턴트'} onClick={() => {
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
        ) : active === '매장 설정' ? (
          <CrmStoreSettings store={store} initialStep={settingsStart} onStoreNameChange={setStoreName} navigationGuard={settingsNavigation} onStart={() => setActive('대시보드')} />
        ) : (
          <Stack spacing={2} sx={{ p: crmPagePadding }}>
            <Tabs value={tab} onChange={(_, value) => setTab(value)} sx={crmTabStyle}>{['전체', '진행 중', '완료'].map((label) => <Tab key={label} label={label} />)}</Tabs>
            <Box sx={crmFilterStyle}><Stack direction="row" gap={1} flexWrap="wrap"><TextField size="small" placeholder="이름·예약번호 검색" InputProps={crmSearchAdornment} /><Button variant="outlined">기간 선택</Button><Button variant="outlined">필터</Button></Stack></Box>
            <Card><CardContent>
              <Typography fontWeight={800} sx={{ mb: 1 }}>{active} 목록</Typography>
              <Box sx={{ minHeight: 180, display: 'grid', placeItems: 'center', textAlign: 'center', color: 'text.secondary', borderTop: '1px solid #edf0ee' }}>
                <CrmEmptyState title={`${active} 데이터가 없습니다.`} detail="업무 API가 연결되면 실제 매장 정보를 표시합니다." />
              </Box>
            </CardContent></Card>
          </Stack>
        )}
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
      {chatOpen && <Paper component="section" aria-label="EatLog 매장 챗봇" elevation={8} sx={{ position: 'fixed', zIndex: 30, right: { xs: 12, sm: 24 }, bottom: 160, width: { xs: 'calc(100vw - 24px)', sm: 380 }, height: 500, maxHeight: 'calc(100dvh - 188px)', display: 'flex', flexDirection: 'column', overflow: 'hidden', borderRadius: 3 }}>
        <Stack direction="row" alignItems="center" justifyContent="space-between" sx={{ px: 2, py: 1.5, bgcolor: green, color: '#fff' }}><Box><Typography fontWeight={800}>EatLog 매장 AI</Typography><Typography variant="caption" sx={{ opacity: .8 }}>운영 브리핑 · 고객관리 도우미</Typography></Box><IconButton aria-label="챗봇 닫기" onClick={() => setChatOpen(false)} sx={{ color: '#fff', fontSize: 22 }}>×</IconButton></Stack>
        <Stack spacing={1.25} sx={{ flex: 1, overflowY: 'auto', p: 1.5, bgcolor: '#f7f9f8' }}>{chatMessages.length ? chatMessages.map((item, index) => <Box key={`${item.from}-${index}`} sx={{ alignSelf: item.from === 'user' ? 'flex-end' : 'flex-start', maxWidth: '88%', p: 1.25, borderRadius: 2, bgcolor: item.from === 'user' ? green : '#fff', color: item.from === 'user' ? '#fff' : 'text.primary' }}><Typography variant="body2">{item.text}</Typography></Box>) : <Box sx={{ flex: 1, display: 'grid', placeItems: 'center', textAlign: 'center', color: 'text.secondary' }}><Typography variant="body2">매장 AI API 연결 전입니다.<br />연결되면 운영 데이터 기반으로 답변합니다.</Typography></Box>}</Stack>
        <Box component="form" onSubmit={sendChat} sx={{ display: 'flex', gap: 1, p: 1.25, borderTop: '1px solid #e8eeea' }}><TextField fullWidth size="small" value={chatInput} onChange={(event) => setChatInput(event.target.value)} placeholder="매장 AI API 연결 전" inputProps={{ 'aria-label': '챗봇 메시지 입력' }} disabled /><Button type="submit" variant="contained" disabled>전송</Button></Box>
      </Paper>}
      <IconButton aria-label="가상 POS 열기" onClick={() => { setPosFocusVisitId(null); setPosOpen(true); }} sx={{ position: 'fixed', zIndex: 31, right: { xs: 16, sm: 28 }, bottom: 92, width: 56, height: 56, borderRadius: 2, bgcolor: '#fff', color: settingsColors.navy, border: '1px solid', borderColor: '#c6dad4', boxShadow: 4, '&:hover': { bgcolor: '#edf6f3' } }}>
        <Stack alignItems="center" spacing={0}><svg width="23" height="23" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><rect x="3" y="7" width="18" height="14" rx="2" /><path d="M6 7V4h12v3M6 11h12M7 16h3M14 16h3" /></svg><Typography component="span" fontSize={10} lineHeight={1} fontWeight={900}>POS</Typography></Stack>
      </IconButton>
      <IconButton aria-label={chatOpen ? '챗봇 닫기' : '매장 AI 챗봇 열기'} onClick={() => setChatOpen((open) => !open)} sx={{ position: 'fixed', zIndex: 31, right: { xs: 16, sm: 28 }, bottom: 24, width: 56, height: 56, borderRadius: '50%', bgcolor: green, color: '#fff', boxShadow: 4, '&:hover': { bgcolor: green } }}>
        <svg width="26" height="26" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M20 11.5a7.5 7.5 0 0 1-7.5 7.5H6l-3 2v-5.2A7.5 7.5 0 1 1 20 11.5Z" /><path d="M8 11h.01M12 11h.01M16 11h.01" /></svg>
      </IconButton>
    </Box>
  );
}
