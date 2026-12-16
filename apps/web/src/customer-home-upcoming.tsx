import React from 'react';
import { Box, ButtonBase, Stack, Typography } from '@mui/material';
import { customerColors, customerHomeHeading } from './theme';
import { ChevronIcon } from './chevron-icon';

// C06·C07 홈 '다가오는 일정': 로그인 고객 본인의 진행 중 웨이팅과 가장 가까운 예약만 보여 준다.
// 매장이 호출하면 홈 최상단에 강조 알림을 띄우고, 화면이 보이는 동안 30초마다·앱 복귀 시 다시 불러온다.
// 본인 조회 API(/customer/me/*)만 쓰고, 일정이 없거나 조회에 실패하면 섹션 전체를 숨긴다.
type Reservation = { id: string; store_id: string; store_name: string; scheduled_start: string; party_size: number; status: string };
type Waitlist = { id: string; store_id: string; status: string; position: number | null; is_called: boolean; waiting_team_count: number };
type Item =
  | { kind: 'waitlist'; id: string; storeId: string; storeName: string; entry: Waitlist }
  | { kind: 'reservation'; id: string; storeId: string; storeName: string; reservation: Reservation };

async function getJson<T>(path: string, signal: AbortSignal): Promise<T> {
  const response = await fetch(`/api${path}`, { credentials: 'include', signal });
  if (!response.ok) throw new Error(String(response.status));
  return response.json() as Promise<T>;
}

/** 화면이 보이는 동안 주기적으로, 그리고 앱으로 돌아왔을 때 다시 불러오게 하는 신호. 호출 상태를 놓치지 않으려는 용도다. */
export function useRefreshTick(enabled: boolean, intervalMs = 30000) {
  const [tick, setTick] = React.useState(0);
  React.useEffect(() => {
    if (!enabled) return;
    const bump = () => { if (document.visibilityState === 'visible') setTick((value) => value + 1); };
    const timer = window.setInterval(bump, intervalMs);
    document.addEventListener('visibilitychange', bump);
    window.addEventListener('focus', bump);
    return () => { window.clearInterval(timer); document.removeEventListener('visibilitychange', bump); window.removeEventListener('focus', bump); };
  }, [enabled, intervalMs]);
  return tick;
}

/** 홈 일정 데이터. 홈 최상단 호출 알림(`CustomerCallAlert`)과 `다가오는 일정` 카드가 함께 쓴다. */
export function useUpcoming(enabled: boolean) {
  const [items, setItems] = React.useState<Item[]>([]);
  const tick = useRefreshTick(enabled);
  React.useEffect(() => {
    if (!enabled) { setItems([]); return; }
    const controller = new AbortController();
    void Promise.all([
      getJson<Reservation[]>('/customer/me/reservations', controller.signal).catch(() => null),
      getJson<Waitlist[]>('/customer/me/waitlist', controller.signal).catch(() => null),
    ]).then(async ([reservations, waitlist]) => {
      // 새로고침 중 일시적으로 실패하면 이전 화면을 유지한다(빈 목록으로 깜빡이지 않게).
      if (reservations === null || waitlist === null) return;
      const activeWaits = waitlist.filter((entry) => entry.is_called || ['waiting', 'called'].includes(entry.status)).slice(0, 2);
      // 웨이팅 목록 API에는 매장 이름이 없어 공개 상세에서 이름만 가져온다.
      const names = new Map<string, string>();
      await Promise.all([...new Set(activeWaits.map((entry) => entry.store_id))].map(async (storeId) => {
        const store = await getJson<{ name: string }>(`/customer/stores/${encodeURIComponent(storeId)}`, controller.signal).catch(() => null);
        names.set(storeId, store?.name || '매장 웨이팅');
      }));
      const next = reservations
        .filter((r) => ['confirmed', 'called', 'grace_expired'].includes(r.status))
        .sort((a, b) => new Date(a.scheduled_start).getTime() - new Date(b.scheduled_start).getTime())[0];
      if (controller.signal.aborted) return;
      setItems([
        ...activeWaits.map((entry): Item => ({ kind: 'waitlist', id: entry.id, storeId: entry.store_id, storeName: names.get(entry.store_id) || '매장 웨이팅', entry })),
        ...(next ? [{ kind: 'reservation', id: next.id, storeId: next.store_id, storeName: next.store_name, reservation: next } as Item] : []),
      ]);
    });
    return () => controller.abort();
  }, [enabled, tick]);
  return items;
}
export type UpcomingItem = Item;
const isCalled = (item: Item) => item.kind === 'waitlist' ? item.entry.is_called : item.reservation.status === 'called';

