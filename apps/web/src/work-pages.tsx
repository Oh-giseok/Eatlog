import React from 'react';
import {
  Alert, Box, Button, Card, CardContent, Chip, Divider, IconButton,
  InputAdornment, Paper, Stack, Tab, Tabs, TextField, Typography,
} from '@mui/material';
import { linkSocialLogin, type CurrentUser, type SocialProvider, type StoreAccess } from './auth-client';

export type WorkPage = 'search' | 'detail' | 'reservation' | 'reservation-form' | 'reservation-done' | 'waiting' | 'waiting-done' | 'booking-list' | 'history' | 'coupons' | 'membership' | 'preferences' | 'support' | 'ai' | 'account' | 'store-select' | 'store-register';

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
const places = [
  { name: '강남일식당', kind: '일식 · 스시', distance: '0.5km', rating: '4.8', price: '1인 2~4만원', wait: '대기 3팀', tag: '예약 가능' },
  { name: '맛있는 식당', kind: '한식 · 구이', distance: '0.8km', rating: '4.7', price: '1인 1~2만원', wait: '바로 입장', tag: '예약 가능' },
  { name: '파스타하우스', kind: '양식 · 파스타', distance: '1.2km', rating: '4.6', price: '1인 2~3만원', wait: '대기 1팀', tag: '웨이팅 가능' },
];
const nav = ['홈', '검색', '예약·웨이팅', '이용기록', '이벤트·쿠폰'];

function Header({ active, onNavigate }: { active: string; onNavigate: (page: string) => void }) {
  return <Paper component="header" square elevation={0} sx={{ position: 'fixed', zIndex: 10, top: 0, left: '50%', transform: 'translateX(-50%)', width: '100%', maxWidth: 480, borderBottom: '1px solid #eceeec', bgcolor: '#fff' }}>
    <Stack direction="row" alignItems="center" justifyContent="space-between" sx={{ height: 56, px: 2 }}><Typography fontSize={22} fontWeight={900}>EatLog</Typography></Stack>
    <Stack component="nav" direction="row" justifyContent="space-around" sx={{ height: 44, px: 0.5 }}>{nav.map((label, i) => <Button key={label} disableRipple onClick={() => onNavigate(['home', 'search', 'booking-list', 'history', 'coupons'][i])} sx={{ minWidth: 0, px: 0.75, borderRadius: 0, fontSize: 13, color: active === label ? '#17231e' : '#64716b', borderBottom: active === label ? `2px solid ${green}` : '2px solid transparent', '&:hover': { bgcolor: 'transparent' } }}>{label}</Button>)}</Stack>
  </Paper>;
}

function PlaceCard({ place, onOpen }: { place: typeof places[number]; onOpen: () => void }) {
  return <Card variant="outlined" sx={{ borderRadius: 2, mb: 1.25 }}><CardContent sx={{ p: 1.5, '&:last-child': { pb: 1.5 } }}><Stack direction="row" spacing={1.4} alignItems="center"><Box sx={{ width: 76, height: 76, bgcolor: '#f1f3f1', borderRadius: 1.5, display: 'grid', placeItems: 'center', fontSize: 28, flexShrink: 0 }}>🍽️</Box><Box sx={{ flex: 1, minWidth: 0 }}><Stack direction="row" justifyContent="space-between"><Typography fontWeight={800}>{place.name}</Typography><Typography variant="caption">⭐ {place.rating}</Typography></Stack><Typography variant="body2" color="text.secondary">{place.kind} · {place.distance}</Typography><Typography variant="caption" color="text.secondary">{place.price} · {place.wait}</Typography><Stack direction="row" justifyContent="space-between" alignItems="center" sx={{ mt: .75 }}><Chip size="small" label={place.tag} color="success" variant="outlined" /><Button size="small" onClick={onOpen}>매장 보기 →</Button></Stack></Box></Stack></CardContent></Card>;
}

