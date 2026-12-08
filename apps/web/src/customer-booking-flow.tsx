import React from 'react';
import { Alert, Box, Button, Card, CardContent, Chip, CircularProgress, Paper, Stack, TextField, Typography } from '@mui/material';
import { CustomerBottomNav } from './customer-bottom-nav';
import { CustomerBrand } from './customer-brand';

type Store = { id: string; name: string; address: string };
type Place = Store & { source: 'eatlog' | 'kakao'; category: string | null; place_url: string | null };
type PlaceSearchResponse = { items: Place[]; next_page: number | null; external_error: string | null };
type StoreDetail = Store & {
  menu: { id: string; name: string; description: string | null; price: string; currency: string; image_url: string | null }[];
  weekly_hours: { weekday: number; kind: string; starts_at: string; ends_at: string; crosses_midnight: boolean }[];
  hours_exceptions: { service_date: string; is_closed: boolean | null; periods: { kind: string; starts_at: string; ends_at: string; crosses_midnight: boolean }[] }[];
};
const weekdays = ['월', '화', '수', '목', '금', '토', '일'];
const hoursText = (start: string, end: string, overnight: boolean) => `${start.slice(0, 5)}–${end.slice(0, 5)}${overnight ? ' (+1일)' : ''}`;
const waitlistLabel = (entry: WaitlistEntry) => entry.is_called ? '호출됨' : ({ waiting: '대기 중', call_expired: '호출 만료', admitted: '입장 완료', cancelled: '취소' }[entry.status] || entry.status);
type Table = { table_id: string; label: string; max_capacity: number; is_available: boolean };
type Plan = { tables: Table[] };
type Reservation = { id: string; store_name: string; scheduled_start: string; party_size: number; status: string };
type WaitlistStatus = { id: string; status: string; position: number | null; waiting_team_count: number };
type WaitlistEntry = { id: string; store_id: string; status: string; position: number | null; is_called: boolean; waiting_team_count: number; store_name: string };
export type CustomerDiscoveryLocation = { region: string } | { latitude: number; longitude: number };

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`/api${path}`, {
    ...init, credentials: 'include', headers: { 'Content-Type': 'application/json', ...init?.headers },
  });
  const body = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(body?.error?.code || body?.detail?.code || body?.detail || `HTTP ${response.status}`);
  return body as T;
}

