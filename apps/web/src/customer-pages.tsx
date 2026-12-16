import React from 'react';
import { Swiper, SwiperSlide } from 'swiper/react';
import type { Swiper as SwiperInstance } from 'swiper';
import { Autoplay } from 'swiper/modules';
import 'swiper/css';
import {
  Alert,
  Box,
  Button,
  ButtonBase,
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
import { CustomerBottomNav, CustomerMainHeader } from './customer-bottom-nav';
import { HomeCallAlerts, HomeUpcoming, useUpcoming } from './customer-home-upcoming';
import { HomeReviewPrompt } from './customer-home-review';
import { openHeroEvent } from './customer-event-landing';
import { customerColors, customerHomeHeading } from './theme';
import { CustomerDiscoveryLocation } from './customer-booking-flow';
import { AuthApiError, CurrentUser, SocialProvider, StoreAccess, completeSocialSignup, loginLocal, startSocialLogin, verifyMockPerson } from './auth-client';
import { ChevronIcon } from './chevron-icon';

export type CustomerPage = 'home' | 'login' | 'signup' | 'search' | 'detail' | 'reservation' | 'reservation-form' | 'reservation-done' | 'waiting' | 'waiting-done' | 'booking-list' | 'history' | 'notifications' | 'coupons' | 'membership' | 'preferences' | 'support' | 'ai' | 'account' | 'store-select' | 'store-register' | 'event';

type IconName = 'my' | 'search' | 'pin' | 'locate' | 'chevronDown' | 'spark' | 'calendar' | 'bell' | 'user' | 'arrow' | 'home' | 'clock' | 'plate' | 'ticket' | 'gift' | 'menu' | 'history';

function Icon({ name, size = 20, strokeWidth = name === 'my' ? 1.5 : 1.8 }: { name: IconName; size?: number; strokeWidth?: number }) {
  const icons: Record<IconName, React.ReactNode> = {
    my: <><path d="M4 20.5C4 18 5.5 14 12 14C18.5 14 20 18 20 20.5" /><path d="M16 7C16 9.20914 14.2091 11 12 11C9.79086 11 8 9.20914 8 7C8 4.79086 9.79086 3 12 3C14.2091 3 16 4.79086 16 7Z" /></>,
    search: <><circle cx="10.8" cy="10.8" r="6.8" /><path d="m16 16 4.2 4.2" /></>,
    pin: <><path d="M19 10c0 5-7 11-7 11S5 15 5 10a7 7 0 1 1 14 0Z" /><circle cx="12" cy="10" r="2.2" /></>,
    locate: <path fillRule="evenodd" clipRule="evenodd" d="M12.9001 2.1001V4.1508C16.544 4.56403 19.4362 7.45621 19.8494 11.1001H21.9001V12.9001H19.8494C19.4362 16.544 16.544 19.4362 12.9001 19.8494V21.9001H11.1001V19.8494C7.45621 19.4362 4.56403 16.544 4.1508 12.9001H2.1001V11.1001H4.1508C4.56403 7.45621 7.45621 4.56403 11.1001 4.1508V2.1001H12.9001ZM12.0001 5.9001C8.63116 5.9001 5.9001 8.63116 5.9001 12.0001C5.9001 15.369 8.63116 18.1001 12.0001 18.1001C15.369 18.1001 18.1001 15.369 18.1001 12.0001C18.1001 8.63116 15.369 5.9001 12.0001 5.9001ZM12.0001 9.9001C10.8403 9.9001 9.9001 10.8403 9.9001 12.0001C9.9001 13.1599 10.8403 14.1001 12.0001 14.1001C13.1599 14.1001 14.1001 13.1599 14.1001 12.0001C14.1001 10.8403 13.1599 9.9001 12.0001 9.9001ZM8.1001 12.0001C8.1001 9.84619 9.84619 8.1001 12.0001 8.1001C14.154 8.1001 15.9001 9.84619 15.9001 12.0001C15.9001 14.154 14.154 15.9001 12.0001 15.9001C9.84619 15.9001 8.1001 14.154 8.1001 12.0001Z" fill="currentColor" stroke="none" />,
    chevronDown: <path d="m6 9 6 6 6-6" />,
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

const foodCategories = ['전체', '한식', '중식', '일식', '양식', '분식'] as const;
const priceRanges = [
  { label: '3만원 이하', band: 'up_to_30000' },
  { label: '3–5만원', band: '30000_to_50000' },
  { label: '5–10만원', band: '50000_to_100000' },
  { label: '10만원 이상', band: '100000_and_up' },
] as const;
// 탐색 → 예약·웨이팅 → 방문 기록 → 관심매장 소식 순서로 EatLog 이용 흐름을 보여준다.
const customerHeroBanners = [
  { id: 'explore', src: '/images/eatlog-banner-01.webp', label: '맛집 탐색', title: '오늘은\n무엇을 먹을까요?', body: '내 주변 맛집을 찾아보세요' },
  { id: 'booking', src: '/images/eatlog-banner-02.webp', label: '예약 · 웨이팅', title: '줄 서지 말고\n앱으로 기다려요', body: '웨이팅 호출 알림까지 한 번에' },
  { id: 'records', src: '/images/eatlog-banner-03.webp', label: '방문 기록', title: '다녀온 맛집\n기록으로 남겨요', body: '방문한 매장과 리뷰를 한곳에' },
  { id: 'interest', src: '/images/eatlog-banner-04.webp', label: '관심 매장', title: '단골 매장 소식\n놓치지 마세요', body: '관심 매장 이벤트 알림 받기' },
] as const;
// 첫 장은 사진 대신 EatLog 패턴 배경 위에서 단어가 바뀌는 글자 배너('promo')다.
type HeroSlide = { kind: 'promo' } | ({ kind: 'photo' } & (typeof customerHeroBanners)[number]);
const customerHeroSlides: HeroSlide[] = [{ kind: 'promo' }, ...customerHeroBanners.map((banner) => ({ kind: 'photo' as const, ...banner }))];
const customerHeroSlideSequence = Array.from({ length: 3 }, () => customerHeroSlides).flat();

// 글자 배너에서 밑줄 칸에 번갈아 들어가는 단어. 실제로 제공하는 기능만 적는다.
const heroPromoWords = ['맛집 찾기', '자리 예약', '웨이팅 알림', '방문 기록'] as const;
const heroPromoGold = '#E3C185';

function HeroPromoSlide({ isActive }: { isActive: boolean }) {
  const [wordIndex, setWordIndex] = React.useState(0);
  // 보이는 배너일 때만 단어를 바꾼다(옆에 걸친 복제 슬라이드는 멈춰 둔다).
  React.useEffect(() => {
    if (!isActive) return;
    const timer = window.setInterval(() => setWordIndex((index) => (index + 1) % heroPromoWords.length), 1300);
    return () => window.clearInterval(timer);
  }, [isActive]);
  return <Box sx={{ position: 'absolute', inset: 0, display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', textAlign: 'center', backgroundColor: customerColors.navy, backgroundImage: 'url(/images/eatlog-banner-pattern.svg)', backgroundSize: '180px auto', color: '#fff', px: 2 }}>
    <Typography sx={{ fontSize: 14, fontWeight: 600, color: heroPromoGold, opacity: .85, letterSpacing: '-0.01em' }}>#EatLog 연말 모임 준비</Typography>
    <Typography component={isActive ? 'h1' : 'p'} id={isActive ? 'customer-discovery-title' : undefined} sx={{ mt: 0.75, fontSize: 28, fontWeight: 800, letterSpacing: '-0.045em', lineHeight: 1.35 }}>
      {/* 화면 읽기 프로그램에는 바뀌는 단어 대신 문장 하나로 읽힌다. */}
      <Box component="span" sx={visuallyHidden}>EatLog 하나로 맛집 찾기부터 방문 기록까지</Box>
      <Box component="span" aria-hidden sx={{ display: 'block', color: heroPromoGold }}>EatLog 하나로</Box>
      <Box component="span" aria-hidden sx={{ display: 'flex', alignItems: 'flex-end', justifyContent: 'center', gap: 1 }}>
        <Box component="span" sx={{ position: 'relative', width: 170, height: '1.35em', overflow: 'hidden', borderBottom: '1.5px solid rgba(255,255,255,.85)' }}>
          <Box component="span" key={wordIndex} sx={{ position: 'absolute', inset: 0, display: 'flex', alignItems: 'center', justifyContent: 'center', whiteSpace: 'nowrap',
            animation: 'heroPromoWordIn .45s cubic-bezier(.2,.8,.2,1) both',
            '@keyframes heroPromoWordIn': { from: { transform: 'translateY(100%)', opacity: 0 }, to: { transform: 'translateY(0)', opacity: 1 } },
            '@media (prefers-reduced-motion: reduce)': { animation: 'none' } }}>
            {heroPromoWords[wordIndex]}
          </Box>
        </Box>
        <Box component="span">까지</Box>
      </Box>
    </Typography>
    <Typography sx={{ mt: 1.5, fontSize: 14, fontWeight: 500, opacity: .88 }}>내 주변 맛집 둘러보기</Typography>
  </Box>;
}

// 배너 페이지 표시(1 / 4). 슬라이드 밖에 두어 넘길 때 같이 움직이지 않고 가운데 배너 오른쪽 아래에 고정된다.
// 번호 상태를 여기에만 두어 배너가 넘어갈 때마다 홈 전체가 다시 그려지지 않게 한다.
function HeroCounter({ swiperRef }: { swiperRef: React.RefObject<SwiperInstance | null> }) {
  const [current, setCurrent] = React.useState(0);
  React.useEffect(() => {
    const swiper = swiperRef.current;
    if (!swiper) return;
    const update = () => setCurrent(swiper.realIndex % customerHeroSlides.length);
    update();
    swiper.on('slideChange', update);
    return () => { swiper.off('slideChange', update); };
  }, [swiperRef]);
  return <Box aria-hidden sx={{ position: 'absolute', top: 0, left: '50%', transform: 'translateX(-50%)', zIndex: 5, width: 'min(429px, calc(100% - 40px))', aspectRatio: '429 / 281', pointerEvents: 'none' }}>
    <Box sx={{ position: 'absolute', right: 12, bottom: 14, px: 1, py: 0.25, borderRadius: 99, bgcolor: 'rgba(255,255,255,.16)', backdropFilter: 'blur(6px)', color: '#fff', fontSize: 11, fontWeight: 600, letterSpacing: '0.04em', fontVariantNumeric: 'tabular-nums' }}>
      {current + 1} / {customerHeroSlides.length}
    </Box>
  </Box>;
}

// 검색어 상태를 홈 전체가 아닌 이 컴포넌트에만 둔다. 홈에 두면 한 글자마다 배너·카드 전체가 다시 그려져 입력이 늦게 보인다.
const HomeSearchBox = React.memo(function HomeSearchBox({ onSearch }: { onSearch: (query: string) => void }) {
  const [query, setQuery] = React.useState('');
  return <Paper component="form" variant="outlined" onSubmit={(event: React.FormEvent<HTMLFormElement>) => { event.preventDefault(); if (query.trim()) onSearch(query.trim()); }} sx={{ minWidth: 0, height: 38, px: 1, display: 'flex', alignItems: 'center', borderRadius: 99, boxShadow: 'none', bgcolor: customerColors.secondaryBackground, '&:focus-within': { borderColor: customerColors.navy, bgcolor: '#fff' } }}>
    <Box sx={{ color: customerColors.navy, display: 'flex', alignItems: 'center', flexShrink: 0 }}><Icon name="search" size={18} /></Box>
    <InputBase value={query} onChange={(event) => setQuery(event.target.value)} placeholder="음식점 또는 메뉴 검색" inputProps={{ 'aria-label': '음식점 또는 메뉴 검색' }} sx={{ ml: 0.75, flex: 1, minWidth: 0, fontSize: 12 }} />
    {query && <IconButton size="small" aria-label="검색어 지우기" onClick={() => setQuery('')} sx={{ width: 22, height: 26, p: 0, flexShrink: 0, color: 'text.secondary', fontSize: 14 }}>×</IconButton>}
    <IconButton type="submit" size="small" aria-label="검색 실행" disabled={!query.trim()} sx={{ width: 28, height: 28, ml: 0.25, flexShrink: 0, color: query.trim() ? customerColors.navy : customerColors.disabledText, '&.Mui-disabled': { color: customerColors.disabledText } }}>
      <Icon name="arrow" size={16} />
    </IconButton>
  </Paper>;
});

// 가격대별 매장은 스와이프할 때마다 상태가 바뀌므로 HomePage 전체가 다시 그려지지 않게 분리한다.
// 슬라이드를 마우스·손가락으로 끌었다가 놓을 때 생기는 클릭을 막는다.
// Swiper는 넘어가는 애니메이션 중일 때만 클릭 전달을 끊어서, 살짝 끌었거나 넘길 페이지가 하나뿐이면 매장이 눌린다.
// 누른 자리에서 6px 넘게 움직였으면 끌기로 보고 그 클릭을 버린다. 키보드(Enter·Space) 클릭은 그대로 둔다.
function useDragClickGuard() {
  const start = React.useRef<{ x: number; y: number } | null>(null);
  return React.useMemo(() => ({
    onPointerDownCapture: (event: React.PointerEvent) => { start.current = { x: event.clientX, y: event.clientY }; },
    onClickCapture: (event: React.MouseEvent) => {
      const from = start.current;
      if (event.detail === 0 || !from) return;
      if (Math.hypot(event.clientX - from.x, event.clientY - from.y) > 6) { event.stopPropagation(); event.preventDefault(); }
    },
  }), []);
}

const PriceRangeSlide = React.memo(function PriceRangeSlide({ stores, expanded, onStoreOpen }: {
  stores: NearbyStore[]; expanded: boolean; onStoreOpen: (id: string) => void;
}) {
  return <Stack sx={{ gap: `${FOOD_CARD_GAP}px`, pb: 0.5 }}>
    {stores.slice(0, expanded ? undefined : 5).map((store) =>
      <FoodStoreRow key={store.id} store={store} eager={false} categoryFirst onStoreOpen={onStoreOpen} />)}
  </Stack>;
});

const PriceRangeSection = React.memo(function PriceRangeSection({ location, onStoreOpen }: {
  location: CustomerDiscoveryLocation | null; onStoreOpen: (id: string) => void;
}) {
  const dragGuard = useDragClickGuard();
  const [priceRangeIndex, setPriceRangeIndex] = React.useState(0);
  // 펼친 가격대 번호. 슬라이드를 넘겨도 바로 접지 않고 전환이 끝난 뒤 접어 이동 중 높이 계산을 막는다.
  const [expandedBand, setExpandedBand] = React.useState<number | null>(null);
  const priceRangeSwiper = React.useRef<SwiperInstance | null>(null);
  const expanded = expandedBand === priceRangeIndex;
  const locationQuery = location ? new URLSearchParams('region' in location
    ? { region: location.region }
    : { latitude: String(location.latitude), longitude: String(location.longitude) }).toString() : '';
  const [results, setResults] = React.useState<{ query: string; bands: (NearbyStore[] | null)[] }>();
  const [retry, setRetry] = React.useState(0);
  const bands = results?.query === locationQuery ? results.bands : undefined;
  const currentStores = bands?.[priceRangeIndex];
  React.useEffect(() => {
    if (!locationQuery) return;
    const controller = new AbortController();
    void Promise.all(priceRanges.map(async ({ band }) => {
      try {
        const response = await fetch(`/api/customer/discovery/stores?${locationQuery}&price_band=${band}`, { signal: controller.signal });
        return response.ok ? await response.json() as NearbyStore[] : null;
      } catch { return null; }
    })).then(bands => {
      if (!controller.signal.aborted) setResults({ query: locationQuery, bands });
    });
    return () => controller.abort();
  }, [locationQuery, retry]);
  React.useEffect(() => {
    priceRangeSwiper.current?.updateAutoHeight(200);
  }, [expandedBand, bands]);

  return (
        <Box component="section" aria-labelledby="price-range-title" sx={{ mt: 6, mr: 2, pb: 1 }}>
          <Box aria-hidden sx={{ width: 28, height: 3, borderRadius: 99, bgcolor: customerColors.navy, mb: 0.75 }} />
          <Typography id="price-range-title" variant="subtitle1" sx={foodSectionTitle}>가격대별 매장</Typography>
          <Typography variant="caption" color="text.secondary" display="block" sx={foodSectionDescription}>매장의 대표 메뉴 가격대로 둘러보세요.</Typography>

          <Box role="tablist" aria-label="가격대 선택" sx={{ display: 'grid', gridTemplateColumns: `repeat(${priceRanges.length}, minmax(0, 1fr))`, gap: 0.5, mb: 1 }}>
            {priceRanges.map(({ label }, index) => {
              const selected = priceRangeIndex === index;
              return <Button key={label} role="tab" id={`price-range-tab-${index}`} aria-selected={selected} aria-controls={`price-range-panel-${index}`} onClick={() => priceRangeSwiper.current?.slideTo(index)} sx={{ height: 32, minWidth: 0, px: 0, borderRadius: 99, color: selected ? '#fff' : customerColors.navy, bgcolor: selected ? customerColors.navy : '#fff', fontSize: 12, fontWeight: 700, whiteSpace: 'nowrap', border: '1px solid', borderColor: selected ? customerColors.navy : '#dfe6ee', boxShadow: '0 1px 3px rgba(16, 40, 65, 0.07)', '&:hover': { bgcolor: selected ? customerColors.navy : '#f4f7fa' } }}>
                {label}
              </Button>;
            })}
          </Box>

          <Box {...dragGuard} sx={{ overflow: 'hidden', touchAction: 'pan-y' }}>
            <Swiper
              onSwiper={(swiper) => { priceRangeSwiper.current = swiper; }}
              onSlideChange={(swiper) => setPriceRangeIndex(swiper.realIndex)}
              onSlideChangeTransitionEnd={(swiper) => setExpandedBand((band) => (band === null || band === swiper.realIndex ? band : null))}
              slidesPerView={1}
              slidesPerGroup={1}
              autoHeight
              spaceBetween={12}
              speed={350}
              grabCursor
              aria-label="가격대별 추천 매장"
            >
              {priceRanges.map(({ label }, index) => <SwiperSlide key={label} role="tabpanel" id={`price-range-panel-${index}`} aria-labelledby={`price-range-tab-${index}`}>
                {bands?.[index]?.length ? <PriceRangeSlide stores={bands[index]!} expanded={expandedBand === index} onStoreOpen={onStoreOpen} /> :
                  <Typography role="status" variant="body2" color="text.secondary" sx={{ py: 2 }}>
                    {!locationQuery ? '지역을 선택해 주세요.' : !bands ? '매장을 불러오고 있어요.'
                      : bands[index] === null ? '매장을 불러오지 못했어요.' : '이 가격대에 해당하는 공개 매장이 없어요.'}
                  </Typography>}
              </SwiperSlide>)}
            </Swiper>
          </Box>

          <Button fullWidth variant="outlined" disabled={currentStores !== null && !currentStores?.length}
            onClick={() => { if (currentStores === null) { setResults(undefined); setRetry(value => value + 1); } else setExpandedBand(expanded ? null : priceRangeIndex); }}
            sx={{ mt: 1.25, minHeight: 40, borderRadius: 99, color: customerColors.navy, bgcolor: '#fff', borderColor: '#dfe6ee', boxShadow: '0 1px 3px rgba(16, 40, 65, 0.07)', fontSize: 13, fontWeight: 700, '&:hover': { bgcolor: '#f4f7fa' } }}>
            {currentStores === null ? '다시 시도' : expanded && currentStores?.length ? '목록 접기' : `${priceRanges[priceRangeIndex].label} 매장 ${currentStores?.length ?? 0}곳 전체보기`} <ChevronIcon size={14} sx={{ ml: 0.5 }} />
          </Button>
        </Box>
  );
});

type FoodCategory = (typeof foodCategories)[number];

// 홈 `오늘 뭐 먹지?`.
// 모든 음식 종류의 매장을 5곳씩 끊은 페이지를 한 줄로 이어 붙인 슬라이드다(전체 → 한식 → … → 분식).
// 한 종류의 마지막 페이지에서 넘기면 다음 종류 매장이 이어서 나오고, 보고 있는 페이지에 맞춰 위 탭이 바뀐다.
// 탭을 누르면 그 종류의 첫 페이지로 이동한다. 탭·페이지 상태를 이 섹션에만 두어 홈 전체가 다시 그려지지 않게 한다.
type CategoryResult = { stores: NearbyStore[]; failed: boolean };
type FoodSlide = { category: FoodCategory; page: number; pageCount: number; stores: NearbyStore[]; state: 'stores' | 'empty' | 'failed' };
const STORES_PER_PAGE = 5;
const FOOD_CARD_HEIGHT = 68;
const FOOD_CARD_GAP = 5;
const foodSectionTitle = { ...customerHomeHeading, mb: 0.5, color: customerColors.navy } as const;
const foodSectionDescription = { mb: 1.5, fontSize: 13, lineHeight: 1.45 } as const;

function discoveryParams(location: CustomerDiscoveryLocation | null) {
  const params = new URLSearchParams();
  if (location && 'region' in location && location.region) params.set('region', location.region);
  else if (location && 'latitude' in location) {
    params.set('latitude', String(location.latitude));
    params.set('longitude', String(location.longitude));
  }
  return params;
}

// 여섯 종류를 한 번에 불러온다(API가 빠르고, 이어 붙인 슬라이드는 모든 종류가 있어야 순서가 정해진다).
function useAllCategoryStores(location: CustomerDiscoveryLocation | null) {
  const base = discoveryParams(location).toString();
  const [state, setState] = React.useState<{ base: string; results: Record<FoodCategory, CategoryResult> } | null>(null);
  const [retry, setRetry] = React.useState(0);
  React.useEffect(() => {
    if (!base) return;
    const controller = new AbortController();
    void Promise.all(foodCategories.map(async (category): Promise<[FoodCategory, CategoryResult]> => {
      const params = new URLSearchParams(base);
      if (category !== '전체') params.set('category', category);
      try {
        const response = await fetch(`/api/customer/discovery/stores?${params}`, { signal: controller.signal });
        if (!response.ok) throw new Error('Store discovery failed');
        return [category, { stores: await response.json() as NearbyStore[], failed: false }];
      } catch {
        return [category, { stores: [], failed: true }];
      }
    })).then((entries) => {
      if (!controller.signal.aborted) setState({ base, results: Object.fromEntries(entries) as Record<FoodCategory, CategoryResult> });
    });
    return () => controller.abort();
  }, [base, retry]);
  return { hasLocation: Boolean(base), results: state?.base === base ? state.results : null, retry: () => setRetry((value) => value + 1) };
}

const FoodStoreRow = React.memo(function FoodStoreRow({ store, eager, categoryFirst = false, onStoreOpen }: { store: NearbyStore; eager: boolean; categoryFirst?: boolean; onStoreOpen: (id: string) => void }) {
  return <ButtonBase onClick={() => onStoreOpen(store.id)} aria-label={`${store.name} 상세 보기`}
    sx={{ height: FOOD_CARD_HEIGHT, width: '100%', minWidth: 0, px: 1.25, justifyContent: 'flex-start', textAlign: 'left', gap: 1.25, borderRadius: '13px', border: '1px solid #e9edf2', bgcolor: '#fff', color: customerColors.navy, boxShadow: '0 2px 4px rgba(16, 40, 65, 0.06)', '&.Mui-focusVisible': { outline: `2px solid ${customerColors.navy}`, outlineOffset: -2 } }}>
    <Box aria-hidden sx={{ width: 76, height: 50, flexShrink: 0, display: 'grid', placeItems: 'center', overflow: 'hidden', bgcolor: customerColors.secondaryBackground, borderRadius: '9px', color: customerColors.navy }}>
      {store.thumbnail_url ? <Box component="img" src={`/api${store.thumbnail_url}`} alt="" decoding="async" loading={eager ? undefined : 'lazy'} sx={{ width: '100%', height: '100%', objectFit: 'cover' }} /> : <Icon name="pin" size={19} />}
    </Box>
    <Box sx={{ flex: 1, minWidth: 0, ml: '3px' }}>
      <Typography variant="body2" fontWeight={800} noWrap sx={{ fontSize: 16, lineHeight: 1.35 }}>{store.name}</Typography>
      <Stack direction="row" alignItems="center" gap={0.375} sx={{ mt: 0.25, '& .MuiTypography-caption': { fontSize: 13, lineHeight: 1.35 } }}>
        <Box component="span" sx={{ display: 'inline-flex', flexShrink: 0 }}><Icon name="pin" size={14} /></Box>
        {categoryFirst && store.category && <Typography variant="caption" color="text.secondary" noWrap sx={{ flexShrink: 0 }}>{store.category}{store.address ? ' ·' : ''}</Typography>}
        <Typography variant="caption" color="text.secondary" noWrap sx={{ minWidth: 0 }}>{store.address}</Typography>
        {!categoryFirst && store.category && <Typography variant="caption" color="text.secondary" noWrap sx={{ flexShrink: 0 }}>{store.address ? '· ' : ''}{store.category}</Typography>}
      </Stack>
    </Box>
    <Box component="span" aria-hidden sx={{ width: 28, height: 28, borderRadius: '50%', bgcolor: '#f0f4f8', display: 'grid', placeItems: 'center', flexShrink: 0 }}>
      <Box component="span" sx={{ display: 'inline-flex', transform: 'rotate(-90deg)' }}><Icon name="chevronDown" size={14} strokeWidth={2.5} /></Box>
    </Box>
  </ButtonBase>;
});

const FoodCategorySection = React.memo(function FoodCategorySection({ location, onStoreOpen }: { location: CustomerDiscoveryLocation | null; onStoreOpen: (id: string) => void }) {
  const dragGuard = useDragClickGuard();
  const [foodCategory, setFoodCategory] = React.useState<FoodCategory>('전체');
  const swiperRef = React.useRef<SwiperInstance | null>(null);
  const reduceMotion = React.useMemo(() => window.matchMedia?.('(prefers-reduced-motion: reduce)').matches ?? false, []);
  const { hasLocation, results, retry } = useAllCategoryStores(location);

  // 종류별 페이지를 순서대로 이어 붙인다. 매장이 없거나 불러오지 못한 종류도 안내 페이지 1장을 둬서 탭과 위치가 어긋나지 않게 한다.
  const slides = React.useMemo<FoodSlide[]>(() => {
    if (!results) return [];
    return foodCategories.flatMap((category): FoodSlide[] => {
      const { stores, failed } = results[category];
      if (failed) return [{ category, page: 0, pageCount: 1, stores: [], state: 'failed' as const }];
      if (!stores.length) return [{ category, page: 0, pageCount: 1, stores: [], state: 'empty' as const }];
      const pageCount = Math.ceil(stores.length / STORES_PER_PAGE);
      return Array.from({ length: pageCount }, (_, page) => ({ category, page, pageCount, stores: stores.slice(page * STORES_PER_PAGE, (page + 1) * STORES_PER_PAGE), state: 'stores' as const }));
    });
  }, [results]);
  const firstSlide = React.useMemo(() => Object.fromEntries(foodCategories.map((category) => [category, Math.max(0, slides.findIndex((slide) => slide.category === category))])) as Record<FoodCategory, number>, [slides]);

  const select = (category: FoodCategory) => {
    setFoodCategory(category);
    swiperRef.current?.slideTo(firstSlide[category]);
  };
  // 넘긴 위치의 종류로 선택된 탭을 맞춘다.
  const syncTab = (swiper: SwiperInstance) => {
    const category = slides[swiper.activeIndex]?.category;
    if (!category) return;
    setFoodCategory(category);
  };

  const pageHeight = STORES_PER_PAGE * FOOD_CARD_HEIGHT + (STORES_PER_PAGE - 1) * FOOD_CARD_GAP;
  return <Box component="section" aria-labelledby="food-category-title" sx={{ mt: 6, mr: 2 }}>
    <Box aria-hidden sx={{ width: 28, height: 3, borderRadius: 99, bgcolor: customerColors.navy, mb: 0.75 }} />
    <Typography id="food-category-title" variant="subtitle1" sx={foodSectionTitle}>오늘 뭐 먹지?</Typography>
    <Typography variant="caption" color="text.secondary" display="block" sx={foodSectionDescription}>음식 종류별로 이 지역의 매장을 둘러보세요.</Typography>
    <Box role="group" aria-label="음식 종류" sx={{ display: 'grid', gridTemplateColumns: `repeat(${foodCategories.length}, minmax(0, 1fr))`, gap: 0.5, mb: 1 }}>
        {foodCategories.map((category) => {
          const selected = category === foodCategory;
          return <Button key={category} aria-pressed={selected} disableRipple onClick={() => select(category)} sx={{ height: 32, minWidth: 0, px: 0, borderRadius: 99, color: selected ? '#fff' : customerColors.navy, bgcolor: selected ? customerColors.navy : '#fff', fontWeight: 700, whiteSpace: 'nowrap', border: '1px solid', borderColor: selected ? customerColors.navy : '#dfe6ee', boxShadow: '0 1px 3px rgba(16, 40, 65, 0.07)', '&:hover': { bgcolor: selected ? customerColors.navy : '#f4f7fa' } }}>{category}</Button>;
        })}
    </Box>
    <Box {...dragGuard} sx={{ overflow: 'hidden', touchAction: 'pan-y' }} aria-label="매장 목록 슬라이드">
      {!hasLocation ? <Typography variant="body2" color="text.secondary" sx={{ py: 2 }}>지역을 선택해 주세요.</Typography>
        : !results ? <Typography role="status" variant="body2" sx={{ py: 2 }}>매장을 불러오고 있어요.</Typography>
        // 3.5초마다 다음 페이지로 넘어가고(종류도 이어서 바뀐다) 끝에서는 처음으로 돌아간다. 동작 줄이기 설정이면 자동 넘김을 끈다.
        : <Swiper key={discoveryParams(location).toString()} modules={[Autoplay]} onSwiper={(swiper) => { swiperRef.current = swiper; }} onSlideChange={syncTab}
          autoplay={reduceMotion ? false : { delay: 3500, disableOnInteraction: false, pauseOnMouseEnter: true }} rewind
          slidesPerView={1} spaceBetween={12} grabCursor style={{ paddingBottom: 4 }} aria-label="음식 종류별 매장">
          {slides.map((slide, index) => <SwiperSlide key={`${slide.category}-${slide.page}`} style={{ height: 'auto' }}>
            {slide.state === 'stores'
              ? <Stack sx={{ minHeight: pageHeight, gap: `${FOOD_CARD_GAP}px` }}>{slide.stores.map((store) => <FoodStoreRow key={store.id} store={store} eager={index <= 1} onStoreOpen={onStoreOpen} />)}</Stack>
              : <Stack alignItems="center" justifyContent="center" gap={1} sx={{ minHeight: pageHeight, borderRadius: 2, bgcolor: customerColors.secondaryBackground, px: 2, textAlign: 'center' }}>
                <Typography role="status" variant="body2" color="text.secondary">{slide.state === 'failed' ? '매장을 불러오지 못했어요.' : `이 지역에 공개된 ${slide.category} 매장이 아직 없어요.`}</Typography>
                {slide.state === 'failed' && <Button size="small" onClick={retry}>다시 시도</Button>}
              </Stack>}
          </SwiperSlide>)}
        </Swiper>}
    </Box>
  </Box>;
});

function HomePage({ onPageChange, onSearch, onChooseRegion, onLocate, onStoreOpen, location, user }: { onPageChange: (page: CustomerPage) => void; onSearch: (query: string) => void; onChooseRegion: () => void; onLocate: () => void; onStoreOpen: (id: string) => void; location: CustomerDiscoveryLocation | null; user: CurrentUser | null }) {
  const locationLabel = location && 'region' in location ? location.region : '내 주변';
  const homeSearch = <HomeSearchBox onSearch={onSearch} />;
  const heroSwiper = React.useRef<SwiperInstance | null>(null);
  const heroDragGuard = useDragClickGuard();
  // 다가오는 일정은 홈 최상단 호출 알림과 일정 카드가 함께 쓴다(한 번만 불러온다).
  const upcoming = useUpcoming(Boolean(user));
  const openBookings = () => onPageChange('booking-list' as CustomerPage);

  return (
    <Box className="customer-screen" sx={{ bgcolor: '#fff', minHeight: '100dvh', width: '100%', maxWidth: 480, mx: 'auto' }}>
      <CustomerMainHeader onNavigate={(next) => onPageChange(next as CustomerPage)} searchSlot={homeSearch} />

      <Box sx={{ pl: 2, pr: 0, pt: '68px', pb: 12 }}>
        <Box component="section" aria-label="위치 선택" sx={{ pr: 2, mb: 1.5 }}>
          <Stack direction="row" alignItems="center" justifyContent="space-between">
            <Button size="small" startIcon={<Icon name="pin" size={16} />} endIcon={<Icon name="chevronDown" size={15} />} onClick={onChooseRegion} sx={{ minHeight: 36, borderRadius: 99, px: 1.35, color: customerColors.navy, bgcolor: '#fff', border: `1px solid ${customerColors.border}`, fontSize: 12, fontWeight: 700, lineHeight: 1, '&:hover': { bgcolor: customerColors.secondaryBackground }, '& .MuiButton-startIcon': { mr: 0.65 }, '& .MuiButton-endIcon': { ml: 0.15, mr: -0.25 } }}>
              {locationLabel}
            </Button>
            <Button size="small" startIcon={<Icon name="locate" size={16} />} onClick={onLocate} sx={{ minHeight: 36, borderRadius: 99, px: 1.25, color: customerColors.navy, fontSize: 12, fontWeight: 700, lineHeight: 1, '&:hover': { bgcolor: customerColors.secondaryBackground }, '& .MuiButton-startIcon': { mr: 0.65 } }}>
              현재 위치로
            </Button>
          </Stack>
        </Box>
        <HomeCallAlerts items={upcoming} onOpen={openBookings} />
        <Box component="section" aria-label="메인 배너">
          <Box {...heroDragGuard} sx={{ position: 'relative', ml: -2, mr: 0, overflow: 'hidden' }}>
            <Swiper
              onSwiper={(swiper) => { heroSwiper.current = swiper; }}
              className="customer-hero-swiper"
              modules={[Autoplay]}
              slidesPerView="auto"
              centeredSlides
              spaceBetween={8}
              loop
              initialSlide={customerHeroSlides.length}
              loopAdditionalSlides={3}
              autoplay={{ delay: 4200, disableOnInteraction: false, pauseOnMouseEnter: true }}
              grabCursor
              style={{ width: '100%' }}
              aria-label="EatLog 추천 배너"
            >
              {customerHeroSlideSequence.map((banner, index) => <SwiperSlide key={`hero-${index}`} style={{ width: 'min(429px, calc(100% - 40px))' }}>
                {/* 가운데 배너를 누르면 같은 주제의 소개 페이지로, 옆에 걸친 배너를 누르면 그 배너로 넘긴다. 끌어서 넘길 때는 Swiper가 클릭을 막는다. */}
                {({ isActive }) => <ButtonBase component="div" disableRipple aria-label={`${banner.kind === 'promo' ? 'EatLog 연말 모임 준비' : banner.label} 자세히 보기`}
                  onClick={() => {
                    if (!isActive) { heroSwiper.current?.slideToLoop(index % customerHeroSlides.length); return; }
                    openHeroEvent(banner.kind === 'promo' ? 'year-end' : banner.id);
                    onPageChange('event');
                  }}
                  sx={{ display: 'block', position: 'relative', width: '100%', aspectRatio: '429 / 281', overflow: 'hidden', borderRadius: '10px', textAlign: 'left' }}>
                  {banner.kind === 'promo' ? <HeroPromoSlide isActive={isActive} /> : <>
                  <Box component="img" src={banner.src} loading={isActive ? 'eager' : 'lazy'} fetchPriority={isActive ? 'high' : 'low'} decoding="async" alt="" sx={{ display: 'block', width: '100%', height: '100%', objectFit: 'cover' }} />
                  <Box sx={{ position: 'absolute', inset: 0, zIndex: 2, display: 'flex', flexDirection: 'column', justifyContent: 'flex-end', px: 2, pt: 2, pb: 2.25, pointerEvents: 'none', color: 'common.white', background: 'linear-gradient(90deg, rgba(10,8,6,.55) 0%, rgba(10,8,6,.15) 60%, transparent 85%), linear-gradient(0deg, rgba(10,8,6,.6) 0%, transparent 60%)', textShadow: '0 1px 8px rgba(0,0,0,.3)' }}>
                    <Stack direction="row" alignItems="center" gap={0.75} sx={{ opacity: .9 }}><Box sx={{ width: 14, height: '1px', bgcolor: 'currentColor' }} /><Typography sx={{ fontSize: 11, fontWeight: 600, letterSpacing: '0.08em' }}>{banner.label}</Typography></Stack>
                    <Typography component={isActive ? 'h1' : 'p'} id={isActive ? 'customer-discovery-title' : undefined} sx={{ mt: 0.75, fontSize: 22, fontWeight: 700, letterSpacing: '-0.04em', lineHeight: 1.3, whiteSpace: 'pre-line', wordBreak: 'keep-all' }}>
                      {banner.title}
                    </Typography>
                    <Typography sx={{ mt: 0.75, fontSize: 12.5, fontWeight: 400, opacity: .82, letterSpacing: '-0.01em', wordBreak: 'keep-all' }}>
                      {banner.body}
                    </Typography>
                  </Box>
                  </>}
                </ButtonBase>}
              </SwiperSlide>)}
            </Swiper>
            <HeroCounter swiperRef={heroSwiper} />
          </Box>
        </Box>

        <HomeUpcoming items={upcoming} onStoreOpen={onStoreOpen} onSeeAll={openBookings} />
        <FoodCategorySection location={location} onStoreOpen={onStoreOpen} />

        <HomeReviewPrompt enabled={Boolean(user)} onStoreOpen={onStoreOpen} onSeeAll={() => onPageChange('history' as CustomerPage)} />

        <NearbyRestaurants location={location} onStoreOpen={onStoreOpen} />

        <PriceRangeSection location={location} onStoreOpen={onStoreOpen} />
      </Box>

      <CustomerBottomNav page="home" onNavigate={(next) => onPageChange((next === 'ai' && !user ? 'login' : next) as CustomerPage)} />
    </Box>
  );
}

// GET /customer/discovery/stores 응답. 사진이 없는 매장은 기존 자리표시를 사용한다.
type NearbyStore = { id: string; name: string; address: string; neighborhood?: string | null; category?: string | null; rating?: number | null; review_count?: number | null; thumbnail_url?: string | null };

function NearbyStoreCard({ store, onOpen }: { store: NearbyStore; onOpen: (id: string) => void }) {
  const area = store.neighborhood || store.address;
  const subtitle = [area, store.category].filter(Boolean).join(' · ');
  const hasRating = typeof store.rating === 'number';
  return <Box component="article">
    <ButtonBase onClick={() => onOpen(store.id)} aria-label={`${store.name} 매장 보기`} sx={{ display: 'block', width: '100%', textAlign: 'left', borderRadius: '15px' }}>
      <Box sx={{ width: '95%', aspectRatio: '1 / 1', borderRadius: '15px', overflow: 'hidden', bgcolor: customerColors.secondaryBackground, display: 'grid', placeItems: 'center' }}>
        {store.thumbnail_url ? <Box component="img" decoding="async" loading="lazy" src={`/api${store.thumbnail_url}`} alt="" sx={{ width: '100%', height: '100%', objectFit: 'cover' }} /> : <Typography aria-hidden sx={{ fontSize: 44 }}>🍽️</Typography>}
      </Box>
      <Typography variant="body2" fontWeight={800} noWrap sx={{ mt: 1 }}>{store.name}</Typography>
      {subtitle && <Typography variant="caption" color="text.secondary" noWrap component="p" sx={{ mt: .25 }}>{subtitle}</Typography>}
      {hasRating && <Stack direction="row" alignItems="center" gap={.4} sx={{ mt: .5 }}>
        <Typography aria-hidden sx={{ color: '#F5B400', fontSize: 15, lineHeight: 1 }}>★</Typography>
        <Typography variant="body2" fontWeight={800} sx={{ lineHeight: 1 }}><Box component="span" sx={visuallyHidden}>별점 </Box>{store.rating!.toFixed(1)}</Typography>
        {typeof store.review_count === 'number' && <Typography variant="caption" color="text.secondary" sx={{ lineHeight: 1 }}>({store.review_count.toLocaleString('ko-KR')}<Box component="span" sx={visuallyHidden}>개 리뷰</Box>)</Typography>}
      </Stack>}
    </ButtonBase>
  </Box>;
}

const visuallyHidden = { position: 'absolute', width: 1, height: 1, p: 0, m: -1, overflow: 'hidden', clip: 'rect(0 0 0 0)', whiteSpace: 'nowrap', border: 0 } as const;
const nearbyCityLandmarks = [
  ['수원', 'suwon'],
  ['서울', 'seoul'],
  ['부산', 'busan'],
  ['대전', 'daejeon'],
  ['충주', 'chungju'],
] as const;

function NearbyRestaurants({ location, onStoreOpen }: { location: CustomerDiscoveryLocation | null; onStoreOpen: (id: string) => void }) {
  const [stores, setStores] = React.useState<NearbyStore[]>([]);
  const [loading, setLoading] = React.useState(false);
  const [error, setError] = React.useState('');
  const [showLocationInfo, setShowLocationInfo] = React.useState(false);
  const locationInfoButton = React.useRef<HTMLDivElement | null>(null);
  // 안내 말풍선이 열려 있으면 ⓘ 아이콘 밖을 누르거나 Esc를 눌렀을 때 닫는다.
  React.useEffect(() => {
    if (!showLocationInfo) return;
    const closeOutside = (event: PointerEvent) => {
      if (!locationInfoButton.current?.contains(event.target as Node)) setShowLocationInfo(false);
    };
    const closeOnEscape = (event: KeyboardEvent) => { if (event.key === 'Escape') setShowLocationInfo(false); };
    document.addEventListener('pointerdown', closeOutside);
    document.addEventListener('keydown', closeOnEscape);
    return () => {
      document.removeEventListener('pointerdown', closeOutside);
      document.removeEventListener('keydown', closeOnEscape);
    };
  }, [showLocationInfo]);
  const locationKey = location && ('region' in location ? `region:${location.region}` : `geo:${location.latitude},${location.longitude}`);
  React.useEffect(() => {
    if (!location) { setStores([]); setError(''); setLoading(false); return; }
    const controller = new AbortController();
    const params = new URLSearchParams();
    if ('region' in location) params.set('region', location.region);
    else { params.set('latitude', String(location.latitude)); params.set('longitude', String(location.longitude)); }
    setStores([]); setLoading(true); setError('');
    fetch(`/api/customer/discovery/stores?${params.toString()}`, { credentials: 'include', signal: controller.signal })
      .then(async (response) => {
        const body = await response.json().catch(() => null);
        if (!response.ok) throw new Error('주변 매장을 불러오지 못했어요.');
        return body as NearbyStore[];
      })
      .then((items) => { if (!controller.signal.aborted) setStores(items); })
      .catch((cause: unknown) => { if (!controller.signal.aborted) setError(cause instanceof Error ? cause.message : '주변 매장을 불러오지 못했어요.'); })
      .finally(() => { if (!controller.signal.aborted) setLoading(false); });
    return () => controller.abort();
  }, [locationKey]);

  const label = location && 'region' in location ? location.region : '내 주변';
  const region = label.trim().replace(/^경기도\s+|^충청북도\s+|^경기\s+|^충북\s+/, '');
  const landmark = nearbyCityLandmarks.find(([city]) => region.startsWith(city))?.[1] ?? 'city';
  return <Box component="section" aria-labelledby="nearby-restaurants-title" sx={{ mt: 6, containerType: 'inline-size', containerName: 'nearby-header' }}>
    <Box sx={{
      display: 'grid', gridTemplateColumns: 'max-content minmax(0, 1fr)',
      gridTemplateRows: '1fr 1fr', rowGap: 0.25, ml: -2, pl: 2, py: 1.5, mb: 0.25,
      background: 'radial-gradient(ellipse 70% 54% at 82% 55%, #edf3fa 0%, #f5f8fc 50%, transparent 100%)',
      '@container nearby-header (max-width: 430px)': { gridTemplateColumns: 'minmax(0, 1fr)', gridTemplateRows: 'auto auto auto' },
    }}>
      <Box sx={{ gridColumn: 1, gridRow: 1, alignSelf: 'end', minWidth: 0, width: 0, minInlineSize: '100%' }}>
        {/* 말풍선 본체는 제목 줄(Stack) 기준으로 왼쪽을 맞춰 화면 밖으로 나가지 않게 하고, 꼬리만 ⓘ 아이콘 위에 둔다. */}
        <Stack direction="row" alignItems="center" gap={.25} sx={{ position: 'relative' }}>
          <Box component="span" aria-hidden="true" sx={{ display: 'inline-flex', flexShrink: 0, color: customerColors.navy, mr: 0.25 }}>
            <svg width="20" height="20" viewBox="0 0 24 24" aria-hidden="true"><path fill="currentColor" fillRule="evenodd" d="M12 1.75a8.25 8.25 0 0 0-8.25 8.25c0 5.32 8.25 12.25 8.25 12.25s8.25-6.93 8.25-12.25A8.25 8.25 0 0 0 12 1.75Zm0 11.5a3.25 3.25 0 1 0 0-6.5 3.25 3.25 0 0 0 0 6.5Z" /></svg>
          </Box>
          <Typography id="nearby-restaurants-title" variant="subtitle1" fontWeight={800} sx={{ color: customerColors.navy, wordBreak: 'keep-all' }}>{label} 지금 갈 수 있는 맛집</Typography>
          <Box ref={locationInfoButton} sx={{ position: 'relative', flexShrink: 0 }}>
            <IconButton size="small" aria-label="위치별 매장 안내" aria-expanded={showLocationInfo} onClick={() => setShowLocationInfo((open) => !open)} sx={{ width: 26, height: 26, pl: 0, color: customerColors.secondaryText }}>
              <svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="9" /><path d="M12 11v5m0-8h.01" /></svg>
            </IconButton>
            {showLocationInfo && <Box aria-hidden sx={{ position: 'absolute', zIndex: 6, left: '50%', bottom: 'calc(100% + 4px)', width: 8, height: 8, bgcolor: customerColors.navy, transform: 'translateX(-50%) rotate(45deg)' }} />}
          </Box>
          {showLocationInfo && <Paper role="note" sx={{ position: 'absolute', zIndex: 5, left: 0, bottom: 'calc(100% + 7px)', width: 'max-content', maxWidth: 'min(280px, calc(100% - 16px))', px: 1.25, py: .9, borderRadius: 1.75, bgcolor: customerColors.navy, color: '#fff', boxShadow: '0 4px 14px rgba(16,40,65,.18)' }}>
            <Typography variant="caption" sx={{ display: 'block', lineHeight: 1.5 }}>상단 위치 버튼에서 지역이나 현재 위치를 선택하면 가까운 매장을 보여드려요.</Typography>
          </Paper>}
        </Stack>
      </Box>
      <Box component="img" src={`/images/city-landmarks/${landmark}.png`} alt="" loading="lazy" decoding="async" sx={{
        display: 'block', gridColumn: 2, gridRow: '1 / 3', alignSelf: 'center', justifySelf: 'center', width: '100%', maxWidth: 180, height: 62,
        objectFit: 'contain', objectPosition: 'center', opacity: 0.92,
        maskImage: 'linear-gradient(to bottom, #000 87%, transparent 100%)',
        '@container nearby-header (max-width: 430px)': { gridColumn: 1, gridRow: 3, justifySelf: 'end', width: 180, maxWidth: '65%', height: 52 },
      }} />
      <Typography variant="caption" color="text.secondary" display="block" sx={{
        gridColumn: 1, gridRow: 2, alignSelf: 'start', pl: 3, whiteSpace: 'nowrap',
        '@container nearby-header (max-width: 290px)': { pl: 0 },
      }}>선택한 위치에서 가까운 매장을 한눈에 둘러보세요.</Typography>
    </Box>
    {location && loading && stores.length === 0 ? <Box role="status" sx={{ minHeight: 150, display: 'grid', placeItems: 'center' }}><Stack direction="row" spacing={1} alignItems="center"><CircularProgress size={18} /><Typography variant="body2" color="text.secondary">{label} 주변을 찾고 있어요.</Typography></Stack></Box>
      : error ? <Alert severity="error" sx={{ mr: 2, borderRadius: 2 }}>{error}</Alert>
        : location && stores.length === 0 ? <Typography variant="caption" color="text.secondary" sx={{ display: 'block', mt: .35 }}>이 위치에 공개된 매장이 아직 없어요.</Typography>
          : location && <Box sx={{ overflow: 'hidden', touchAction: 'pan-y' }} aria-label="주변 매장 슬라이드">
            <Swiper slidesPerView="auto" slidesPerGroup={1} spaceBetween={3} grabCursor aria-label={`${label} 주변 매장`} style={{ paddingBottom: 4 }}>
              {stores.slice(0, 12).map((store) => <SwiperSlide key={store.id} style={{ width: 128, height: 'auto' }}>
                <NearbyStoreCard store={store} onOpen={onStoreOpen} />
              </SwiperSlide>)}
            </Swiper>
          </Box>}
  </Box>;
}


function LoginPage({ onAuthenticated }: { onAuthenticated: () => Promise<void> }) {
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
    const buttonStyle = {
      minHeight: { xs: 55, sm: 72 }, borderRadius: { xs: '11px', sm: '14px' },
      px: 6, fontSize: { xs: 16, sm: 23 }, fontWeight: 800, position: 'relative',
    } as const;
    const providerIcon = { position: 'absolute', left: { xs: 14, sm: 22 }, width: { xs: 23, sm: 32 }, height: { xs: 23, sm: 32 } } as const;
    const utilityStyle = { color: '#536477', fontSize: { xs: 14, sm: 18 }, py: 1, px: 1.5 } as const;
    return (
      <Box component="main" sx={{
        '--ticket-surround': '#f2f4f6', bgcolor: 'var(--ticket-surround)', minHeight: '100dvh',
        display: 'flex', px: 2, py: 1.5
      }}>
        <Box component="section" aria-labelledby="eatlog-login-title" sx={{
          width: '100%', maxWidth: 644, m: 'auto',
          bgcolor: '#fff', borderRadius: { xs: '24px', sm: '34px' }, overflow: 'hidden', textAlign: 'center', color: '#102841',
          zoom: 0.8,
          '@media (min-width: 600px) and (max-height: 800px)': { zoom: 0.74 },
          '@media (min-width: 600px) and (max-height: 720px)': { zoom: 0.68 },
          '@media (min-width: 600px) and (max-height: 680px)': { zoom: 0.62 },
          '@media (min-width: 600px) and (max-height: 620px)': { zoom: 0.6 },
          '& .Mui-focusVisible': { outline: '2px solid #102841', outlineOffset: '-3px' }
        }}>
          <Box sx={{ px: 2.5, pt: { xs: 2.75, sm: 5.25 }, pb: { xs: 4, sm: 7.5 } }}>
            <Box component="img" src="/images/eatlog-logo.png" width={2159} height={728} alt="EatLog"
              sx={{ display: 'block', width: { xs: 247, sm: 368 }, maxWidth: '100%', height: 'auto', mx: 'auto', mb: { xs: 2.5, sm: 5.5 } }} />
            <Typography id="eatlog-login-title" component="h1" sx={{ fontSize: { xs: 28, sm: 44 }, lineHeight: 1.2, fontWeight: 850 }}>당신의 다음 맛집은?</Typography>
            <Typography sx={{ mt: 1.25, color: '#536477', fontSize: { xs: 15, sm: 20 } }}>맛집 찾기부터 예약까지, EatLog</Typography>
          </Box>

          <Box aria-hidden="true" sx={{
            '--ticket-notch': { xs: '28px', sm: '40px' }, position: 'relative', height: '1px',
            '&::before, &::after': {
              content: '""', position: 'absolute', top: '50%', width: 'var(--ticket-notch)', height: 'var(--ticket-notch)',
              bgcolor: 'var(--ticket-surround)', borderRadius: '50%'
            },
            '&::before': { left: 0, transform: 'translate(-50%, -50%)' },
            '&::after': { right: 0, transform: 'translate(50%, -50%)' }
          }}>
            <Box sx={{ mx: { xs: '20px', sm: '28px' }, height: '1px', background: 'repeating-linear-gradient(to right, #c7beb1 0 9px, transparent 9px 16px)' }} />
          </Box>

          <Box sx={{ px: { xs: 2.75, sm: 5.5 }, pt: { xs: 3.5, sm: 5.75 }, pb: { xs: 3.5, sm: 8 } }}>
            <Typography component="h2" sx={{ fontSize: { xs: 24, sm: 34 }, fontWeight: 850, lineHeight: 1.25 }}>간편 로그인</Typography>
            <Typography sx={{ mt: { xs: 1, sm: 1.5 }, mb: { xs: 2.5, sm: 4 }, color: '#536477', fontSize: { xs: 15, sm: 20 } }}>자주 사용하는 계정으로 시작하세요.</Typography>
            <Stack spacing={{ xs: 1.25, sm: 2.25 }}>
              <Button fullWidth onClick={() => socialLogin('kakao')} sx={{ ...buttonStyle, bgcolor: '#fee500', color: '#211700', '&:hover': { bgcolor: '#f4dc00' } }}>
                <Box component="img" src="/images/kakao-talk.svg" alt="" draggable={false} sx={providerIcon} />카카오로 시작하기
              </Button>
              <Button fullWidth onClick={() => socialLogin('naver')} sx={{ ...buttonStyle, bgcolor: '#03c75a', color: '#fff', '&:hover': { bgcolor: '#02b350' } }}>
                <Box component="span" aria-hidden="true" sx={{ ...providerIcon, display: 'grid', placeItems: 'center', fontFamily: 'Arial, sans-serif', fontSize: { xs: 23, sm: 32 }, fontWeight: 900, lineHeight: 1 }}>N</Box>네이버로 시작하기
              </Button>
              <Button fullWidth onClick={() => socialLogin('google')} sx={{ ...buttonStyle, bgcolor: '#fff', color: '#202124', border: '1px solid #d6dde5', '&:hover': { bgcolor: '#f7f8f8' } }}>
                <Box component="img" src="/images/google-g.svg" alt="" draggable={false} sx={providerIcon} />구글로 시작하기
              </Button>
            </Stack>
            <Stack direction="row" alignItems="center" justifyContent="center"
              sx={{
                mt: { xs: 2, sm: 3.75 }, pt: { xs: 1.5, sm: 4.25 }, borderTop: '1px solid #dcd4c7',
                '& > button': { flex: '0 1 45%' }
              }}>
              {import.meta.env.DEV && <>
                <Button onClick={openPhoneLogin} sx={utilityStyle}>기존 로컬 계정 이전</Button>
                <Box aria-hidden="true" sx={{ width: '1px', height: 24, bgcolor: '#d0cbc4', flexShrink: 0 }} />
              </>}
              <Button onClick={() => setMessage('고객센터는 서비스 준비 중입니다.')} sx={utilityStyle}>고객센터</Button>
            </Stack>
            {message && <Alert severity="info" sx={{ mt: 1, textAlign: 'left' }}>{message}</Alert>}
          </Box>
        </Box>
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

export function CustomerPages({ page, onPageChange, onAiStoreNavigate, onAuthenticated, user, stores, onEnterStore, onSelectStore, onRegisterStore, onLogout }: { page: CustomerPage; onPageChange: (page: CustomerPage) => void; onAiStoreNavigate: (id: string, page: 'detail' | 'reservation') => void; onAuthenticated: () => Promise<void>; user: CurrentUser | null; stores: StoreAccess[]; onEnterStore: () => Promise<void>; onSelectStore: (storeId: string) => Promise<void>; onRegisterStore: (name: string, address: string, key: string) => Promise<void>; onLogout: () => Promise<void> }) {
  const [notice, setNotice] = React.useState<{ message: string; severity: 'info' | 'warning' | 'error' } | null>(null);
  const [searchQuery, setSearchQuery] = React.useState('');
  const [location, setLocation] = React.useState<CustomerDiscoveryLocation | null>({ region: '수원' });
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
    if (page !== 'home') navigate('search');
  };
  const locateNearby = () => {
    if (!navigator.geolocation) { setNotice({ message: '이 브라우저에서는 현재 위치를 확인할 수 없어요. 지역을 직접 선택해 주세요.', severity: 'error' }); return; }
    navigator.geolocation.getCurrentPosition(
      ({ coords }) => { setLocation({ latitude: coords.latitude, longitude: coords.longitude }); },
      () => setNotice({ message: '현재 위치를 확인하지 못했어요. 위치 권한을 확인하거나 지역을 직접 선택해 주세요.', severity: 'error' }),
      { enableHighAccuracy: false, maximumAge: 60_000, timeout: 10_000 },
    );
  };
  const simplePages = ['home', 'login', 'signup'];
  const workPage = page as WorkPage;
  return (
    <>
      {page === 'home' && <HomePage onPageChange={navigate} onSearch={(query) => { setSearchQuery(query); onPageChange('search'); }} onChooseRegion={openRegionDialog} onLocate={locateNearby} onStoreOpen={(id) => onAiStoreNavigate(id, 'detail')} location={location} user={user} />}
      {page === 'login' && <LoginPage onAuthenticated={onAuthenticated} />}
      {page === 'signup' && <SignupPage onPageChange={onPageChange} onAuthenticated={onAuthenticated} />}
      {!simplePages.includes(page) && <CustomerWorkPage page={workPage} initialSearchQuery={searchQuery} location={location} onChooseRegion={openRegionDialog} onNavigate={(next) => navigate(next as CustomerPage)} user={user} stores={stores} onEnterStore={onEnterStore} onSelectStore={onSelectStore} onRegisterStore={onRegisterStore} onLogout={onLogout} onAiStoreNavigate={onAiStoreNavigate} />}
      <Snackbar open={Boolean(notice)} autoHideDuration={2600} onClose={() => setNotice(null)}>
        <Alert severity={notice?.severity ?? 'warning'}>{notice?.message}</Alert>
      </Snackbar>
      <Dialog open={regionDialogOpen} onClose={() => setRegionDialogOpen(false)} fullWidth maxWidth="xs">
        <DialogTitle>지역 선택</DialogTitle>
        <DialogContent>
          <Typography variant="body2" color="text.secondary" sx={{ mb: 1.5 }}>입력한 지역명이 주소에 포함된 공개 매장을 찾아요.</Typography>
          <TextField autoFocus fullWidth label="시·군·구 또는 동" placeholder="예: 수원 팔달구" value={regionDraft} onChange={(event) => setRegionDraft(event.target.value)} onKeyDown={(event) => { if (event.key === 'Enter') chooseRegion(); }} />
        </DialogContent>
        <DialogActions sx={{ px: 3, pb: 2 }}>
          <Button onClick={() => setRegionDialogOpen(false)}>취소</Button>
          <Button variant="contained" onClick={chooseRegion} disabled={!regionDraft.trim()}>{page === 'home' ? '이 위치로 설정' : '이 지역 매장 보기'}</Button>
        </DialogActions>
      </Dialog>
    </>
  );
}

