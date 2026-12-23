import React from 'react';
import { Alert, Box, Button, ButtonBase, Chip, CircularProgress, Dialog, DialogContent, DialogTitle, Paper, Stack, TextField, Typography } from '@mui/material';
import { Swiper, SwiperSlide } from 'swiper/react';
import type { Swiper as SwiperInstance } from 'swiper';
import 'swiper/css';
import { customerColors } from './theme';
import { CustomerReviewList } from './customer-review-list';
import { StoreInterestHeart, StoreInterestToast, useStoreInterest } from './customer-store-interest';
import { StoreShareButton } from './customer-store-share';
import { rememberRecentStore } from './customer-recent-stores';

// C04 매장 상세 + C12 고객 불편 접수(화면 표기: 불편접수, API: complaints).
// API에 없는 값(지하철 거리, 가격대, 전화, 태그, 저장 수, AI 요약 등)은 화면에 지어내지 않는다.

type Period = { kind: string; starts_at: string; ends_at: string; crosses_midnight: boolean };
export type CustomerStoreDetailData = {
  is_demo?: boolean;
  visit_purposes?: string[];
  id: string; name: string; address: string; introduction?: string | null; timezone: string; image_urls?: string[];
  // 백엔드 요청 중인 필드. false일 때만 막고, 아직 오지 않으면(undefined) 기존처럼 열어 둔다.
  reservation_enabled?: boolean; reservation_policy_ready?: boolean; waitlist_enabled?: boolean;
  menu: { id: string; name: string; description: string | null; price: string; currency: string; image_url: string | null; is_representative?: boolean; is_best?: boolean; menu_kind?: string; menu_group?: string }[];
  weekly_hours: (Period & { weekday: number })[];
  hours_exceptions: { service_date: string; is_closed: boolean | null; periods: Period[] }[];
};
type PublicReview = { id: string; rating: number; media: { asset_id: string; kind: string }[] };
type ComplaintSummary = { id: string; store_id: string; subject: string; status: string; resolved_at: string | null; created_at: string };
type ComplaintDetail = ComplaintSummary & { body: string; public_replies: { id: string; body: string; published_at: string }[] };

const weekdays = ['월', '화', '수', '목', '금', '토', '일'];
const tabs = [
  { key: 'home', label: '홈' }, { key: 'complaint', label: '불편접수' }, { key: 'menu', label: '메뉴' },
  { key: 'photo', label: '사진' }, { key: 'review', label: '리뷰' }, { key: 'info', label: '매장정보' },
] as const;
type TabKey = typeof tabs[number]['key'];
const complaintErrors: Record<string, string> = {
  AUTH_REQUIRED: '로그인 후 불편 사항을 접수할 수 있어요.',
  SUBJECT_REQUIRED: '제목을 입력해 주세요.',
  BODY_REQUIRED: '내용을 입력해 주세요.',
  STORE_NOT_FOUND: '공개된 매장이 아니어서 접수할 수 없어요.',
  COMPLAINT_REQUEST_KEY_CONFLICT: '이미 같은 요청이 접수되었어요. 내역을 확인해 주세요.',
};

// 전역 규칙(main.tsx)이 hover 시 버튼의 background-image를 지우므로, 그라데이션은 가상 요소에 둔다.
const softNavyButton = {
  position: 'relative', isolation: 'isolate', overflow: 'hidden', color: '#fff', backgroundColor: customerColors.navy,
  '&::before': { content: '""', position: 'absolute', inset: 0, zIndex: -1, backgroundImage: 'linear-gradient(135deg, #2A4A6E 0%, #102841 100%)' },
  '&&:hover, &&:active': { backgroundColor: customerColors.navy },
  '&.Mui-disabled': { color: '#fff', opacity: 0.45 },
} as const;

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`/api${path}`, { ...init, credentials: 'include', headers: { 'Content-Type': 'application/json', ...init?.headers } });
  const body = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(body?.error?.code || body?.detail?.code || body?.detail || `HTTP ${response.status}`);
  return body as T;
}

const hm = (value: string) => value.slice(0, 5);
const periodText = (p: Period) => `${hm(p.starts_at)} ~ ${hm(p.ends_at)}${p.crosses_midnight ? ' (+1일)' : ''}`;
const priceText = (price: string, currency: string) => `${Number(price).toLocaleString('ko-KR')}${currency === 'KRW' ? '원' : ` ${currency}`}`;

function todayIn(timezone: string) {
  const now = new Date();
  const date = now.toLocaleDateString('en-CA', { timeZone: timezone });
  const short = now.toLocaleDateString('en-US', { timeZone: timezone, weekday: 'short' });
  const weekday = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'].indexOf(short);
  return { date, weekday, label: `${date.slice(5).replace('-', '/')} (${weekdays[weekday]})` };
}

function todayHours(detail: CustomerStoreDetailData) {
  const today = todayIn(detail.timezone || 'Asia/Seoul');
  const exception = detail.hours_exceptions.find((item) => item.service_date === today.date);
  const periods = exception ? (exception.is_closed ? [] : exception.periods) : detail.weekly_hours.filter((item) => item.weekday === today.weekday);
  const opens = periods.filter((item) => item.kind === 'open');
  return { label: today.label, text: opens.length ? opens.map(periodText).join(', ') : '휴무', changed: Boolean(exception) };
}

