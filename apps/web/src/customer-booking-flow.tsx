import React from 'react';
import { customerPurposes } from './visit-purposes';
import { Alert, Box, Button, ButtonBase, CircularProgress, IconButton, MenuItem, Select, Paper, Stack, Tab, Tabs, TextField, Typography, type SxProps, type Theme } from '@mui/material';
import { MessageDialog } from './site-message';
import { TrashIcon } from './customer-notifications';
import { CustomerBottomNav, CustomerMainHeader } from './customer-bottom-nav';
import { customerColors } from './theme';
import { CustomerEmptyState } from './customer-empty-state';
import { type RecordTone } from './customer-record-parts';
import { RecentSearches, SearchPlaceCard, useRecentSearches } from './customer-search-parts';
import { RecentStores } from './customer-recent-stores';
import { CustomerStoreDetail, type CustomerStoreDetailData } from './customer-store-detail';

type Store = { id: string; name: string; address: string };
type Place = Store & { source: 'eatlog' | 'kakao'; category: string | null; place_url: string | null; thumbnail_url?: string | null; visit_purposes?: string[] };
type PlaceSearchResponse = { items: Place[]; next_page: number | null; external_error: string | null };
type StoreDetail = CustomerStoreDetailData;
// 예약 상태 코드(confirmed·grace_expired·admitted·cancelled·no_show)를 고객용 한국어 라벨과 색으로 바꾼다.
const reservationStatus: Record<string, { label: string; bg: string; fg: string }> = {
  confirmed: { label: '예약 확정', bg: customerColors.navy, fg: '#fff' },
  called: { label: '호출 중', bg: '#FFF1E8', fg: '#E8590C' },
  grace_expired: { label: '도착 확인 중', bg: '#FFF3E0', fg: '#C46A00' },
  admitted: { label: '이용 완료', bg: '#F1F3F5', fg: '#414A59' },
  cancelled: { label: '예약 취소', bg: '#F1F3F5', fg: '#414A59' },
  no_show: { label: '미방문', bg: '#FDECEE', fg: '#C8323F' },
};
const reservationStatusOf = (status: string) => reservationStatus[status] ?? { label: '확인 중', bg: '#F1F3F5', fg: '#6B7684' };
const formatDateTime = (value: string, timeZone = 'Asia/Seoul') => new Date(value).toLocaleString('ko-KR', { year: 'numeric', month: 'numeric', day: 'numeric', weekday: 'short', hour: 'numeric', minute: '2-digit', timeZone });
const waitlistToneOf = (entry: WaitlistEntry): RecordTone => {
  const label = waitlistLabel(entry);
  if (entry.is_called) return { label, bg: '#FFF3E0', fg: '#C46A00' };
  if (entry.status === 'waiting') return { label, bg: '#E8F0FB', fg: '#1F5FBF' };
  if (entry.status === 'admitted') return { label, bg: '#E6F6EF', fg: '#17825A' };
  return { label, bg: '#F1F3F5', fg: '#6B7684' };
};
const waitlistLabel = (entry: WaitlistEntry) => entry.is_called ? '호출됨' : ({ waiting: '대기 중', call_expired: '호출 만료', admitted: '입장 완료', cancelled: '취소' }[entry.status] || entry.status);
import { ReservationFloorPlan, type Plan } from './reservation-floor-plan';
import { ReservationSchedulePicker } from './customer-reservation-picker';
import { CustomerCallAlert } from './customer-home-upcoming';
import { ChevronIcon } from './chevron-icon';
const slotNotices = {
  closed: '선택하신 날짜는 휴무일이에요. 다른 날짜를 골라 주세요.',
  outside_hours: '선택하신 날짜의 영업이 끝났어요. 다른 날짜를 골라 주세요.',
  no_slots: '선택하신 날짜에 남은 예약 시간이 없어요. 다른 날짜를 골라 주세요.',
  no_tables: '선택하신 인원으로 예약할 수 있는 자리가 없어요. 날짜나 인원을 바꿔 보세요.',
};
type ReservationSlots = { timezone: string; unavailable_reason?: keyof typeof slotNotices | null; slots: { scheduled_start: string; available_table_count: number }[] };
const reservationPath = (demo?: boolean) => demo ? '/customer/me/demo-reservations' : '/customer/me/reservations';
type Reservation = { is_demo?: boolean; id: string; store_id: string; store_name: string; scheduled_start: string; party_size: number; status: string; can_dismiss?: boolean; table_label?: string | null; contact_name?: string | null; contact_phone?: string | null };
type WaitlistStatus = { id: string; status: string; position: number | null; waiting_team_count: number };
export type WaitlistEligibility = { store_id: string; party_size: number; can_join: boolean; guidance?: string; reason: 'AVAILABLE' | 'WAITLIST_DISABLED' | 'ALREADY_WAITING' | 'NOT_ELIGIBLE' | 'SETUP_UNAVAILABLE' };
const waitlistReasonText = (reason: WaitlistEligibility['reason']) => ({
  AVAILABLE: '웨이팅을 신청할 수 있어요.',
  WAITLIST_DISABLED: '이 매장은 현재 웨이팅을 운영하지 않아요.',
  ALREADY_WAITING: '이 매장에 이미 신청한 웨이팅이 있어요. 내역에서 확인해 주세요.',
  NOT_ELIGIBLE: '지금은 웨이팅을 신청할 수 없어요. 영업시간이나 빈자리를 확인해 주세요.',
  SETUP_UNAVAILABLE: '매장의 웨이팅 설정이 아직 준비되지 않았어요.',
})[reason];
type WaitlistEntry = { id: string; store_id: string; status: string; position: number | null; is_called: boolean; waiting_team_count: number; store_name: string; can_dismiss?: boolean; registered_at?: string; party_size?: number };
// 테이블 표기: 숫자면 '2번 테이블', 이름이면 '창가 테이블'처럼 뒤에 '테이블'을 붙인다(이미 '테이블'이 들어간 이름은 그대로).
const tableText = (label?: string | null) => !label ? null : label.includes('테이블') ? label : /^\d+$/.test(label.trim()) ? `${label.trim()}번 테이블` : `${label} 테이블`;
const activeReservation = (status: string) => ['confirmed', 'called', 'grace_expired'].includes(status);
const activeWaitlist = (status: string) => ['waiting', 'called'].includes(status);
export type CustomerDiscoveryLocation = { region: string } | { latitude: number; longitude: number };

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`/api${path}`, {
    ...init, credentials: 'include', headers: { 'Content-Type': 'application/json', ...init?.headers },
  });
  const body = await response.json().catch(() => ({}));
  if (!response.ok) {
    // 백엔드가 코드 없이 문장만 보내면 공통 처리기가 REQUEST_FAILED로 감싸므로 원문 message를 쓴다.
    const code = body?.error?.code === 'REQUEST_FAILED' ? body?.error?.message : body?.error?.code;
    throw new Error(code || body?.detail?.code || body?.detail || `HTTP ${response.status}`);
  }
  return body as T;
}

const sortLabels = {
  recommended: '추천순', rating: '평점순', popular: '인기순', newest: '신규 등록순',
};
type StoreSort = keyof typeof sortLabels;

