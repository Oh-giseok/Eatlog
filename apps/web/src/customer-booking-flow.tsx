import React from 'react';
import { Alert, Box, Button, CircularProgress, Dialog, DialogActions, DialogContent, DialogTitle, Paper, Stack, TextField, Typography } from '@mui/material';
import { CustomerBottomNav, CustomerMainHeader } from './customer-bottom-nav';
import { customerColors } from './theme';
import { CustomerEmptyState } from './customer-empty-state';
import { RecordCancelButton, RecordRow, RecordSection, RecordStatus, type RecordTone } from './customer-record-parts';
import { RecentSearches, SearchPlaceCard, useRecentSearches } from './customer-search-parts';
import { CustomerStoreDetail, type CustomerStoreDetailData } from './customer-store-detail';

type Store = { id: string; name: string; address: string };
type Place = Store & { source: 'eatlog' | 'kakao'; category: string | null; place_url: string | null };
type PlaceSearchResponse = { items: Place[]; next_page: number | null; external_error: string | null };
type StoreDetail = CustomerStoreDetailData;
// 예약 상태 코드(confirmed·grace_expired·admitted·cancelled·no_show)를 고객용 한국어 라벨과 색으로 바꾼다.
const reservationStatus: Record<string, { label: string; bg: string; fg: string }> = {
  confirmed: { label: '예약 확정', bg: '#E8F0FB', fg: '#1F5FBF' },
  grace_expired: { label: '도착 확인 중', bg: '#FFF3E0', fg: '#C46A00' },
  admitted: { label: '방문 완료', bg: '#E6F6EF', fg: '#17825A' },
  cancelled: { label: '취소됨', bg: '#F1F3F5', fg: '#6B7684' },
  no_show: { label: '노쇼', bg: '#FDECEE', fg: '#C8323F' },
};
const reservationStatusOf = (status: string) => reservationStatus[status] ?? { label: '확인 중', bg: '#F1F3F5', fg: '#6B7684' };
// 예약일까지 남은 날짜(기기 시간대 기준 달력 날짜 차이).
const dDayLabel = (value: string) => {
  const target = new Date(value); const today = new Date();
  const days = Math.round((new Date(target.getFullYear(), target.getMonth(), target.getDate()).getTime() - new Date(today.getFullYear(), today.getMonth(), today.getDate()).getTime()) / 86400000);
  return days <= 0 ? '오늘' : days === 1 ? '내일' : `D-${days}`;
};
// 예정된 예약의 D-day는 일시 줄 앞에 굵은 글씨로 둔다. 오늘·내일은 주황색.
function DDayText({ value }: { value: string }) {
  const label = dDayLabel(value);
  const soon = label === '오늘' || label === '내일';
  return <Box component="span" sx={{ fontWeight: 800, color: soon ? '#E8590C' : customerColors.navy }}>{label}</Box>;
}
const formatShortDateTime = (value: string) => new Date(value).toLocaleString('ko-KR', { month: 'numeric', day: 'numeric', weekday: 'short', hour: 'numeric', minute: '2-digit' });
const formatDateTime = (value: string) => new Date(value).toLocaleString('ko-KR', { year: 'numeric', month: 'numeric', day: 'numeric', weekday: 'short', hour: 'numeric', minute: '2-digit' });
const waitlistToneOf = (entry: WaitlistEntry): RecordTone => {
  const label = waitlistLabel(entry);
  if (entry.is_called) return { label, bg: '#FFF3E0', fg: '#C46A00' };
  if (entry.status === 'waiting') return { label, bg: '#E8F0FB', fg: '#1F5FBF' };
  if (entry.status === 'admitted') return { label, bg: '#E6F6EF', fg: '#17825A' };
  return { label, bg: '#F1F3F5', fg: '#6B7684' };
};
const waitlistLabel = (entry: WaitlistEntry) => entry.is_called ? '호출됨' : ({ waiting: '대기 중', call_expired: '호출 만료', admitted: '입장 완료', cancelled: '취소' }[entry.status] || entry.status);
type Table = { table_id: string; label: string; max_capacity: number; is_available: boolean; x: number; y: number; width: number; height: number; rotation: number; shape_code: string };
type Plan = { canvas_width: number; canvas_height: number; tables: Table[] };
type ReservationSlots = { timezone: string; slots: { scheduled_start: string; available_table_count: number }[] };
type Reservation = { id: string; store_id: string; store_name: string; scheduled_start: string; party_size: number; status: string };
type WaitlistStatus = { id: string; status: string; position: number | null; waiting_team_count: number };
export type WaitlistEligibility = { store_id: string; party_size: number; can_join: boolean; reason: 'AVAILABLE' | 'WAITLIST_DISABLED' | 'ALREADY_WAITING' | 'NOT_ELIGIBLE' | 'SETUP_UNAVAILABLE' };
const waitlistReasonText = (reason: WaitlistEligibility['reason']) => ({
  AVAILABLE: '웨이팅을 신청할 수 있어요.',
  WAITLIST_DISABLED: '이 매장은 현재 웨이팅을 운영하지 않아요.',
  ALREADY_WAITING: '이 매장에 이미 신청한 웨이팅이 있어요. 내역에서 확인해 주세요.',
  NOT_ELIGIBLE: '지금은 웨이팅을 신청할 수 없어요. 영업시간이나 빈자리를 확인해 주세요.',
  SETUP_UNAVAILABLE: '매장의 웨이팅 설정이 아직 준비되지 않았어요.',
})[reason];
type WaitlistEntry = { id: string; store_id: string; status: string; position: number | null; is_called: boolean; waiting_team_count: number; store_name: string };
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