// 매장이 CRM에서 발행한 예약·웨이팅 정책(GET /customer/stores/{id}/booking-policy). 예약을 받지 않는 매장은 404라 안내를 숨긴다.
type BookingPolicy = { reservation_duration_minutes: number; reservation_interval_minutes: number; reservation_grace_minutes: number; waitlist_call_grace_minutes: number };

function policyLines(policy: BookingPolicy, mode: 'reservation' | 'waiting') {
  if (mode === 'waiting') return policy.waitlist_call_grace_minutes > 0 ? [`호출 후 ${policy.waitlist_call_grace_minutes}분 안에 입장하지 않으면 웨이팅이 취소돼요`] : [];
  return [
    `한 번 예약하면 ${policy.reservation_duration_minutes}분 동안 이용할 수 있어요`,
    `예약 시간은 ${policy.reservation_interval_minutes}분 단위로 고를 수 있어요`,
    ...(policy.reservation_grace_minutes > 0 ? [`예약 시간에서 ${policy.reservation_grace_minutes}분이 지나면 자리가 보장되지 않을 수 있어요`] : []),
  ];
}

function SectionTitle({ children }: { children: React.ReactNode }) {
  return <Typography fontWeight={800} sx={{ fontSize: 17, letterSpacing: '-0.02em', mb: 1.25 }}>{children}</Typography>;
}

