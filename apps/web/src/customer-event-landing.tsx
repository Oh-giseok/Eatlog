import React from 'react';
import { Box, Button, ButtonBase, Stack, Typography } from '@mui/material';
import { ChevronIcon } from './chevron-icon';
import { customerColors } from './theme';

// 메인 배너를 누르면 여는 소개(이벤트) 페이지. 배너 문구와 같은 주제로, 실제로 제공하는 기능과 그 화면으로 가는 버튼만 싣는다.
// 할인·쿠폰처럼 정해지지 않은 혜택은 적지 않는다.
export type HeroEventId = 'year-end' | 'explore' | 'booking' | 'records' | 'interest';
type Target = 'search' | 'booking-list' | 'history' | 'preferences' | 'home';
type IconKind = 'search' | 'calendar' | 'bell' | 'receipt' | 'heart' | 'pin' | 'star' | 'users';

type EventContent = {
  image?: string;
  eyebrow: string;
  title: string;
  lead: string;
  steps: { icon: IconKind; title: string; body: string; action?: { label: string; target: Target } }[];
  tips?: { icon: IconKind; title: string; body: string }[];
  cta: { label: string; target: Target };
};

const gold = '#E3C185';

export const heroEvents: Record<HeroEventId, EventContent> = {
  'year-end': {
    eyebrow: '#EatLog 연말 모임 준비',
    title: 'EatLog 하나로\n맛집 찾기부터 방문 기록까지',
    lead: '연말 모임 장소를 고르고, 자리를 잡고, 다녀온 곳을 남기는 일까지 한 앱에서 끝내 보세요.',
    steps: [
      { icon: 'search', title: '맛집 찾기', body: '지역과 음식 종류, 가격대로 모임 장소를 골라 보세요.', action: { label: '맛집 찾기', target: 'search' } },
      { icon: 'calendar', title: '자리 예약', body: '매장 상세에서 날짜·인원을 고르고 배치도에서 자리를 직접 선택해요.', action: { label: '매장 둘러보기', target: 'search' } },
      { icon: 'bell', title: '웨이팅 알림', body: '현장 웨이팅은 앱으로 신청하고, 매장이 호출하면 홈 맨 위에 알려드려요.', action: { label: '예약·웨이팅 내역', target: 'booking-list' } },
      { icon: 'receipt', title: '방문 기록', body: '다녀온 매장은 이용 기록에 모이고, 리뷰도 남길 수 있어요.', action: { label: '이용 기록 보기', target: 'history' } },
    ],
    tips: [
      { icon: 'users', title: '단체 모임이라면', body: '매장 상세에서 예약 가능한 시간과 좌석을 먼저 확인하세요.' },
      { icon: 'calendar', title: '일정이 바뀌면', body: '예약·웨이팅 내역에서 변경·취소할 수 있어요. 가능한 시점은 매장마다 달라요.' },
    ],
    cta: { label: '모임 장소 찾으러 가기', target: 'search' },
  },
  explore: {
    image: '/images/eatlog-banner-01.webp',
    eyebrow: '맛집 탐색',
    title: '오늘은\n무엇을 먹을까요?',
    lead: '내 주변에서 지금 갈 만한 곳을 빠르게 찾는 방법을 모았어요.',
    steps: [
      { icon: 'pin', title: '지역 고르기', body: '홈 위쪽에서 지역을 고르거나 현재 위치로 주변 매장을 볼 수 있어요.', action: { label: '홈에서 지역 고르기', target: 'home' } },
      { icon: 'search', title: '음식점·메뉴 검색', body: '매장 이름이나 먹고 싶은 메뉴로 바로 검색해 보세요.', action: { label: '검색하기', target: 'search' } },
      { icon: 'star', title: '음식 종류·가격대로 보기', body: '홈의 \'오늘 뭐 먹지?\'와 가격대별 매장에서 조건에 맞는 곳을 넘겨 보세요.' },
    ],
    cta: { label: '맛집 찾으러 가기', target: 'search' },
  },
  booking: {
    image: '/images/eatlog-banner-02.webp',
    eyebrow: '예약 · 웨이팅',
    title: '줄 서지 말고\n앱으로 기다려요',
    lead: '자리 예약부터 웨이팅 호출까지, 매장 앞에서 기다리지 않는 방법이에요.',
    steps: [
      { icon: 'calendar', title: '자리 골라 예약', body: '매장 상세에서 날짜·시간·인원을 고르고 배치도에서 원하는 자리를 선택해요.' },
      { icon: 'bell', title: '웨이팅 신청', body: '바로 앉을 자리가 없을 때 앱으로 웨이팅을 걸어 두고, 내 순서를 확인해요.' },
      { icon: 'bell', title: '호출 알림', body: '매장이 부르면 홈과 내역 맨 위에 주황색 알림이 떠요.' },
      { icon: 'receipt', title: '변경·취소', body: '예약·웨이팅 내역에서 진행 중인 건을 변경하거나 취소할 수 있어요.', action: { label: '예약·웨이팅 내역', target: 'booking-list' } },
    ],
    cta: { label: '예약할 매장 찾기', target: 'search' },
  },
  records: {
    image: '/images/eatlog-banner-03.webp',
    eyebrow: '방문 기록',
    title: '다녀온 맛집\n기록으로 남겨요',
    lead: '방문이 확인된 매장은 자동으로 이용 기록에 쌓여요.',
    steps: [
      { icon: 'receipt', title: '이용 기록', body: '매장에서 방문이 확인되면 언제, 어디를 다녀왔는지 모아서 보여드려요.', action: { label: '이용 기록 보기', target: 'history' } },
      { icon: 'star', title: '리뷰 남기기', body: '다녀온 매장에 별점과 리뷰를 남기면 매장 답변도 여기서 확인할 수 있어요.' },
      { icon: 'search', title: '다시 찾아가기', body: '기록에서 매장을 눌러 바로 상세와 예약으로 이어갈 수 있어요.' },
    ],
    cta: { label: '내 이용 기록 보기', target: 'history' },
  },
  interest: {
    image: '/images/eatlog-banner-04.webp',
    eyebrow: '관심 매장',
    title: '단골 매장 소식\n놓치지 마세요',
    lead: '좋아하는 매장을 담아 두고, 원하는 매장만 이벤트 알림을 받아 보세요.',
    steps: [
      { icon: 'heart', title: '하트로 담기', body: '매장 상세의 이름 옆 하트를 누르면 관심 매장에 추가돼요.' },
      { icon: 'bell', title: '이벤트 알림 켜기', body: '알림은 기본으로 꺼져 있어요. 마이페이지에서 매장별로 직접 켤 수 있어요.', action: { label: '관심매장 · 홍보 수신', target: 'preferences' } },
      { icon: 'search', title: '새 단골 찾기', body: '아직 담은 매장이 없다면 주변 맛집부터 둘러보세요.', action: { label: '맛집 찾기', target: 'search' } },
    ],
    cta: { label: '관심 매장 관리하기', target: 'preferences' },
  },
};