// 예약·웨이팅 오류를 고객용 문구로 바꾼다. 백엔드에 코드가 생기면 같은 표에 코드도 추가한다.
const bookingErrorMessages: Record<string, string> = {
  AUTH_REQUIRED: '로그인 후 이용할 수 있어요.',
  INVALID_REQUEST: '입력한 날짜와 인원을 다시 확인해 주세요.',
  'Waitlist unavailable': '지금은 웨이팅을 받지 않는 매장이에요.',
  'Waitlist entry is not eligible': '지금은 웨이팅을 신청할 수 없어요. 영업시간이 아니거나 바로 앉을 수 있는 자리가 있어요.',
  'Active waitlist entry already exists': '이 매장에 이미 웨이팅 중이에요. 내역에서 확인해 주세요.',
  'Waitlist entry cannot be cancelled': '이미 입장했거나 종료된 웨이팅이라 취소할 수 없어요.',
  'Reservations unavailable': '지금은 예약을 받지 않는 매장이에요.',
  'Reservation time unavailable': '선택한 시간에는 예약할 수 없어요. 다른 시간을 골라 주세요.',
  'Reservation interval unavailable': '선택한 시간에는 예약할 수 없어요. 다른 시간을 골라 주세요.',
  'Reservation time has passed': '이미 지난 시간이에요. 다른 시간을 골라 주세요.',
  'Table unavailable': '방금 다른 손님이 선택한 자리예요. 다른 자리를 골라 주세요.',
  'Reservation allocation unavailable': '방금 다른 손님이 선택한 자리예요. 다른 자리를 골라 주세요.',
  'Published floor plan changed': '매장 좌석 배치가 바뀌었어요. 다시 선택해 주세요.',
  'Reservation policy changed': '매장 예약 조건이 바뀌었어요. 다시 시도해 주세요.',
  'Reservation cannot be cancelled': '이미 진행된 예약이라 취소할 수 없어요.',
};
const bookingErrorText = (cause: unknown, fallback: string) => {
  const key = (cause instanceof Error ? cause.message : String(cause)).trim();
  if (bookingErrorMessages[key]) return bookingErrorMessages[key];
  if (/policy|floor plan|Store not found/i.test(key)) return '매장의 예약·웨이팅 설정이 아직 준비되지 않았어요.';
  return fallback;
};