/** 매장이 나를 호출했을 때 보이는 강조 알림(홈 최상단·예약·웨이팅 내역 상단 공용). */
export function CustomerCallAlert({ storeName, kind, onOpen, actionLabel = '내역 보기' }: { storeName: string; kind: 'waitlist' | 'reservation'; onOpen?: () => void; actionLabel?: string }) {
  return <Box role="alert" sx={{ position: 'relative', overflow: 'hidden', display: 'flex', alignItems: 'center', gap: 1.5, px: 2, py: 1.6, borderRadius: '14px', bgcolor: '#F76808', color: '#fff', boxShadow: '0 6px 18px rgba(247,104,8,.28)' }}>
    {/* 깜빡이는 점: 움직임을 줄이도록 설정한 사용자에게는 멈춘다. */}
    <Box aria-hidden sx={{ position: 'relative', width: 12, height: 12, flexShrink: 0,
      '&::before, &::after': { content: '""', position: 'absolute', inset: 0, borderRadius: '50%', bgcolor: '#fff' },
      '&::after': { animation: 'eatlogCallPulse 1.4s ease-out infinite' },
      '@keyframes eatlogCallPulse': { '0%': { transform: 'scale(1)', opacity: 0.8 }, '100%': { transform: 'scale(2.6)', opacity: 0 } },
      '@media (prefers-reduced-motion: reduce)': { '&::after': { animation: 'none' } } }} />
    <Box sx={{ flex: 1, minWidth: 0 }}>
      <Typography sx={{ fontSize: 15, fontWeight: 800, letterSpacing: '-0.02em', lineHeight: 1.35 }}>{storeName}에서 호출했어요</Typography>
      <Typography sx={{ mt: 0.25, fontSize: 12.5, opacity: 0.92 }}>{kind === 'waitlist' ? '지금 매장으로 입장해 주세요.' : '예약 시간이에요. 매장으로 와 주세요.'}</Typography>
    </Box>
    {onOpen && <ButtonBase onClick={onOpen} sx={{ flexShrink: 0, px: 1.4, py: 0.8, borderRadius: 99, bgcolor: '#fff', color: '#E8590C', fontSize: 12.5, fontWeight: 800 }}>{actionLabel}</ButtonBase>}
  </Box>;
}

/** 홈 최상단 호출 알림. 호출된 일정이 없으면 아무것도 그리지 않는다. */
export function HomeCallAlerts({ items, onOpen }: { items: Item[]; onOpen: () => void }) {
  const called = items.filter(isCalled);
  if (!called.length) return null;
  return <Stack spacing={0.75} sx={{ pr: 2, mb: 1.5 }}>
    {called.map((item) => <CustomerCallAlert key={`${item.kind}-${item.id}`} storeName={item.storeName} kind={item.kind} onOpen={onOpen} />)}
  </Stack>;
}
const dDayOf = (value: string) => {
  const target = new Date(value); const today = new Date();
  return Math.round((new Date(target.getFullYear(), target.getMonth(), target.getDate()).getTime() - new Date(today.getFullYear(), today.getMonth(), today.getDate()).getTime()) / 86400000);
};
const dayText = (value: string) => new Date(value).toLocaleDateString('ko-KR', { month: 'numeric', day: 'numeric', weekday: 'short' });
const timeText = (value: string) => new Date(value).toLocaleTimeString('ko-KR', { hour: 'numeric', minute: '2-digit' });

function MiniIcon({ name }: { name: 'calendar' | 'clock' | 'people' }) {
  const paths = {
    calendar: <><rect x="4" y="5" width="16" height="15" rx="2.5" /><path d="M8 3v4M16 3v4M4 10h16" /></>,
    clock: <><circle cx="12" cy="12" r="8.5" /><path d="M12 7.5V12l3 2" /></>,
    people: <><circle cx="9" cy="9" r="3.2" /><path d="M3.5 19c.6-3.2 2.8-5 5.5-5s4.9 1.8 5.5 5" /><path d="M15.5 6.2a3 3 0 0 1 0 5.6M17.5 14.4c1.6.6 2.6 2.2 3 4.6" /></>,
  } as const;
  return <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={1.9} strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">{paths[name]}</svg>;
}

// 한 줄 일정 카드. 모두 흰 카드로 두고 종류별 색(웨이팅 초록·예약 남색, 임박하면 주황)을 왼쪽 띠와 핵심 숫자 상자에만 쓴다.
const tones = {
  waitlist: { bar: '#22A06B', bg: '#E8F6EF', fg: '#178A5A' },
  reservation: { bar: customerColors.navy, bg: customerColors.selected, fg: customerColors.navy },
  urgent: { bar: '#F76808', bg: '#FFF1E8', fg: '#E8590C' },
} as const;

