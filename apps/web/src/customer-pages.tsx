import React from 'react';
import { Swiper, SwiperSlide } from 'swiper/react';
import type { Swiper as SwiperInstance } from 'swiper';
import { Autoplay } from 'swiper/modules';
import 'swiper/css';
import {
  Alert,
  Box,
  Button,
  Checkbox,
  CircularProgress,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  FormControlLabel,
  IconButton,

  InputBase,
  Paper,
  Snackbar,
  Stack,
  TextField,
  Typography,
} from '@mui/material';

import { CustomerWorkPage, WorkPage } from './work-pages';
import { CustomerBottomNav } from './customer-bottom-nav';
import { CustomerBrand } from './customer-brand';
import { customerColors } from './theme';
import { CustomerDiscoveryLocation } from './customer-booking-flow';
import { AuthApiError, CurrentUser, SocialProvider, StoreAccess, completeSocialSignup, loginLocal, startSocialLogin, verifyMockPerson } from './auth-client';

export type CustomerPage = 'home' | 'login' | 'signup' | 'search' | 'detail' | 'reservation' | 'reservation-form' | 'reservation-done' | 'waiting' | 'waiting-done' | 'booking-list' | 'history' | 'notifications' | 'coupons' | 'membership' | 'preferences' | 'support' | 'ai' | 'account' | 'store-select' | 'store-register';

type IconName = 'my' | 'search' | 'pin' | 'spark' | 'calendar' | 'bell' | 'user' | 'arrow' | 'home' | 'clock' | 'plate' | 'ticket' | 'gift' | 'menu' | 'history';

function Icon({ name, size = 20, strokeWidth = name === 'my' ? 1.5 : 1.8 }: { name: IconName; size?: number; strokeWidth?: number }) {
  const icons: Record<IconName, React.ReactNode> = {
    my: <><path d="M4 20.5C4 18 5.5 14 12 14C18.5 14 20 18 20 20.5" /><path d="M16 7C16 9.20914 14.2091 11 12 11C9.79086 11 8 9.20914 8 7C8 4.79086 9.79086 3 12 3C14.2091 3 16 4.79086 16 7Z" /></>,
    search: <><circle cx="10.8" cy="10.8" r="6.8" /><path d="m16 16 4.2 4.2" /></>,
    pin: <><path d="M19 10c0 5-7 11-7 11S5 15 5 10a7 7 0 1 1 14 0Z" /><circle cx="12" cy="10" r="2.2" /></>,
    spark: <><path d="m12 3 1.7 5.3L19 10l-5.3 1.7L12 17l-1.7-5.3L5 10l5.3-1.7L12 3Z" /><path d="m19 16 .8 2.2L22 19l-2.2.8L19 22l-.8-2.2L16 19l2.2-.8L19 16Z" /></>,
    calendar: <><rect x="3.5" y="5" width="17" height="16" rx="2" /><path d="M7.5 3v4M16.5 3v4M3.5 9.5h17" /></>,
    bell: <><path d="M18 9a6 6 0 0 0-12 0c0 7-3 7-3 9h18c0-2-3-2-3-9Z" /><path d="M10 21h4" /></>,
    user: <><circle cx="12" cy="8" r="4" /><path d="M4 21a8 8 0 0 1 16 0" /></>,
    arrow: <><path d="M5 12h14M13 6l6 6-6 6" /></>,
    home: <><path d="m3 10 9-7 9 7v10a1 1 0 0 1-1 1h-5v-7H9v7H4a1 1 0 0 1-1-1V10Z" /></>,
    clock: <><circle cx="12" cy="12" r="9" /><path d="M12 7v5l3 2" /></>,
    plate: <><path d="M4 3v7M7 3v7M10 3v7M7 10v11M16 3v18M16 3c3 2 4 5 4 8h-4" /></>,
    ticket: <><path d="M3 7a2 2 0 0 0 0 4v2a2 2 0 0 0 0 4v2h18v-2a2 2 0 0 1 0-4v-2a2 2 0 0 1 0-4V7H3Z" /><path d="M12 8v2m0 3v3" /></>,
    gift: <><rect x="3" y="10" width="18" height="11" rx="1" /><path d="M2 7h20v3H2zM12 7v14M12 7H8a2 2 0 1 1 2-2c0 1.3 2 2 2 2Zm0 0h4a2 2 0 1 0-2-2c0 1.3-2 2-2 2Z" /></>,
    menu: <><path d="M4 6h16M4 12h16M4 18h16" /></>,
    history: <><path d="M3 12a9 9 0 1 0 2.7-6.4L3 8" /><path d="M3 3v5h5M12 7v5l3 2" /></>,
  };
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={strokeWidth} strokeLinecap={name === 'my' ? 'square' : 'round'} strokeLinejoin="round" aria-hidden="true">
      {icons[name]}
    </svg>
  );
}

const foodCategories = ['전체', '한식', '중식', '일식', '양식', '분식', '카페'];
const priceRangeTabs = ['3만원 이하', '3–5만원', '5–10만원', '10만원 이상'];
const customerHeroBanners = ['/images/eatlog-slide-01.svg', '/images/eatlog-slide-02.svg', '/images/eatlog-slide-03.svg'];
const customerHeroSlideSequence = Array.from({ length: 3 }, () => customerHeroBanners).flat();