export function CustomerStoreDetail({ detail, loading, fallbackName, fallbackAddress, waitlistParty, onWaitlistPartyChange, waitlistAvailable, waitlistReason, waitlistChecking, waitlistCheckError, onWaitlistRetry, onReserve, onWaiting, onInterestSettings }: {
  detail: CustomerStoreDetailData | null; loading: boolean; fallbackName: string; fallbackAddress: string;
  waitlistParty: number; onWaitlistPartyChange: (value: number) => void; waitlistAvailable: boolean; waitlistReason: string | null;
  waitlistChecking: boolean; waitlistCheckError: boolean; onWaitlistRetry: () => void;
  onReserve: () => void; onWaiting: () => void; onInterestSettings?: () => void;
}) {
  const [tab, setTab] = React.useState<TabKey>('home');
  const [mode, setMode] = React.useState<'reservation' | 'waiting'>('reservation');
  const [reviews, setReviews] = React.useState<PublicReview[] | null>(null);
  const [heroIndex, setHeroIndex] = React.useState(0);
  const [gallery, setGallery] = React.useState<{ sources: string[]; index: number } | null>(null);
  const [galleryIndex, setGalleryIndex] = React.useState(0);
  const gallerySwiper = React.useRef<SwiperInstance | null>(null);
  const [policy, setPolicy] = React.useState<BookingPolicy | null>(null);

  // 실제 등록 매장 상세를 열면 최근 본 매장에 남긴다(이 기기에만 저장).
  React.useEffect(() => {
    if (!detail || detail.is_demo) return;
    rememberRecentStore({ id: detail.id, name: detail.name, address: detail.address, image_url: detail.image_urls?.[0] ?? null });
  }, [detail?.id]);

  React.useEffect(() => {
    if (!detail) return;
    const controller = new AbortController();
    setPolicy(null);
    void fetch(`/api/customer/stores/${encodeURIComponent(detail.id)}/booking-policy`, { signal: controller.signal })
      .then((response) => response.ok ? response.json() as Promise<BookingPolicy> : null)
      .then((value) => { if (!controller.signal.aborted) setPolicy(value); })
      .catch(() => { if (!controller.signal.aborted) setPolicy(null); });
    return () => controller.abort();
  }, [detail?.id]);
  const setupMissing = detail?.reservation_policy_ready === false;
  const walkInOnly = !setupMissing && detail?.reservation_enabled === false;
  const reservationBlocked = !detail || setupMissing || walkInOnly;
  const guide = policy && !(mode === 'reservation' && reservationBlocked) ? policyLines(policy, mode) : [];

  React.useEffect(() => {
    if (!detail) return;
    const controller = new AbortController();
    setReviews(null);
    void fetch(`/api/customer/stores/${encodeURIComponent(detail.id)}/reviews`, { signal: controller.signal })
      .then((response) => response.ok ? response.json() as Promise<PublicReview[]> : [])
      .then((rows) => { if (!controller.signal.aborted) setReviews(rows); })
      .catch(() => { if (!controller.signal.aborted) setReviews([]); });
    return () => controller.abort();
  }, [detail?.id]);

  const reviewCount = reviews?.length ?? 0;
  const rating = reviewCount ? reviews!.reduce((sum, item) => sum + item.rating, 0) / reviewCount : null;
  const reviewPhotos = (reviews ?? []).flatMap((item) => item.media.filter((media) => media.kind === 'visit_photo').map((media) => media.asset_id));
  const storeImages = (detail?.image_urls ?? []).map((url) => `/api${url}`);
  const menuImages = (detail?.menu ?? []).filter((item) => item.image_url).map((item) => `/api${item.image_url}`);
  const heroImages = Array.from(new Set([...storeImages, ...menuImages])).slice(0, 10);
  const openGallery = (sources: string[], index: number) => {
    setGalleryIndex(index);
    setGallery({ sources, index });
  };
  const photoCount = storeImages.length + reviewPhotos.length;
  const hours = detail ? todayHours(detail) : null;
  const name = detail?.name ?? fallbackName;
  const waitlistOff = detail?.waitlist_enabled === false;
  const waitlistUnavailable = waitlistOff || !waitlistAvailable;
  const waitlistNotice = waitlistOff ? '이 매장은 현재 웨이팅을 운영하지 않아요.' : waitlistChecking ? '웨이팅 가능 여부를 확인하고 있어요.' : waitlistCheckError ? '웨이팅 가능 여부를 확인하지 못했어요.' : waitlistReason;
  const interest = useStoreInterest(detail?.id, onInterestSettings);
  const disabledButton = { '&.Mui-disabled': { bgcolor: customerColors.secondaryBackground, color: customerColors.disabledText, borderColor: customerColors.border } };

  return <Box sx={{ mx: -2, mt: '-12px', pb: 4 }}>
    {/* 상단 이미지 */}
    <Box sx={{ position: 'relative', height: 240, bgcolor: customerColors.benefitBackground }}>
      {heroImages.length ? <>
        <Swiper key={detail?.id} slidesPerView={1} allowTouchMove={heroImages.length > 1} grabCursor={heroImages.length > 1} onSlideChange={(swiper) => setHeroIndex(swiper.activeIndex)} onSwiper={() => setHeroIndex(0)} style={{ height: '100%' }} aria-label={`${name} 사진`}>
          {heroImages.map((src, index) => <SwiperSlide key={src}>
            <ButtonBase aria-label={`${name} 사진 ${index + 1} 확대`} onClick={() => openGallery(heroImages, index)} sx={{ width: '100%', height: '100%', cursor: 'zoom-in' }}>
              <Box component="img" src={src} alt={`${name} 사진 ${index + 1}`} loading={index === 0 ? 'eager' : 'lazy'} fetchPriority={index === 0 ? 'high' : 'auto'} decoding="async" draggable={false} sx={{ width: '100%', height: '100%', objectFit: 'cover', display: 'block' }} />
            </ButtonBase>
          </SwiperSlide>)}
        </Swiper>
        {heroImages.length > 1 && <Box aria-live="polite" sx={{ position: 'absolute', right: 12, bottom: 12, zIndex: 2, px: 1.1, py: 0.35, borderRadius: 999, bgcolor: 'rgba(16,40,65,0.55)', color: '#fff', fontSize: 12, fontWeight: 700, letterSpacing: '0.02em', pointerEvents: 'none' }}>{heroIndex + 1} / {heroImages.length}</Box>}
      </> : <Stack alignItems="center" justifyContent="center" sx={{ height: '100%', color: customerColors.benefitText }}>
        <Typography sx={{ fontSize: 44, fontWeight: 800, color: customerColors.benefit, opacity: 0.45 }}>{name.slice(0, 1)}</Typography>
        <Typography variant="caption">등록된 매장 사진이 없어요</Typography>
      </Stack>}
    </Box>

    {/* 기본 정보 */}
    <Box sx={{ px: 2, pt: 2.25, pb: 2 }}>
              <Stack direction="row" alignItems="flex-start" gap={1}>
        <Typography component="h1" fontWeight={800} sx={{ flex: 1, minWidth: 0, fontSize: 22, letterSpacing: '-0.03em' }}>{name}</Typography>
        {/* 상세 API로 받은 매장(=EatLog 등록·공개)에만 관심 하트. 데모·카카오 매장은 상세 데이터가 없어 표시되지 않는다. */}
        {/* 공유는 실제 등록 매장만. 데모 매장은 받은 사람이 같은 매장을 열 수 없다. */}
        {detail && <Stack direction="row" sx={{ mt: -0.75, mr: -1 }}>
          {!detail.is_demo && <StoreShareButton storeId={detail.id} storeName={detail.name} />}
          <StoreInterestHeart state={interest} storeName={detail.name} />
        </Stack>}
      </Stack>
      <Stack direction="row" alignItems="center" flexWrap="wrap" sx={{ mt: 0.75, columnGap: 0.75, fontSize: 14 }}>
        {rating !== null ? <>
          <Typography component="span" sx={{ color: customerColors.benefit, fontWeight: 800, fontSize: 14 }}>★ {rating.toFixed(1)}</Typography>
          {/* 글꼴은 별점과 같은 Typography로 맞추고, 화살표는 문자(›) 대신 SVG로 글자 높이 가운데에 둔다. */}
          <ButtonBase onClick={() => setTab('review')} sx={{ gap: 0.25, color: customerColors.secondaryText, borderRadius: 1 }}>
            <Typography component="span" sx={{ fontSize: 14, fontWeight: 500, lineHeight: 1, color: 'inherit' }}>리뷰 {reviewCount.toLocaleString('ko-KR')}개</Typography>
            <Box component="svg" aria-hidden viewBox="0 0 16 16" sx={{ width: 13, height: 13, display: 'block', flexShrink: 0 }}>
              <path d="M6 3.5 10.5 8 6 12.5" fill="none" stroke="currentColor" strokeWidth={1.6} strokeLinecap="round" strokeLinejoin="round" />
            </Box>
          </ButtonBase>
        </> : <Typography component="span" sx={{ color: customerColors.secondaryText, fontSize: 14 }}>{reviews ? '아직 리뷰가 없어요' : '리뷰 확인 중…'}</Typography>}
      </Stack>
      <StoreInterestToast state={interest} />
      {!!detail?.visit_purposes?.length && <Stack direction="row" flexWrap="wrap" gap={.75} sx={{ mt: 1.25 }} aria-label="방문 목적">
        {detail.visit_purposes.map(purpose => <Box key={purpose} sx={{ bgcolor: customerColors.selected, px: 1, py: .5, borderRadius: 1.5, fontSize: 13 }}>{purpose}</Box>)}
      </Stack>}
      {detail?.introduction && <Typography sx={{ mt: 1.5, fontSize: 14, color: customerColors.text, whiteSpace: 'pre-wrap', lineHeight: 1.6 }}>{detail.introduction}</Typography>}
      <Stack spacing={0.75} sx={{ mt: 1.75, fontSize: 14 }}>
        <Stack direction="row" gap={1}><Typography sx={{ width: 20, flexShrink: 0, fontSize: 14 }} aria-hidden>📍</Typography><Typography sx={{ fontSize: 14 }}>{detail?.address ?? fallbackAddress}</Typography></Stack>
        {hours && <Stack direction="row" gap={1}><Typography sx={{ width: 20, flexShrink: 0, fontSize: 14 }} aria-hidden>🕑</Typography>
          <Typography sx={{ fontSize: 14 }}>{hours.label} · <Box component="span" sx={{ fontWeight: 700, color: hours.text === '휴무' ? customerColors.secondaryText : customerColors.navy }}>{hours.text}</Box>{hours.changed && <Box component="span" sx={{ color: customerColors.secondaryText }}> (변경된 영업일)</Box>}</Typography>
        </Stack>}
      </Stack>
    </Box>

    {/* 탭 */}
    <Box role="tablist" aria-label="매장 상세 메뉴" sx={{ position: 'sticky', top: 60, zIndex: 2, bgcolor: '#fff', display: 'grid', gridTemplateColumns: `repeat(${tabs.length}, minmax(0, 1fr))`, borderTop: `8px solid ${customerColors.secondaryBackground}`, borderBottom: `1px solid ${customerColors.border}` }}>
      {tabs.map((item) => {
        const count = item.key === 'photo' && photoCount ? photoCount : item.key === 'review' && reviewCount ? reviewCount : null;
        const active = tab === item.key;
        return <ButtonBase key={item.key} role="tab" aria-selected={active} onClick={() => setTab(item.key)} sx={{ minWidth: 0, justifyContent: 'center', py: 1.5, fontSize: 14, letterSpacing: '-0.02em', '@media (max-width: 380px)': { fontSize: 13, letterSpacing: '-0.04em' }, whiteSpace: 'nowrap', fontWeight: active ? 800 : 500, color: active ? customerColors.navy : customerColors.secondaryText, borderBottom: `2px solid ${active ? customerColors.navy : 'transparent'}`, mb: '-1px', transition: 'color .15s, border-color .15s' }}>
          {item.label}{count !== null && <Box component="span" sx={{ ml: 0.4, fontSize: 12, fontWeight: 600, color: customerColors.disabledText }}>{count.toLocaleString('ko-KR')}</Box>}
        </ButtonBase>;
      })}
    </Box>

    <Box role="tabpanel" sx={{ px: 2, pt: 2.5 }}>
      {loading && !detail && <Stack direction="row" spacing={1} alignItems="center" role="status"><CircularProgress size={18} /><Typography variant="body2" color="text.secondary">매장 정보를 불러오고 있어요.</Typography></Stack>}

      {tab === 'home' && <>
        <Box sx={{ display: 'grid', gridTemplateColumns: '1fr 1fr', p: 0.5, borderRadius: 2.5, bgcolor: customerColors.secondaryBackground }}>
          {(['reservation', 'waiting'] as const).map((key) => <ButtonBase key={key} onClick={() => setMode(key)} aria-pressed={mode === key} sx={{ py: 1.1, borderRadius: 2, fontSize: 15, fontWeight: 700, color: mode === key ? customerColors.navy : customerColors.secondaryText, bgcolor: mode === key ? '#fff' : 'transparent', boxShadow: mode === key ? '0 2px 8px rgba(16,40,65,0.08)' : 'none', transition: 'all .15s' }}>{key === 'reservation' ? '예약' : '웨이팅'}</ButtonBase>)}
        </Box>
        <Box sx={{ mt: 1.5, p: 2.25, borderRadius: 3, bgcolor: customerColors.secondaryBackground }}>
          {mode === 'reservation' && reservationBlocked ? <>
            <Typography fontWeight={800}>{walkInOnly ? '예약 없이 방문할 수 있어요' : '예약 정보를 확인해 주세요'}</Typography>
            <Typography variant="body2" color="text.secondary" sx={{ mt: 0.5 }}>
              {walkInOnly ? '방문 전 영업시간을 확인해 주세요. 혼잡할 때는 대기할 수 있어요.' : loading ? '예약 정보를 불러오고 있어요.' : '예약 가능 여부는 매장에 문의해 주세요.'}
            </Typography>
          </> : <>
          <Typography fontWeight={800}>{mode === 'reservation' ? '날짜·인원을 고르고 좌석을 선택해요' : waitlistUnavailable ? '지금은 웨이팅을 신청할 수 없어요' : '지금 대기 순서에 등록해요'}</Typography>
          <Typography variant="body2" color="text.secondary" sx={{ mt: 0.5 }}>{mode === 'reservation' ? '예약 가능한 시간과 테이블을 실시간으로 확인합니다.' : waitlistNotice || '인원을 입력하면 현재 대기 팀 수와 함께 접수됩니다.'}</Typography>
          {mode === 'waiting' && <TextField fullWidth size="small" label="방문 인원" type="number" value={waitlistParty} onChange={(event) => onWaitlistPartyChange(Number(event.target.value))} inputProps={{ min: 1, max: 100 }} sx={{ mt: 1.5 }} />}
          {mode === 'waiting' && waitlistCheckError && <Button size="small" onClick={onWaitlistRetry} sx={{ mt: 0.5 }}>다시 확인</Button>}
          <Button fullWidth disableElevation disabled={mode === 'waiting' && waitlistUnavailable} onClick={mode === 'reservation' ? onReserve : onWaiting} sx={{ ...disabledButton, mt: 1.75, minHeight: 46, borderRadius: 2.5, fontWeight: 700, color: customerColors.navy, bgcolor: '#fff', border: `1px solid ${customerColors.selected}`, '&&:hover, &&:active': { bgcolor: '#fff' } }}>{mode === 'reservation' ? '예약 가능한 시간 찾기' : waitlistUnavailable ? '웨이팅 신청 불가' : '웨이팅 신청하러 가기'}</Button>
          </>}
        </Box>
        {guide.length > 0 && <Box component="section" aria-label={mode === 'reservation' ? '예약 이용 안내' : '웨이팅 이용 안내'} sx={{ mt: 2, px: 0.5 }}>
          <Typography sx={{ fontSize: 13, fontWeight: 800, color: customerColors.text, mb: 0.5 }}>{mode === 'reservation' ? '예약 안내' : '웨이팅 안내'}</Typography>
          <Box component="ul" sx={{ m: 0, pl: 2, color: customerColors.secondaryText, '& li': { fontSize: 13, lineHeight: 1.6 } }}>
            {guide.map((line) => <li key={line}>{line}</li>)}
          </Box>
        </Box>}
      </>}

      {tab === 'complaint' && detail && <ComplaintPanel storeId={detail.id} />}

      {tab === 'menu' && detail && <>
        <SectionTitle>메뉴 {detail.menu.length}</SectionTitle>
        {detail.menu.length ? <MenuList key={detail.id} items={detail.menu} onPhoto={(url) => openGallery(menuImages, menuImages.indexOf(url))} /> : <Typography variant="body2" color="text.secondary">등록된 메뉴가 없어요.</Typography>}
      </>}

      {tab === 'photo' && <>
        <SectionTitle>사진</SectionTitle>
        {photoCount === 0 ? <Typography variant="body2" color="text.secondary">아직 등록된 사진이 없어요.</Typography>
          : <Box sx={{ display: 'grid', gridTemplateColumns: 'repeat(3, 1fr)', gap: '3px', borderRadius: 2, overflow: 'hidden' }}>
            {storeImages.map((src, index) => <ButtonBase key={src} aria-label={`매장 사진 ${index + 1} 확대`} onClick={() => openGallery(storeImages, index)} sx={{ cursor: 'zoom-in' }}>
              <Box component="img" decoding="async" loading="lazy" src={src.replace(/\/full$/, '/thumb')} alt="매장 사진" sx={{ width: '100%', aspectRatio: '1', objectFit: 'cover', display: 'block' }} />
            </ButtonBase>)}
            {reviewPhotos.map((id) => <Box key={id} component="img" decoding="async" loading="lazy" src={`/api/review-images/${encodeURIComponent(id)}/thumb`} alt="방문 리뷰 사진" sx={{ width: '100%', aspectRatio: '1', objectFit: 'cover', display: 'block' }} />)}
          </Box>}
      </>}

      {tab === 'review' && detail && <Box sx={{ mt: -3 }}><CustomerReviewList storeId={detail.id} /></Box>}

      {tab === 'info' && detail && <>
        <SectionTitle>위치</SectionTitle>
        <Typography sx={{ fontSize: 14 }}>{detail.address}</Typography>
        <Box sx={{ mt: 3.5 }}><SectionTitle>영업시간</SectionTitle></Box>
        {weekdays.map((day, index) => {
          const periods = detail.weekly_hours.filter((item) => item.weekday === index);
          const opens = periods.filter((item) => item.kind === 'open');
          const breaks = periods.filter((item) => item.kind === 'break');
          const isToday = hours && todayIn(detail.timezone || 'Asia/Seoul').weekday === index;
          return <Stack key={day} direction="row" gap={1.5} sx={{ py: 0.9, borderBottom: `1px solid ${customerColors.border}`, fontSize: 14 }}>
            <Typography sx={{ width: 24, fontSize: 14, fontWeight: isToday ? 800 : 600, color: isToday ? customerColors.navy : customerColors.text }}>{day}</Typography>
            <Box><Typography sx={{ fontSize: 14 }}>{opens.length ? opens.map(periodText).join(', ') : '휴무'}</Typography>
              {breaks.length > 0 && <Typography sx={{ fontSize: 13, color: customerColors.secondaryText }}>브레이크타임 {breaks.map(periodText).join(', ')}</Typography>}</Box>
          </Stack>;
        })}
        {detail.hours_exceptions.length > 0 && <Box sx={{ mt: 2.5 }}>
          <Typography fontWeight={800} sx={{ fontSize: 15, mb: 0.75 }}>날짜별 변경</Typography>
          {detail.hours_exceptions.map((item) => <Typography key={item.service_date} sx={{ fontSize: 14, py: 0.4 }}>{item.service_date} · {item.is_closed ? '휴무' : item.periods.map(periodText).join(', ')}</Typography>)}
        </Box>}
      </>}
    </Box>

    {/* 하단 고정 예약 바 */}
    <Box sx={{ position: 'fixed', left: 0, right: 0, bottom: 'calc(64px + env(safe-area-inset-bottom))', zIndex: 3, display: 'flex', justifyContent: 'center', pointerEvents: 'none' }}>
      <Stack direction="row" gap={1} sx={{ width: '100%', maxWidth: 480, px: 2, py: 1.25, bgcolor: 'rgba(255,255,255,0.96)', backdropFilter: 'blur(8px)', borderTop: `1px solid ${customerColors.border}`, pointerEvents: 'auto' }}>
        <Button disableElevation disabled={waitlistUnavailable} aria-label={waitlistUnavailable ? `웨이팅 신청 불가: ${waitlistNotice || '신청 가능 여부 확인 중'}` : '웨이팅'} onClick={onWaiting} sx={{ ...disabledButton, minHeight: 50, minWidth: 104, flexShrink: 0, px: 2.5, whiteSpace: 'nowrap', borderRadius: 3, fontWeight: 700, color: customerColors.navy, bgcolor: customerColors.selected, '&&:hover, &&:active': { bgcolor: customerColors.selected } }}>웨이팅</Button>
        <Button fullWidth variant="contained" disableElevation disabled={reservationBlocked} onClick={onReserve} sx={{ minHeight: 50, borderRadius: 3, fontWeight: 800, fontSize: 16, ...softNavyButton, boxShadow: '0 4px 14px rgba(16,40,65,0.18)' }}>{walkInOnly ? '현장 방문' : '예약하기'}</Button>
      </Stack>
    </Box>
    <Box sx={{ height: 72 }} />
    <Dialog open={gallery !== null} onClose={() => setGallery(null)} fullWidth maxWidth="md" aria-labelledby="store-photo-title"
      onKeyDown={(event) => {
        if (event.key === 'ArrowLeft') gallerySwiper.current?.slidePrev();
        if (event.key === 'ArrowRight') gallerySwiper.current?.slideNext();
      }}>
      {gallery && <>
        <DialogTitle id="store-photo-title" sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 1 }}>
          {name} 사진 <Button onClick={() => setGallery(null)} autoFocus>닫기</Button>
        </DialogTitle>
        <DialogContent sx={{ px: { xs: 1, sm: 2 } }}>
          <Swiper initialSlide={gallery.index} onSwiper={(swiper) => { gallerySwiper.current = swiper; }}
            onSlideChange={(swiper) => setGalleryIndex(swiper.activeIndex)} allowTouchMove={gallery.sources.length > 1}>
            {gallery.sources.map((src, index) => <SwiperSlide key={`${src}:${index}`}>
              {Math.abs(index - galleryIndex) <= 1 && <Box component="img" decoding="async" loading="lazy" src={src.replace(/\/thumb$/, '/full')} alt={`확대 사진 ${index + 1}`} sx={{ display: 'block', width: '100%', height: 'min(60dvh, 600px)', objectFit: 'contain', bgcolor: customerColors.secondaryBackground }} />}
            </SwiperSlide>)}
          </Swiper>
          {gallery.sources.length > 1 && <Stack direction="row" justifyContent="space-between" alignItems="center" sx={{ mt: 1 }}>
            <Button disabled={galleryIndex === 0} onClick={() => gallerySwiper.current?.slidePrev()}>이전 사진</Button>
            <Typography variant="body2" aria-live="polite">{galleryIndex + 1} / {gallery.sources.length}</Typography>
            <Button disabled={galleryIndex === gallery.sources.length - 1} onClick={() => gallerySwiper.current?.slideNext()}>다음 사진</Button>
          </Stack>}
        </DialogContent>
      </>}
    </Dialog>
  </Box>;
}