function StoreResults({ places, onOpen }: {
  places: Place[]; onOpen: (place: Place) => void;
}) {
  const [sort, setSort] = React.useState<StoreSort>('recommended');
  const [order, setOrder] = React.useState<string[] | null>(null);
  const [pending, setPending] = React.useState(false);
  const [notice, setNotice] = React.useState('');
  const active = React.useRef<AbortController | null>(null);
  React.useEffect(() => () => active.current?.abort(), []);
  const [preferences, setPreferences] = React.useState<string[]>([]);
  const [purpose, setPurpose] = React.useState('');
  const own = new Map(places.filter(p => p.source === 'eatlog').map(p => [p.id, p]));
  const available = [...new Set([...own.values()].flatMap(p => p.visit_purposes ?? []))];
  const hasPurposes = available.length > 0;
  React.useEffect(() => {
    if (!hasPurposes) return;
    const controller = new AbortController();
    customerPurposes(undefined, controller.signal)
      .then(values => { if (!controller.signal.aborted) setPreferences(values); })
      .catch(() => {}); // Preferences are optional. Keep the original order on failure.
    return () => controller.abort();
  }, [hasPurposes]);
  const match = (place: Place) => Number(place.visit_purposes?.some(p => preferences.includes(p)) ?? false);
  const ordered = order ? order.flatMap(id => own.get(id) ?? [])
    : [...own.values()].sort((a, b) => match(b) - match(a));
  const matching = purpose ? ordered.filter(p => p.visit_purposes?.includes(purpose)) : ordered;
  const results = [...matching, ...places.filter(p => p.source === 'kakao')];

  const changeOrder = async (next: StoreSort) => {
    setNotice('');
    if (next === 'recommended') { setOrder(null); setSort(next); return; }
    const controller = new AbortController();
    active.current = controller;
    setPending(true);
    try {
      const ids = await call<string[]>('/customer/discovery/store-order', {
        method: 'POST', signal: controller.signal,
        body: JSON.stringify({ store_ids: [...own.keys()], sort: next }),
      });
      if (!controller.signal.aborted) { setOrder(ids); setSort(next); }
    } catch {
      if (!controller.signal.aborted) setNotice('정렬하지 못했어요. 잠시 후 다시 시도해 주세요.');
    } finally {
      if (!controller.signal.aborted) setPending(false);
    }
  };

  return <>
    {hasPurposes && <Stack direction="row" flexWrap="wrap" gap={.75} role="group" aria-label="잇로그 매장 방문 목적 필터" sx={{ mb: 1.5 }}>
      {['', ...available].map(label => <Button key={label} size="small" aria-pressed={purpose === label}
        onClick={() => setPurpose(label)} sx={{ borderRadius: 99, px: 1.5, minWidth: 48,
          bgcolor: purpose === label ? customerColors.selected : customerColors.secondaryBackground,
          color: customerColors.navy, fontWeight: purpose === label ? 800 : 500 }}>{label || '전체'}</Button>)}
    </Stack>}
    <Stack direction="row" alignItems="center" justifyContent="space-between" sx={{ mb: 1 }}>
      <Typography variant="body2" fontWeight={700}>{purpose ? `잇로그 매장 ${matching.length}곳` : `검색 결과 ${results.length}곳`}</Typography>
      {own.size > 0 && <Select size="small" value={sort} disabled={pending}
        inputProps={{ 'aria-label': '잇로그 매장 정렬' }}
        onChange={event => void changeOrder(event.target.value as StoreSort)}
        sx={{ borderRadius: 2.5, fontSize: 13, fontWeight: 700, color: customerColors.navy, minWidth: 116 }}>
        {Object.entries(sortLabels).map(([key, label]) => <MenuItem key={key} value={key}>{label}</MenuItem>)}
      </Select>}
    </Stack>
    {pending && <Typography role="status" variant="caption">정렬 중…</Typography>}
    {notice && <Alert severity="info">{notice}</Alert>}
    <Box sx={{ borderTop: `1px solid ${customerColors.border}` }}>
      {results.map((place, index) => <React.Fragment key={`${place.source}:${place.id}`}>
        {purpose && index === matching.length && <Typography variant="body2" color="text.secondary" sx={{ mt: 2 }}>카카오맵 검색 결과 · 방문 목적 필터 제외</Typography>}
        <SearchPlaceCard place={place} onOpen={() => onOpen(place)} />
      </React.Fragment>)}
    </Box>
  </>;
}

// 예약·웨이팅 오류를 고객용 문구로 바꾼다. 백엔드에 코드가 생기면 같은 표에 코드도 추가한다.
const bookingErrorMessages: Record<string, string> = {
  AUTH_REQUIRED: '로그인 후 이용할 수 있어요.',
  INVALID_REQUEST: '입력한 날짜와 인원을 다시 확인해 주세요.',
  'Waitlist unavailable': '지금은 웨이팅을 받지 않는 매장이에요.',
  'Waitlist entry is not eligible': '지금은 웨이팅을 신청할 수 없어요. 영업시간이 아니거나 바로 앉을 수 있는 자리가 있어요.',
  'Active waitlist entry already exists': '이 매장에 이미 웨이팅 중이에요. 내역에서 확인해 주세요.',
  'Waitlist entry cannot be cancelled': '이미 입장했거나 종료된 웨이팅이라 취소할 수 없어요.',
  'Reservations unavailable': '예약 설정을 확인할 수 없어요. 매장에 문의해 주세요.',
  'Reservation time unavailable': '선택한 시간에는 예약할 수 없어요. 다른 시간을 골라 주세요.',
  'Reservation interval unavailable': '선택한 시간에는 예약할 수 없어요. 다른 시간을 골라 주세요.',
  'Reservation time has passed': '이미 지난 시간이에요. 다른 시간을 골라 주세요.',
  'Table unavailable': '방금 다른 손님이 선택한 자리예요. 다른 자리를 골라 주세요.',
  'Reservation allocation unavailable': '방금 다른 손님이 선택한 자리예요. 다른 자리를 골라 주세요.',
  'Published floor plan changed': '매장 좌석 배치가 바뀌었어요. 다시 선택해 주세요.',
  'Reservation policy changed': '매장 예약 조건이 바뀌었어요. 다시 시도해 주세요.',
  'Reservation cannot be cancelled': '이미 진행된 예약이라 취소할 수 없어요.',
  'Reservation cannot be changed': '이미 진행됐거나 취소된 예약이라 변경할 수 없어요.',
  'Reservation not found': '예약을 찾을 수 없어요. 예약 내역을 새로고침해 주세요.',
  RESERVATION_POS_CALL_ACTIVE: '매장에서 입장을 준비 중인 예약이라 지금은 변경할 수 없어요. 매장에 문의해 주세요.',
};
const bookingErrorText = (cause: unknown, fallback: string) => {
  const key = (cause instanceof Error ? cause.message : String(cause)).trim();
  if (bookingErrorMessages[key]) return bookingErrorMessages[key];
  if (/policy|floor plan|Store not found/i.test(key)) return '매장의 예약·웨이팅 설정이 아직 준비되지 않았어요.';
  return fallback;
};