function CustomerContent({ page, go, user, stores, onEnterStore, onSelectStore, onRegisterStore, onLogout }: { page: WorkPage; go: (page: string) => void; user: CurrentUser | null; stores: StoreAccess[]; onEnterStore: () => Promise<void>; onSelectStore: (storeId: string) => Promise<void>; onRegisterStore: (name: string, address: string, key: string) => Promise<void>; onLogout: () => Promise<void> }) {
  const [tab, setTab] = React.useState(0); const [query, setQuery] = React.useState(''); const [seat, setSeat] = React.useState('B2'); const [party, setParty] = React.useState(2); const [notice, setNotice] = React.useState('');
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
  const title: Record<WorkPage, string> = { search: '음식점 검색', detail: '강남일식당', reservation: '좌석 예약하기', 'reservation-form': '예약 정보 입력', 'reservation-done': '예약 접수 완료', waiting: '웨이팅 신청', 'waiting-done': '웨이팅 신청 완료', 'booking-list': '예약·웨이팅 내역', history: '이용 기록', coupons: '이벤트 · 쿠폰', membership: '매장 멤버십', preferences: '관심사 · 홍보 수신', support: '불편 접수 · 처리 결과', ai: 'EatLog AI 어시스턴트', account: '마이페이지', 'store-select': '매장 선택', 'store-register': '매장 등록' };
  const section = (heading: string, content: React.ReactNode) => <Box sx={{ mb: 2.5 }}><Typography variant="h6" fontWeight={800} sx={{ mb: 1.25 }}>{heading}</Typography>{content}</Box>;
  const formField = (label: string, placeholder: string, multiline = false) => <TextField fullWidth label={label} placeholder={placeholder} multiline={multiline} minRows={multiline ? 3 : undefined} size="small" sx={{ mb: 1.5 }} />;
  return <Box className="customer-screen" sx={{ minHeight: '100dvh', maxWidth: 480, mx: 'auto', position: 'relative', bgcolor: '#fff' }}><Header active={page === 'search' ? '검색' : page === 'booking-list' ? '예약·웨이팅' : page === 'history' ? '이용기록' : page === 'coupons' ? '이벤트·쿠폰' : ''} onNavigate={go} /><Box sx={{ pt: '116px', pb: 11, px: 2, maxWidth: 480, mx: 'auto' }}>
    <Button onClick={() => go('home')} sx={{ mb: 1, color: 'text.secondary' }}>← 홈으로</Button><Typography variant="h5" fontWeight={900} sx={{ mb: .5 }}>{title[page]}</Typography><Typography variant="body2" color="text.secondary" sx={{ mb: 2.5 }}>EatLog에서 음식점 이용을 한곳에서 관리하세요.</Typography>
    {page === 'search' && <>{<TextField fullWidth value={query} onChange={e => setQuery(e.target.value)} placeholder="음식점 또는 메뉴를 검색하세요" InputProps={{ startAdornment: <InputAdornment position="start">⌕</InputAdornment> }} sx={{ mb: 1.5 }} />}<Stack direction="row" spacing={1} sx={{ mb: 2, overflowX: 'auto' }}>{['전체 28', '예약 가능 18', '웨이팅 가능 10'].map((x, i) => <Chip key={x} label={x} color={i === 0 ? 'primary' : 'default'} onClick={() => setTab(i)} />)}</Stack><Typography variant="body2" color="text.secondary" sx={{ mb: 1 }}>‘{query || '일식'}’ 주변 검색 결과</Typography>{places.map(p => <PlaceCard key={p.name} place={p} onOpen={() => go('detail')} />)}</>}
    {page === 'detail' && <><Paper sx={{ height: 150, bgcolor: '#eef1ef', borderRadius: 2, display: 'grid', placeItems: 'center', fontSize: 44, mb: 2 }}>🍣</Paper><Typography color="text.secondary" sx={{ mb: 1 }}>신선한 재료로 만드는 정통 일식 전문점</Typography><Stack direction="row" spacing={1} sx={{ mb: 2 }}>{['일식', '초밥', '사시미'].map(x => <Chip key={x} label={x} />)}</Stack><Divider sx={{ mb: 2 }} /><Typography variant="body2" sx={{ mb: 1 }}>📍 서울특별시 강남구 테헤란로 123</Typography><Typography variant="body2" sx={{ mb: 2 }}>🕒 11:30–22:00 · 매주 월요일 휴무</Typography><Tabs value={tab} onChange={(_, v) => setTab(v)} sx={{ mb: 2 }}>{['기본 정보', '메뉴', '이벤트'].map(x => <Tab key={x} label={x} />)}</Tabs>{section('대표 메뉴', <Stack direction="row" spacing={1}>{['특선 초밥 세트 ₩25,000', '사시미 모듬 ₩38,000'].map(x => <Chip key={x} label={x} />)}</Stack>)}<Button fullWidth variant="contained" onClick={() => go('reservation')}>좌석 예약하기</Button><Button fullWidth sx={{ mt: 1 }} variant="outlined" onClick={() => go('waiting')}>웨이팅 신청하기 · 현재 3팀</Button></>}
    {page === 'reservation' && <>{section('예약 일시', <Stack direction="row" spacing={1}>{<TextField type="date" size="small" fullWidth defaultValue="2026-12-10" />}<TextField select size="small" fullWidth SelectProps={{ native: true }} defaultValue="18:00"><option>18:00</option><option>18:30</option><option>19:00</option></TextField></Stack>)}{section('이용 인원', <Stack direction="row" alignItems="center" spacing={2}><Button onClick={() => setParty(Math.max(1, party - 1))}>−</Button><Typography>{party}명</Typography><Button onClick={() => setParty(Math.min(8, party + 1))}>＋</Button></Stack>)}{section('좌석 선택', <><Alert severity="info" sx={{ mb: 1 }}>배치도에서 예약 가능한 좌석을 선택해 주세요.</Alert><Box sx={{ display: 'grid', gridTemplateColumns: 'repeat(3,1fr)', gap: 1, p: 2, bgcolor: '#f5f6f5', borderRadius: 2 }}>{['A1', 'A2', 'A3', 'B1', 'B2', 'B3', 'C1', 'C2', 'C3'].map(s => <Button key={s} variant={seat === s ? 'contained' : 'outlined'} onClick={() => setSeat(s)} sx={{ minHeight: 58 }}>{s}<br />4인</Button>)}</Box></>)}<Button fullWidth variant="contained" onClick={() => go('reservation-form')}>다음 단계</Button></>}
    {page === 'reservation-form' && <>{section('예약자 정보', <>{formField('이름', '예약자 이름')}{formField('연락처', '010-0000-0000')}</>)}{section('방문 요청 사항', formField('요청 사항 (선택)', '좌석 위치, 알레르기 등', true))}<Alert severity="info" sx={{ mb: 2 }}>예약 신청 후 매장 확인에 따라 접수 또는 확정 상태로 표시됩니다.</Alert><Button fullWidth variant="contained" onClick={() => go('reservation-done')}>예약 신청하기</Button></>}
    {page === 'reservation-done' && <Paper variant="outlined" sx={{ p: 3, textAlign: 'center' }}><Typography fontSize={46}>✓</Typography><Typography variant="h6" fontWeight={800}>예약 신청이 접수되었습니다</Typography><Typography color="text.secondary" sx={{ my: 2 }}>12월 10일 18:00 · 2명 · 좌석 {seat}</Typography><Chip label="매장 확인 대기" color="warning" /><Button fullWidth sx={{ mt: 2 }} variant="contained" onClick={() => go('booking-list')}>예약 내역 확인</Button></Paper>}
    {page === 'waiting' && <>{section('강남일식당 웨이팅', <Alert severity="info">현재 3팀 대기 · 예상 대기 약 20~30분</Alert>)}{section('방문 정보', <>{formField('연락처', '010-0000-0000')}<TextField type="number" label="방문 인원" value={party} onChange={e => setParty(Number(e.target.value))} /></>)}{formField('요청 사항 (선택)', '아이 동반, 휠체어 이용 등', true)}<FormNotice text={notice} onChange={setNotice} /><Button fullWidth variant="contained" onClick={() => go('waiting-done')}>웨이팅 신청하기</Button></>}
    {page === 'waiting-done' && <Paper variant="outlined" sx={{ p: 3, textAlign: 'center' }}><Typography fontSize={46}>✓</Typography><Typography variant="h6" fontWeight={800}>웨이팅 신청이 완료되었습니다</Typography><Typography variant="h4" fontWeight={900} sx={{ my: 2 }}>W-012</Typography><Typography>현재 3팀 대기 · 약 20~30분</Typography><Button fullWidth sx={{ mt: 2 }} onClick={() => go('booking-list')}>웨이팅 내역 보기</Button></Paper>}
    {page === 'booking-list' && <><Tabs value={tab} onChange={(_, v) => setTab(v)} sx={{ mb: 2 }}><Tab label="예약 내역" /><Tab label="웨이팅 내역" /></Tabs>{section('진행 중', <Card variant="outlined"><CardContent><Typography fontWeight={800}>강남일식당 · 12월 10일 18:00</Typography><Typography color="text.secondary">2명 · 좌석 B2 · 접수</Typography><Stack direction="row" spacing={1} sx={{ mt: 1 }}><Button variant="outlined" onClick={() => go('reservation')}>변경</Button><Button color="error" onClick={() => setNotice('취소 요청을 접수했습니다.')}>예약 취소</Button></Stack></CardContent></Card>)}{notice && <Alert sx={{ mt: 1 }}>{notice}</Alert>}{section('지난 내역', <Typography color="text.secondary">완료된 예약·웨이팅 내역이 여기에 표시됩니다.</Typography>)}</>}
    {page === 'history' && <><Stack direction="row" spacing={1} sx={{ mb: 2 }}>{['전체 12회', '예약 7회', '웨이팅 5회'].map(x => <Chip key={x} label={x} />)}</Stack>{places.map((p, i) => <Card key={p.name} variant="outlined" sx={{ mb: 1 }}><CardContent><Typography fontWeight={800}>{p.name}</Typography><Typography variant="body2" color="text.secondary">2026. 11. {28 - i * 4} · 2명 · {i ? '웨이팅 이용 완료' : '예약 이용 완료'}</Typography><Typography variant="caption">이용 메뉴 · 초밥 세트</Typography></CardContent></Card>)}</>}
    {page === 'coupons' && <>{section('진행 중인 이벤트', <Card variant="outlined"><CardContent><Chip label="강남일식당" /><Typography fontWeight={800} sx={{ mt: 1 }}>평일 방문 할인 쿠폰</Typography><Typography color="text.secondary">평일 17시 이후 · 주문 금액 10% 할인</Typography><Button onClick={() => setNotice('쿠폰을 받았습니다.')}>쿠폰 받기</Button></CardContent></Card>)}{section('내 쿠폰', <Stack direction="row" spacing={1}>{['사용 가능', '사용 완료', '기간 만료'].map((x, i) => <Chip key={x} label={x} onClick={() => setTab(i)} color={tab === i ? 'primary' : 'default'} />)}</Stack>)}<Alert severity="success">사용 가능한 쿠폰 2장</Alert>{notice && <Alert sx={{ mt: 1 }}>{notice}</Alert>}</>}
    {page === 'membership' && <>{section('매장 멤버십', <><Typography color="text.secondary" sx={{ mb: 1 }}>매장별 회원 혜택과 적립 내역을 확인합니다.</Typography>{formField('휴대폰 번호', '010-0000-0000')}<Button variant="contained" onClick={() => setNotice('인증 절차는 본인확인 API 연결 후 진행됩니다.')}>멤버십 조회·연결</Button></>)}{notice && <Alert>{notice}</Alert>}</>}
    {page === 'preferences' && <>{section('관심 음식', <Stack direction="row" flexWrap="wrap" gap={1}>{['한식', '중식', '일식', '양식', '카페', '분식', '디저트'].map((x, i) => <Chip key={x} label={x} clickable color={i === 2 ? 'primary' : 'default'} />)}</Stack>)}{section('방문 선호 시간', <Stack direction="row" spacing={1}>{['점심', '저녁', '주말'].map(x => <Chip key={x} label={x} clickable />)}</Stack>)}<FormNotice text={notice} onChange={setNotice} /><Button variant="contained" onClick={() => setNotice('관심사 설정을 저장했습니다.')}>저장하기</Button>{notice && <Alert sx={{ mt: 1 }}>{notice}</Alert>}</>}
    {page === 'support' && <>{section('불편 접수', <>{formField('문의 유형', '예약 · 웨이팅 · 매장 이용')}{formField('내용', '불편 사항을 입력해 주세요.', true)}<Button variant="contained" onClick={() => setNotice('불편 접수 내용을 저장했습니다.')}>접수하기</Button></>)}{section('접수 내역', <Alert severity="info">접수 내용과 매장 답변 상태가 여기에 표시됩니다.</Alert>)}{notice && <Alert sx={{ mt: 1 }}>{notice}</Alert>}</>}
    {page === 'ai' && <><Alert severity="info" sx={{ mb: 2 }}>로그인 후 본인 예약·이용 기록을 조회할 수 있습니다.</Alert><Stack spacing={1}>{['지금 예약 가능한 맛집 알려줘', '지난 방문했던 매장 다시 알려줘', '사용할 수 있는 쿠폰이 있어?'].map(x => <Button key={x} variant="outlined" onClick={() => setNotice('추천 결과는 연결된 기록 API가 준비되면 표시됩니다.')}>{x}</Button>)}</Stack><TextField fullWidth placeholder="EatLog에게 물어보세요" sx={{ mt: 3 }} /><Button variant="contained" sx={{ mt: 1 }} onClick={() => setNotice('AI 대화 API 연결 후 답변을 표시합니다.')}>보내기</Button>{notice && <Alert sx={{ mt: 1 }}>{notice}</Alert>}</>}
    {page === 'account' && <>{section('내 계정', <Card variant="outlined"><CardContent><Typography fontWeight={800}>{user?.account.display_name || '로그인 정보 확인 중'}</Typography><Typography variant="body2" color="text.secondary">{user?.account.id || ''}</Typography><Button variant="outlined" sx={{ mt: 1 }} onClick={() => void onLogout()}>로그아웃</Button></CardContent></Card>)}{['매장 멤버십', '관심사 · 홍보 수신', '불편 접수 · 처리 결과', '계정 · 알림 설정'].map((x, i) => <Button key={x} fullWidth variant="outlined" sx={{ justifyContent: 'space-between', mb: 1 }} onClick={() => go(['membership', 'preferences', 'support', 'account'][i])}>{x}　›</Button>)}<Button fullWidth variant="contained" sx={{ mt: 1 }} onClick={() => void onEnterStore()}>매장 CRM 전환　›</Button></>}
    {page === 'store-select' && <>{section('접근 가능한 매장', <Alert severity="info">로그인한 계정의 현재 소속 매장입니다. 이용할 매장을 직접 선택해 주세요.</Alert>)}{stores.map((store) => <Card key={store.store_id} variant="outlined" sx={{ mb: 1 }}><CardContent><Stack direction="row" justifyContent="space-between" alignItems="center"><Box><Typography fontWeight={800}>{store.name}</Typography><Typography variant="body2" color="text.secondary">역할: {store.role_code}</Typography></Box><Button variant="contained" onClick={() => void onSelectStore(store.store_id)}>이 매장 열기</Button></Stack></CardContent></Card>)}</>}
    {page === 'store-register' && <>{section('매장 등록', <Alert severity="info">가상 매장을 등록하면 소유자 권한으로 CRM에 들어갑니다. 등록 직후 고객 화면에는 공개되지 않습니다.</Alert>)}<Box component="form" onSubmit={(event: React.FormEvent<HTMLFormElement>) => void submitRegistration(event)}><TextField required fullWidth name="store_name" label="매장명" placeholder="예: 강남일식당" inputProps={{ maxLength: 120 }} sx={{ mb: 1.5 }} /><TextField required fullWidth name="address" label="주소" placeholder="도로명 주소를 입력하세요" sx={{ mb: 1.5 }} />{notice && <Alert severity="error" sx={{ mb: 1.5 }}>{notice}</Alert>}<Button fullWidth type="submit" variant="contained" disabled={registering}>{registering ? '등록 중…' : '매장 등록하고 CRM 열기'}</Button></Box></>}
    {page === 'account' && section('소셜 로그인 수단 연결', <Stack spacing={1}>{(['google', 'naver', 'kakao'] as SocialProvider[]).map((provider) => <Button key={provider} variant="outlined" onClick={() => linkSocialLogin(provider)}>{provider === 'google' ? '구글' : provider === 'naver' ? '네이버' : '카카오'} 계정 연결</Button>)}<Typography variant="caption" color="text.secondary">현재 계정에 로그인한 상태에서만 연결됩니다.</Typography></Stack>)}
  </Box><Paper component="nav" aria-label="고객 메뉴" square elevation={0} sx={{ position: 'fixed', bottom: 0, zIndex: 1200, left: '50%', transform: 'translateX(-50%)', width: '100%', maxWidth: 480, borderTop: '1px solid #eceeec', bgcolor: '#fff' }}><Stack direction="row" justifyContent="space-around" sx={{ py: .75 }}>{[
    { label: '홈', icon: 'home' as const, page: 'home', active: page === 'detail' || page === 'reservation' || page.startsWith('waiting') ? 0 : -1 },
    { label: '검색', icon: 'search' as const, page: 'search', active: page === 'search' ? 1 : -1 },
    { label: '예약', icon: 'calendar' as const, page: 'booking-list', active: ['reservation', 'reservation-form', 'reservation-done', 'waiting', 'waiting-done', 'booking-list'].includes(page) ? 2 : -1 },
    { label: '이용 기록', icon: 'history' as const, page: 'history', active: page === 'history' ? 3 : -1 },
    { label: '마이', icon: 'my' as const, page: 'account', active: ['account', 'coupons', 'membership', 'preferences', 'support', 'ai'].includes(page) ? 4 : -1 },
  ].map((item, index) => <Button key={item.label} disableRipple onClick={() => go(item.page)} sx={{ minWidth: 0, px: .75, color: item.active === index ? green : index === 4 ? '#424242' : '#64716b', display: 'flex', flexDirection: 'column', gap: .25, fontSize: 10, fontWeight: item.active === index ? 800 : 500, '&:hover,&:active,&:focus': { bgcolor: 'transparent' } }}><Box sx={{ width: 24, height: 24, display: 'grid', placeItems: 'center' }}><FooterGlyph name={item.icon} /></Box>{item.label}</Button>)}</Stack></Paper></Box>;
}