function MenuList({ items, onPhoto }: { items: CustomerStoreDetailData['menu']; onPhoto: (url: string) => void }) {
  const [selectedCategory, setSelectedCategory] = React.useState<string | null>(null);
  const representative = items.find(item => item.is_representative);
  const foodGroups = new Map<string, CustomerStoreDetailData['menu']>();
  const sideGroups = new Map<string, CustomerStoreDetailData['menu']>();
  for (const item of items) {
    const groups = item.menu_kind === 'side' ? sideGroups : foodGroups;
    const title = item.menu_group || (item.menu_kind === 'side' ? '사이드' : '기본 메뉴');
    const key = title.trim().toLowerCase();
    const group = groups.get(key);
    if (group) group.push(item);
    else groups.set(key, [item]);
  }
  const categoryPriority = (key: string) => key === '파스타' ? 0 : key === '피자' ? 1 : 2;
  const categories = new Map([...foodGroups].sort(([a], [b]) => categoryPriority(a) - categoryPriority(b)));
  for (const [key, group] of sideGroups) categories.set(`side:${key}`, group);
  const activeCategory = selectedCategory && categories.has(selectedCategory) ? selectedCategory : null;
  const categoryLabel = (key: string, group: CustomerStoreDetailData['menu']) =>
    group[0].menu_group || (key.startsWith('side:') ? '사이드' : '기본 메뉴');
  const renderItem = (item: CustomerStoreDetailData['menu'][number]) =>
    <Stack key={item.id} direction="row" gap={1.5} alignItems="center" sx={{ py: 1.5 }}>
      {item.image_url && <ButtonBase aria-label={`${item.name} 사진 확대`} onClick={() => onPhoto(`/api${item.image_url}`)} sx={{ flexShrink: 0, borderRadius: '10px', cursor: 'zoom-in' }}>
        <Box component="img" decoding="async" loading="lazy" src={`/api${item.image_url}`} alt="" sx={{ width: { xs: 90, sm: 112 }, aspectRatio: '1.5', borderRadius: '10px', objectFit: 'cover' }} />
      </ButtonBase>}
      <Box sx={{ flex: 1, minWidth: 0 }}>
        <Stack direction="row" alignItems="center" gap={0.75} flexWrap="wrap">
          <Typography fontWeight={700} sx={{ fontSize: 15 }}>{item.name}</Typography>
          {item.is_representative && <Chip label="대표 메뉴" size="small" sx={{ bgcolor: customerColors.navy, color: '#fff', fontWeight: 700 }} />}
          {item.is_best && <Chip label="BEST" size="small" sx={{ bgcolor: '#FFEBD8', color: '#934611', fontWeight: 700 }} />}
        </Stack>
        {item.description && <Typography sx={{ fontSize: 13, color: customerColors.secondaryText, mt: 0.25 }}>{item.description}</Typography>}
        <Typography fontWeight={800} sx={{ fontSize: 15, mt: 0.5 }}>{priceText(item.price, item.currency)}</Typography>
      </Box>
    </Stack>;
  const heading = (label: string) => <Typography component="h3" fontWeight={800} color={customerColors.navy}
    sx={{ display: 'flex', alignItems: 'center', gap: 1, '&::before': { content: '""', width: 4, height: 18, borderRadius: 2, bgcolor: customerColors.navy } }}>
    {label}
  </Typography>;
  const categoryButton = (key: string | null, label: string) => <Button
    key={key ?? 'all'} aria-pressed={activeCategory === key} onClick={() => setSelectedCategory(key)}
    sx={{ flexShrink: 0, borderRadius: 99, px: 2, border: `1px solid ${customerColors.border}`,
      color: activeCategory === key ? '#fff' : customerColors.navy,
      bgcolor: activeCategory === key ? customerColors.navy : '#f5f7fa',
      '&:hover': { bgcolor: activeCategory === key ? customerColors.navy : '#eef1f8' } }}>
    {label}
  </Button>;
  return <Stack gap={2.5}>
    {categories.size > 0 && <Stack role="group" aria-label="메뉴 카테고리" direction="row" gap={1} sx={{ overflowX: 'auto', pb: 0.5 }}>
      {categoryButton(null, '전체')}
      {[...categories].map(([key, group]) => categoryButton(key, categoryLabel(key, group)))}
    </Stack>}
    {representative && <Box>
      <Box sx={{ px: 1.25, py: 0.75, mb: 0.5, borderRadius: 2, bgcolor: '#eef1f8' }}>{heading('대표 메뉴')}</Box>
      {renderItem(representative)}
    </Box>}
    {[...categories].filter(([key]) => activeCategory === null || activeCategory === key).map(([key, group]) => <Box key={key}>
      <Stack direction="row" alignItems="center" justifyContent="space-between" sx={{ pb: 1, mb: 0.75, borderBottom: `1px solid ${customerColors.border}` }}>
        {heading(categoryLabel(key, group))}
        <Typography variant="body2" color={customerColors.secondaryText}>{group.length}개</Typography>
      </Stack>
      <Stack divider={<Box sx={{ borderBottom: `1px solid ${customerColors.border}` }} />}>{group.map(renderItem)}</Stack>
    </Box>)}
  </Stack>;
}

