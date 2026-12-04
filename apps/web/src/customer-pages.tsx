import React from 'react';
import {
  Alert,
  Box,
  Button,
  Card,
  CardContent,
  Checkbox,
  Chip,
  Divider,
  FormControlLabel,
  IconButton,

  InputBase,
  Paper,
  Snackbar,
  Stack,
  TextField,
  Typography,
} from '@mui/material';

import { A11y, Autoplay, Pagination } from 'swiper/modules';
import { Swiper, SwiperSlide } from 'swiper/react';
import 'swiper/css';
import 'swiper/css/pagination';
import { CustomerWorkPage, WorkPage } from './work-pages';
import { AuthApiError, CurrentUser, StoreAccess, loginLocal, signupLocal, verifyMockPerson } from './auth-client';

export type CustomerPage = 'home' | 'login' | 'signup' | 'search' | 'detail' | 'reservation' | 'reservation-form' | 'reservation-done' | 'waiting' | 'waiting-done' | 'booking-list' | 'history' | 'coupons' | 'membership' | 'preferences' | 'support' | 'ai' | 'account' | 'store-select' | 'store-register';
const pageForNavigation: Record<string, CustomerPage> = { '홈': 'home', '검색': 'search', '예약·웨이팅': 'booking-list', '이용기록': 'history', '이벤트·쿠폰': 'coupons' };

type IconName = 'my' | 'search' | 'pin' | 'spark' | 'calendar' | 'bell' | 'user' | 'arrow' | 'home' | 'clock' | 'plate' | 'ticket' | 'gift' | 'menu' | 'history';