function HomePage({ onPageChange, onNotice, onSearch, onChooseRegion, onLocate, location, user }: { onPageChange: (page: CustomerPage) => void; onNotice: (message: string) => void; onSearch: (query: string) => void; onChooseRegion: () => void; onLocate: () => void; location: CustomerDiscoveryLocation | null; user: CurrentUser | null }) {
  const [query, setQuery] = React.useState('');
  const [foodCategory, setFoodCategory] = React.useState('전체');
  const [priceRangeIndex, setPriceRangeIndex] = React.useState(0);
  const priceRangeSwiper = React.useRef<SwiperInstance | null>(null);
  const [nearbyStores, setNearbyStores] = React.useState<{ id: string; name: string; address: string }[]>([]);
  const [nearbyLoading, setNearbyLoading] = React.useState(false);
  const [nearbyError, setNearbyError] = React.useState('');
  const [nearbyReload, setNearbyReload] = React.useState(0);
  const nearbyRequest = React.useRef(0);
  const locationLabel = location && 'region' in location ? location.region : location ? '내 주변' : '전국';
  React.useEffect(() => {
    if (!location) { setNearbyStores([]); setNearbyLoading(false); setNearbyError(''); return; }
    const requestId = ++nearbyRequest.current;
    const params = new URLSearchParams();
    if ('region' in location) params.set('region', location.region);
    else { params.set('latitude', String(location.latitude)); params.set('longitude', String(location.longitude)); }
    if (foodCategory !== '전체') params.set('category', foodCategory);
    setNearbyLoading(true); setNearbyError('');
    void fetch(`/api/customer/discovery/stores?${params}`, { credentials: 'include' })
      .then(async (response) => {
        const body = await response.json().catch(() => ({}));
        if (!response.ok) throw new Error('STORE_DISCOVERY_FAILED');
        return body as { id: string; name: string; address: string }[];
      })
      .then((stores) => { if (requestId === nearbyRequest.current) setNearbyStores(stores); })
      .catch(() => { if (requestId === nearbyRequest.current) setNearbyError('매장 목록을 불러오지 못했어요. 다시 시도해 주세요.'); })
      .finally(() => { if (requestId === nearbyRequest.current) setNearbyLoading(false); });
    return () => { nearbyRequest.current += 1; };
  }, [location, nearbyReload, foodCategory]);

  return (
    <Box className="customer-screen" sx={{ bgcolor: '#fff', minHeight: '100dvh', width: '100%', maxWidth: 480, mx: 'auto' }}>
      <Paper
        square
        elevation={0}
        component="header"
        sx={{ position: 'fixed', top: 0, left: '50%', transform: 'translateX(-50%)', width: '100%', maxWidth: 480, zIndex: 1200, bgcolor: 'background.paper', borderBottom: `1px solid ${customerColors.border}` }}
      >
        <Stack direction="row" alignItems="center" sx={{ px: 2, height: 56 }}>
          <CustomerBrand />
          <Stack direction="row" alignItems="center" spacing={0.25} sx={{ ml: 'auto' }}>
            <IconButton aria-label="이용 기록" onClick={() => onPageChange('history')} sx={{ color: 'text.secondary' }}><Icon name="history" size={24} /></IconButton>
            <IconButton aria-label="알림함" onClick={() => onPageChange('notifications')} sx={{ color: 'text.secondary' }}><Icon name="bell" size={24} /></IconButton>
          </Stack>
        </Stack>
      </Paper>

      <Box sx={{ pl: 2, pr: 0, pt: '68px', pb: 12 }}>
        <Box component="section" aria-label="메인 배너">
        <Box sx={{ ml: -2, mr: 0, overflow: 'hidden' }}>
          <Swiper
            className="customer-hero-swiper"
            modules={[Autoplay]}
            slidesPerView={1.1}
            centeredSlides
            spaceBetween={8}
            loop
            initialSlide={3}
            loopAdditionalSlides={3}
            autoplay={{ delay: 4200, disableOnInteraction: false, pauseOnMouseEnter: true }}
            grabCursor
            style={{ width: '100%' }}
            aria-label="EatLog 추천 배너"
          >
            {customerHeroSlideSequence.map((src, index) => <SwiperSlide key={`hero-${index}`}>
              <Box component="img" src={src} alt={`EatLog 메인 배너 ${(index % customerHeroBanners.length) + 1}`} sx={{ display: 'block', width: '100%', aspectRatio: '960 / 520', objectFit: 'cover', borderRadius: 2.5 }} />
            </SwiperSlide>)}
          </Swiper>
        </Box>
        </Box>

        <Box component="section" aria-labelledby="customer-discovery-title" sx={{ pr: 2, mt: 6 }}>
          <Stack direction="row" alignItems="center" justifyContent="space-between" sx={{ mb: 2 }}>
            <Button size="small" startIcon={<Icon name="pin" size={17} />} onClick={onChooseRegion} sx={{ borderRadius: 20, px: 1.25, color: 'text.primary', border: `1px solid ${customerColors.border}` }}>
              {locationLabel}
            </Button>
            <Button size="small" startIcon={<Icon name="pin" size={16} />} onClick={onLocate} sx={{ color: 'text.secondary', fontSize: 12 }}>
              현재 위치로
            </Button>
          </Stack>
          <Typography component="h1" id="customer-discovery-title" sx={{ fontSize: 23, fontWeight: 800, letterSpacing: '-0.055em', lineHeight: 1.25 }}>
            오늘은 무엇을 먹을까요?
          </Typography>
          <Typography variant="body2" color="text.secondary" sx={{ mt: 0.65, fontSize: 13 }}>
            내 주변 맛집과 취향에 맞는 메뉴를 찾아보세요.
          </Typography>

          <Paper component="form" variant="outlined" onSubmit={(event: React.FormEvent<HTMLFormElement>) => { event.preventDefault(); if (query.trim()) onSearch(query.trim()); }} sx={{ mt: 2, minHeight: 52, px: 1.5, display: 'flex', alignItems: 'center', borderRadius: 2.5, boxShadow: 'none', bgcolor: customerColors.secondaryBackground, '&:focus-within': { borderColor: customerColors.navy, bgcolor: '#fff' } }}>
            <Box sx={{ color: customerColors.navy, display: 'flex', alignItems: 'center' }}><Icon name="search" size={20} /></Box>
            <InputBase value={query} onChange={(event) => setQuery(event.target.value)} placeholder="음식점 또는 메뉴 검색" inputProps={{ 'aria-label': '음식점 또는 메뉴 검색' }} sx={{ ml: 1.15, flex: 1, minWidth: 0, py: 0.75, fontSize: 14 }} />
            {query && <IconButton size="small" aria-label="검색어 지우기" onClick={() => setQuery('')} sx={{ color: 'text.secondary' }}>×</IconButton>}
            <IconButton type="submit" size="small" aria-label="검색 실행" disabled={!query.trim()} sx={{ width: 34, height: 34, ml: 0.5, bgcolor: query.trim() ? customerColors.navy : 'transparent', color: query.trim() ? '#fff' : customerColors.disabledText, '&:hover': { bgcolor: customerColors.navyPressed }, '&.Mui-disabled': { color: customerColors.disabledText } }}>
              <Icon name="arrow" size={18} />
            </IconButton>
          </Paper>

          <Button fullWidth variant="outlined" onClick={() => onNotice('AI 추천은 아직 연결되지 않았어요. 매장명이나 메뉴를 검색해 보세요.')} sx={{ mt: 1, minHeight: 48, justifyContent: 'flex-start', px: 1.25, borderRadius: 2.5, color: 'text.primary', borderColor: customerColors.border, fontWeight: 700, textAlign: 'left' }}>
            <Box sx={{ width: 30, height: 30, mr: 1, display: 'grid', placeItems: 'center', borderRadius: 1.5, bgcolor: customerColors.selected, color: customerColors.navy, flexShrink: 0 }}><Icon name="spark" size={17} /></Box>
            <Box sx={{ flex: 1 }}>EatLog AI 추천 안내</Box>
            <Typography component="span" sx={{ px: 0.8, py: 0.35, borderRadius: 1, bgcolor: customerColors.secondaryBackground, color: 'text.secondary', fontSize: 10, fontWeight: 700 }}>준비 중</Typography>
          </Button>

          <Paper variant="outlined" sx={{ mt: 1.75, p: 1.5, borderRadius: 2.5, boxShadow: 'none' }}>
            <Stack direction="row" alignItems="center" spacing={1.25}>
              <Box sx={{ width: 44, height: 44, display: 'grid', placeItems: 'center', bgcolor: customerColors.secondaryBackground, color: customerColors.navy, borderRadius: 2, flexShrink: 0 }}>
                <Icon name="calendar" size={21} />
              </Box>
              <Box sx={{ flex: 1, minWidth: 0 }}>
                <Typography variant="body2" fontWeight={800}>나의 예약 · 웨이팅 현황</Typography>
                <Typography variant="caption" color="text.secondary">{user ? '내 예약과 웨이팅 신청 상태를 확인하세요.' : '로그인 후 예약·웨이팅 내역을 확인할 수 있어요.'}</Typography>
              </Box>
              <Button size="small" onClick={() => onPageChange(user ? 'booking-list' : 'login')} endIcon={<Icon name="arrow" size={15} />} sx={{ color: customerColors.navy, fontWeight: 700, minWidth: 0, px: 0.5, whiteSpace: 'nowrap' }}>
                {user ? '내역 보기' : '로그인'}
              </Button>
            </Stack>
          </Paper>
        </Box>

      <Box component="section" aria-label="음식 종류별 매장" sx={{ mt: 6, overflow: 'hidden' }}>
        <Typography variant="subtitle1" fontWeight={800} sx={{ pr: 2, mb: 0.5 }}>오늘 뭐 먹지?</Typography>
        <Typography variant="caption" color="text.secondary" display="block" sx={{ mb: 0.75 }}>먹고 싶은 종류를 골라 주변 매장을 둘러보세요.</Typography>
        <Box sx={{ mr: -2, overflow: 'hidden', touchAction: 'pan-y' }} aria-label="음식 종류 카테고리 슬라이드">
          <Swiper slidesPerView="auto" slidesPerGroup={1} spaceBetween={8} grabCursor role="tablist" aria-label="음식 종류" style={{ paddingRight: 16 }}>
          {foodCategories.map((category) => {
            const selected = category === foodCategory;
            return <SwiperSlide key={category} style={{ width: 'auto' }}>
              <Button role="tab" aria-selected={selected} disableRipple onClick={() => { setFoodCategory(category); setNearbyStores([]); }} sx={{ minWidth: 62, px: 1.25, borderRadius: 0, color: selected ? 'text.primary' : 'text.secondary', fontWeight: selected ? 800 : 500, borderBottom: `2px solid ${selected ? customerColors.navy : 'transparent'}`, '&:hover': { bgcolor: 'transparent' } }}>{category}</Button>
            </SwiperSlide>;
          })}
          </Swiper>
        </Box>

        {nearbyError ? <Alert severity="error" sx={{ mr: 2 }} action={<Button color="inherit" size="small" onClick={() => setNearbyReload((value) => value + 1)}>다시 시도</Button>}>{nearbyError}</Alert>
          : nearbyLoading ? <Stack direction="row" spacing={1} alignItems="center" role="status" sx={{ py: 2 }}><CircularProgress size={18} /><Typography variant="body2" color="text.secondary">공개 매장을 불러오고 있어요.</Typography></Stack>
            : nearbyStores.length === 0 ? <Typography variant="body2" color="text.secondary" sx={{ mr: 2, py: 2 }}>{location ? '이 지역에 등록된 매장이 없습니다.' : '지역을 선택하면 주변 매장을 확인할 수 있어요.'}</Typography>
              : <Box sx={{ mr: -2, overflow: 'hidden', touchAction: 'pan-y' }} aria-label="매장 목록 슬라이드">
                <Swiper key={foodCategory} slidesPerView="auto" slidesPerGroup={1} spaceBetween={8} grabCursor style={{ paddingBottom: 4 }}>
                  {Array.from({ length: Math.ceil(nearbyStores.length / 5) }, (_, pageIndex) => {
                    const pageCount = Math.ceil(nearbyStores.length / 5);
                    const pageStores = nearbyStores.slice(pageIndex * 5, pageIndex * 5 + 5);
                    const isLastPage = pageIndex === pageCount - 1;
                    return <SwiperSlide key={`store-page-${pageIndex}`} style={{ width: isLastPage ? '100%' : 'calc(min(100vw, 480px) - 80px)', height: 'auto' }}>
                      <Stack spacing={0.5}>
                        {pageStores.map((store) => <Box key={store.id} title={`${store.name} · ${store.address}`} sx={{ height: 68, minWidth: 0, display: 'flex', alignItems: 'center', gap: 1 }}>
                          <Box aria-hidden="true" sx={{ width: 48, height: 48, flexShrink: 0, display: 'grid', placeItems: 'center', bgcolor: customerColors.secondaryBackground, borderRadius: 2, color: customerColors.navy }}><Icon name="pin" size={19} /></Box>
                          <Box sx={{ flex: 1, minWidth: 0 }}>
                            <Typography variant="body2" fontWeight={800} noWrap>{store.name}</Typography>
                            <Typography variant="caption" color="text.secondary" noWrap>{store.address}</Typography>
                          </Box>
                        </Box>)}
                      </Stack>
                    </SwiperSlide>;
                  })}
                </Swiper>
              </Box>}
      </Box>

      <Box component="section" aria-labelledby="price-range-title" sx={{ mt: 6, pb: 1, overflow: 'hidden' }}>
        <Stack direction="row" alignItems="center" justifyContent="space-between" sx={{ pr: 2, mb: 0.5 }}>
          <Typography id="price-range-title" variant="subtitle1" fontWeight={800}>가격대별 BEST</Typography>
          <Typography sx={{ px: 0.7, py: 0.2, border: `1px solid ${customerColors.border}`, borderRadius: 1, color: 'text.secondary', fontSize: 9, lineHeight: 1.2 }}>준비 중</Typography>
        </Stack>
        <Typography variant="caption" color="text.secondary" display="block" sx={{ pr: 2, mb: 0.75 }}>가격대별 매장 정보가 준비되면 이곳에 표시됩니다.</Typography>

        <Box role="tablist" aria-label="가격대 선택" sx={{ display: 'flex', mr: 2, borderBottom: `1px solid ${customerColors.border}` }}>
          {priceRangeTabs.map((label, index) => {
            const selected = priceRangeIndex === index;
            return <Button key={label} role="tab" id={`price-range-tab-${index}`} aria-selected={selected} aria-controls={`price-range-panel-${index}`} onClick={() => priceRangeSwiper.current?.slideTo(index)} sx={{ flex: 1, minWidth: 0, px: 0.25, py: 1.1, borderRadius: 0, borderBottom: `2px solid ${selected ? customerColors.navy : 'transparent'}`, color: selected ? customerColors.navy : 'text.secondary', fontSize: 12, fontWeight: selected ? 800 : 500, whiteSpace: 'nowrap', '&:hover': { bgcolor: 'transparent' } }}>
              {label}
            </Button>;
          })}
        </Box>

        <Box sx={{ mr: -2, overflow: 'hidden', touchAction: 'pan-y' }}>
          <Swiper
            onSwiper={(swiper) => { priceRangeSwiper.current = swiper; }}
            onSlideChange={(swiper) => setPriceRangeIndex(swiper.realIndex)}
            slidesPerView={1}
            slidesPerGroup={1}
            spaceBetween={0}
            speed={350}
            grabCursor
            style={{ paddingRight: 16 }}
            aria-label="가격대별 추천 매장"
          >
            {priceRangeTabs.map((label, index) => <SwiperSlide key={label} role="tabpanel" id={`price-range-panel-${index}`} aria-labelledby={`price-range-tab-${index}`}>
              <Box sx={{ minHeight: 190, display: 'grid', placeItems: 'center', pr: 2 }}>
                <Typography variant="body2" color="text.secondary">이 가격대에 표시할 매장 정보가 없습니다.</Typography>
              </Box>
            </SwiperSlide>)}
          </Swiper>
        </Box>

        <Button fullWidth variant="outlined" onClick={() => onNotice('가격대별 실제 매장 목록은 아직 연결되지 않았어요.')} sx={{ mr: 2, width: 'calc(100% - 16px)', minHeight: 44, borderRadius: 2, color: customerColors.navy, borderColor: customerColors.border, fontSize: 13, fontWeight: 700 }}>
          {priceRangeTabs[priceRangeIndex]} 매장 전체보기 <Box component="span" sx={{ ml: 0.75, fontSize: 18, lineHeight: 1 }}>›</Box>
        </Button>
      </Box>
      </Box>

      <CustomerBottomNav page="home" onNavigate={(next) => onPageChange(next as CustomerPage)} />
    </Box>
  );
}