function ComplaintPanel({ storeId }: { storeId: string }) {
  const [subject, setSubject] = React.useState('');
  const [body, setBody] = React.useState('');
  const [requestKey, setRequestKey] = React.useState(() => crypto.randomUUID());
  const [busy, setBusy] = React.useState(false);
  const [error, setError] = React.useState('');
  const [notice, setNotice] = React.useState('');
  const [list, setList] = React.useState<ComplaintSummary[] | null>(null);
  const [listError, setListError] = React.useState('');
  const [reload, setReload] = React.useState(0);
  const [openId, setOpenId] = React.useState<string | null>(null);
  const [details, setDetails] = React.useState<Record<string, ComplaintDetail>>({});

  React.useEffect(() => {
    let active = true;
    setListError('');
    void call<ComplaintSummary[]>('/customer/me/complaints')
      .then((rows) => { if (active) setList(rows.filter((row) => row.store_id === storeId)); })
      .catch((cause) => { if (active) { setList([]); setListError(String(cause).includes('AUTH_REQUIRED') ? 'auth' : 'fail'); } });
    return () => { active = false; };
  }, [storeId, reload]);

  const toggle = (id: string) => {
    setOpenId((current) => current === id ? null : id);
    if (details[id]) return;
    void call<ComplaintDetail>(`/customer/me/complaints/${encodeURIComponent(id)}`)
      .then((value) => setDetails((current) => ({ ...current, [id]: value })))
      .catch(() => undefined);
  };

  const submit = async () => {
    if (!subject.trim() || !body.trim()) { setError('제목과 내용을 모두 입력해 주세요.'); return; }
    setBusy(true); setError(''); setNotice('');
    try {
      // 같은 작성 내용의 재시도는 같은 request_key를 써서 중복 접수를 막는다.
      await call('/customer/me/complaints', { method: 'POST', body: JSON.stringify({ store_id: storeId, request_key: requestKey, subject: subject.trim(), body: body.trim() }) });
      setSubject(''); setBody(''); setRequestKey(crypto.randomUUID());
      setNotice('불편 사항이 접수되었어요. 매장에서 확인 후 답변을 남겨요.');
      setReload((count) => count + 1);
    } catch (cause) {
      const code = String(cause).replace(/^Error:\s*/, '');
      setError(complaintErrors[code] || '접수하지 못했어요. 잠시 후 다시 시도해 주세요.');
    } finally { setBusy(false); }
  };

  const changeField = (setter: (value: string) => void) => (event: React.ChangeEvent<HTMLInputElement>) => {
    setter(event.target.value);
    setRequestKey(crypto.randomUUID()); // 내용이 바뀌면 새 요청으로 본다.
  };

  return <>
    <SectionTitle>불편 및 접수사항</SectionTitle>
    <Typography variant="body2" color="text.secondary" sx={{ mt: -0.5, mb: 1.75 }}>남긴 내용은 이 매장 담당자에게만 전달되고, 공개 리뷰에는 표시되지 않아요.</Typography>
    {listError === 'auth' ? <Alert severity="info" sx={{ borderRadius: 2 }}>로그인 후 불편 사항을 접수하고 답변을 확인할 수 있어요.</Alert> : <>
      <Stack spacing={1.25}>
        <TextField label="제목" value={subject} onChange={changeField(setSubject)} inputProps={{ maxLength: 120 }} fullWidth />
        <TextField label="내용" value={body} onChange={changeField(setBody)} inputProps={{ maxLength: 4000 }} helperText={`${body.length}/4000`} multiline minRows={4} fullWidth />
        {error && <Alert severity="error" sx={{ borderRadius: 2 }}>{error}</Alert>}
        {notice && <Alert severity="success" sx={{ borderRadius: 2 }}>{notice}</Alert>}
        <Button variant="contained" disableElevation disabled={busy} onClick={() => void submit()} sx={{ minHeight: 48, borderRadius: 3, fontWeight: 800, ...softNavyButton }}>{busy ? '접수 중…' : '접수하기'}</Button>
      </Stack>
      <Box sx={{ mt: 3.5 }}>
        <SectionTitle>내 접수 내역</SectionTitle>

        {list === null ? <Typography variant="body2" color="text.secondary">불러오는 중…</Typography>
          : listError === 'fail' ? <Alert severity="warning" sx={{ borderRadius: 2 }}>접수 내역을 불러오지 못했어요.</Alert>
            : list.length === 0 ? <Typography variant="body2" color="text.secondary">이 매장에 접수한 불편 사항이 없어요.</Typography>
              : <Stack spacing={1}>{list.map((item) => {
                const resolved = item.status === 'resolved';
                const detail = details[item.id];
                return <Paper key={item.id} variant="outlined" sx={{ borderRadius: 2.5, overflow: 'hidden' }}>
                  <ButtonBase onClick={() => toggle(item.id)} aria-expanded={openId === item.id} sx={{ width: '100%', p: 1.75, justifyContent: 'space-between', gap: 1, textAlign: 'left' }}>
                    <Box sx={{ minWidth: 0 }}>
                      <Typography fontWeight={700} noWrap sx={{ fontSize: 15 }}>{item.subject}</Typography>
                      <Typography sx={{ fontSize: 12, color: customerColors.secondaryText, mt: 0.25 }}>{new Date(item.created_at).toLocaleDateString('ko-KR')}</Typography>
                    </Box>
                    <Chip size="small" label={resolved ? '처리 완료' : '접수됨'} sx={{ flexShrink: 0, fontWeight: 700, bgcolor: resolved ? customerColors.successBackground : customerColors.warningBackground, color: resolved ? customerColors.success : customerColors.warning }} />
                  </ButtonBase>
                  {openId === item.id && <Box sx={{ px: 1.75, pb: 1.75 }}>
                    {!detail ? <Typography variant="body2" color="text.secondary">불러오는 중…</Typography> : <>
                      <Typography variant="body2" sx={{ whiteSpace: 'pre-wrap' }}>{detail.body}</Typography>
                      {detail.public_replies.map((reply) => <Box key={reply.id} sx={{ mt: 1.25, p: 1.25, borderRadius: 2, bgcolor: customerColors.secondaryBackground }}>
                        <Typography variant="caption" fontWeight={800}>매장 답변 · {new Date(reply.published_at).toLocaleDateString('ko-KR')}</Typography>
                        <Typography variant="body2" sx={{ whiteSpace: 'pre-wrap', mt: 0.25 }}>{reply.body}</Typography>
                      </Box>)}
                      {detail.public_replies.length === 0 && <Typography sx={{ mt: 1, fontSize: 13, color: customerColors.secondaryText }}>아직 매장 답변이 없어요.</Typography>}
                    </>}
                  </Box>}
                </Paper>;
              })}</Stack>}
      </Box>
    </>}
  </>;
}