function Icon({ name, size = 20, strokeWidth = name === 'my' ? 1.5 : 1.8 }: { name: IconName; size?: number; strokeWidth?: number }) {
  const icons: Record<IconName, React.ReactNode> = {
    my: <><path d="M4 20.5C4 18 5.5 14 12 14C18.5 14 20 18 20 20.5" /><path d="M16 7C16 9.20914 14.2091 11 12 11C9.79086 11 8 9.20914 8 7C8 4.79086 9.79086 3 12 3C14.2091 3 16 4.79086 16 7Z" /></>,
    search: <><circle cx="10.8" cy="10.8" r="6.8" /><path d="m16 16 4.2 4.2" /></>,
    pin: <><path d="M19 10c0 5-7 11-7 11S5 15 5 10a7 7 0 1 1 14 0Z" /><circle cx="12" cy="10" r="2.2" /></>,
    spark: <><path d="m12 3 1.7 5.3L19 10l-5.3 1.7L12 17l-1.7-5.3L5 10l5.3-1.7L12 3Z" /><path d="m19 16 .8 2.2L22 19l-2.2.8L19 22l-.8-2.2L16 19l2.2-.8L19 16Z" /></>,
    calendar: <><rect x="3.5" y="5" width="17" height="16" rx="2" /><path d="M7.5 3v4M16.5 3v4M3.5 9.5h17" /></>,
    bell: <><path d="M18 9a6 6 0 0 0-12 0c0 7-3 7-3 9h18c0-2-3-2-3-9ZM10 21h4" /></>,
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
const restaurants = [
  { name: '맛있는 식당', category: '한식', distance: '0.3km', status: '예약 가능', image: '/images/eatlog-slide-02.svg' },
  { name: '강남일식당', category: '일식', distance: '0.5km', status: '대기 3팀', image: '/images/eatlog-slide-01.svg' },
  { name: '파스타하우스', category: '양식', distance: '0.7km', status: '예약 가능', image: '/images/eatlog-slide-03.svg' },
  { name: '중화반점', category: '중식', distance: '0.9km', status: '예약 가능', image: '/images/eatlog-slide-02.svg' },
  { name: '카페온', category: '카페', distance: '0.4km', status: '영업 중', image: '/images/eatlog-slide-03.svg' },
  { name: '김밥공방', category: '분식', distance: '0.6km', status: '예약 가능', image: '/images/eatlog-slide-01.svg' },
  { name: '달콤한 오후', category: '디저트', distance: '0.8km', status: '영업 중', image: '/images/eatlog-slide-03.svg' },
];

const recommendations = [
  { name: '고기마을', category: '한식', distance: '1.2km', status: '예약 가능', image: '/images/eatlog-slide-02.svg' },
  { name: '스시타로', category: '일식', distance: '1.5km', status: '대기 2팀', image: '/images/eatlog-slide-01.svg' },
  { name: '브런치데이', category: '양식', distance: '1.8km', status: '예약 가능', image: '/images/eatlog-slide-03.svg' },
];

function SectionTitle({ title, action, actionPr = 0 }: { title: string; action?: string; actionPr?: number }) {
  return (
    <Stack direction="row" alignItems="center" justifyContent="space-between" sx={{ mb: 1.25 }}>
      <Typography component="h2" variant="subtitle1" fontWeight={600}>{title}</Typography>
      {action && <Button
        disableRipple
        size="small"
        endIcon={<Icon name="arrow" size={16} />}
        sx={{
          minWidth: 0,
          color: 'text.secondary',
          pl: 0.5,
          pr: actionPr,
          '&:hover, &:active, &:focus': { bgcolor: 'transparent' },
          '&.Mui-focusVisible': { bgcolor: 'transparent', outline: '2px solid #275f4f', outlineOffset: '-2px' },
        }}
      >{action}</Button>}
    </Stack>
  );
}

function PlaceStrip({ title, action, items, mt = 6, onOpen }: { title: string; action: string; items: typeof restaurants; mt?: number; onOpen?: () => void }) {
  return (
    <Box sx={{ mt, pr: 0, overflow: 'hidden' }}>
      <SectionTitle title={title} action={action} actionPr={2} />
      <Swiper slidesPerView="auto" spaceBetween={10} grabCursor style={{ overflow: 'visible', paddingBottom: 4 }}>
        {items.map((place) => (
          <SwiperSlide key={place.name} style={{ width: 168, height: 'auto' }}>
          <Card onClick={onOpen} variant="outlined" sx={{ width: 168, height: '100%', borderRadius: 2.5, overflow: 'hidden', cursor: onOpen ? 'pointer' : 'default' }}>
            <Box component="img" src={place.image} alt={`${place.name} 음식점 이미지 예시`} sx={{ display: 'block', width: '100%', height: 96, bgcolor: '#f0f2ef', objectFit: 'cover' }} />
            <CardContent sx={{ p: 1.25, '&:last-child': { pb: 1.25 } }}>
              <Typography variant="body2" fontWeight={800} noWrap>{place.name}</Typography>
              <Typography variant="caption" color="text.secondary">{place.category} · {place.distance}</Typography>
              <Chip label={place.status} size="small" variant="outlined" sx={{ display: 'flex', mt: 0.8, width: 'fit-content', height: 24, fontSize: 11 }} />
            </CardContent>
          </Card>
          </SwiperSlide>
        ))}
      </Swiper>
    </Box>
  );
}

const navigationItems = ['홈', '검색', '예약·웨이팅', '이용기록', '이벤트·쿠폰'];

const promotionSlides = [
  { image: '/images/eatlog-slide-01.svg', badge: 'EATLOG PICK', title: '오늘의 맛집을\n찾아보세요', description: '내 주변 인기 음식점을 한눈에' },
  { image: '/images/eatlog-slide-02.svg', badge: '신규 회원 혜택', title: '첫 예약 쿠폰\n받아가세요', description: 'EatLog에서 준비한 웰컴 혜택' },
  { image: '/images/eatlog-slide-03.svg', badge: '예약하고 편하게', title: '기다림 없이\n즐기는 식사', description: '예약 가능한 매장을 찾아보세요' },
];

function PromotionCarousel() {
  return (
    <Box
      aria-label="EatLog 추천 및 이벤트"
      sx={{
        mt: 1,
        '& .swiper-pagination': { left: 'auto !important', right: '12px', bottom: '12px !important', width: 'auto !important', display: 'flex', alignItems: 'center', gap: '5px' },
        '& .swiper-pagination-bullet': { width: 6, height: 6, bgcolor: '#fff', opacity: 0.55, margin: '0 !important' },
        '& .swiper-pagination-bullet-active': { width: 18, borderRadius: 4, opacity: 1 },
      }}
    >
      <Swiper
        modules={[Autoplay, Pagination, A11y]}
        slidesPerView={1.06}
        spaceBetween={8}
        loop
        autoplay={{ delay: 4200, disableOnInteraction: false, pauseOnMouseEnter: true }}
        pagination={{ clickable: true }}
        aria-label="메인 프로모션 슬라이드"
      >
        {promotionSlides.map((slide) => (
          <SwiperSlide key={slide.image}>
            <Box sx={{ position: 'relative', height: 238, borderRadius: 2.5, overflow: 'hidden', bgcolor: '#e8ece8' }}>
              <Box component="img" src={slide.image} alt="" sx={{ position: 'absolute', inset: 0, width: '100%', height: '100%', objectFit: 'cover' }} />
              <Box sx={{ position: 'absolute', inset: 0, background: 'linear-gradient(90deg, rgba(16,30,25,.78) 0%, rgba(16,30,25,.45) 48%, rgba(16,30,25,0) 100%)' }} />
              <Stack sx={{ position: 'absolute', left: 20, top: 24, right: 62, color: '#fff' }}>
                <Chip label={slide.badge} size="small" sx={{ alignSelf: 'flex-start', mb: 1.5, bgcolor: '#f45a32', color: '#fff', fontWeight: 800 }} />
                <Typography variant="h5" fontWeight={900} lineHeight={1.18} sx={{ whiteSpace: 'pre-line', letterSpacing: '-0.035em' }}>{slide.title}</Typography>
                <Typography variant="body2" sx={{ mt: 1, opacity: 0.9 }}>{slide.description}</Typography>
              </Stack>
              <Typography variant="caption" sx={{ position: 'absolute', right: 12, bottom: 31, px: 1, py: 0.4, borderRadius: 3, bgcolor: 'rgba(0,0,0,.45)', color: '#fff', fontWeight: 700 }}>
                이미지 교체용 시안
              </Typography>
            </Box>
          </SwiperSlide>
        ))}
      </Swiper>
    </Box>
  );
}

const quickLinks = [
  { label: '연말 추천 맛집', image: '/images/quick-banner-01.svg' },
  { label: '2026 미쉐린', image: '/images/quick-banner-02.svg' },
  { label: '예약 핫플', image: '/images/quick-banner-03.svg' },
  { label: '데이트 맛집', image: '/images/quick-banner-04.svg' },
  { label: '위스키 다이닝', image: '/images/quick-banner-05.svg' },
  { label: '오늘 예약', image: '/images/quick-banner-06.svg' },
  { label: '브랜드 상품권', image: '/images/quick-banner-07.svg' },
  { label: '호텔 뷔페', image: '/images/quick-banner-08.svg' },
  { label: '웨이팅 맛집', image: '/images/quick-banner-09.svg' },
  { label: '콜키지 프리', image: '/images/quick-banner-10.svg' },
];

function QuickLinkBanners({ onNotice }: { onNotice: (message: string) => void }) {
  return (
    <Box sx={{ mt: 1.5, pr: 2 }}>
      <Box sx={{ display: 'grid', gridTemplateColumns: 'repeat(5, minmax(0, 1fr))', columnGap: 0.5, rowGap: 1.4 }}>
        {quickLinks.map((item) => (
          <Button key={item.label} onClick={() => onNotice(`${item.label} 배너는 UI 시안입니다.`)} sx={{ minWidth: 0, px: 0.25, py: 0.25, color: 'text.primary', display: 'flex', flexDirection: 'column', gap: 0.5, '&:hover': { bgcolor: 'transparent' } }}>
            <Box component="img" src={item.image} alt="" draggable={false} sx={{ width: 48, height: 48, objectFit: 'contain' }} />
            <Typography component="span" sx={{ minHeight: 28, fontSize: 14, lineHeight: 1.2, textAlign: 'center', fontWeight: 500, display: 'flex', alignItems: 'flex-start', justifyContent: 'center' }}>{item.label}</Typography>
          </Button>
        ))}
      </Box>
    </Box>
  );
}

function HomePage({ onPageChange, onNotice }: { onPageChange: (page: CustomerPage) => void; onNotice: (message: string) => void }) {
  const [category, setCategory] = React.useState('전체');
  const [query, setQuery] = React.useState('');
  const [activeNavigation, setActiveNavigation] = React.useState('홈');
  const categories = ['전체', '한식', '중식', '일식', '양식', '카페', '분식', '디저트'];

  const selectNavigation = (item: string) => {
    setActiveNavigation(item);
    onPageChange(pageForNavigation[item] || 'home');
  };

  return (
    <Box className="customer-screen" sx={{ bgcolor: '#fff', minHeight: '100dvh', width: '100%', maxWidth: 480, mx: 'auto' }}>
      <Paper
        square
        elevation={0}
        component="header"
        sx={{ position: 'fixed', top: 0, left: '50%', transform: 'translateX(-50%)', width: '100%', maxWidth: 480, zIndex: 1200, bgcolor: '#fff', borderBottom: '1px solid #eceeec' }}
      >
        <Stack direction="row" alignItems="center" justifyContent="space-between" sx={{ px: 2, height: 56 }}>
          <Typography variant="h5" fontWeight={900} letterSpacing="-0.06em">EatLog</Typography>
          <Stack direction="row" alignItems="center" spacing={0.5}>
            <IconButton aria-label="검색" size="small" onClick={() => selectNavigation('검색')}><Icon name="search" /></IconButton>
            <Button size="small" onClick={() => onPageChange('login')} startIcon={<Icon name="user" size={18} />} sx={{ color: 'text.primary', fontWeight: 700 }}>로그인</Button>
            <IconButton aria-label="알림" size="small"><Icon name="bell" /></IconButton>
          </Stack>
        </Stack>
        <Box component="nav" aria-label="고객 주요 메뉴" sx={{ height: 44, overflowX: 'auto', scrollbarWidth: 'none', '&::-webkit-scrollbar': { display: 'none' } }}>
          <Stack direction="row" justifyContent="space-around" sx={{ minWidth: '100%', height: '100%', px: 0.5 }}>
            {navigationItems.map((item) => (
              <Button
                key={item} disableRipple
                onClick={() => selectNavigation(item)}
                aria-current={activeNavigation === item ? 'page' : undefined}
                sx={{
                  minWidth: 'auto',
                  px: 1.1,
                  flexShrink: 0,
                  borderRadius: 0,
                  color: activeNavigation === item ? 'text.primary' : 'text.secondary',
                  fontSize: 14,
                  fontWeight: activeNavigation === item ? 800 : 600,
                  borderBottom: activeNavigation === item ? '2px solid #275f4f' : '2px solid transparent',
                  '&:hover': { bgcolor: 'transparent' },
                  '&:active': { bgcolor: 'transparent' },
                  '&:focus': { bgcolor: 'transparent' },
                  '&.Mui-focusVisible': { bgcolor: 'transparent', outline: '2px solid #275f4f', outlineOffset: '-2px' },
                }}
              >
                {item}
              </Button>
            ))}
          </Stack>
        </Box>
      </Paper>

      <Box sx={{ pl: 2, pr: 0, pt: '112px', pb: 12 }}>
        <Stack direction="row" alignItems="center" justifyContent="space-between" sx={{ pr: 2 }}>
          <Button size="small" startIcon={<Icon name="pin" size={17} />} onClick={() => onNotice('지역 선택 화면은 다음 단계에서 연결됩니다.')} sx={{ borderRadius: 20, px: 1.25, color: 'text.primary', border: '1px solid #e3e6e3' }}>
            전국
          </Button>
          <Button size="small" startIcon={<Icon name="pin" size={16} />} onClick={() => onNotice('현재 위치 확인은 다음 단계에서 연결됩니다.')} sx={{ color: 'text.secondary', fontSize: 12 }}>
            현재 위치로
          </Button>
        </Stack>

        <PromotionCarousel />

        <QuickLinkBanners onNotice={onNotice} />

        <Box sx={{ pr: 2 }}>
          <Typography component="h1" variant="h5" fontWeight={600} letterSpacing="-0.045em" sx={{ mt: 6, lineHeight: 1.25 }}>
          오늘은 무엇을 먹을까요?
        </Typography>
        <Typography variant="body2" color="text.secondary" sx={{ mt: 0.6 }}>내 주변 맛집과 취향에 맞는 메뉴를 찾아보세요.</Typography>

        <Paper variant="outlined" sx={{ mt: 2, px: 1.5, py: 0.35, display: 'flex', alignItems: 'center', borderRadius: 2, boxShadow: 'none' }}>
          <Icon name="search" />
          <InputBase value={query} onChange={(event) => setQuery(event.target.value)} placeholder="음식점 또는 메뉴 검색" inputProps={{ 'aria-label': '음식점 또는 메뉴 검색' }} sx={{ ml: 1, flex: 1, minWidth: 0, py: 0.75, fontSize: 14 }} />
          {query && <IconButton size="small" aria-label="검색어 지우기" onClick={() => setQuery('')}>×</IconButton>}
        </Paper>
        <Button fullWidth variant="outlined" startIcon={<Icon name="spark" />} onClick={() => onNotice('AI 추천은 로그인 후 연결될 예정입니다.')} sx={{ mt: 1, borderRadius: 2, py: 1.1, color: 'text.primary', borderColor: '#dfe3df', fontWeight: 700 }}>
          EatLog AI에게 물어보기
        </Button>

      </Box>

        <Stack direction="row" spacing={1} sx={{ mt: 2, pr: 2, overflowX: 'auto', pb: 0.6, scrollbarWidth: 'none', '&::-webkit-scrollbar': { display: 'none' } }}>
          {categories.map((item) => (
            <Chip key={item} label={item} clickable onClick={() => setCategory(item)} color={category === item ? 'primary' : 'default'} variant={category === item ? 'filled' : 'outlined'} sx={{ flexShrink: 0, fontWeight: 700 }} />
          ))}
        </Stack>
        <PlaceStrip title={category === '전체' ? '내 주변 음식점' : `내 주변 ${category} 음식점`} action="더 보기" items={category === '전체' ? restaurants : restaurants.filter((place) => place.category === category)} mt={2.5} onOpen={() => onPageChange('detail')} />


        <Box sx={{ pr: 2 }}>
          <Paper variant="outlined" sx={{ mt: 2.25, p: 1.5, borderRadius: 2.5, boxShadow: 'none' }}>
          <Stack direction="row" alignItems="center" spacing={1.25}>
            <Box sx={{ width: 42, height: 42, display: 'grid', placeItems: 'center', bgcolor: '#f1f3f1', borderRadius: 2, flexShrink: 0 }}>
              <Icon name="calendar" size={21} />
            </Box>
            <Box sx={{ flex: 1, minWidth: 0 }}>
              <Typography variant="body2" fontWeight={800}>나의 예약 · 웨이팅 현황</Typography>
              <Typography variant="caption" color="text.secondary">내가 신청한 예약과 대기 상태를 확인하세요.</Typography>
            </Box>
            <Button size="small" onClick={() => onPageChange('login')} sx={{ color: 'text.primary', fontWeight: 700, minWidth: 0, px: 0.5 }}>
              확인 <Icon name="arrow" size={16} />
            </Button>
          </Stack>
        </Paper>

        </Box>
        <PlaceStrip title="내 취향 맞춤 추천" action="더 보기" items={recommendations} onOpen={() => onPageChange('detail')} />

        <Box sx={{ mt: 6, pr: 2 }}>
          <SectionTitle title="진행 중인 이벤트 · 쿠폰" action="전체 보기" />
          <Paper variant="outlined" sx={{ p: 1.5, display: 'flex', alignItems: 'center', gap: 1.5, borderRadius: 2.5, bgcolor: '#f8faf8', boxShadow: 'none' }}>
            <Box sx={{ width: 44, height: 44, borderRadius: 2, bgcolor: '#e9f0eb', display: 'grid', placeItems: 'center', flexShrink: 0, color: 'primary.main' }}>
              <Icon name="gift" size={23} />
            </Box>
            <Box sx={{ flex: 1, minWidth: 0 }}>
              <Typography variant="body2" fontWeight={800}>신규 회원 웰컴 쿠폰</Typography>
              <Typography variant="caption" color="text.secondary">첫 예약 시 할인 혜택 · 예시</Typography>
            </Box>
            <Icon name="arrow" size={18} />
          </Paper>
        </Box>
      </Box>

      <Paper square elevation={0} component="nav" aria-label="고객 메뉴" sx={{ position: 'fixed', bottom: 0, left: '50%', transform: 'translateX(-50%)', width: '100%', maxWidth: 480, borderTop: '1px solid #eceeec', bgcolor: '#fff', zIndex: 1200 }}>
        <Stack direction="row" justifyContent="space-around" sx={{ py: 0.75 }}>
          {[
            { label: '홈', icon: 'home' as const, page: 'home' as CustomerPage },
            { label: '검색', icon: 'search' as const, page: 'search' as CustomerPage },
            { label: '예약', icon: 'calendar' as const, page: 'booking-list' as CustomerPage },
            { label: '이용 기록', icon: 'history' as const, page: 'history' as CustomerPage },
            { label: '마이', icon: 'my' as const, page: 'account' as CustomerPage },
          ].map((item, index) => (
            <Button key={item.label} onClick={() => onPageChange(item.page)} sx={{ minWidth: 0, px: 0.75, color: index === 0 ? 'primary.main' : index === 4 ? '#424242' : 'text.secondary', display: 'flex', flexDirection: 'column', gap: 0.25, fontSize: 10, fontWeight: index === 0 ? 800 : 500 }}>
              <Box sx={{ width: 24, height: 24, display: 'grid', placeItems: 'center' }}><Icon name={item.icon} size={24} /></Box>{item.label}
            </Button>
          ))}
        </Stack>
      </Paper>
    </Box>
  );
}


function LoginPage({ onPageChange, onAuthenticated }: { onPageChange: (page: CustomerPage) => void; onAuthenticated: () => Promise<void> }) {
  const initialPhoneLogin = new URLSearchParams(window.location.search).get('login') === 'phone';
  const [phoneForm, setPhoneForm] = React.useState(initialPhoneLogin);
  const [identifier, setIdentifier] = React.useState('');
  const [password, setPassword] = React.useState('');
  const [showPassword, setShowPassword] = React.useState(false);
  const [message, setMessage] = React.useState('');
  const [showRecentKakao] = React.useState(() => window.localStorage.getItem('eatlog:last-successful-login-method') === 'kakao');
  const [busy, setBusy] = React.useState(false);
  const enteredFromLanding = React.useRef(false);

  React.useEffect(() => {
    const syncScreenWithUrl = () => setPhoneForm(new URLSearchParams(window.location.search).get('login') === 'phone');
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

  const socialLogin = (provider: string) => setMessage(provider + " 로그인 API 연결 전 UI 시안입니다.");

  if (!phoneForm) {
    return (
      <Box className="customer-screen" sx={{ bgcolor: '#fff', minHeight: '100dvh', width: '100%', maxWidth: 480, mx: 'auto', px: 3, pb: '74px', display: 'flex', flexDirection: 'column' }}>
        <Box sx={{ pt: '20vh', textAlign: 'center' }}>
          <Typography variant="caption" sx={{ color: '#6b7280', fontSize: 11 }}>맛집 찾기부터 예약까지, EatLog</Typography>
          <Box component="img" src="/images/eatlog-logo.png" alt="EatLog" sx={{ display: 'block', width: 250, height: 132, objectFit: 'cover', mx: 'auto' }} />
        </Box>

        <Box sx={{ mt: 'auto', pb: 2, textAlign: 'center' }}>
          <Box sx={{ position: 'relative', mb: 2 }}>
            <Box sx={{ position: 'absolute', top: -47, left: '50%', transform: 'translateX(-50%)', px: 1.1, py: 0.45, whiteSpace: 'nowrap', color: '#f04420', border: '1px solid #f04420', borderRadius: 4, fontSize: 12, fontWeight: 700, display: showRecentKakao ? 'block' : 'none', '&::after': { content: '""', position: 'absolute', bottom: -6, left: 'calc(50% - 5px)', width: 8, height: 8, bgcolor: '#fff', borderRight: '1px solid #f04420', borderBottom: '1px solid #f04420', transform: 'rotate(45deg)' } }}>최근 사용한 로그인 방법</Box>
            <Button fullWidth onClick={() => socialLogin('카카오')} sx={{ height: 50, borderRadius: '8px', bgcolor: '#fee500', color: '#111', fontWeight: 800, '&:hover': { bgcolor: '#f4dc00' } }}>
              <Box component="img" src="/images/kakao-talk.svg" alt="" draggable={false} sx={{ width: 20, height: 20, mr: 0.8 }} /> 카카오로 시작
            </Button>
          </Box>

          <Stack direction="row" alignItems="center" spacing={1.2} sx={{ mb: 2.3, color: '#929292' }}>
            <Divider sx={{ flex: 1 }} /><Typography variant="caption">또는</Typography><Divider sx={{ flex: 1 }} />
          </Stack>

          <Stack direction="row" justifyContent="center" alignItems="center" spacing={1.6}>
            <IconButton aria-label="네이버 로그인" onClick={() => socialLogin('네이버')} sx={{ width: 50, height: 50, border: '1px solid #dedede', color: '#03c75a', fontSize: 23, fontWeight: 900 }}>N</IconButton>
            <Divider orientation="vertical" flexItem sx={{ alignSelf: 'center', height: 16 }} />
            <IconButton aria-label="Google 로그인" onClick={() => socialLogin('Google')} sx={{ width: 50, height: 50, border: '1px solid #dedede', color: '#4285f4', fontSize: 21, fontWeight: 800 }}>G</IconButton>
            <Divider orientation="vertical" flexItem sx={{ alignSelf: 'center', height: 16 }} />
            <IconButton aria-label="이메일 또는 휴대폰 로그인" onClick={openPhoneLogin} sx={{ width: 50, height: 50, border: '1px solid #dedede', color: '#111', fontSize: 22 }}><Box component="img" src="/images/phone.svg" alt="" draggable={false} sx={{ width: 20, height: 20 }} /></IconButton>
          </Stack>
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
        <Stack direction="row" alignItems="center" justifyContent="center" sx={{ mt: 4 }}>
          <Button onClick={() => onPageChange('signup')} sx={{ flex: 1, color: '#111', fontWeight: 700 }}>회원가입</Button>
          <Divider orientation="vertical" flexItem sx={{ height: 22, alignSelf: 'center' }} />
          <Button onClick={() => setMessage('비밀번호 찾기는 서비스 준비 중입니다.')} sx={{ flex: 1, color: '#111', fontWeight: 700 }}>비밀번호 찾기</Button>
        </Stack>
        {message && <Alert severity="info" sx={{ mt: 2 }}>{message}</Alert>}
      </Box>

      <Button type="submit" form="eatlog-login-form" disabled={!identifier || !password || busy} variant="contained" sx={{ position: 'fixed', bottom: 8, left: '50%', transform: 'translateX(-50%)', width: 'calc(min(100% - 32px, 448px))', height: 56, borderRadius: 1.5, bgcolor: '#d4d4d4', color: '#fff', fontWeight: 800, '&:not(:disabled)': { bgcolor: '#ff4b24' } }}>{busy ? '로그인 중…' : '로그인'}</Button>
    </Box>
  );
}
function SignupPage({ onPageChange, onAuthenticated }: { onPageChange: (page: CustomerPage) => void; onAuthenticated: () => Promise<void> }) {
  const [mode, setMode] = React.useState<'고객' | '매장 운영자'>('고객');
  const [verification, setVerification] = React.useState('');
  const [busy, setBusy] = React.useState(false);
  const [message, setMessage] = React.useState('');
  const submit = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!verification) { setMessage('개발용 mock 테스트 코드를 입력해 주세요. PASS·토스인증·공공인증서는 담당 API 연결 후 이용할 수 있습니다.'); return; }
    const form = new FormData(event.currentTarget);
    const name = String(form.get('display_name') || '').trim();
    const email = String(form.get('email') || '').trim();
    const password = String(form.get('password') || '');
    const confirmation = String(form.get('password_confirm') || '');
    if (password.length < 8) { setMessage('비밀번호는 8자 이상 입력해 주세요.'); return; }
    if (password !== confirmation) { setMessage('비밀번호가 일치하지 않습니다.'); return; }
    setBusy(true); setMessage('');
    try {
      const proof = await verifyMockPerson(verification.trim());
      await signupLocal({ display_name: name, email, password, preferred_mode: mode === '고객' ? 'customer' : 'store', verification_ticket: proof.verification_ticket });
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
          EatLog 계정으로 고객·매장 기능을 이용해 보세요.
        </Typography>

        <Box component="form" onSubmit={submit}>
          <Stack spacing={1.5}>
            <TextField fullWidth required name="display_name" label="이름" placeholder="이름을 입력하세요" autoComplete="name" />
            <TextField fullWidth required name="email" type="email" label="이메일" placeholder="이메일을 입력하세요" autoComplete="email" />
            <TextField fullWidth required name="password" type="password" label="비밀번호" placeholder="8자 이상 입력하세요" autoComplete="new-password" />
            <TextField fullWidth required name="password_confirm" type="password" label="비밀번호 확인" placeholder="비밀번호를 다시 입력하세요" autoComplete="new-password" />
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
              <Typography variant="body2" fontWeight={800} sx={{ mb: 0.75 }}>간편 본인확인</Typography>
              <Typography variant="caption" color="text.secondary" display="block" sx={{ mb: 1 }}>실제 인증 API 연결 전입니다. 아래 방식은 담당 팀원이 연동 예정이며, 지금은 개발용 mock 가입만 가능합니다.</Typography>
              <Stack direction="row" spacing={0.8}>
                {['PASS', '토스인증', '공공인증서'].map((item) => (
                  <Button key={item} fullWidth disabled variant="outlined" sx={{ minWidth: 0, px: 0.5, py: 1.15, borderRadius: 2, fontWeight: 700, fontSize: 12 }}>
                    {item}
                  </Button>
                ))}
              </Stack>
              <TextField fullWidth required label="개발용 mock 테스트 코드" placeholder="시드 파일의 proof_code" value={verification} onChange={(event) => setVerification(event.target.value)} helperText="로컬 API의 mock 가상 인물 확인에만 사용됩니다." sx={{ mt: 1.25 }} />
            </Box>

            <FormControlLabel control={<Checkbox required size="small" />} label={<Typography variant="caption">서비스 이용 및 개인정보 수집 안내에 동의합니다. (필수)</Typography>} sx={{ alignItems: 'flex-start', mr: 0 }} />

            <Button fullWidth type="submit" disabled={busy} variant="contained" size="large" sx={{ py: 1.35, borderRadius: 2, fontWeight: 800 }}>{busy ? 'mock 확인 및 가입 중…' : 'mock 확인 후 가입'}</Button>
          </Stack>
        </Box>

        {message && <Alert severity={verification ? 'info' : 'warning'} sx={{ mt: 1.5 }}>{message}</Alert>}
        <Typography variant="caption" color="text.secondary" display="block" textAlign="center" sx={{ mt: 1.25 }}>
          가입 후 기존 계정과 동일인 여부를 확인합니다. 이름·이메일만으로 계정을 자동 연결하지 않습니다.
        </Typography>
        <Button fullWidth onClick={() => onPageChange('login')} sx={{ mt: 1.5, color: 'text.secondary' }}>이미 계정이 있나요? 로그인</Button>
      </Box>
    </Box>
  );
}

export function CustomerPages({ page, onPageChange, onAuthenticated, user, stores, onEnterStore, onSelectStore, onLogout }: { page: CustomerPage; onPageChange: (page: CustomerPage) => void; onAuthenticated: () => Promise<void>; user: CurrentUser | null; stores: StoreAccess[]; onEnterStore: () => Promise<void>; onSelectStore: (storeId: string) => Promise<void>; onLogout: () => Promise<void> }) {
  const [notice, setNotice] = React.useState('');
  const simplePages = ['home', 'login', 'signup'];
  const workPage = page as WorkPage;
  return (
    <>
      {page === 'home' && <HomePage onPageChange={onPageChange} onNotice={setNotice} />}
      {page === 'login' && <LoginPage onPageChange={onPageChange} onAuthenticated={onAuthenticated} />}
      {page === 'signup' && <SignupPage onPageChange={onPageChange} onAuthenticated={onAuthenticated} />}
      {!simplePages.includes(page) && <CustomerWorkPage page={workPage} onNavigate={(next) => onPageChange(next as CustomerPage)} user={user} stores={stores} onEnterStore={onEnterStore} onSelectStore={onSelectStore} onLogout={onLogout} />}
      <Snackbar open={Boolean(notice)} autoHideDuration={2600} onClose={() => setNotice('')} message={notice} />
    </>
  );
}