export function CustomerBookingFlow({ page, go, initialSearchQuery = '', location, onChooseRegion }: { page: string; go: (page: string) => void; initialSearchQuery?: string; location: CustomerDiscoveryLocation | null; onChooseRegion: () => void }) {
  const [query, setQuery] = React.useState(initialSearchQuery);
  const [places, setPlaces] = React.useState<Place[]>([]);
  const [nextPage, setNextPage] = React.useState<number | null>(null);
  const [externalError, setExternalError] = React.useState<string | null>(null);
  const [store, setStore] = React.useState<Store | null>(null);
  const [detail, setDetail] = React.useState<StoreDetail | null>(null);
  const [detailLoading, setDetailLoading] = React.useState(false);
  const [start, setStart] = React.useState('');
  const [party, setParty] = React.useState(2);
  const [tables, setTables] = React.useState<Table[]>([]);
  const [tableId, setTableId] = React.useState('');
  const [history, setHistory] = React.useState<Reservation[]>([]);
  const [waitlistHistory, setWaitlistHistory] = React.useState<WaitlistEntry[]>([]);
  const [bookingLoading, setBookingLoading] = React.useState(false);
  const [bookingReload, setBookingReload] = React.useState(0);
  const [error, setError] = React.useState('');
  const [busy, setBusy] = React.useState(false);
  const [searchCompleted, setSearchCompleted] = React.useState(false);
  const searchSequence = React.useRef(0);
  const [confirmed, setConfirmed] = React.useState<Reservation | null>(null);
  const [wait, setWait] = React.useState<WaitlistStatus | null>(null);

  const runSearch = React.useCallback(async (term: string, pageNumber = 1) => {
    const normalized = term.trim();
    if (!normalized) {
      setError('매장명이나 메뉴를 입력해 주세요.');
      setPlaces([]);
      setSearchCompleted(false);
      return;
    }
    const sequence = ++searchSequence.current;
    if (pageNumber === 1) setQuery(normalized);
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
  }, []);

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
      const result = await call<Store[]>(`/customer/discovery/stores?${params.toString()}`);
      if (sequence === searchSequence.current) setPlaces(result.map(store => ({ ...store, source: 'eatlog', category: null, place_url: null })));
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
    if (page !== 'detail' || !store) return;
    let active = true;
    setDetail(null); setDetailLoading(true);
    void call<StoreDetail>(`/customer/stores/${encodeURIComponent(store.id)}`)
      .then((value) => { if (active) setDetail(value); })
      .catch((cause) => { if (active) setError(`매장 상세를 불러오지 못했습니다. ${String(cause)}`); })
      .finally(() => { if (active) setDetailLoading(false); });
    return () => { active = false; };
  }, [page, store?.id]);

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
      setTables(plan.tables); setTableId(''); go('reservation-form');
    } catch (e) { setError(String(e)); }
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
    } catch (e) { setError(String(e)); }
    finally { setBusy(false); }
  };
  const joinWaiting = async () => {
    if (!store || party < 1) return;
    setError(''); setBusy(true);
    try {
      setWait(await call<WaitlistStatus>('/customer/me/waitlist', { method: 'POST', body: JSON.stringify({ store_id: store.id, party_size: party }) }));
      go('waiting-done');
    } catch (e) { setError(String(e)); }
    finally { setBusy(false); }
  };

  return <Box className="customer-screen" sx={{ minHeight: '100dvh', maxWidth: 480, mx: 'auto', bgcolor: '#fff', px: 2, pt: 2, pb: 9 }}>
    <Stack direction="row" justifyContent="space-between" alignItems="center" sx={{ mb: 2 }}>
      <CustomerBrand />
      <Button onClick={() => go('home')}>홈</Button>
    </Stack>
    {error && page !== 'search' && page !== 'booking-list' && <Alert severity="error" sx={{ mb: 2 }} onClose={() => setError('')}>{error}</Alert>}
    {page === 'booking-list' ? <>
      <Typography variant="h6" fontWeight={800} gutterBottom>예약 · 웨이팅 내역</Typography>
      {bookingLoading && <Stack direction="row" spacing={1} alignItems="center" role="status" sx={{ py: 2 }}><CircularProgress size={18} /><Typography variant="body2" color="text.secondary">내역을 불러오고 있어요.</Typography></Stack>}
      {!bookingLoading && error && <Alert severity="error" action={<Button color="inherit" size="small" onClick={() => setBookingReload((count) => count + 1)}>다시 시도</Button>}>{error}</Alert>}
      {!bookingLoading && !error && history.length === 0 && waitlistHistory.length === 0 && <Alert severity="info">아직 예약이나 웨이팅 내역이 없습니다.</Alert>}
      {!bookingLoading && history.length > 0 && <Typography variant="subtitle2" fontWeight={800} sx={{ mt: 1, mb: 1 }}>예약</Typography>}
      {history.map(r => <Card key={r.id} variant="outlined" sx={{ mb: 1 }}><CardContent>
        <Typography fontWeight={700}>{r.store_name}</Typography><Typography variant="body2">{new Date(r.scheduled_start).toLocaleString('ko-KR')} · {r.party_size}명</Typography><Chip label={r.status} size="small" />
      </CardContent></Card>)}
      {!bookingLoading && waitlistHistory.length > 0 && <Typography variant="subtitle2" fontWeight={800} sx={{ mt: 2, mb: 1 }}>웨이팅</Typography>}
      {waitlistHistory.map((entry) => <Card key={entry.id} variant="outlined" sx={{ mb: 1 }}><CardContent>
        <Typography fontWeight={700}>{entry.store_name}</Typography>
        <Typography variant="body2" color="text.secondary">{waitlistLabel(entry)}{entry.position ? ` · ${entry.position}번째` : ''} · 현재 ${entry.waiting_team_count}팀</Typography>
      </CardContent></Card>)}
      {wait && <Alert severity="info" sx={{ mt: 2 }}>현재 웨이팅 {wait.status} · 대기 {wait.waiting_team_count}팀</Alert>}
    </> : page === 'waiting-done' ? <>
      <Typography variant="h6" fontWeight={800}>웨이팅 신청 완료</Typography>
      <Typography>{store?.name} · {party}명 · 현재 {wait?.waiting_team_count ?? '-'}팀 대기</Typography>
      <Button sx={{ mt: 2 }} onClick={() => go('booking-list')}>내 내역 확인</Button>
    </> : page === 'waiting' ? <>
      <Typography variant="h6" fontWeight={800}>{store?.name || '매장 선택 필요'} · 웨이팅</Typography>
      <Typography variant="body2" color="text.secondary" sx={{ mb: 2 }}>예약 가능한 자리가 없는 경우 웨이팅을 신청할 수 있습니다.</Typography>
      <TextField label="인원" type="number" value={party} onChange={e => setParty(Number(e.target.value))} inputProps={{ min: 1 }} />
      <Button variant="contained" disabled={busy || !store || party < 1} onClick={() => void joinWaiting()} sx={{ ml: 1 }}>웨이팅 신청</Button>
    </> : page === 'reservation-done' ? <>
      <Typography variant="h6" fontWeight={800}>예약이 확정되었습니다</Typography>
      {confirmed && <Typography>{confirmed.store_name} · {new Date(confirmed.scheduled_start).toLocaleString('ko-KR')} · {confirmed.party_size}명</Typography>}
      <Button variant="contained" sx={{ mt: 2 }} onClick={() => go('booking-list')}>내 예약 확인</Button>
    </> : page === 'reservation-form' ? <>
      <Typography variant="h6" fontWeight={800} gutterBottom>{store?.name} · 좌석 선택</Typography>
      <Typography variant="body2" color="text.secondary" sx={{ mb: 2 }}>예약자는 로그인한 계정으로 기록됩니다. 입장은 매장 직원이 확인합니다.</Typography>
      <Stack spacing={1}>{tables.map(t => <Button key={t.table_id} variant={tableId === t.table_id ? 'contained' : 'outlined'} disabled={!t.is_available} onClick={() => setTableId(t.table_id)}>{t.label} · 최대 {t.max_capacity}인 {t.is_available ? '' : '· 예약 불가'}</Button>)}</Stack>
      {tables.length === 0 && <Alert severity="info">선택할 좌석이 없습니다.</Alert>}
      <Button fullWidth variant="contained" sx={{ mt: 2 }} disabled={busy || !tableId} onClick={() => void submit()}>예약 확정</Button>
    </> : page === 'reservation' ? <>
      <Typography variant="h6" fontWeight={800} gutterBottom>{store?.name || '매장 선택 필요'} · 예약</Typography>
      <Stack spacing={2}>
        <TextField label="예약 일시" type="datetime-local" value={start} onChange={e => setStart(e.target.value)} InputLabelProps={{ shrink: true }} />
        <TextField label="인원" type="number" value={party} onChange={e => setParty(Number(e.target.value))} inputProps={{ min: 1 }} />
        <Button variant="contained" disabled={busy || !store || !start || party < 1} onClick={() => void availability()}>가능한 좌석 확인</Button>
      </Stack>
    </> : page === 'detail' && store ? <>
      <Typography variant="h6" fontWeight={800}>{detail?.name ?? store.name}</Typography><Typography color="text.secondary" sx={{ mb: 2 }}>{detail?.address ?? store.address}</Typography>
      {detailLoading && <Typography variant="body2" color="text.secondary">매장 메뉴와 영업시간을 불러오는 중…</Typography>}
      {detail && <>
        <Typography fontWeight={800} sx={{ mt: 2, mb: 1 }}>메뉴</Typography>
        {detail.menu.length ? detail.menu.map((item) => <Paper key={item.id} variant="outlined" sx={{ p: 1, mb: 1 }}><Stack direction="row" gap={1.5} alignItems="center">{item.image_url && <Box component="img" src={`/api${item.image_url}`} alt={`${item.name} 이미지`} sx={{ width: 64, height: 64, borderRadius: 1, objectFit: 'cover' }} />}<Box sx={{ flex: 1 }}><Typography fontWeight={700}>{item.name}</Typography>{item.description && <Typography variant="caption" color="text.secondary">{item.description}</Typography>}</Box><Typography fontWeight={800}>{Number(item.price).toLocaleString('ko-KR')} {item.currency}</Typography></Stack></Paper>) : <Typography variant="body2" color="text.secondary">공개된 메뉴가 없습니다.</Typography>}
        <Typography fontWeight={800} sx={{ mt: 2, mb: 1 }}>영업시간</Typography>
        {weekdays.map((day, index) => { const periods = detail.weekly_hours.filter((item) => item.weekday === index); const opens = periods.filter((item) => item.kind === 'open'); const breaks = periods.filter((item) => item.kind === 'break'); return <Stack key={day} direction="row" gap={1} sx={{ py: .5, borderBottom: '1px solid #edf0ee' }}><Typography fontWeight={700} sx={{ width: 25 }}>{day}</Typography><Box><Typography variant="body2">{opens.length ? opens.map((item) => hoursText(item.starts_at, item.ends_at, item.crosses_midnight)).join(', ') : '휴무'}</Typography>{breaks.length > 0 && <Typography variant="caption" color="text.secondary">브레이크 {breaks.map((item) => hoursText(item.starts_at, item.ends_at, item.crosses_midnight)).join(', ')}</Typography>}</Box></Stack>; })}
        {detail.hours_exceptions.length > 0 && <><Typography variant="subtitle2" fontWeight={800} sx={{ mt: 1.5 }}>날짜별 변경</Typography>{detail.hours_exceptions.map((item) => <Typography key={item.service_date} variant="body2">{item.service_date} · {item.is_closed ? '휴무' : item.periods.map((period) => hoursText(period.starts_at, period.ends_at, period.crosses_midnight)).join(', ')}</Typography>)}</>}
      </>}
      <Button variant="contained" onClick={() => go('reservation')}>좌석 예약하기</Button>
      <Button sx={{ ml: 1 }} onClick={() => go('waiting')}>웨이팅 신청</Button>
    </> : <>
      <Stack direction="row" alignItems="center" justifyContent="space-between" sx={{ mb: 1.5 }}>
        <Typography variant="h6" fontWeight={800}>매장 찾기</Typography>
        <Button size="small" onClick={onChooseRegion}>{location && 'region' in location ? location.region : location ? '내 주변' : '지역 선택'}</Button>
      </Stack>
      <Stack component="form" direction="row" spacing={1} sx={{ mb: 2 }} onSubmit={(event: React.FormEvent<HTMLFormElement>) => { event.preventDefault(); search(); }}><TextField fullWidth size="small" label="매장명 또는 메뉴" value={query} onChange={e => setQuery(e.target.value)} /><Button type="submit" variant="contained" disabled={busy || !query.trim()}>{busy ? '검색 중…' : '검색'}</Button></Stack>
      {busy && <Stack direction="row" spacing={1} alignItems="center" role="status" sx={{ py: 2 }}><CircularProgress size={18} /><Typography variant="body2" color="text.secondary">공개 매장을 검색하고 있어요.</Typography></Stack>}
      {!busy && error && <Alert severity="error" action={<Button color="inherit" size="small" onClick={retrySearch}>다시 시도</Button>}>{error}</Alert>}
      {externalError && <Alert severity="warning" sx={{ mb: 2 }}>{externalError === 'KAKAO_LOCAL_NOT_CONFIGURED' ? '카카오 매장 검색 설정이 필요합니다. EatLog 매장은 계속 검색할 수 있습니다.' : '카카오 매장 검색을 잠시 사용할 수 없습니다. EatLog 매장은 계속 검색할 수 있습니다.'}</Alert>}
      {!busy && !error && searchCompleted && places.length === 0 && <Alert severity="info">{query.trim() ? '검색 결과가 없어요. 매장명이나 메뉴를 바꿔 검색해 보세요.' : '이 지역에 공개된 매장이 아직 없습니다.'}</Alert>}
      {!busy && !error && !searchCompleted && <Stack spacing={1} sx={{ py: 1.5 }}><Typography variant="body2" color="text.secondary">매장명이나 메뉴를 검색해 보세요.</Typography><Button variant="outlined" onClick={onChooseRegion} sx={{ alignSelf: 'flex-start' }}>지역을 선택해 매장 목록 보기</Button></Stack>}
      {!busy && !error && searchCompleted && places.length > 0 && !query.trim() && <Typography variant="caption" color="text.secondary" sx={{ display: 'block', mb: 1 }}>선택한 위치의 공개 매장 {places.length}곳</Typography>}
      {places.map(place => <Card key={`${place.source}:${place.id}`} variant="outlined" sx={{ mb: 1 }}><CardContent>
        <Stack direction="row" alignItems="center" spacing={1} sx={{ mb: 0.5 }}><Typography fontWeight={800}>{place.name}</Typography><Chip size="small" label={place.source === 'eatlog' ? 'EatLog 매장' : '카카오 검색'} color={place.source === 'eatlog' ? 'success' : 'default'} /></Stack>
        <Typography variant="body2" color="text.secondary">{place.address}</Typography>
        {place.source === 'kakao' && place.category && <Typography variant="caption" color="text.secondary">{place.category}</Typography>}
        <Box sx={{ mt: 1 }}>{place.source === 'eatlog'
          ? <Button onClick={() => { setStore(place); go('detail'); }}>상세·예약</Button>
          : <Button component="a" href={place.place_url || '#'} target="_blank" rel="noopener noreferrer" disabled={!place.place_url}>카카오맵에서 보기</Button>}</Box>
      </CardContent></Card>)}
      {nextPage && <Button fullWidth variant="outlined" disabled={busy} onClick={() => void runSearch(query, nextPage)} sx={{ mt: 1 }}>더 보기</Button>}
    </>}
    <CustomerBottomNav page={page} onNavigate={go} />
  </Box>;
}