function FormNotice({ text, onChange }: { text: string; onChange: (x: string) => void }) { return <TextField fullWidth size="small" placeholder="요청 사항 (선택)" value={text} onChange={e => onChange(e.target.value)} sx={{ mb: 1.5 }} />; }

export function CustomerWorkPage({ page, onNavigate, user, stores, onEnterStore, onSelectStore, onRegisterStore, onLogout }: { page: WorkPage; onNavigate: (page: string) => void; user: CurrentUser | null; stores: StoreAccess[]; onEnterStore: () => Promise<void>; onSelectStore: (storeId: string) => Promise<void>; onRegisterStore: (name: string, address: string, key: string) => Promise<void>; onLogout: () => Promise<void> }) { return <CustomerContent page={page} go={onNavigate} user={user} stores={stores} onEnterStore={onEnterStore} onSelectStore={onSelectStore} onRegisterStore={onRegisterStore} onLogout={onLogout} />; }

const crmNav = ['대시보드', '예약·좌석', '웨이팅', '방문·주문', '고객 CRM', '이벤트·쿠폰', '불편 접수', '분석 리포트', 'AI 어시스턴트', '매장 설정'];
export function CrmWorkspace({ store, onExit }: { store: StoreAccess; onExit: () => void }) {
  const [active, setActive] = React.useState(crmNav[0]);
  const [tab, setTab] = React.useState(0);
  const [toast, setToast] = React.useState('');
  const [chatOpen, setChatOpen] = React.useState(false);
  const [chatInput, setChatInput] = React.useState('');
  const [chatMessages, setChatMessages] = React.useState([{ from: 'assistant', text: '안녕하세요, EatLog 매장 AI입니다. 예약·웨이팅 현황이나 고객관리 데이터를 물어보세요.' }]);
  const metrics = [['오늘 예약', '18건', '+12%'], ['현재 웨이팅', '3팀', '평균 18분'], ['오늘 방문', '42팀', '재방문 16팀'], ['오늘 매출', '₩1,284,000', '전주 대비 +8%']];
  const customers = [['김민준', '단골 · 12회', '2026.11.28', '초밥 세트'], ['박서연', '재방문 고객 · 5회', '2026.11.24', '사시미 모듬'], ['이도윤', '첫 방문 · 1회', '2026.11.19', '런치 세트']];
  const lists: Record<string, string[]> = {
    '예약·좌석': ['18:00 김민준 · 2명 · B2 · 예약 접수', '18:30 박서연 · 4명 · A3 · 예약 확정', '19:00 이도윤 · 3명 · 좌석 배정 필요'],
    웨이팅: ['W-012 최민지 · 3명 · 호출 대기', 'W-013 정우진 · 2명 · 대기 중', 'W-014 한지수 · 4명 · 대기 중'],
    '방문·주문': ['V-1204 김민준 · 2명 · 주문 3건 · 결제 완료', 'V-1203 익명 방문 · 4명 · 주문 5건 · 결제 완료', 'V-1202 박서연 · 4명 · 주문 2건 · 결제 대기'],
    '고객 CRM': customers.map((c) => `${c[0]} · ${c[1]} · 최근 방문 ${c[2]} · 선호 ${c[3]}`),
    '이벤트·쿠폰': ['평일 재방문 쿠폰 · 발급 42 · 사용 18', '런치 세트 프로모션 · 발송 예약', '신규 고객 웰컴 혜택 · 운영 중'],
    '불편 접수': ['접수 #CS-031 · 예약 변경 문의 · 답변 대기', '접수 #CS-029 · 대기 호출 문의 · 처리 완료'],
    '분석 리포트': ['매출 추이 · 이번 주 ₩8,420,000 · 전주 대비 +8%', '고객 재방문율 · 38% · 전월 대비 +4%', '예약 노쇼율 · 3.2% · 지난달 4.1%'],
    '매장 설정': ['매장 정보 · 영업시간 · 메뉴 관리', '좌석 배치도 · 운영 기준', '직원 권한 · 알림 설정'],
    'AI 어시스턴트': ['오늘 매장 운영 요약을 확인해 보세요.', '이번 주 재방문 고객 추이를 알려줘', '방문 간격이 길어진 단골 고객을 찾아줘'],
  };
  const isDashboard = active === '대시보드';
  const sendChat = (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const message = chatInput.trim();
    if (!message) return;
    setChatMessages((current) => [...current, { from: 'user', text: message }, { from: 'assistant', text: '현재는 챗봇 화면 예시입니다. 매장 AI API가 연결되면 실제 운영 데이터에 기반해 답변합니다.' }]);
    setChatInput('');
  };
  return (
    <Box sx={{ minHeight: '100vh', bgcolor: '#f4f6f5', display: 'flex' }}>
      <Paper square elevation={0} sx={{ width: 230, position: 'fixed', inset: '0 auto 0 0', p: 2, borderRight: '1px solid #e8eeea', display: { xs: 'none', md: 'block' } }}>
        <Typography fontSize={22} fontWeight={900} color={green} sx={{ mb: 3 }}>EatLog <Typography component="span" color="text.secondary" fontSize={13}>CRM</Typography></Typography>
        <Button fullWidth sx={{ justifyContent: 'flex-start', mb: 2 }} onClick={onExit}>← 고객 화면</Button>
        <Stack spacing={0.5}>{crmNav.map((label) => <Button key={label} onClick={() => setActive(label)} variant={active === label ? 'contained' : 'text'} sx={{ justifyContent: 'flex-start' }}>{label}</Button>)}</Stack>
        <Box sx={{ position: 'absolute', bottom: 18, left: 18 }}><Typography variant="caption" color="text.secondary">{store.name} · {store.role_code}</Typography></Box>
      </Paper>
      <Box sx={{ ml: { xs: 0, md: '230px' }, width: '100%', p: { xs: 2, md: 4 }, maxWidth: 1440, mx: { xs: 0, md: 'auto' } }}>
        <Stack direction="row" justifyContent="space-between" alignItems="center" sx={{ mb: 3 }}>
          <Box><Button onClick={onExit} sx={{ mb: 0.5, px: 0, minWidth: 0 }}>← 고객 화면</Button><Typography variant="h5" fontWeight={900}>{active}</Typography><Typography variant="body2" color="text.secondary">{store.name} 운영과 고객관리를 한곳에서 확인하세요.</Typography></Box>
          <Stack direction="row" spacing={1}><Button variant="outlined" onClick={() => setToast('최신 매장 정보를 불러왔습니다.')}>새로고침</Button><Button variant="contained" onClick={() => setToast('내보내기 파일을 준비했습니다.')}>내보내기</Button></Stack>
        </Stack>
        {isDashboard ? (
          <>
            <Stack direction={{ xs: 'column', sm: 'row' }} spacing={2} sx={{ mb: 2.5 }}>{metrics.map((metric) => <Card key={metric[0]} sx={{ flex: 1 }}><CardContent><Typography color="text.secondary">{metric[0]}</Typography><Typography variant="h4" fontWeight={900} sx={{ my: 1 }}>{metric[1]}</Typography><Chip size="small" color="success" label={metric[2]} /></CardContent></Card>)}</Stack>
            <Stack direction={{ xs: 'column', lg: 'row' }} spacing={2}>
              <Card sx={{ flex: 1 }}><CardContent><Typography fontWeight={800}>매출 · 방문 추이</Typography><Box sx={{ height: 220, display: 'flex', alignItems: 'end', gap: 2, px: 2, pt: 3 }}>{[42, 58, 48, 72, 64, 88, 76].map((height, i) => <Box key={i} sx={{ flex: 1, height: `${height}%`, bgcolor: i === 5 ? green : '#b8d1c4', borderRadius: '6px 6px 0 0', position: 'relative' }}><Typography variant="caption" sx={{ position: 'absolute', bottom: -24, left: '50%', transform: 'translateX(-50%)' }}>{['월', '화', '수', '목', '금', '토', '일'][i]}</Typography></Box>)}</Box></CardContent></Card>
              <Card sx={{ flex: 1 }}><CardContent><Typography fontWeight={800} sx={{ mb: 1 }}>오늘 예약 현황</Typography>{['17:30 예약 접수 · 2명', '18:00 예약 확정 · 4명', '18:30 좌석 배정 · 3명', '19:00 예약 접수 · 2명'].map((item) => <Typography key={item} sx={{ py: 1, borderBottom: '1px solid #edf0ee' }}>{item}</Typography>)}</CardContent></Card>
            </Stack>
            <Card sx={{ mt: 2 }}><CardContent><Typography fontWeight={800} sx={{ mb: 1 }}>다음 고객관리 행동</Typography><Alert severity="info">최근 30일 방문이 뜸해진 단골 8명에게 평일 저녁 혜택을 제안해 보세요.</Alert></CardContent></Card>
          </>
        ) : (
          <>
            <Tabs value={tab} onChange={(_, value) => setTab(value)} sx={{ mb: 2 }}>{['전체', '진행 중', '완료'].map((label) => <Tab key={label} label={label} />)}</Tabs>
            <Stack direction="row" spacing={1} sx={{ mb: 2 }}><TextField size="small" placeholder="이름·예약번호 검색" /><Button variant="outlined">기간 선택</Button><Button variant="outlined">필터</Button></Stack>
            <Card><CardContent>
              <Stack direction="row" justifyContent="space-between" sx={{ mb: 1 }}><Typography fontWeight={800}>{active} 목록</Typography><Button variant="contained" onClick={() => setToast(`${active} 추가 입력 화면을 열었습니다.`)}>+ 추가</Button></Stack>
              {(lists[active] || ['운영 데이터를 불러오면 여기에 표시됩니다.']).map((row, i) => <Stack key={row} direction="row" justifyContent="space-between" alignItems="center" sx={{ py: 1.5, borderTop: '1px solid #edf0ee', gap: 1 }}><Typography variant="body2">{row}</Typography><Stack direction="row" spacing={0.5}><Chip size="small" label={i === 0 ? '확인 필요' : '정상'} /><Button size="small" onClick={() => setToast('상세 정보를 열었습니다.')}>상세</Button></Stack></Stack>)}
            </CardContent></Card>
            {active === '고객 CRM' && <Card sx={{ mt: 2 }}><CardContent><Typography fontWeight={800} sx={{ mb: 1 }}>고객 방문 이력</Typography>{customers.map((customer) => <Typography key={customer[0]} sx={{ py: 0.75 }}>{customer.join('　·　')}</Typography>)}</CardContent></Card>}
          </>
        )}
        {toast && <Alert onClose={() => setToast('')} sx={{ position: 'fixed', bottom: 20, right: 20, zIndex: 20 }}>{toast}</Alert>}
      </Box>
      {chatOpen && <Paper component="section" aria-label="EatLog 매장 챗봇" elevation={8} sx={{ position: 'fixed', zIndex: 30, right: { xs: 12, sm: 24 }, bottom: 92, width: { xs: 'calc(100vw - 24px)', sm: 380 }, height: 500, maxHeight: 'calc(100dvh - 120px)', display: 'flex', flexDirection: 'column', overflow: 'hidden', borderRadius: 3 }}>
        <Stack direction="row" alignItems="center" justifyContent="space-between" sx={{ px: 2, py: 1.5, bgcolor: green, color: '#fff' }}><Box><Typography fontWeight={800}>EatLog 매장 AI</Typography><Typography variant="caption" sx={{ opacity: .8 }}>운영 브리핑 · 고객관리 도우미</Typography></Box><IconButton aria-label="챗봇 닫기" onClick={() => setChatOpen(false)} sx={{ color: '#fff', fontSize: 22 }}>×</IconButton></Stack>
        <Stack spacing={1.25} sx={{ flex: 1, overflowY: 'auto', p: 1.5, bgcolor: '#f7f9f8' }}>{chatMessages.map((item, index) => <Box key={`${item.from}-${index}`} sx={{ alignSelf: item.from === 'user' ? 'flex-end' : 'flex-start', maxWidth: '88%', p: 1.25, borderRadius: 2, bgcolor: item.from === 'user' ? green : '#fff', color: item.from === 'user' ? '#fff' : 'text.primary', boxShadow: item.from === 'assistant' ? 1 : 0 }}><Typography variant="body2">{item.text}</Typography></Box>)}</Stack>
        <Box component="form" onSubmit={sendChat} sx={{ display: 'flex', gap: 1, p: 1.25, borderTop: '1px solid #e8eeea' }}><TextField fullWidth size="small" value={chatInput} onChange={(event) => setChatInput(event.target.value)} placeholder="매장 운영에 대해 질문하세요" inputProps={{ 'aria-label': '챗봇 메시지 입력' }} /><Button type="submit" variant="contained">전송</Button></Box>
      </Paper>}
      <IconButton aria-label={chatOpen ? '챗봇 닫기' : '매장 AI 챗봇 열기'} onClick={() => setChatOpen((open) => !open)} sx={{ position: 'fixed', zIndex: 31, right: { xs: 16, sm: 28 }, bottom: 24, width: 56, height: 56, borderRadius: '50%', bgcolor: green, color: '#fff', boxShadow: 4, '&:hover': { bgcolor: green } }}>
        <svg width="26" height="26" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M20 11.5a7.5 7.5 0 0 1-7.5 7.5H6l-3 2v-5.2A7.5 7.5 0 1 1 20 11.5Z" /><path d="M8 11h.01M12 11h.01M16 11h.01" /></svg>
      </IconButton>
    </Box>
  );
}