function LoginPage({ onPageChange, onAuthenticated }: { onPageChange: (page: CustomerPage) => void; onAuthenticated: () => Promise<void> }) {
  const initialPhoneLogin = import.meta.env.DEV && new URLSearchParams(window.location.search).get('login') === 'phone';
  const [phoneForm, setPhoneForm] = React.useState(initialPhoneLogin);
  const [identifier, setIdentifier] = React.useState('');
  const [password, setPassword] = React.useState('');
  const [showPassword, setShowPassword] = React.useState(false);
  const [message, setMessage] = React.useState('');
  const [busy, setBusy] = React.useState(false);
  const enteredFromLanding = React.useRef(false);

  React.useEffect(() => {
    const syncScreenWithUrl = () => setPhoneForm(import.meta.env.DEV && new URLSearchParams(window.location.search).get('login') === 'phone');
    window.addEventListener('popstate', syncScreenWithUrl);
    return () => window.removeEventListener('popstate', syncScreenWithUrl);
  }, []);

  const openPhoneLogin = () => {
    window.history.pushState({ login: 'phone' }, '', `${window.location.pathname}?login=phone`);
    enteredFromLanding.current = true;
    setPhoneForm(true);
    setMessage('');
  };

  const closePhoneLogin = () => {
    if (enteredFromLanding.current) {
      enteredFromLanding.current = false;
      window.history.back();
      return;
    }
    window.history.replaceState({}, '', window.location.pathname);
    setPhoneForm(false);
  };

  const submit = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setBusy(true);
    setMessage('');
    try {
      await loginLocal(identifier.trim(), password);
      await onAuthenticated();
    } catch (error) {
      setMessage(error instanceof Error ? error.message : '로그인에 실패했습니다.');
    } finally { setBusy(false); }
  };

  const socialLogin = (provider: SocialProvider) => startSocialLogin(provider);

  if (!phoneForm) {
    return (
      <Box className="customer-screen" sx={{ bgcolor: '#fff', minHeight: '100dvh', width: '100%', maxWidth: 480, mx: 'auto', px: 3, pb: '74px', display: 'flex', flexDirection: 'column' }}>
        <Box sx={{ pt: '20vh', textAlign: 'center' }}>
          <Typography variant="caption" sx={{ color: '#6b7280', fontSize: 11 }}>맛집 찾기부터 예약까지, EatLog</Typography>
          <Box component="img" src="/images/eatlog-logo.png" alt="EatLog" sx={{ display: 'block', width: 250, height: 132, objectFit: 'cover', mx: 'auto' }} />
        </Box>

        <Box sx={{ mt: 'auto', pb: 2, textAlign: 'center' }}>
          <Stack spacing={1.25}>
            <Button fullWidth onClick={() => socialLogin('kakao')} sx={{ height: 50, borderRadius: '8px', bgcolor: '#fee500', color: '#111', fontWeight: 800, position: 'relative', '&:hover': { bgcolor: '#f4dc00' } }}>
              <Box component="img" src="/images/kakao-talk.svg" alt="" draggable={false} sx={{ width: 20, height: 20, position: 'absolute', left: 18 }} /> 카카오로 시작하기
            </Button>
            <Button fullWidth onClick={() => socialLogin('naver')} sx={{ height: 50, borderRadius: '8px', bgcolor: '#03c75a', color: '#fff', fontWeight: 800, position: 'relative', '&:hover': { bgcolor: '#02b350' } }}>
              <Box component="span" aria-hidden="true" sx={{ position: 'absolute', left: 18, fontFamily: 'Arial, sans-serif', fontSize: 22, fontWeight: 900, lineHeight: 1 }}>N</Box> 네이버로 시작하기
            </Button>
            <Button fullWidth onClick={() => socialLogin('google')} sx={{ height: 50, borderRadius: '8px', bgcolor: '#fff', color: '#202124', border: '1px solid #dadce0', fontWeight: 800, position: 'relative', '&:hover': { bgcolor: '#f7f8f8' } }}>
              <Box component="img" src="/images/google-g.svg" alt="" draggable={false} sx={{ width: 20, height: 20, position: 'absolute', left: 18 }} /> 구글로 시작하기
            </Button>
          </Stack>
          {import.meta.env.DEV && <Button onClick={openPhoneLogin} sx={{ mt: 1.5, color: '#666', fontSize: 11 }}>기존 로컬 계정 이전</Button>}
          <Button onClick={() => setMessage('고객센터는 서비스 준비 중입니다.')} sx={{ mt: 2.5, textDecoration: 'underline', color: '#8a8a8a', fontSize: 11 }}>고객센터</Button>
          {message && <Alert severity="info" sx={{ mt: 1, textAlign: 'left' }}>{message}</Alert>}
        </Box>

        <Paper square elevation={0} component="nav" aria-label="고객 메뉴" sx={{ position: 'fixed', bottom: 0, left: '50%', transform: 'translateX(-50%)', width: '100%', maxWidth: 480, borderTop: '1px solid #eceeec', bgcolor: '#fff', zIndex: 1200 }}>
          <Stack direction="row" justifyContent="space-around" sx={{ py: 0.75 }}>
            {[
              { label: '홈', icon: 'home' as const },
              { label: '검색', icon: 'search' as const },
              { label: '예약', icon: 'calendar' as const },
              { label: '이용 기록', icon: 'history' as const },
              { label: '마이', icon: 'my' as const },
            ].map((item, index) => (
              <Button key={item.label} onClick={() => index === 0 ? onPageChange('home') : index === 4 ? undefined : setMessage(item.label + ' 화면은 서비스 준비 중입니다.')} sx={{ minWidth: 0, px: 0.75, color: index === 0 ? 'primary.main' : index === 4 ? '#424242' : 'text.secondary', display: 'flex', flexDirection: 'column', gap: 0.25, fontSize: 10, fontWeight: index === 0 ? 800 : 500 }}>
                <Box sx={{ width: 24, height: 24, display: 'grid', placeItems: 'center' }}><Icon name={item.icon} size={24} /></Box>{item.label}
              </Button>
            ))}
          </Stack>
        </Paper>
      </Box>
    );
  }

  return (
    <Box className="customer-screen" sx={{ bgcolor: '#fff', minHeight: '100dvh', width: '100%', maxWidth: 480, mx: 'auto', px: 3, position: 'relative' }}>
      <IconButton aria-label="로그인 방법 선택으로 돌아가기" onClick={closePhoneLogin} sx={{ position: 'absolute', top: 8, left: 20, color: '#111' }}><Typography component="span" sx={{ fontSize: 26, lineHeight: 1 }}>←</Typography></IconButton>
      <Box sx={{ pt: '20vh' }}>
        <Typography variant="caption" sx={{ color: '#6b7280', fontSize: 11 }}>맛집 찾기부터 예약까지, EatLog</Typography>
        <Box component="img" src="/images/eatlog-logo.png" alt="EatLog" sx={{ display: 'block', width: 250, height: 132, objectFit: 'cover', ml: -1 }} />
      </Box>

      <Box component="form" id="eatlog-login-form" onSubmit={submit} sx={{ mt: '6vh' }}>
        <TextField fullWidth variant="standard" type="email" value={identifier} onChange={(event) => setIdentifier(event.target.value)} placeholder="이메일" autoComplete="email" inputProps={{ 'aria-label': '이메일' }} sx={{ '& .MuiInput-root': { py: 1.3, fontSize: 14 }, '& .MuiInput-root:before': { borderBottomColor: '#dedede' } }} />
        <Box sx={{ position: 'relative', mt: 3 }}>
          <TextField fullWidth variant="standard" type={showPassword ? 'text' : 'password'} value={password} onChange={(event) => setPassword(event.target.value)} placeholder="비밀번호" autoComplete="current-password" inputProps={{ 'aria-label': '비밀번호' }} sx={{ '& .MuiInput-root': { py: 1.3, pr: 5, fontSize: 14 }, '& .MuiInput-root:before': { borderBottomColor: '#dedede' } }} />
          <IconButton aria-label={showPassword ? '비밀번호 숨기기' : '비밀번호 보기'} onClick={() => setShowPassword(!showPassword)} sx={{ position: 'absolute', right: 0, bottom: 0, color: '#aaa', fontSize: 16 }}>{showPassword ? '◉' : '◉̸'}</IconButton>
        </Box>
        <Typography variant="body2" color="text.secondary" sx={{ mt: 3 }}>기존 계정으로 로그인한 뒤 마이페이지에서 구글·네이버·카카오를 연결하세요.</Typography>
        {message && <Alert severity="info" sx={{ mt: 2 }}>{message}</Alert>}
      </Box>

      <Button type="submit" form="eatlog-login-form" disabled={!identifier || !password || busy} variant="contained" sx={{ position: 'fixed', bottom: 8, left: '50%', transform: 'translateX(-50%)', width: 'calc(min(100% - 32px, 448px))', height: 56, borderRadius: 1.5, bgcolor: customerColors.border, color: '#fff', fontWeight: 800, '&:not(:disabled)': { bgcolor: customerColors.navy } }}>{busy ? '로그인 중…' : '로그인'}</Button>
    </Box>
  );
}
function SignupPage({ onPageChange, onAuthenticated }: { onPageChange: (page: CustomerPage) => void; onAuthenticated: () => Promise<void> }) {
  const [mode, setMode] = React.useState<'고객' | '매장 운영자'>('고객');
  const [busy, setBusy] = React.useState(false);
  const [message, setMessage] = React.useState('');
  const submit = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const fields = new FormData(event.currentTarget);
    const proofCode = String(fields.get('proof_code') || '');
    if (!proofCode.trim()) { setMessage('가상 인물 확인 코드를 입력해 주세요.'); return; }
    setBusy(true);
    setMessage('');
    try {
      const { verification_ticket } = await verifyMockPerson(proofCode.trim());
      await completeSocialSignup({
        display_name: String(fields.get('display_name') || '').trim(),
        preferred_mode: mode === '고객' ? 'customer' : 'store',
        verification_ticket,
      });
      await onAuthenticated();
    } catch (error) {
      setMessage(error instanceof AuthApiError ? error.message : '가입 처리 중 오류가 발생했습니다.');
    } finally { setBusy(false); }
  };

  return (
    <Box className="customer-screen" sx={{ bgcolor: '#fff', minHeight: '100dvh', width: '100%', maxWidth: 480, mx: 'auto', px: 2, pt: '58px', pb: 3 }}>
      <Stack direction="row" alignItems="center" justifyContent="space-between" sx={{ height: 58, borderBottom: '1px solid #eceeec', px: 2, position: 'fixed', top: 0, left: '50%', transform: 'translateX(-50%)', width: '100%', maxWidth: 480, zIndex: 1200, bgcolor: '#fff' }}>
        <Typography variant="h5" fontWeight={900} letterSpacing="-0.06em">EatLog</Typography>
        <Button size="small" onClick={() => onPageChange('login')} sx={{ color: 'text.secondary' }}>로그인</Button>
      </Stack>

      <Box sx={{ maxWidth: 390, mx: 'auto', pt: 3.5 }}>
        <Typography component="h1" variant="h4" textAlign="center" fontWeight={900} letterSpacing="-0.04em">회원가입</Typography>
        <Typography variant="body2" color="text.secondary" textAlign="center" sx={{ mt: 0.75, mb: 2.5 }}>
          소셜 로그인을 확인했습니다. 가상 인물 코드로 첫 가입을 완료해 주세요.
        </Typography>

        <Box component="form" onSubmit={submit}>
          <Stack spacing={1.5}>
            <TextField fullWidth required name="display_name" label="이름" placeholder="이름을 입력하세요" autoComplete="name" />
            <Box>
              <Typography variant="body2" fontWeight={800} sx={{ mb: 0.75 }}>첫 이용 유형</Typography>
              <Stack direction="row" spacing={1}>
                {(['고객', '매장 운영자'] as const).map((item) => (
                  <Button key={item} fullWidth variant={mode === item ? 'contained' : 'outlined'} onClick={() => setMode(item)} sx={{ py: 1.1, borderRadius: 2, fontWeight: 700 }}>
                    {item}
                  </Button>
                ))}
              </Stack>
              {mode === '매장 운영자' && <Typography variant="caption" color="text.secondary" sx={{ display: 'block', mt: 0.75 }}>매장 모드는 서버에서 소속·역할을 확인한 뒤 이용할 수 있습니다.</Typography>}
            </Box>

            <Box>
              <Typography variant="body2" fontWeight={800} sx={{ mb: 0.75 }}>가상 인물 확인</Typography>
              <Typography variant="caption" color="text.secondary" display="block" sx={{ mb: 1 }}>학원 프로젝트용 가상 인물 코드입니다. 실제 본인확인 서비스를 호출하지 않습니다.</Typography>
              <TextField fullWidth required name="proof_code" label="가상 인물 코드" autoComplete="off" inputProps={{ minLength: 24 }} />
            </Box>

            <FormControlLabel control={<Checkbox required size="small" />} label={<Typography variant="caption">서비스 이용 및 개인정보 수집 안내에 동의합니다. (필수)</Typography>} sx={{ alignItems: 'flex-start', mr: 0 }} />

            <Button fullWidth type="submit" disabled={busy} variant="contained" size="large" sx={{ py: 1.35, borderRadius: 2, fontWeight: 800 }}>{busy ? '가입 중...' : '소셜 계정 가입 완료'}</Button>
          </Stack>
        </Box>

        {message && <Alert severity="warning" sx={{ mt: 1.5 }}>{message}</Alert>}
        <Typography variant="caption" color="text.secondary" display="block" textAlign="center" sx={{ mt: 1.25 }}>
          이미 가입한 가상 인물이라면 새 계정을 만들지 않습니다. 기존 계정에 로그인해 소셜 수단을 연결하세요.
        </Typography>
        <Button fullWidth onClick={() => onPageChange('login')} sx={{ mt: 1.5, color: 'text.secondary' }}>이미 계정이 있나요? 로그인</Button>
      </Box>
    </Box>
  );
}