export function CustomerBookingFlow({ page, go, initialSearchQuery = '', location, onChooseRegion, onStoreOpen }: { page: string; go: (page: string) => void; initialSearchQuery?: string; location: CustomerDiscoveryLocation | null; onChooseRegion: () => void; onStoreOpen?: (storeId: string) => void }) {
  const [query, setQuery] = React.useState(initialSearchQuery);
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
  const [slotsError, setSlotsError] = React.useState('');
  const [party, setParty] = React.useState(2);
  const [plan, setPlan] = React.useState<Plan | null>(null);
  const [tableId, setTableId] = React.useState('');
  const [history, setHistory] = React.useState<Reservation[]>([]);
  const [waitlistHistory, setWaitlistHistory] = React.useState<WaitlistEntry[]>([]);
  const [bookingLoading, setBookingLoading] = React.useState(false);
  const [bookingReload, setBookingReload] = React.useState(0);
  // 예약과 웨이팅 취소가 같은 확인 창을 쓴다. 서버가 소유자·취소 가능 상태를 다시 확인한다.
  const [cancelTarget, setCancelTarget] = React.useState<{ kind: 'reservation'; item: Reservation } | { kind: 'waitlist'; item: WaitlistEntry } | null>(null);
  const [cancellingId, setCancellingId] = React.useState<string | null>(null);
  const [error, setError] = React.useState('');
  const [busy, setBusy] = React.useState(false);
  const [searchCompleted, setSearchCompleted] = React.useState(false);
  const searchSequence = React.useRef(0);
  const [confirmed, setConfirmed] = React.useState<Reservation | null>(null);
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
    setSlotsLoading(true); setSlotsError(''); setSlots([]); setStart(''); setPlan(null); setTableId('');
    void call<ReservationSlots>(`/customer/stores/${encodeURIComponent(store.id)}/reservation-slots?service_date=${encodeURIComponent(serviceDate)}&party_size=${party}`, { signal: controller.signal })
      .then(result => { if (!controller.signal.aborted) setSlots(result.slots); })
      .catch(() => { if (!controller.signal.aborted) setSlotsError('예약 가능한 시간을 불러오지 못했어요. 다시 선택해 주세요.'); })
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
    if (pageNumber === 1) { setQuery(normalized); addRecent(normalized); }
    setError('');
    if (pageNumber === 1) {
      setPlaces([]); setNextPage(null); setExternalError(null); setSearchCompleted(false);
    }
    setBusy(true);
    try {
      const result = await call<PlaceSearchResponse>(`/customer/places/search?q=${encodeURIComponent(normalized)}&page=${pageNumber}&size=10`);
      if (sequence !== searchSequence.current) return;
      setPlaces(previous => pageNumber === 1 ? result.items : [
        ...previous,
        ...result.items.filter(item => !previous.some(loaded => loaded.source === item.source && loaded.id === item.id)),
      ]);
      setNextPage(result.next_page);
      setExternalError(result.external_error);
      setSearchCompleted(true);
    } catch {
      if (sequence === searchSequence.current) setError('검색 결과를 불러오지 못했어요. 잠시 후 다시 시도해 주세요.');
    } finally {
      if (sequence === searchSequence.current) setBusy(false);
    }
  }, [addRecent]);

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
    if (page !== 'search') return;
    if (initialSearchQuery.trim()) void runSearch(initialSearchQuery);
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
      .catch(cause => { if (active) setError(`매장 정보를 불러오지 못했습니다. ${String(cause)}`); });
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
      const uniqueStoreIds = [...new Set(entries.slice(0, 20).map((entry) => entry.store_id))];
      const names = new Map<string, string>();
      await Promise.all(uniqueStoreIds.map(async (storeId) => {
        try {
          const visibleStore = await call<StoreDetail>(`/customer/stores/${encodeURIComponent(storeId)}`);
          names.set(storeId, visibleStore.name);
        } catch {
          names.set(storeId, '매장 정보 확인 불가');
        }
      }));
      if (active) setWaitlistHistory(entries.slice(0, 20).map((entry) => ({ ...entry, store_name: names.get(entry.store_id) || '매장 웨이팅' })));
    }).catch(() => {
      if (active) setError('예약·웨이팅 내역을 불러오지 못했어요. 잠시 후 다시 시도해 주세요.');
    }).finally(() => { if (active) setBookingLoading(false); });
    return () => { active = false; };
  }, [page, bookingReload]);

  React.useEffect(() => {
    if (page !== 'detail' || !store || detail?.id === store.id) return;
    let active = true;
    setDetail(null); setDetailLoading(true);
    void call<StoreDetail>(`/customer/stores/${encodeURIComponent(store.id)}`)
      .then((value) => { if (active) setDetail(value); })
      .catch((cause) => { if (active) setError(`매장 상세를 불러오지 못했습니다. ${String(cause)}`); })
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
      const result = await call<Reservation>('/customer/me/reservations', { method: 'POST', body: JSON.stringify({
        store_id: store.id, table_id: tableId, scheduled_start: new Date(start).toISOString(), party_size: party,
      }) });
      setConfirmed(result); go('reservation-done');
    } catch (e) { setError(bookingErrorText(e, '예약하지 못했어요. 잠시 후 다시 시도해 주세요.')); }
    finally { setBusy(false); }
  };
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
      const path = target.kind === 'reservation' ? `/customer/me/reservations/${encodeURIComponent(target.item.id)}/cancel` : `/customer/me/waitlist/${encodeURIComponent(target.item.id)}/cancel`;
      await call<unknown>(path, { method: 'POST' });
      setCancelTarget(null);
      setBookingReload((count) => count + 1);
    } catch {
      setError(target.kind === 'reservation' ? '예약을 취소하지 못했어요. 예약 상태를 확인한 뒤 다시 시도해 주세요.' : '웨이팅을 취소하지 못했어요. 이미 입장했거나 취소된 웨이팅인지 확인해 주세요.');
    } finally {
      setCancellingId(null);
    }
  };


  // 취소 가능한(확정·도착 확인 중) 예약은 위에, 나머지는 '지난 예약'으로 나눈다.
  const upcoming = history.filter((r) => ['confirmed', 'grace_expired'].includes(r.status));
  const past = history.filter((r) => !['confirmed', 'grace_expired'].includes(r.status));
  return <Box className="customer-screen" sx={{ minHeight: '100dvh', maxWidth: 480, mx: 'auto', bgcolor: '#fff' }}>
    <CustomerMainHeader onNavigate={go} />
    <Box sx={{ px: 2, pt: '76px', pb: 11 }}>
    {error && page !== 'search' && page !== 'booking-list' && <Alert severity="error" sx={{ mb: 2, borderRadius: 2 }}>{error}</Alert>}
    {page === 'booking-list' ? <>
      <Typography variant="h5" fontWeight={800} letterSpacing="-0.045em" sx={{ mb: .6 }}>예약 · 웨이팅 내역</Typography>
      <Typography variant="body2" color="text.secondary" sx={{ mb: 2.5 }}>예약과 웨이팅 진행 상황을 확인하세요.</Typography>
      {bookingLoading && <Stack direction="row" spacing={1} alignItems="center" role="status" sx={{ py: 2 }}><CircularProgress size={18} /><Typography variant="body2" color="text.secondary">내역을 불러오고 있어요.</Typography></Stack>}
      {!bookingLoading && error && <Alert severity="error" action={<Button color="inherit" size="small" onClick={() => setBookingReload((count) => count + 1)}>다시 시도</Button>}>{error}</Alert>}
      {!bookingLoading && !error && history.length === 0 && waitlistHistory.length === 0 && <CustomerEmptyState icon="calendar" title="아직 예약·웨이팅 내역이 없어요" description="예약하거나 웨이팅을 신청하면 이곳에서 확인할 수 있어요." />}
      {!bookingLoading && waitlistHistory.length > 0 && <RecordSection title="웨이팅" count={waitlistHistory.length}>
        {waitlistHistory.map((entry) => {
          const cancellable = ['waiting', 'called', 'call_expired'].includes(entry.status);
          return <RecordRow key={entry.id} name={entry.store_name} onOpen={onStoreOpen && (() => onStoreOpen(entry.store_id))}
            badge={<RecordStatus tone={waitlistToneOf(entry)} />}
            trailing={cancellable ? <RecordCancelButton label="웨이팅 취소" busy={cancellingId === entry.id} disabled={cancellingId !== null} onClick={() => setCancelTarget({ kind: 'waitlist', item: entry })} /> : undefined}
            meta={`${entry.position ? `${entry.position}번째 대기 · ` : ''}현재 ${entry.waiting_team_count}팀 대기`} />;
        })}
      </RecordSection>}
      {!bookingLoading && upcoming.length > 0 && <RecordSection title="예정된 예약" count={upcoming.length}>
        {upcoming.map((r) => <RecordRow key={r.id} name={r.store_name} onOpen={onStoreOpen && (() => onStoreOpen(r.store_id))}
          meta={<><DDayText value={r.scheduled_start} /> · {formatShortDateTime(r.scheduled_start)} · {r.party_size}명</>}
          badge={r.status === 'grace_expired' ? <RecordStatus tone={reservationStatusOf(r.status)} /> : undefined}
          trailing={<RecordCancelButton label="예약 취소" busy={cancellingId === r.id} disabled={cancellingId !== null} onClick={() => setCancelTarget({ kind: 'reservation', item: r })} />} />
        )}
      </RecordSection>}
      {!bookingLoading && past.length > 0 && <RecordSection title="지난 예약" count={past.length}>
        {past.map((r) => <RecordRow key={r.id} name={r.store_name} onOpen={onStoreOpen && (() => onStoreOpen(r.store_id))} status={reservationStatusOf(r.status)} meta={`${formatDateTime(r.scheduled_start)} · ${r.party_size}명`} />)}
      </RecordSection>}
      {wait && <Alert severity="info" sx={{ mt: 2 }}>현재 웨이팅 {wait.status} · 대기 {wait.waiting_team_count}팀</Alert>}
    </> : page === 'waiting-done' ? <>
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
        {!Number.isInteger(party) || party < 1 || party > 100 ? <Alert severity="info" sx={{ mt: 1.5 }}>방문 인원은 1~100명으로 입력해 주세요.</Alert> : waitlistChecking ? <Typography variant="body2" sx={{ mt: 1.5 }}>웨이팅 가능 여부를 확인하고 있어요.</Typography> : waitlistCheckError ? <Alert severity="warning" sx={{ mt: 1.5 }} action={<Button color="inherit" size="small" onClick={() => setWaitlistRefresh(value => value + 1)}>다시 확인</Button>}>웨이팅 가능 여부를 확인하지 못했어요.</Alert> : currentWaitlistEligibility && !currentWaitlistEligibility.can_join ? <Alert severity="info" sx={{ mt: 1.5 }}>{waitlistReasonText(currentWaitlistEligibility.reason)}</Alert> : null}
        <Button fullWidth variant="contained" disabled={busy || !waitingAllowed} onClick={() => void joinWaiting()} sx={{ mt: 1.5, minHeight: 48 }}>{busy ? '신청 중…' : '웨이팅 신청'}</Button>
      </Paper>
    </> : page === 'reservation-done' ? <>
      <Paper variant="outlined" sx={{ p: 2.5, borderRadius: 3, textAlign: 'center' }}>
        <Typography variant="h5" fontWeight={800} letterSpacing="-0.04em">예약이 확정되었습니다</Typography>
        {confirmed && <Typography variant="body2" color="text.secondary" sx={{ mt: 1 }}>{confirmed.store_name}<br />{formatDateTime(confirmed.scheduled_start)} · {confirmed.party_size}명</Typography>}
        <Button fullWidth variant="contained" sx={{ mt: 2.5, minHeight: 48 }} onClick={() => go('booking-list')}>내 예약 확인</Button>
      </Paper>
    </> : page === 'reservation-form' ? <>
      <Typography variant="h5" fontWeight={800} letterSpacing="-0.04em">좌석 선택</Typography>
      <Typography variant="body2" color="text.secondary" sx={{ mt: 0.75, mb: 2 }}>{store?.name} · 예약자는 로그인한 계정으로 기록됩니다.</Typography>
      <Paper variant="outlined" sx={{ p: 2, borderRadius: 2.5 }}>
        <Typography variant="subtitle2" fontWeight={800} sx={{ mb: 1.25 }}>매장 테이블 배치{start ? ` · ${new Date(start).toLocaleString('ko-KR', { timeZone: detail?.timezone || 'Asia/Seoul', month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit' })}` : ''}</Typography>
        {plan && <Box sx={{ position: 'relative', width: '100%', aspectRatio: `${plan.canvas_width} / ${plan.canvas_height}`, bgcolor: customerColors.secondaryBackground, border: `1px solid ${customerColors.border}`, borderRadius: 2, mb: 2, overflow: 'hidden' }}>
          {tables.map(t => <Button key={t.table_id} aria-label={`${t.label} 테이블, 최대 ${t.max_capacity}명, ${t.is_available ? '예약 가능' : '예약 불가'}`} variant={tableId === t.table_id ? 'contained' : 'outlined'} disabled={!t.is_available} onClick={() => setTableId(t.table_id)} sx={{ position: 'absolute', left: `${Number(t.x) / plan.canvas_width * 100}%`, top: `${Number(t.y) / plan.canvas_height * 100}%`, width: `${Number(t.width) / plan.canvas_width * 100}%`, height: `${Number(t.height) / plan.canvas_height * 100}%`, minWidth: 0, minHeight: 0, p: 0.25, fontSize: 12, fontWeight: 800, lineHeight: 1, borderRadius: ['circle', 'round'].includes(t.shape_code) ? '50%' : 1.5, transform: `rotate(${Number(t.rotation)}deg)`, bgcolor: tableId === t.table_id ? undefined : '#fff' }}>{t.label}</Button>)}
        </Box>}
        <Typography variant="subtitle2" fontWeight={800} sx={{ mb: 1.25 }}>예약 가능한 좌석</Typography>
        <Stack spacing={1}>{tables.map(t => <Button key={t.table_id} variant={tableId === t.table_id ? 'contained' : 'outlined'} disabled={!t.is_available} onClick={() => setTableId(t.table_id)} sx={{ minHeight: 48, justifyContent: 'space-between' }}>{t.label}<Typography component="span" variant="caption" sx={{ color: tableId === t.table_id ? 'inherit' : 'text.secondary' }}>최대 {t.max_capacity}인 {t.is_available ? '' : '· 예약 불가'}</Typography></Button>)}</Stack>
        {tables.length === 0 && <Alert severity="info" sx={{ borderRadius: 2 }}>선택할 좌석이 없습니다.</Alert>}
      </Paper>
      <Button fullWidth variant="contained" sx={{ mt: 1.5, minHeight: 48 }} disabled={busy || !tableId} onClick={() => void submit()}>예약 확정</Button>
    </> : page === 'reservation' ? <>
      <Typography variant="h5" fontWeight={800} letterSpacing="-0.04em">예약 일정 선택</Typography>
      <Typography variant="body2" color="text.secondary" sx={{ mt: 0.75, mb: 2 }}>{store?.name || '매장 선택 필요'} · 영업일과 인원을 선택해 주세요.</Typography>
      <Paper variant="outlined" sx={{ p: 2, borderRadius: 2.5 }}>
        <Stack spacing={1.5}>
          <TextField fullWidth label="방문 날짜" type="date" value={serviceDate} onChange={e => setServiceDate(e.target.value)} InputLabelProps={{ shrink: true }} />
          <TextField fullWidth label="방문 인원" type="number" value={party} onChange={e => setParty(Number(e.target.value))} inputProps={{ min: 1 }} />
          <Typography variant="subtitle2" fontWeight={800}>예약 가능한 시간</Typography>
          {slotsLoading && <Typography variant="body2" color="text.secondary">시간을 확인하고 있어요.</Typography>}
          {!slotsLoading && slotsError && <Alert severity="error">{slotsError}</Alert>}
          {!slotsLoading && !slotsError && slots.length === 0 && <Alert severity="info">이 날짜에는 예약 가능한 시간이 없습니다. 다른 영업일을 선택해 주세요.</Alert>}
          {!slotsLoading && !slotsError && slots.length > 0 && slots.every(slot => slot.available_table_count === 0) && <Alert severity="info">이 날짜에는 예약 가능한 테이블이 없습니다. 날짜나 인원을 바꿔 주세요.</Alert>}
          <Box sx={{ display: 'grid', gridTemplateColumns: 'repeat(3, minmax(0, 1fr))', gap: 1 }}>
            {slots.map(slot => <Button key={slot.scheduled_start} variant={start === slot.scheduled_start ? 'contained' : 'outlined'} disabled={slot.available_table_count === 0} onClick={() => setStart(slot.scheduled_start)} sx={{ minWidth: 0, minHeight: 48, flexDirection: 'column', fontWeight: 800 }}>{new Date(slot.scheduled_start).toLocaleTimeString('ko-KR', { timeZone: detail?.timezone || 'Asia/Seoul', hour: '2-digit', minute: '2-digit' })}<Typography component="span" variant="caption" sx={{ color: 'inherit' }}>테이블 {slot.available_table_count}개</Typography></Button>)}
          </Box>
          <Button fullWidth variant="contained" disabled={busy || !store || !start || party < 1} onClick={() => void availability()} sx={{ minHeight: 48 }}>{busy ? '좌석 확인 중…' : '가능한 좌석 확인'}</Button>
        </Stack>
      </Paper>
    </> : page === 'detail' && store ? <>
      <CustomerStoreDetail detail={detail?.id === store.id ? detail : null} loading={detailLoading} fallbackName={store.name} fallbackAddress={store.address} waitlistParty={party} onWaitlistPartyChange={setParty} waitlistAvailable={waitingAllowed} waitlistReason={currentWaitlistEligibility && !currentWaitlistEligibility.can_join ? waitlistReasonText(currentWaitlistEligibility.reason) : null} waitlistChecking={waitlistChecking} waitlistCheckError={waitlistCheckError} onWaitlistRetry={() => setWaitlistRefresh(value => value + 1)} onReserve={() => go('reservation')} onWaiting={() => go('waiting')} />
    </> : <>
      <Typography variant="h5" fontWeight={800} letterSpacing="-0.04em">매장 검색</Typography>
      <Stack direction="row" alignItems="center" justifyContent="space-between" sx={{ mt: 0.75, mb: 2 }}>
        <Typography variant="body2" color="text.secondary">매장 이름이나 메뉴로 찾아보세요.</Typography>
        <Button size="small" onClick={onChooseRegion} sx={{ color: customerColors.navy, fontWeight: 700, whiteSpace: 'nowrap' }}>{location && 'region' in location ? location.region : location ? '내 주변' : '지역 선택'}</Button>
      </Stack>
      <Stack component="form" direction="row" spacing={1} sx={{ mb: 2.5 }} onSubmit={(event: React.FormEvent<HTMLFormElement>) => { event.preventDefault(); search(); }}><TextField fullWidth label="매장명 또는 메뉴" value={query} onChange={e => setQuery(e.target.value)} sx={{ '& .MuiOutlinedInput-root': { height: 46, borderRadius: 2.5, bgcolor: customerColors.secondaryBackground }, '& .MuiOutlinedInput-root:hover:not(.Mui-focused) .MuiOutlinedInput-notchedOutline': { borderColor: 'rgba(0, 0, 0, 0.23)' }, '& .MuiOutlinedInput-input': { py: 0 }, '& .MuiInputLabel-root:not(.MuiInputLabel-shrink)': { transform: 'translate(14px, 12px) scale(1)' } }} /><Button type="submit" variant="contained" disabled={busy || !query.trim()} sx={{ height: 46, minWidth: 76, borderRadius: 2.5, flexShrink: 0 }}>{busy ? '검색 중…' : '검색'}</Button></Stack>
      <RecentSearches items={recent.items} onSelect={(term) => void runSearch(term)} onRemove={recent.remove} onClear={recent.clear} />
      {busy && <Stack direction="row" spacing={1} alignItems="center" role="status" sx={{ py: 2 }}><CircularProgress size={18} /><Typography variant="body2" color="text.secondary">공개 매장을 검색하고 있어요.</Typography></Stack>}
      {!busy && error && <Alert severity="error" action={<Button color="inherit" size="small" onClick={retrySearch}>다시 시도</Button>}>{error}</Alert>}
      {externalError && <Alert severity="warning" sx={{ mb: 2 }}>{externalError === 'KAKAO_LOCAL_NOT_CONFIGURED' ? '카카오 매장 검색 설정이 필요합니다. EatLog 매장은 계속 검색할 수 있습니다.' : '카카오 매장 검색을 잠시 사용할 수 없습니다. EatLog 매장은 계속 검색할 수 있습니다.'}</Alert>}
      {!busy && !error && searchCompleted && places.length === 0 && <Alert severity="info">{query.trim() ? '검색 결과가 없어요. 매장명이나 메뉴를 바꿔 검색해 보세요.' : '이 지역에 공개된 매장이 아직 없습니다.'}</Alert>}
      {!busy && !error && !searchCompleted && <Stack spacing={1} sx={{ py: 1.5 }}><Typography variant="body2" color="text.secondary">매장명이나 메뉴를 검색해 보세요.</Typography><Button variant="outlined" onClick={onChooseRegion} sx={{ alignSelf: 'flex-start' }}>지역을 선택해 매장 목록 보기</Button></Stack>}
      {!busy && !error && searchCompleted && places.length > 0 && !query.trim() && <Typography variant="caption" color="text.secondary" sx={{ display: 'block', mb: 1 }}>선택한 위치의 공개 매장 {places.length}곳</Typography>}
      {places.length > 0 && <Box sx={{ borderTop: `1px solid ${customerColors.border}` }}>{places.map(place => <SearchPlaceCard key={`${place.source}:${place.id}`} place={place} onOpen={() => { setStore(place); go('detail'); }} />)}</Box>}
      {nextPage && <Button fullWidth variant="outlined" disabled={busy} onClick={() => void runSearch(query, nextPage)} sx={{ mt: 1 }}>더 보기</Button>}
    </>}
    </Box>
    <CustomerBottomNav page={page} onNavigate={go} />
    <Dialog open={Boolean(cancelTarget)} onClose={() => { if (!cancellingId) setCancelTarget(null); }} fullWidth maxWidth="xs">
      <DialogTitle>{cancelTarget?.kind === 'waitlist' ? '웨이팅을 취소할까요?' : '예약을 취소할까요?'}</DialogTitle>
      <DialogContent>
        {cancelTarget && <Typography variant="body2" color="text.secondary">{cancelTarget.kind === 'reservation'
          ? `${cancelTarget.item.store_name} · ${formatDateTime(cancelTarget.item.scheduled_start)} · ${cancelTarget.item.party_size}명`
          : `${cancelTarget.item.store_name} · ${cancelTarget.item.position ? `${cancelTarget.item.position}번째 대기` : waitlistLabel(cancelTarget.item)}`}</Typography>}
        {cancelTarget?.kind === 'waitlist' && <Typography variant="body2" color="text.secondary" sx={{ mt: 1 }}>취소하면 대기 순서가 사라지고 되돌릴 수 없어요.</Typography>}
        {error && <Alert severity="error" sx={{ mt: 1.5 }}>{error}</Alert>}
      </DialogContent>
      <DialogActions sx={{ px: 3, pb: 2 }}>
        <Button onClick={() => setCancelTarget(null)} disabled={Boolean(cancellingId)}>돌아가기</Button>
        <Button color="error" variant="contained" onClick={() => void confirmCancel()} disabled={Boolean(cancellingId)}>{cancellingId ? '취소 중…' : cancelTarget?.kind === 'waitlist' ? '웨이팅 취소하기' : '예약 취소하기'}</Button>
      </DialogActions>
    </Dialog>
  </Box>;
}