// 배너를 누를 때 어떤 소개를 열지 넘겨 둔다(쿠폰 화면의 이벤트 강조와 같은 방식).
const eventKey = 'eatlog:hero-event';
export const openHeroEvent = (id: HeroEventId) => { try { sessionStorage.setItem(eventKey, id); } catch { /* 저장소를 못 쓰면 첫 소개를 연다 */ } };
const readHeroEvent = (): HeroEventId => {
  try { const id = sessionStorage.getItem(eventKey); if (id && id in heroEvents) return id as HeroEventId; } catch { /* 기본값 사용 */ }
  return 'year-end';
};

function StepIcon({ kind, round = false }: { kind: IconKind; round?: boolean }) {
  const paths: Record<IconKind, React.ReactNode> = {
    search: <><circle cx="11" cy="11" r="6.5" /><path d="M16 16l4 4" /></>,
    calendar: <><rect x="4" y="5.5" width="16" height="14" rx="2.5" /><path d="M4 10h16M8.5 3.5v4M15.5 3.5v4" /></>,
    bell: <><path d="M12 4.5c-3.3 0-5.5 2.4-5.5 5.8v3.4l-1.6 2.3h14.2l-1.6-2.3v-3.4c0-3.4-2.2-5.8-5.5-5.8z" /><path d="M10 19a2 2 0 0 0 4 0" /></>,
    receipt: <><path d="M6.5 3.5h11v17l-2.2-1.4-1.6 1.4-1.7-1.4-1.7 1.4-1.6-1.4-2.2 1.4z" /><path d="M9.5 8.5h5M9.5 12h5" /></>,
    // 매장 상세 하트와 같은 Material 하트(면). 선 아이콘 사이에서도 모양이 또렷하다.
    heart: <path fill="currentColor" stroke="none" transform="translate(1.2 1.2) scale(.9)" d="M12 21.35l-1.45-1.32C5.4 15.36 2 12.28 2 8.5 2 5.42 4.42 3 7.5 3c1.74 0 3.41.81 4.5 2.09C13.09 3.81 14.76 3 16.5 3 19.58 3 22 5.42 22 8.5c0 3.78-3.4 6.86-8.55 11.54L12 21.35z" />,
    pin: <><path d="M12 20.5s6-5.6 6-10.5a6 6 0 0 0-12 0c0 4.9 6 10.5 6 10.5z" /><circle cx="12" cy="10" r="2.3" /></>,
    star: <path d="M12 4l2.4 4.9 5.4.8-3.9 3.8.9 5.4-4.8-2.5-4.8 2.5.9-5.4-3.9-3.8 5.4-.8z" />,
    users: <><circle cx="9" cy="8.5" r="3" /><path d="M3.5 19c.6-3.2 2.8-5 5.5-5s4.9 1.8 5.5 5" /><path d="M15.5 5.8a3 3 0 0 1 0 5.4M17.5 14.3c1.6.7 2.7 2.3 3 4.7" /></>,
  };
  const size = round ? 34 : 40;
  return <Box aria-hidden sx={{ width: size, height: size, flexShrink: 0, display: 'grid', placeItems: 'center', borderRadius: round ? '50%' : '12px', bgcolor: round ? customerColors.benefitBackground : customerColors.selected, color: round ? customerColors.benefit : customerColors.navy }}>
    <svg width={round ? 18 : 21} height={round ? 18 : 21} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">{paths[kind]}</svg>
  </Box>;
}