function UpcomingCard({ item, onOpen }: { item: Item; onOpen: () => void }) {
  const isWait = item.kind === 'waitlist';
  const days = isWait ? 0 : dDayOf(item.reservation.scheduled_start);
  const urgent = isWait ? item.entry.is_called : item.reservation.status === 'called' || days <= 1;
  const tone = urgent ? tones.urgent : isWait ? tones.waitlist : tones.reservation;
  const figureTop = isWait ? '대기' : '예약';
  const figure = isWait
    ? (item.entry.is_called ? '입장' : item.entry.position ? `${item.entry.position}번` : `${item.entry.waiting_team_count}팀`)
    : days <= 0 ? '오늘' : days === 1 ? '내일' : `D-${days}`;

  return <ButtonBase onClick={onOpen} aria-label={isCalled(item) ? `${item.storeName} 호출, 내역 보기` : `${item.storeName} 매장 보기`}
    sx={{ position: 'relative', overflow: 'hidden', width: '100%', justifyContent: 'flex-start', textAlign: 'left', gap: 1.25, pl: 1.75, pr: 1.25, py: 1.1, borderRadius: '14px',
      bgcolor: '#fff', border: `1px solid ${customerColors.border}`, '&&:hover': { bgcolor: '#fff' },
      '&::after': { content: '""', position: 'absolute', left: 0, top: 10, bottom: 10, width: 4, borderRadius: '0 4px 4px 0', bgcolor: tone.bar } }}>
    <Box aria-hidden sx={{ width: 46, height: 46, flexShrink: 0, borderRadius: '12px', display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', bgcolor: tone.bg, color: tone.fg }}>
      <Box component="span" sx={{ fontSize: 9.5, fontWeight: 700, opacity: 0.8, lineHeight: 1.2 }}>{figureTop}</Box>
      <Box component="span" sx={{ fontSize: 14, fontWeight: 800, letterSpacing: '-0.03em', lineHeight: 1.25 }}>{figure}</Box>
    </Box>
    <Box sx={{ flex: 1, minWidth: 0 }}>
      <Stack direction="row" alignItems="center" gap={0.6} sx={{ minWidth: 0 }}>
        <Typography noWrap sx={{ minWidth: 0, fontSize: 14.5, fontWeight: 800, letterSpacing: '-0.02em', color: customerColors.text }}>{item.storeName}</Typography>
        <Box component="span" sx={{ flexShrink: 0, fontSize: 11, fontWeight: 700, color: tone.fg }}>{isWait ? (item.entry.is_called ? '호출됨' : '웨이팅 중') : item.reservation.status === 'grace_expired' ? '도착 확인 중' : item.reservation.status === 'called' ? '호출 중' : '예약 확정'}</Box>
      </Stack>
      {isWait
        ? <Typography noWrap sx={{ mt: 0.25, fontSize: 11.5, color: customerColors.secondaryText }}>
          {item.entry.is_called ? '지금 매장으로 입장해 주세요' : `${item.entry.position ? `내 앞 ${item.entry.position - 1}팀 · ` : ''}전체 ${item.entry.waiting_team_count}팀 대기`}
        </Typography>
        : <Stack direction="row" alignItems="center" gap={1} sx={{ mt: 0.25, color: customerColors.secondaryText, fontSize: 11.5, whiteSpace: 'nowrap', overflow: 'hidden', '& > span': { display: 'inline-flex', alignItems: 'center', gap: '3px' } }}>
          <span><MiniIcon name="calendar" />{dayText(item.reservation.scheduled_start)}</span>
          <span><MiniIcon name="clock" />{timeText(item.reservation.scheduled_start)}</span>
          <span><MiniIcon name="people" />{item.reservation.party_size}명</span>
        </Stack>}
    </Box>
    <ChevronIcon size={16} sx={{ color: customerColors.disabledText }} />
  </ButtonBase>;
}

export function HomeUpcoming({ items, onStoreOpen, onSeeAll }: { items: Item[]; onStoreOpen: (storeId: string) => void; onSeeAll: () => void }) {
  if (!items.length) return null;
  // 제목 줄·설명·간격은 홈의 다른 섹션(오늘 뭐 먹지?, 가격대별 매장)과 같은 값을 쓴다.
  return <Box component="section" aria-labelledby="home-upcoming-title" sx={{ mt: 6, pr: 2 }}>
    <Stack direction="row" alignItems="center" justifyContent="space-between" sx={{ mb: 0.5 }}>
      <Typography id="home-upcoming-title" variant="subtitle1" sx={{ ...customerHomeHeading, color: customerColors.navy }}>다가오는 일정</Typography>
      <ButtonBase onClick={onSeeAll} sx={{ display: 'inline-flex', alignItems: 'center', gap: '2px', p: 0, borderRadius: 1, fontSize: 12, fontWeight: 600, color: 'text.secondary', '&&:hover': { bgcolor: 'transparent', color: customerColors.text } }}>
        전체 보기<ChevronIcon size={12} />
      </ButtonBase>
    </Stack>
    <Typography variant="caption" color="text.secondary" display="block" sx={{ mb: 0.75 }}>예약과 웨이팅 진행 상황을 확인하세요.</Typography>
    <Stack spacing={0.75}>
      {items.map((item) => <UpcomingCard key={`${item.kind}-${item.id}`} item={item} onOpen={() => isCalled(item) ? onSeeAll() : onStoreOpen(item.storeId)} />)}
    </Stack>
  </Box>;
}