export function CustomerBookingFlow({ page, go, initialSearchQuery = '', location, onChooseRegion, onStoreOpen, customerName }: { page: string; go: (page: string) => void; initialSearchQuery?: string; location: CustomerDiscoveryLocation | null; onChooseRegion: () => void; onStoreOpen?: (storeId: string) => void; customerName?: string }) {
  const [query, setQuery] = React.useState(initialSearchQuery);
  const submittedQuery = React.useRef('');
  const region = location && 'region' in location ? location.region : '';
  const recent = useRecentSearches();
  const addRecent = recent.add;
  const [places, setPlaces] = React.useState<Place[]>([]);
  const [nextPage, setNextPage] = React.useState<number | null>(null);
  const [externalError, setExternalError] = React.useState<string | null>(null);
  const [store, setStore] = React.useState<Store | null>(null);
  const [detail, setDetail] = React.useState<StoreDetail | null>(null);
  const [detailLoading, setDetailLoading] = React.useState(false);
  const [start, setStart] = React.useState('');
  const [serviceDate, setServiceDate] = React.useState(() => {
    const now = new Date();
    return new Date(now.getTime() - now.getTimezoneOffset() * 60000).toISOString().slice(0, 10);
  });
  const [slots, setSlots] = React.useState<ReservationSlots['slots']>([]);
  const [slotsLoading, setSlotsLoading] = React.useState(false);
  const [slotsNotice, setSlotsNotice] = React.useState('');
  const [slotsError, setSlotsError] = React.useState('');
  const [party, setParty] = React.useState(2);
  const [plan, setPlan] = React.useState<Plan | null>(null);
  const [tableId, setTableId] = React.useState('');
  const [history, setHistory] = React.useState<Reservation[]>([]);
  const [waitlistHistory, setWaitlistHistory] = React.useState<WaitlistEntry[]>([]);
  const [historyType, setHistoryType] = React.useState<'reservation' | 'waitlist'>('reservation');
  // 지난 내역 편집 모드: 켜면 › 자리에 삭제 버튼이 나온다(평소에는 숨겨 실수로 삭제하지 않게).
  const [editingPast, setEditingPast] = React.useState(false);
  const [historyStores, setHistoryStores] = React.useState<Record<string, StoreDetail>>({});
  const [bookingLoading, setBookingLoading] = React.useState(false);
  const [bookingReload, setBookingReload] = React.useState(0);
  // 예약과 웨이팅 취소가 같은 확인 창을 쓴다. 서버가 소유자·취소 가능 상태를 다시 확인한다.
  const [cancelTarget, setCancelTarget] = React.useState<{ kind: 'reservation'; item: Reservation } | { kind: 'waitlist'; item: WaitlistEntry } | null>(null);
  const [dismissTarget, setDismissTarget] = React.useState<{ collection: 'reservations' | 'waitlist'; id: string } | null>(null);
  const [dismissing, setDismissing] = React.useState(false);
  const [dismissError, setDismissError] = React.useState('');
  const askDismiss = (collection: 'reservations' | 'waitlist', id: string) => {
    setDismissError('');
    setDismissTarget({ collection, id });
  };
  const dismissHistory = async () => {
    if (!dismissTarget || dismissing) return;
    setDismissing(true);
    setDismissError('');
    try {
      await call(`/customer/me/${dismissTarget.collection}/${dismissTarget.id}/history`, { method: 'DELETE' });
      setDismissTarget(null);
      setBookingReload(count => count + 1);
    } catch {
      setDismissError('내역을 삭제하지 못했어요. 상태를 확인한 뒤 다시 시도해 주세요.');
    } finally {
      setDismissing(false);
    }
  };
  const [cancellingId, setCancellingId] = React.useState<string | null>(null);
  const [error, setError] = React.useState('');
  const [busy, setBusy] = React.useState(false);
  const [searchCompleted, setSearchCompleted] = React.useState(false);
  const searchSequence = React.useRef(0);
  const [confirmed, setConfirmed] = React.useState<Reservation | null>(null);
  // C06 예약 변경: 값이 있으면 일정 선택→좌석 선택 흐름을 PATCH /customer/me/reservations/{id} 로 마친다.
  const [changing, setChanging] = React.useState<Reservation | null>(null);
  const [changedFrom, setChangedFrom] = React.useState<Reservation | null>(null);
  const [wait, setWait] = React.useState<WaitlistStatus | null>(null);
  const [waitlistEligibility, setWaitlistEligibility] = React.useState<WaitlistEligibility | null>(null);
  const [waitlistChecking, setWaitlistChecking] = React.useState(false);
  const [waitlistCheckError, setWaitlistCheckError] = React.useState(false);
  const [waitlistRefresh, setWaitlistRefresh] = React.useState(0);
  const tables = plan?.tables ?? [];
  const currentWaitlistEligibility = waitlistEligibility && waitlistEligibility.store_id === store?.id && waitlistEligibility.party_size === party ? waitlistEligibility : null;
  const waitingAllowed = !!currentWaitlistEligibility?.can_join && !waitlistChecking && !waitlistCheckError;

  React.useEffect(() => {
    if (!['detail', 'waiting'].includes(page) || !store || !Number.isInteger(party) || party < 1 || party > 100) return;
    const controller = new AbortController();
    setWaitlistChecking(true);
    setWaitlistCheckError(false);
    void call<WaitlistEligibility>(`/customer/stores/${encodeURIComponent(store.id)}/waitlist-eligibility?party_size=${party}`, { signal: controller.signal, cache: 'no-store' })
      .then(value => { if (!controller.signal.aborted) setWaitlistEligibility(value); })
      .catch(() => { if (!controller.signal.aborted) { setWaitlistEligibility(null); setWaitlistCheckError(true); } })
      .finally(() => { if (!controller.signal.aborted) setWaitlistChecking(false); });
    return () => controller.abort();
  }, [page, store?.id, party, waitlistRefresh]);

  React.useEffect(() => {
    if (!['detail', 'waiting'].includes(page)) return;
    const timer = window.setInterval(() => setWaitlistRefresh(value => value + 1), 15000);
    return () => window.clearInterval(timer);
  }, [page]);

  React.useEffect(() => {
    if (page !== 'reservation' || !store || !serviceDate || party < 1) return;
    const controller = new AbortController();
    setSlotsLoading(true); setSlotsError(''); setSlotsNotice(''); setSlots([]); setStart(''); setPlan(null); setTableId('');
    void call<ReservationSlots>(`/customer/stores/${encodeURIComponent(store.id)}/reservation-slots?service_date=${encodeURIComponent(serviceDate)}&party_size=${party}`, { signal: controller.signal })
      .then(result => {
        if (controller.signal.aborted) return;
        setSlots(result.slots);
        if (result.unavailable_reason) setSlotsNotice(slotNotices[result.unavailable_reason]);
      })
      .catch((cause) => {
        if (controller.signal.aborted) return;
        if (cause instanceof Error && cause.message === 'RESERVATIONS_DISABLED') {
          setSlotsNotice('예약 없이 방문할 수 있어요. 방문 전 영업시간을 확인해 주세요.');
        } else setSlotsError(bookingErrorText(cause, '예약 가능한 시간을 불러오지 못했어요. 다시 선택해 주세요.'));
      })
      .finally(() => { if (!controller.signal.aborted) setSlotsLoading(false); });
    return () => controller.abort();
  }, [page, store?.id, serviceDate, party]);

  const runSearch = React.useCallback(async (term: string, pageNumber = 1) => {
    const normalized = term.trim();
    if (!normalized) {
      setError('매장명이나 메뉴를 입력해 주세요.');
      setPlaces([]);
      setSearchCompleted(false);
      return;
    }
    const sequence = ++searchSequence.current;
    if (pageNumber === 1) { submittedQuery.current = normalized; setQuery(normalized); addRecent(normalized); }
    setError('');
    if (pageNumber === 1) {
      setPlaces([]); setNextPage(null); setExternalError(null); setSearchCompleted(false);
    }
    setBusy(true);
    try {
      const params = new URLSearchParams({ q: normalized, page: String(pageNumber), size: '10' });
      if (region && region !== '전국') params.set('region', region);
      const result = await call<PlaceSearchResponse>(`/customer/places/search?${params}`);
      if (sequence !== searchSequence.current) return;
      // Shuffle each Kakao page once. Changing the EatLog order must not reshuffle it.
      const external = result.items.filter(place => place.source === 'kakao');
      for (let i = external.length - 1; i > 0; i--) {
        const j = Math.floor(Math.random() * (i + 1));
        [external[i], external[j]] = [external[j], external[i]];
      }
      const items = [...result.items.filter(place => place.source === 'eatlog'), ...external];
      setPlaces(previous => pageNumber === 1 ? items : [
        ...previous,
        ...items.filter(item => !previous.some(loaded => loaded.source === item.source && loaded.id === item.id)),
      ]);
      setNextPage(result.next_page);
      setExternalError(result.external_error);
      setSearchCompleted(true);
    } catch {
      if (sequence === searchSequence.current) setError('검색 결과를 불러오지 못했어요. 잠시 후 다시 시도해 주세요.');
    } finally {
      if (sequence === searchSequence.current) setBusy(false);
    }
  }, [addRecent, region]);

  const runDiscovery = React.useCallback(async (selectedLocation: CustomerDiscoveryLocation) => {
    const sequence = ++searchSequence.current;
    const params = new URLSearchParams('');
    if ('region' in selectedLocation) params.set('region', selectedLocation.region);
    else {
      params.set('latitude', String(selectedLocation.latitude));
      params.set('longitude', String(selectedLocation.longitude));
    }
    setError('');
    setPlaces([]); setNextPage(null); setExternalError(null);
    setSearchCompleted(true);
    setBusy(true);
    try {
      const result = await call<(Store & { category?: string | null })[]>(`/customer/discovery/stores?${params.toString()}`);
      if (sequence === searchSequence.current) setPlaces(result.map(store => ({ ...store, source: 'eatlog', category: store.category ?? null, place_url: null })));
    } catch {
      if (sequence === searchSequence.current) setError('매장 목록을 불러오지 못했어요. 잠시 후 다시 시도해 주세요.');
    } finally {
      if (sequence === searchSequence.current) setBusy(false);
    }
  }, []);

  React.useEffect(() => {
    if (page !== 'search') { submittedQuery.current = ''; return; }
    const keyword = submittedQuery.current || initialSearchQuery.trim();
    if (keyword) void runSearch(keyword);
    else if (location) void runDiscovery(location);
    else { setPlaces([]); setNextPage(null); setExternalError(null); setSearchCompleted(false); setError(''); }
    return () => { searchSequence.current += 1; };
  }, [page, initialSearchQuery, location, runDiscovery, runSearch]);

  React.useEffect(() => {
    const id = new URLSearchParams(window.location.search).get('catalog_store_id');
    if (!id || !['detail', 'reservation', 'reservation-form'].includes(page)) return;
    let active = true;
    void call<StoreDetail>(`/customer/stores/${encodeURIComponent(id)}`)
      .then(value => { if (active) { setStore({ id: value.id, name: value.name, address: value.address }); setDetail(value); } })
      .catch(() => { if (active) setError('매장 정보를 불러오지 못했어요. 잠시 후 다시 시도해 주세요.'); });
    return () => { active = false; };
  }, [page]);


  React.useEffect(() => {
    if (page !== 'booking-list') return;
    let active = true;
    setError('');
    setBookingLoading(true);
    void Promise.all([
      call<Reservation[]>('/customer/me/reservations'),
      call<Omit<WaitlistEntry, 'store_name'>[]>('/customer/me/waitlist'),
    ]).then(async ([reservations, entries]) => {
      if (!active) return;
      setHistory(reservations);
      const uniqueStoreIds = [...new Set([...entries, ...reservations].map((entry) => entry.store_id))];
      const stores: Record<string, StoreDetail> = {};
      await Promise.all(uniqueStoreIds.map(async (storeId) => {
        try {
          const visibleStore = await call<StoreDetail>(`/customer/stores/${encodeURIComponent(storeId)}`);
          stores[storeId] = visibleStore;
        } catch { /* Keep the record visible if the public store detail is unavailable. */ }
      }));
      if (active) {
        setHistoryStores(stores);
        setWaitlistHistory(entries.map((entry) => ({ ...entry, store_name: stores[entry.store_id]?.name || '매장 정보 확인 불가' })));
      }
    }).catch(() => {
      if (active) setError('예약·웨이팅 내역을 불러오지 못했어요. 잠시 후 다시 시도해 주세요.');
    }).finally(() => { if (active) setBookingLoading(false); });
    return () => { active = false; };
  }, [page, bookingReload]);

  React.useEffect(() => {
    if (page !== 'reservation-done' || !confirmed || detail?.id === confirmed.store_id) return;
    const controller = new AbortController();
    void call<StoreDetail>(`/customer/stores/${encodeURIComponent(confirmed.store_id)}`, { signal: controller.signal })
      .then((value) => { if (!controller.signal.aborted) setDetail(value); })
      .catch(() => undefined);
    return () => controller.abort();
  }, [page, confirmed, detail?.id]);

  React.useEffect(() => {
    if (page !== 'booking-list') return;
    const timer = window.setInterval(() => setBookingReload(value => value + 1), 10000);
    return () => window.clearInterval(timer);
  }, [page]);

  React.useEffect(() => {
    if (page !== 'detail' || !store || detail?.id === store.id) return;
    let active = true;
    setDetail(null); setDetailLoading(true);
    void call<StoreDetail>(`/customer/stores/${encodeURIComponent(store.id)}`)
      .then((value) => { if (active) setDetail(value); })
      .catch(() => { if (active) setError('매장 상세를 불러오지 못했어요. 잠시 후 다시 시도해 주세요.'); })
      .finally(() => { if (active) setDetailLoading(false); });
    return () => { active = false; };
  }, [page, store?.id, detail?.id]);

  const search = () => { void runSearch(query); };
  const retrySearch = () => {
    if (query.trim()) search();
    else if (location) void runDiscovery(location);
    else onChooseRegion();
  };
  const availability = async () => {
    if (!store || !start || party < 1) { setError('매장, 예약 일시와 인원을 확인해 주세요.'); return; }
    setError(''); setBusy(true);
    try {
      const plan = await call<Plan>(`/customer/stores/${encodeURIComponent(store.id)}/reservation-floor-plan?scheduled_start=${encodeURIComponent(new Date(start).toISOString())}&party_size=${party}`);
      setPlan(plan); setTableId(''); go('reservation-form');
    } catch (e) { setError(bookingErrorText(e, '예약 가능한 좌석을 확인하지 못했어요. 잠시 후 다시 시도해 주세요.')); }
    finally { setBusy(false); }
  };
  const submit = async () => {
    if (!store || !tableId) return;
    setError(''); setBusy(true);
    try {
      const currentDetail = changing || detail?.id === store.id
        ? detail
        : await call<StoreDetail>(`/customer/stores/${encodeURIComponent(store.id)}`);
      const selection = { table_id: tableId, scheduled_start: new Date(start).toISOString(), party_size: party };
      const result = changing
        ? await call<Reservation>(`${reservationPath(changing.is_demo)}/${encodeURIComponent(changing.id)}`, { method: 'PATCH', body: JSON.stringify(selection) })
        : await call<Reservation>(reservationPath(currentDetail?.is_demo), { method: 'POST', body: JSON.stringify({ store_id: store.id, ...selection }) });
      setChangedFrom(changing); setChanging(null);
      setConfirmed(result); go('reservation-done');
    } catch (e) { setError(bookingErrorText(e, changing ? '예약을 변경하지 못했어요. 기존 예약은 그대로 유지돼요.' : '예약하지 못했어요. 잠시 후 다시 시도해 주세요.')); }
    finally { setBusy(false); }
  };
  // 예약 내역의 `변경`: 같은 매장·기존 날짜·인원으로 일정 선택 화면을 연다. 기존 예약은 변경이 성공할 때까지 유지된다.
  const startChange = (reservation: Reservation) => {
    setError(''); setChangedFrom(null); setChanging(reservation);
    setStore({ id: reservation.store_id, name: reservation.store_name, address: '' });
    setParty(reservation.party_size);
    setServiceDate(new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Seoul', year: 'numeric', month: '2-digit', day: '2-digit' }).format(new Date(reservation.scheduled_start)));
    void call<StoreDetail>(`/customer/stores/${encodeURIComponent(reservation.store_id)}`)
      .then(value => { setStore({ id: value.id, name: value.name, address: value.address }); setDetail(value); })
      .catch(() => undefined);
    go('reservation');
  };
  // 예약·좌석 화면이 아닌 곳으로 나가면 변경 모드를 끝낸다(다음 예약이 변경으로 처리되지 않게).
  React.useEffect(() => { if (!['reservation', 'reservation-form'].includes(page)) setChanging(null); }, [page]);
  const joinWaiting = async () => {
    if (!store || !waitingAllowed) return;
    setError(''); setBusy(true);
    try {
      setWait(await call<WaitlistStatus>('/customer/me/waitlist', { method: 'POST', body: JSON.stringify({ store_id: store.id, party_size: party }) }));
      go('waiting-done');
    } catch (e) { setError(bookingErrorText(e, '웨이팅을 신청하지 못했어요. 잠시 후 다시 시도해 주세요.')); setWaitlistRefresh(value => value + 1); }
    finally { setBusy(false); }
  };
  const confirmCancel = async () => {
    if (!cancelTarget || cancellingId) return;
    const target = cancelTarget;
    setCancellingId(target.item.id);
    setError('');
    try {
      const path = target.kind === 'reservation' ? `${reservationPath(target.item.is_demo)}/${encodeURIComponent(target.item.id)}/cancel` : `/customer/me/waitlist/${encodeURIComponent(target.item.id)}/cancel`;
      const result = await call<Reservation | WaitlistStatus>(path, { method: 'POST' });
      if (target.kind === 'reservation') {
        const reservation = result as Reservation;
        setConfirmed((previous) => previous?.id === reservation.id ? reservation : previous);
      }
      setCancelTarget(null);
      setBookingReload((count) => count + 1);
    } catch {
      setError(target.kind === 'reservation' ? '예약을 취소하지 못했어요. 예약 상태를 확인한 뒤 다시 시도해 주세요.' : '웨이팅을 취소하지 못했어요. 이미 입장했거나 취소된 웨이팅인지 확인해 주세요.');
    } finally {
      setCancellingId(null);
    }
  };


  const confirmedStore = confirmed && detail?.id === confirmed.store_id ? detail : null;
  return <Box className="customer-screen" sx={{ minHeight: '100dvh', maxWidth: 480, mx: 'auto', bgcolor: '#fff' }}>
    <CustomerMainHeader onNavigate={go} showBack />
    <Box sx={{ px: 2, pt: '76px', pb: 11 }}>
    {error && page !== 'search' && page !== 'booking-list' && !(page === 'detail' && !store) && <Alert severity="error" sx={{ mb: 2, borderRadius: 2 }}>{error}</Alert>}
    {page === 'booking-list' ? <>
      <Typography component="h1" variant="h5" fontWeight={800} sx={{ mb: 2 }}>예약 · 웨이팅 내역</Typography>
      {/* 매장이 호출한 예약·웨이팅은 탭과 상관없이 맨 위에 강조한다. 누르면 해당 탭의 진행중 목록으로 이동. */}
      {(waitlistHistory.some((entry) => entry.is_called) || history.some((r) => r.status === 'called')) && <Stack spacing={0.75} sx={{ mb: 2 }}>
        {waitlistHistory.filter((entry) => entry.is_called).map((entry) => <CustomerCallAlert key={`w-${entry.id}`} storeName={entry.store_name} kind="waitlist" actionLabel="확인" onOpen={() => setHistoryType('waitlist')} />)}
        {history.filter((r) => r.status === 'called').map((r) => <CustomerCallAlert key={`r-${r.id}`} storeName={r.store_name} kind="reservation" actionLabel="확인" onOpen={() => setHistoryType('reservation')} />)}
      </Stack>}
      <Tabs value={historyType} onChange={(_, value) => { setHistoryType(value); setEditingPast(false); }} variant="fullWidth" aria-label="예약·웨이팅 내역 종류" sx={{ borderBottom: 1, borderColor: 'divider' }}>
        <Tab value="reservation" label="예약 내역" />
        <Tab value="waitlist" label="웨이팅 내역" />
      </Tabs>
      {bookingLoading && !history.length && !waitlistHistory.length && <CircularProgress size={20} sx={{ mt: 2 }} aria-label="내역을 불러오는 중" />}
      {error && <Alert severity="error" sx={{ mt: 2 }} action={<Button color="inherit" size="small" onClick={() => setBookingReload((count) => count + 1)}>다시 시도</Button>}>{error}</Alert>}
      {!bookingLoading && !error && !(historyType === 'reservation' ? history.length : waitlistHistory.length) &&
        <Box sx={{ mt: 3 }}><CustomerEmptyState icon="calendar" title={historyType === 'reservation' ? '아직 예약 내역이 없어요' : '아직 웨이팅 내역이 없어요'} description="매장을 찾아 예약하거나 웨이팅을 걸어 보세요." /></Box>}
      {historyType === 'reservation' ? (() => {
        const upcoming = history.filter((r) => activeReservation(r.status)).sort((a, b) => +new Date(a.scheduled_start) - +new Date(b.scheduled_start));
        const past = history.filter((r) => !activeReservation(r.status)).sort((a, b) => +new Date(b.scheduled_start) - +new Date(a.scheduled_start));
        return <>
          {upcoming.length > 0 && <BookingSection title="다가오는 예약" count={upcoming.length}>
            {upcoming.map((r) => <ActiveBookingCard key={r.id} name={r.store_name} store={historyStores[r.store_id]} status={reservationStatusOf(r.status)}
              onOpen={onStoreOpen && (() => onStoreOpen(r.store_id))}
              figure={dDayText(r.scheduled_start)} headline={formatDateTime(r.scheduled_start, historyStores[r.store_id]?.timezone)}
              detail={[r.party_size + '명', tableText(r.table_label)].filter(Boolean).join(' · ')}
              actions={<>
                {r.status === 'confirmed' && <Button variant="outlined" disabled={Boolean(cancellingId)} onClick={() => startChange(r)}>예약 변경</Button>}
                <Button variant="outlined" color="error" disabled={Boolean(cancellingId)} onClick={() => setCancelTarget({ kind: 'reservation', item: r })}>예약 취소</Button>
              </>} />)}
          </BookingSection>}
          {past.length > 0 && <BookingSection title="지난 예약" count={past.length} action={past.some((r) => r.can_dismiss) && <EditToggle editing={editingPast} onToggle={() => setEditingPast((value) => !value)} />}>
            <Paper variant="outlined" sx={{ borderRadius: 3, overflow: 'hidden' }}>
              {past.map((r) => <PastBookingRow key={r.id} editing={editingPast} name={r.store_name} store={historyStores[r.store_id]} status={reservationStatusOf(r.status)}
                meta={[shortDateTime(r.scheduled_start, historyStores[r.store_id]?.timezone), r.party_size + '명'].join(' · ')}
                onOpen={onStoreOpen && (() => onStoreOpen(r.store_id))} onDismiss={r.can_dismiss ? () => askDismiss('reservations', r.id) : undefined} />)}
            </Paper>
          </BookingSection>}
        </>;
      })() : (() => {
        // 호출 만료(call_expired)도 아직 취소할 수 있어 진행 중으로 둔다.
        const isLive = (entry: WaitlistEntry) => activeWaitlist(entry.status) || entry.status === 'call_expired';
        const live = waitlistHistory.filter(isLive);
        const past = waitlistHistory.filter((entry) => !isLive(entry)).sort((a, b) => +new Date(b.registered_at ?? 0) - +new Date(a.registered_at ?? 0));
        return <>
          {live.length > 0 && <BookingSection title="진행 중인 웨이팅" count={live.length}>
            {live.map((entry) => <ActiveBookingCard key={entry.id} name={entry.store_name} store={historyStores[entry.store_id]} status={waitlistToneOf(entry)}
              onOpen={onStoreOpen && historyStores[entry.store_id] ? () => onStoreOpen(entry.store_id) : undefined}
              figure={entry.is_called ? '입장' : entry.position ? `${entry.position}번째` : `${entry.waiting_team_count}팀`}
              headline={entry.is_called ? '지금 매장으로 입장해 주세요' : entry.status === 'call_expired' ? '호출 시간이 지났어요. 매장에 문의해 주세요' : entry.position ? `내 앞 ${entry.position - 1}팀 · 전체 ${entry.waiting_team_count}팀 대기` : `전체 ${entry.waiting_team_count}팀 대기`}
              detail={[entry.party_size ? entry.party_size + '명' : '', entry.registered_at ? shortDateTime(entry.registered_at, historyStores[entry.store_id]?.timezone) + ' 신청' : ''].filter(Boolean).join(' · ')}
              actions={<Button variant="outlined" color="error" disabled={Boolean(cancellingId)} onClick={() => setCancelTarget({ kind: 'waitlist', item: entry })}>웨이팅 취소</Button>} />)}
          </BookingSection>}
          {past.length > 0 && <BookingSection title="지난 웨이팅" count={past.length} action={past.some((entry) => entry.can_dismiss) && <EditToggle editing={editingPast} onToggle={() => setEditingPast((value) => !value)} />}>
            <Paper variant="outlined" sx={{ borderRadius: 3, overflow: 'hidden' }}>
              {past.map((entry) => <PastBookingRow key={entry.id} editing={editingPast} name={entry.store_name} store={historyStores[entry.store_id]} status={waitlistToneOf(entry)}
                meta={[entry.registered_at ? shortDateTime(entry.registered_at, historyStores[entry.store_id]?.timezone) : '', entry.party_size ? entry.party_size + '명' : ''].filter(Boolean).join(' · ')}
                onOpen={onStoreOpen && historyStores[entry.store_id] ? () => onStoreOpen(entry.store_id) : undefined}
                onDismiss={entry.can_dismiss ? () => askDismiss('waitlist', entry.id) : undefined} />)}
            </Paper>
          </BookingSection>}
        </>;
      })()}    </> : page === 'waiting-done' ? <>
      <Paper variant="outlined" sx={{ p: 2.5, borderRadius: 3, textAlign: 'center' }}>
        <Typography variant="h5" fontWeight={800} letterSpacing="-0.04em">웨이팅 신청 완료</Typography>
        <Typography variant="body2" color="text.secondary" sx={{ mt: 1 }}>{store?.name} · {party}명 · 현재 {wait?.waiting_team_count ?? '-'}팀 대기</Typography>
        <Button variant="contained" fullWidth sx={{ mt: 2.5, minHeight: 48 }} onClick={() => go('booking-list')}>내역 확인하기</Button>
      </Paper>
    </> : page === 'waiting' ? <>
      <Typography variant="h5" fontWeight={800} letterSpacing="-0.04em">웨이팅 신청</Typography>
      <Typography variant="body2" color="text.secondary" sx={{ mt: 0.75, mb: 2 }}>예약 가능한 자리가 없을 때 대기 순서에 등록할 수 있어요.</Typography>
      <Paper variant="outlined" sx={{ p: 2, borderRadius: 2.5 }}>
        <Typography variant="subtitle2" fontWeight={800} sx={{ mb: 1 }}>{store?.name || '매장 선택 필요'}</Typography>
        <TextField fullWidth label="방문 인원" type="number" value={party} onChange={e => setParty(Number(e.target.value))} inputProps={{ min: 1, max: 100 }} />
        {!Number.isInteger(party) || party < 1 || party > 100 ? <Alert severity="info" sx={{ mt: 1.5 }}>방문 인원은 1~100명으로 입력해 주세요.</Alert> : waitlistChecking ? <Typography variant="body2" sx={{ mt: 1.5 }}>웨이팅 가능 여부를 확인하고 있어요.</Typography> : waitlistCheckError ? <Alert severity="warning" sx={{ mt: 1.5 }} action={<Button color="inherit" size="small" onClick={() => setWaitlistRefresh(value => value + 1)}>다시 확인</Button>}>웨이팅 가능 여부를 확인하지 못했어요.</Alert> : currentWaitlistEligibility && !currentWaitlistEligibility.can_join ? <Alert severity="info" sx={{ mt: 1.5 }}>{(currentWaitlistEligibility.guidance ?? waitlistReasonText(currentWaitlistEligibility.reason))}</Alert> : null}
        <Button fullWidth variant="contained" disabled={busy || !waitingAllowed} onClick={() => void joinWaiting()} sx={{ mt: 1.5, minHeight: 48 }}>{busy ? '신청 중…' : '웨이팅 신청'}</Button>
      </Paper>
    </> : page === 'reservation-done' ? <>
      {confirmed ? <Stack spacing={2.25}>
        <Stack alignItems="center" textAlign="center" spacing={1} sx={{ py: 2 }}>
          <Box aria-hidden sx={{ display: 'grid', placeItems: 'center', width: 44, height: 44, borderRadius: '50%', bgcolor: customerColors.navy, color: '#fff', fontSize: 25 }}>{activeReservation(confirmed.status) ? '✓' : '–'}</Box>
          <Typography component="h1" variant="h5" fontWeight={800}>{confirmed.status === 'cancelled' ? '예약이 취소되었습니다' : changedFrom ? '예약이 변경되었습니다' : '예약이 확정되었습니다'}</Typography>
          {activeReservation(confirmed.status) && <Typography color="text.secondary">방문을 기다리고 있어요.</Typography>}
        </Stack>
        <Paper variant="outlined" sx={{ overflow: 'hidden', borderRadius: 3 }}>
          <ButtonBase disabled={!onStoreOpen} onClick={() => onStoreOpen?.(confirmed.store_id)} sx={{ display: 'block', width: '100%', textAlign: 'left' }}>
            <BookingPhoto store={confirmedStore} sx={{ width: '100%', aspectRatio: '2.9 / 1' }} />
            <Stack direction="row" alignItems="center" justifyContent="space-between" sx={{ p: 2 }}>
              <Box><Typography variant="h6" fontWeight={800}>{confirmed.store_name}</Typography>
                {confirmedStore?.introduction && <Typography variant="body2" color="text.secondary">{confirmedStore.introduction}</Typography>}</Box>
              {onStoreOpen && <ChevronIcon size={16} />}
            </Stack>
          </ButtonBase>
        </Paper>
        <BookingDetails title="예약 정보" fields={[
          ['예약 일시', formatDateTime(confirmed.scheduled_start, confirmedStore?.timezone)],
          ['인원', confirmed.party_size + '명'], ['테이블', confirmed.table_label], ['지점', confirmedStore?.address],
        ]} />
        <BookingDetails title="예약자 정보" fields={[
          ['이름', confirmed.contact_name || customerName], ['연락처', confirmed.contact_phone],
        ]} />
        {changedFrom && <Typography variant="caption" color="text.secondary">변경 전 {formatDateTime(changedFrom.scheduled_start, confirmedStore?.timezone)} · {changedFrom.party_size}명</Typography>}
        {activeReservation(confirmed.status) && <Stack direction="row" gap={1}>
          {confirmed.status === 'confirmed' && <Button fullWidth variant="outlined" disabled={Boolean(cancellingId)} onClick={() => startChange(confirmed)}>예약 변경</Button>}
          <Button fullWidth variant="contained" disabled={Boolean(cancellingId)} onClick={() => setCancelTarget({ kind: 'reservation', item: confirmed })}>예약 취소</Button>
        </Stack>}
      </Stack> : <CustomerEmptyState icon="calendar" title="예약 확인 정보가 없어요" description="내역에서 예약 상태를 확인해 주세요." />}
      <Button fullWidth variant="outlined" sx={{ mt: 2, minHeight: 44 }} onClick={() => go('booking-list')}>내 예약 확인</Button>
    </> : page === 'reservation-form' ? <>
      <Typography variant="h5" fontWeight={800} letterSpacing="-0.04em">{changing ? '변경할 좌석 선택' : '좌석 선택'}</Typography>
      {changing && <Alert severity="info" sx={{ mt: 1.25, borderRadius: 2 }}>지금 예약한 자리는 시간이 겹치면 예약 불가로 보일 수 있어요. 변경이 실패하면 기존 예약이 그대로 유지돼요.</Alert>}
      <Typography variant="body2" color="text.secondary" sx={{ mt: 0.75, mb: 2 }}>{store?.name ? `${store.name} · ` : ''}예약자는 로그인한 계정으로 기록됩니다.</Typography>
      <Paper variant="outlined" sx={{ p: 2, borderRadius: 2.5 }}>
        <Typography variant="subtitle2" fontWeight={800} sx={{ mb: 1.25 }}>매장 테이블 배치{start ? ` · ${new Date(start).toLocaleString('ko-KR', { timeZone: detail?.timezone || 'Asia/Seoul', month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit' })}` : ''}</Typography>
        {plan && <ReservationFloorPlan plan={plan} tableId={tableId} setTableId={setTableId} />}
        <Typography variant="subtitle2" fontWeight={800} sx={{ mb: 1.25 }}>예약 가능한 좌석</Typography>
        <Stack spacing={1}>{tables.map(t => <Button key={t.table_id} variant={tableId === t.table_id ? 'contained' : 'outlined'} disabled={!t.is_available} onClick={() => setTableId(t.table_id)} sx={{ minHeight: 48, justifyContent: 'space-between' }}>{t.label}<Typography component="span" variant="caption" sx={{ color: tableId === t.table_id ? 'inherit' : 'text.secondary' }}>최대 {t.max_capacity}인 {t.is_available ? '' : '· 예약 불가'}</Typography></Button>)}</Stack>
        {tables.length === 0 && <Alert severity="info" sx={{ borderRadius: 2 }}>선택할 좌석이 없습니다.</Alert>}
      </Paper>
      <Button fullWidth variant="contained" sx={{ mt: 1.5, minHeight: 48 }} disabled={busy || !tableId} onClick={() => void submit()}>{changing ? '이 자리로 변경' : '예약 확정'}</Button>
    </> : page === 'reservation' ? <ReservationSchedulePicker
      storeName={store?.name ?? null} timeZone={detail?.timezone || 'Asia/Seoul'}
      serviceDate={serviceDate} onServiceDateChange={setServiceDate} party={party} onPartyChange={setParty}
      slots={slots} slotsLoading={slotsLoading} slotsError={slotsError} slotsNotice={slotsNotice} start={start} onStartChange={setStart}
      busy={busy} onNext={() => void availability()} onFindStore={() => go('search')}
      changeFrom={changing} />
    : page === 'detail' && !store && error ? <Stack spacing={1.5} sx={{ pt: 1 }}>
      {/* 매장을 찾지 못하면 검색 화면으로 넘어가지 않고 안내와 이동 버튼만 보여준다. */}
      <CustomerEmptyState title="매장 정보를 찾을 수 없어요" description="매장이 비공개로 바뀌었거나 주소가 잘못되었을 수 있어요." />
      <Button fullWidth variant="outlined" onClick={() => go('search')} sx={{ minHeight: 44, borderRadius: 2, color: customerColors.navy, borderColor: customerColors.border, fontWeight: 700 }}>매장 검색으로 가기</Button>
    </Stack> : page === 'detail' && store ? <>
      <CustomerStoreDetail detail={detail?.id === store.id ? detail : null} loading={detailLoading} fallbackName={store.name} fallbackAddress={store.address} waitlistParty={party} onWaitlistPartyChange={setParty} waitlistAvailable={waitingAllowed} waitlistReason={currentWaitlistEligibility && !currentWaitlistEligibility.can_join ? (currentWaitlistEligibility.guidance ?? waitlistReasonText(currentWaitlistEligibility.reason)) : null} waitlistChecking={waitlistChecking} waitlistCheckError={waitlistCheckError} onWaitlistRetry={() => setWaitlistRefresh(value => value + 1)} onReserve={() => go('reservation')} onWaiting={() => go('waiting')} onInterestSettings={() => go('preferences')} />
    </> : <>
      <Typography variant="h5" fontWeight={800} letterSpacing="-0.04em">매장 검색</Typography>
      <Stack direction="row" alignItems="center" justifyContent="space-between" sx={{ mt: 0.75, mb: 2 }}>
        <Typography variant="body2" color="text.secondary">매장 이름이나 메뉴로 찾아보세요.</Typography>
        {/* 홈 화면 지역 칩과 같은 모양(핀 + 지역 + 아래 화살표) */}
        <Button size="small" onClick={onChooseRegion} aria-label={`지역 선택, 현재 ${location && 'region' in location ? location.region : location ? '내 주변' : '선택 안 함'}`}
          startIcon={<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M19 10c0 5-7 11-7 11S5 15 5 10a7 7 0 1 1 14 0Z" /><circle cx="12" cy="10" r="2.2" /></svg>}
          endIcon={<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="m6 9 6 6 6-6" /></svg>}
          sx={{ flexShrink: 0, minHeight: 36, borderRadius: 99, px: 1.35, color: customerColors.navy, bgcolor: '#fff', border: `1px solid ${customerColors.border}`, fontSize: 12, fontWeight: 700, lineHeight: 1, whiteSpace: 'nowrap', '&:hover': { bgcolor: customerColors.secondaryBackground }, '& .MuiButton-startIcon': { mr: 0.65 }, '& .MuiButton-endIcon': { ml: 0.15, mr: -0.25 } }}>
          {location && 'region' in location ? location.region : location ? '내 주변' : '지역 선택'}
        </Button>
      </Stack>
      <Stack component="form" direction="row" spacing={1} sx={{ mb: 2.5 }} onSubmit={(event: React.FormEvent<HTMLFormElement>) => { event.preventDefault(); search(); }}><TextField fullWidth label="매장명 또는 메뉴" value={query} onChange={e => setQuery(e.target.value)} sx={{ '& .MuiOutlinedInput-root': { height: 46, borderRadius: 2.5, bgcolor: customerColors.secondaryBackground }, '& .MuiOutlinedInput-root:hover:not(.Mui-focused) .MuiOutlinedInput-notchedOutline': { borderColor: 'rgba(0, 0, 0, 0.23)' }, '& .MuiOutlinedInput-input': { py: 0 }, '& .MuiInputLabel-root:not(.MuiInputLabel-shrink)': { transform: 'translate(14px, 12px) scale(1)' } }} /><Button type="submit" variant="contained" disabled={busy || !query.trim()} sx={{ height: 46, minWidth: 76, borderRadius: 2.5, flexShrink: 0 }}>{busy ? '검색 중…' : '검색'}</Button></Stack>
      <RecentSearches items={recent.items} onSelect={(term) => void runSearch(term)} onRemove={recent.remove} onClear={recent.clear} />
      {onStoreOpen && <RecentStores onStoreOpen={onStoreOpen} />}
      {busy && <Stack direction="row" spacing={1} alignItems="center" role="status" sx={{ py: 2 }}><CircularProgress size={18} /><Typography variant="body2" color="text.secondary">공개 매장을 검색하고 있어요.</Typography></Stack>}
      {!busy && error && <Alert severity="error" action={<Button color="inherit" size="small" onClick={retrySearch}>다시 시도</Button>}>{error}</Alert>}
      {externalError && <Alert severity="warning" sx={{ mb: 2 }}>{externalError === 'KAKAO_LOCAL_NOT_CONFIGURED' ? '카카오 매장 검색 설정이 필요합니다. EatLog 매장은 계속 검색할 수 있습니다.' : '카카오 매장 검색을 잠시 사용할 수 없습니다. EatLog 매장은 계속 검색할 수 있습니다.'}</Alert>}
      {!busy && !error && searchCompleted && places.length === 0 && <Alert severity="info">{query.trim() ? '검색 결과가 없어요. 매장명이나 메뉴를 바꿔 검색해 보세요.' : '이 지역에 공개된 매장이 아직 없습니다.'}</Alert>}
      {!busy && !error && !searchCompleted && <Stack spacing={1} sx={{ py: 1.5 }}><Typography variant="body2" color="text.secondary">매장명이나 메뉴를 검색해 보세요.</Typography><Button variant="outlined" onClick={onChooseRegion} sx={{ alignSelf: 'flex-start' }}>지역을 선택해 매장 목록 보기</Button></Stack>}
      {places.length > 0 && <StoreResults places={places} onOpen={place => {
        setStore(place);
        if (onStoreOpen) onStoreOpen(place.id); else go('detail');
      }} />}
      {nextPage && <Button fullWidth variant="outlined" disabled={busy} onClick={() => void runSearch(submittedQuery.current, nextPage)} sx={{ mt: 1 }}>더 보기</Button>}
    </>}
    </Box>
    <CustomerBottomNav page={page} onNavigate={go} />
    <MessageDialog open={Boolean(dismissTarget)} onClose={() => { if (!dismissing) setDismissTarget(null); }} tone="delete"
      title="이 내역을 삭제하시겠습니까?" description={<>
        내 예약·웨이팅 목록에서 이 내역을 숨깁니다.
        {dismissError && <Alert severity="error" sx={{ mt: 1 }}>{dismissError}</Alert>}
      </>}>
      <Button autoFocus variant="outlined" disabled={dismissing} onClick={() => setDismissTarget(null)}>취소</Button>
      <Button variant="contained" color="error" disabled={dismissing} onClick={() => void dismissHistory()}>삭제하기</Button>
    </MessageDialog>
    <MessageDialog open={Boolean(cancelTarget)} onClose={() => { if (!cancellingId) setCancelTarget(null); }} tone="delete"
      title={cancelTarget?.kind === 'waitlist' ? '웨이팅을 취소할까요?' : '예약을 취소할까요?'} description={<>
        {cancelTarget && <Typography variant="body2" color="text.secondary">{cancelTarget.kind === 'reservation'
          ? `${cancelTarget.item.store_name} · ${formatDateTime(cancelTarget.item.scheduled_start)} · ${cancelTarget.item.party_size}명`
          : `${cancelTarget.item.store_name} · ${cancelTarget.item.position ? `${cancelTarget.item.position}번째 대기` : waitlistLabel(cancelTarget.item)}`}</Typography>}
        {cancelTarget?.kind === 'waitlist' && <Typography variant="body2" color="text.secondary" sx={{ mt: 1 }}>취소하면 대기 순서가 사라지고 되돌릴 수 없어요.</Typography>}
        {error && <Alert severity="error" sx={{ mt: 1.5 }}>{error}</Alert>}
      </>}>
        <Button autoFocus variant="outlined" onClick={() => setCancelTarget(null)} disabled={Boolean(cancellingId)}>돌아가기</Button>
        <Button color="error" variant="contained" onClick={() => void confirmCancel()} disabled={Boolean(cancellingId)}>{cancellingId ? '취소 중…' : cancelTarget?.kind === 'waitlist' ? '웨이팅 취소하기' : '예약 취소하기'}</Button>
    </MessageDialog>
  </Box>;
}

function BookingPhoto({ store, sx }: { store?: StoreDetail | null; sx: SxProps<Theme> }) {
  const url = store?.image_urls?.[0]?.replace(/\/full$/, '/thumb');
  return <Box sx={sx}>
    {store && url ? <Box component="img" decoding="async" src={`/api${url}`} alt={`${store.name} 대표 사진`} loading="lazy" sx={{ display: 'block', width: '100%', height: '100%', objectFit: 'cover' }} />
      : <Box aria-hidden sx={{ width: '100%', height: '100%', bgcolor: customerColors.secondaryBackground }} />}
  </Box>;
}

// 내역 상태 표시: 둥근 알약에 연한 바탕 + 진한 글자. 진한 바탕(예약 확정 남색)은 연한 하늘색 바탕 + 남색 글자로 바꾼다.
function BookingStatusDot({ tone }: { tone: RecordTone }) {
  const solid = tone.fg.toLowerCase() === '#fff';
  return <Box component="span" sx={{ flexShrink: 0, display: 'inline-flex', alignItems: 'center', justifyContent: 'center', height: 24, px: 1.1, borderRadius: 99,
    fontSize: 12, fontWeight: 700, lineHeight: 1, whiteSpace: 'nowrap', bgcolor: solid ? customerColors.selected : tone.bg, color: solid ? tone.bg : tone.fg }}>{tone.label}</Box>;
}

const CHEVRON = <Box component="svg" aria-hidden viewBox="0 0 16 16" sx={{ width: 16, height: 16, display: 'block', flexShrink: 0, color: customerColors.disabledText }}>
  <path d="M6 3.5 10.5 8 6 12.5" fill="none" stroke="currentColor" strokeWidth={1.6} strokeLinecap="round" strokeLinejoin="round" />
</Box>;
const dDayText = (value: string) => {
  const target = new Date(value); const today = new Date();
  const days = Math.round((new Date(target.getFullYear(), target.getMonth(), target.getDate()).getTime() - new Date(today.getFullYear(), today.getMonth(), today.getDate()).getTime()) / 86400000);
  return days <= 0 ? '오늘' : days === 1 ? '내일' : `D-${days}`;
};
const shortDateTime = (value: string, timeZone = 'Asia/Seoul') => new Date(value).toLocaleString('ko-KR', { month: 'numeric', day: 'numeric', weekday: 'short', hour: 'numeric', minute: '2-digit', timeZone });

// 내역 구역 제목(다가오는 예약 2 / 지난 예약 5).
function EditToggle({ editing, onToggle }: { editing: boolean; onToggle: () => void }) {
  return <ButtonBase onClick={onToggle} sx={{ ml: 'auto', px: 0.75, py: 0.25, borderRadius: 1, fontSize: 13, fontWeight: 700, color: editing ? customerColors.navy : customerColors.secondaryText }}>{editing ? '완료' : '편집'}</ButtonBase>;
}

function BookingSection({ title, count, action, children }: { title: string; count: number; action?: React.ReactNode; children: React.ReactNode }) {
  return <Box component="section" sx={{ mt: 3 }}>
    <Stack direction="row" alignItems="baseline" gap={0.75} sx={{ mb: 1.25 }}>
      <Typography component="h2" sx={{ fontSize: 16, fontWeight: 800, letterSpacing: '-0.02em' }}>{title}</Typography>
      <Typography sx={{ fontSize: 14, fontWeight: 800, color: customerColors.navy }}>{count}</Typography>
      {action}
    </Stack>
    <Stack spacing={1.25}>{children}</Stack>
  </Box>;
}

// 진행 중 카드: 매장 줄(사진·이름·상태) → 큰 일정(D-day/대기 순번 + 날짜·안내) → 하단 버튼.
function ActiveBookingCard({ name, store, status, onOpen, figure, headline, detail, actions }: {
  name: string; store?: StoreDetail; status: RecordTone; onOpen?: () => void; figure: string; headline: string; detail: string; actions?: React.ReactNode;
}) {
  const head = <>
    <BookingPhoto store={store} sx={{ width: 44, height: 44, flexShrink: 0, borderRadius: '10px', overflow: 'hidden' }} />
    <Typography component="h3" noWrap sx={{ flex: 1, minWidth: 0, fontSize: 16, fontWeight: 800, letterSpacing: '-0.02em', textAlign: 'left' }}>{name}</Typography>
    <BookingStatusDot tone={status} />
    {onOpen && CHEVRON}
  </>;
  const headSx = { width: '100%', display: 'flex', alignItems: 'center', gap: 1.25, justifyContent: 'flex-start' };
  return <Paper variant="outlined" sx={{ borderRadius: '16px', p: 1.75, boxShadow: '0 2px 10px rgba(16,40,65,.06)' }}>
    {onOpen ? <ButtonBase onClick={onOpen} aria-label={`${name} 매장 보기`} sx={{ ...headSx, borderRadius: 1.5 }}>{head}</ButtonBase> : <Box sx={headSx}>{head}</Box>}
    <Stack direction="row" alignItems="center" gap={1.5} sx={{ mt: 1.5, p: 1.5, borderRadius: '12px', bgcolor: customerColors.secondaryBackground }}>
      <Typography sx={{ flexShrink: 0, minWidth: 52, fontSize: 20, fontWeight: 800, letterSpacing: '-0.03em', color: customerColors.navy, textAlign: 'center' }}>{figure}</Typography>
      <Box sx={{ minWidth: 0, pl: 1.5, borderLeft: `1px solid ${customerColors.border}` }}>
        <Typography sx={{ fontSize: 14.5, fontWeight: 700, color: customerColors.text }}>{headline}</Typography>
        {detail && <Typography sx={{ mt: 0.25, fontSize: 13, color: customerColors.secondaryText }}>{detail}</Typography>}
      </Box>
    </Stack>
    {actions && <Stack direction="row" gap={1} sx={{ mt: 1.25, '& > button': { flex: 1, minHeight: 40, borderRadius: '10px', fontWeight: 700, borderColor: customerColors.border } }}>{actions}</Stack>}
  </Paper>;
}

// 지난 내역 한 줄: 작은 사진·이름·날짜 + 상태 + 오른쪽 끝 고정 칸(평소 ›, 편집 모드에서는 삭제 버튼).
// 오른쪽 칸 폭을 고정해 삭제 가능 여부·모드와 상관없이 상태 알약 위치가 줄마다 같다.
function PastBookingRow({ name, store, status, meta, editing, onOpen, onDismiss }: {
  name: string; store?: StoreDetail; status: RecordTone; meta: string; editing: boolean; onOpen?: () => void; onDismiss?: () => void;
}) {
  const openable = Boolean(onOpen) && !editing;
  const body = <>
    <BookingPhoto store={store} sx={{ width: 40, height: 40, flexShrink: 0, borderRadius: '8px', overflow: 'hidden' }} />
    <Box sx={{ flex: 1, minWidth: 0, textAlign: 'left' }}>
      <Typography noWrap sx={{ fontSize: 14.5, fontWeight: 700, color: customerColors.text }}>{name}</Typography>
      <Typography noWrap sx={{ mt: 0.2, fontSize: 12.5, color: customerColors.secondaryText }}>{meta}</Typography>
    </Box>
    <BookingStatusDot tone={status} />
  </>;
  const rowSx = { flex: 1, minWidth: 0, display: 'flex', alignItems: 'center', gap: 1.25, justifyContent: 'flex-start', pl: 1.5, py: 1.25 };
  return <Stack direction="row" alignItems="center" sx={{ pr: 0.75, '& + &': { borderTop: `1px solid ${customerColors.border}` } }}>
    {openable ? <ButtonBase onClick={onOpen} aria-label={`${name} 매장 보기`} sx={rowSx}>{body}</ButtonBase> : <Box sx={rowSx}>{body}</Box>}
    <Box sx={{ width: 36, height: 36, ml: 0.5, flexShrink: 0, display: 'grid', placeItems: 'center' }}>
      {editing
        ? onDismiss && <IconButton aria-label={`${name} 내역 삭제`} onClick={onDismiss} sx={{ width: 36, height: 36, color: customerColors.error }}><TrashIcon /></IconButton>
        : onOpen && <ButtonBase onClick={onOpen} aria-hidden tabIndex={-1} sx={{ width: 36, height: 36, borderRadius: '50%' }}>{CHEVRON}</ButtonBase>}
    </Box>
  </Stack>;
}
function BookingDetails({ title, fields }: { title: string; fields: [string, string | null | undefined][] }) {
  const visible = fields.filter(([, value]) => Boolean(value));
  if (!visible.length) return null;
  return <Paper variant="outlined" sx={{ p: 2, borderRadius: 3 }}>
    <Typography component="h2" fontWeight={800} sx={{ mb: 0.75 }}>{title}</Typography>
    <Box component="dl" sx={{ m: 0 }}>
      {visible.map(([label, value]) => <Box key={label} sx={{ display: 'grid', gridTemplateColumns: 'minmax(66px, 28%) 1fr', gap: 1, py: 0.9,
        '& + &': { borderTop: 1, borderColor: 'divider' } }}>
        <Typography component="dt" variant="body2" color="text.secondary">{label}</Typography>
        <Typography component="dd" variant="body2" sx={{ m: 0, fontWeight: 650, overflowWrap: 'anywhere' }}>{value}</Typography>
      </Box>)}
    </Box>
  </Paper>;
}