export function CustomerEventLanding({ go }: { go: (page: string) => void }) {
  const [id] = React.useState(readHeroEvent);
  const event = heroEvents[id];
  return <Box sx={{ pb: 4 }}>
    {/* 첫 화면: 배너와 같은 사진(또는 네이비 패턴) 위에 배너 문구를 크게 다시 보여준다. */}
    <Box sx={{ position: 'relative', mx: -2, mt: -2, minHeight: 300, display: 'flex', flexDirection: 'column', justifyContent: 'flex-end', px: 2.5, pb: 3, pt: 6, color: '#fff', overflow: 'hidden',
      ...(event.image
        ? { backgroundImage: `linear-gradient(0deg, rgba(10,8,6,.78) 0%, rgba(10,8,6,.35) 55%, rgba(10,8,6,.1) 100%), url(${event.image})`, backgroundSize: 'cover', backgroundPosition: 'center' }
        : { bgcolor: customerColors.navy, backgroundImage: 'url(/images/eatlog-banner-pattern.svg)', backgroundSize: '180px auto', alignItems: 'center', justifyContent: 'center', textAlign: 'center', pb: 4 }) }}>
      <Typography sx={{ fontSize: 13, fontWeight: 600, color: gold, letterSpacing: '0.02em' }}>{event.eyebrow}</Typography>
      <Typography component="h1" sx={{ mt: 1, fontSize: 27, fontWeight: 800, letterSpacing: '-0.045em', lineHeight: 1.3, whiteSpace: 'pre-line', wordBreak: 'keep-all' }}>{event.title}</Typography>
      <Typography sx={{ mt: 1.25, fontSize: 14, lineHeight: 1.6, opacity: .88, wordBreak: 'keep-all' }}>{event.lead}</Typography>
    </Box>

    <Typography component="h2" sx={{ mt: 3.5, mb: 1.5, fontSize: 18, fontWeight: 800, letterSpacing: '-0.03em' }}>이렇게 이용해 보세요</Typography>
    <Stack spacing={1.25}>
      {event.steps.map((step, index) => <Box key={step.title} sx={{ p: 2, borderRadius: 3, border: `1px solid ${customerColors.border}` }}>
        <Stack direction="row" gap={1.5} alignItems="flex-start">
          <StepIcon kind={step.icon} />
          <Box sx={{ minWidth: 0, flex: 1 }}>
            <Typography sx={{ fontSize: 12, fontWeight: 700, color: customerColors.benefit }}>STEP {index + 1}</Typography>
            <Typography sx={{ mt: .25, fontSize: 16, fontWeight: 800, letterSpacing: '-0.03em' }}>{step.title}</Typography>
            <Typography sx={{ mt: .5, fontSize: 13.5, lineHeight: 1.6, color: customerColors.secondaryText, wordBreak: 'keep-all' }}>{step.body}</Typography>
            {step.action && <ButtonBase onClick={() => go(step.action!.target)} sx={{ mt: 1, gap: .25, color: customerColors.navy, fontSize: 13, fontWeight: 700, borderRadius: 1 }}>
              {step.action.label}<ChevronIcon size={13} />
            </ButtonBase>}
          </Box>
        </Stack>
      </Box>)}
    </Stack>

    {/* 팁: 박스 없이 구분선으로 나눈 아이콘 행. 위 단계 카드보다 한 단계 가볍게 보이게 한다. */}
    {event.tips && <Box component="section" aria-labelledby="event-tips-title" sx={{ mt: 3.5 }}>
      <Typography id="event-tips-title" component="h2" sx={{ fontSize: 18, fontWeight: 800, letterSpacing: '-0.03em' }}>알아두면 좋아요</Typography>
      <Box component="ul" sx={{ m: 0, mt: 1, p: 0, listStyle: 'none' }}>
        {event.tips.map((tip, index) => <Stack component="li" key={tip.title} direction="row" gap={1.5} alignItems="flex-start" sx={{ py: 1.75, borderTop: index ? `1px solid ${customerColors.border}` : 'none' }}>
          <StepIcon kind={tip.icon} round />
          <Box sx={{ minWidth: 0 }}>
            <Typography sx={{ fontSize: 15, fontWeight: 800, letterSpacing: '-0.02em' }}>{tip.title}</Typography>
            <Typography sx={{ mt: .25, fontSize: 13.5, lineHeight: 1.6, color: customerColors.secondaryText, wordBreak: 'keep-all' }}>{tip.body}</Typography>
          </Box>
        </Stack>)}
      </Box>
    </Box>}

    <Button fullWidth variant="contained" disableElevation onClick={() => go(event.cta.target)}
      sx={{ mt: 3.5, height: 52, borderRadius: 3, fontSize: 16, fontWeight: 800, bgcolor: customerColors.navy, '&:hover': { bgcolor: customerColors.navyPressed } }}>
      {event.cta.label}
    </Button>
  </Box>;
}