export function CustomerPages({ page, onPageChange, onAuthenticated, user, stores, onEnterStore, onSelectStore, onRegisterStore, onLogout }: { page: CustomerPage; onPageChange: (page: CustomerPage) => void; onAuthenticated: () => Promise<void>; user: CurrentUser | null; stores: StoreAccess[]; onEnterStore: () => Promise<void>; onSelectStore: (storeId: string) => Promise<void>; onRegisterStore: (name: string, address: string, key: string) => Promise<void>; onLogout: () => Promise<void> }) {
  const [notice, setNotice] = React.useState<{ message: string; severity: 'info' | 'warning' | 'error' } | null>(null);
  const [searchQuery, setSearchQuery] = React.useState('');
  const [location, setLocation] = React.useState<CustomerDiscoveryLocation | null>(null);
  const [regionDialogOpen, setRegionDialogOpen] = React.useState(false);
  const [regionDraft, setRegionDraft] = React.useState('');
  const navigate = (next: CustomerPage) => { if (next === 'search') setSearchQuery(''); onPageChange(next); };
  const openRegionDialog = () => {
    setRegionDraft(location && 'region' in location ? location.region : '');
    setRegionDialogOpen(true);
  };
  const chooseRegion = () => {
    const region = regionDraft.trim();
    if (!region) { setNotice({ message: '검색할 지역을 입력해 주세요.', severity: 'warning' }); return; }
    setLocation({ region });
    setRegionDialogOpen(false);
    navigate('search');
  };
  const locateNearby = () => {
    if (!navigator.geolocation) { setNotice({ message: '이 브라우저에서는 현재 위치를 확인할 수 없어요. 지역을 직접 선택해 주세요.', severity: 'error' }); return; }
    navigator.geolocation.getCurrentPosition(
      ({ coords }) => { setLocation({ latitude: coords.latitude, longitude: coords.longitude }); navigate('search'); },
      () => setNotice({ message: '현재 위치를 확인하지 못했어요. 위치 권한을 확인하거나 지역을 직접 선택해 주세요.', severity: 'error' }),
      { enableHighAccuracy: false, maximumAge: 60_000, timeout: 10_000 },
    );
  };
  const simplePages = ['home', 'login', 'signup'];
  const workPage = page as WorkPage;
  return (
    <>
      {page === 'home' && <HomePage onPageChange={navigate} onNotice={(message) => setNotice({ message, severity: 'info' })} onSearch={(query) => { setSearchQuery(query); onPageChange('search'); }} onChooseRegion={openRegionDialog} onLocate={locateNearby} location={location} user={user} />}
      {page === 'login' && <LoginPage onPageChange={onPageChange} onAuthenticated={onAuthenticated} />}
      {page === 'signup' && <SignupPage onPageChange={onPageChange} onAuthenticated={onAuthenticated} />}
      {!simplePages.includes(page) && <CustomerWorkPage page={workPage} initialSearchQuery={searchQuery} location={location} onChooseRegion={openRegionDialog} onNavigate={(next) => navigate(next as CustomerPage)} user={user} stores={stores} onEnterStore={onEnterStore} onSelectStore={onSelectStore} onRegisterStore={onRegisterStore} onLogout={onLogout} />}
      <Snackbar open={Boolean(notice)} autoHideDuration={2600} onClose={() => setNotice(null)}>
        <Alert severity={notice?.severity ?? 'warning'}>{notice?.message}</Alert>
      </Snackbar>
      <Dialog open={regionDialogOpen} onClose={() => setRegionDialogOpen(false)} fullWidth maxWidth="xs">
        <DialogTitle>지역 선택</DialogTitle>
        <DialogContent>
          <Typography variant="body2" color="text.secondary" sx={{ mb: 1.5 }}>입력한 지역명이 주소에 포함된 공개 매장을 찾아요.</Typography>
          <TextField autoFocus fullWidth label="시·군·구 또는 동" placeholder="예: 서울 강남구" value={regionDraft} onChange={(event) => setRegionDraft(event.target.value)} onKeyDown={(event) => { if (event.key === 'Enter') chooseRegion(); }} />
        </DialogContent>
        <DialogActions sx={{ px: 3, pb: 2 }}>
          <Button onClick={() => setRegionDialogOpen(false)}>취소</Button>
          <Button variant="contained" onClick={chooseRegion} disabled={!regionDraft.trim()}>이 지역 매장 보기</Button>
        </DialogActions>
      </Dialog>
    </>
  );
}

