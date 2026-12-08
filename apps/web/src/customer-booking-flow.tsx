import React from 'react';
import { Alert, Box, Button, Card, CardContent, Chip, Paper, Stack, TextField, Typography } from '@mui/material';
import { CustomerBottomNav } from './customer-bottom-nav';
import { CustomerBrand } from './customer-brand';

type Store = { id: string; name: string; address: string };
type StoreDetail = Store & {
  menu: { id: string; name: string; description: string | null; price: string; currency: string; image_url: string | null }[];
  weekly_hours: { weekday: number; kind: string; starts_at: string; ends_at: string; crosses_midnight: boolean }[];
  hours_exceptions: { service_date: string; is_closed: boolean | null; periods: { kind: string; starts_at: string; ends_at: string; crosses_midnight: boolean }[] }[];
};
const weekdays = ['월', '화', '수', '목', '금', '토', '일'];
const hoursText = (start: string, end: string, overnight: boolean) => `${start.slice(0, 5)}–${end.slice(0, 5)}${overnight ? ' (+1일)' : ''}`;
type Table = { table_id: string; label: string; max_capacity: number; is_available: boolean };
type Plan = { tables: Table[] };
type Reservation = { id: string; store_name: string; scheduled_start: string; party_size: number; status: string };
type WaitlistStatus = { id: string; status: string; position: number | null; waiting_team_count: number };

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`/api${path}`, {
    ...init, credentials: 'include', headers: { 'Content-Type': 'application/json', ...init?.headers },
  });
  const body = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(body?.error?.code || body?.detail?.code || body?.detail || `HTTP ${response.status}`);
  return body as T;
}

export function CustomerBookingFlow({ page, go, initialSearchQuery = '' }: { page: string; go: (page: string) => void; initialSearchQuery?: string }) {
  const [query, setQuery] = React.useState(initialSearchQuery);
  const [stores, setStores] = React.useState<Store[]>([]);
  const [store, setStore] = React.useState<Store | null>(null);
  const [detail, setDetail] = React.useState<StoreDetail | null>(null);
  const [detailLoading, setDetailLoading] = React.useState(false);
  const [start, setStart] = React.useState('');
  const [party, setParty] = React.useState(2);
  const [tables, setTables] = React.useState<Table[]>([]);
  const [tableId, setTableId] = React.useState('');
  const [history, setHistory] = React.useState<Reservation[]>([]);
  const [error, setError] = React.useState('');
  const [busy, setBusy] = React.useState(false);
  const [confirmed, setConfirmed] = React.useState<Reservation | null>(null);
  const [wait, setWait] = React.useState<WaitlistStatus | null>(null);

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
    if (!initialSearchQuery.trim()) return;
    let active = true;
    setBusy(true); setError('');
    void call<Store[]>(`/customer/stores?q=${encodeURIComponent(initialSearchQuery.trim())}`)
      .then((result) => { if (active) setStores(result); })
      .catch((cause) => { if (active) setError(String(cause)); })
      .finally(() => { if (active) setBusy(false); });
    return () => { active = false; };
  }, [initialSearchQuery]);

  React.useEffect(() => {
    if (page !== 'booking-list') return;
    void call<Reservation[]>('/customer/me/reservations').then(setHistory).catch(e => setError(String(e)));
  }, [page]);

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

  const search = async () => {
    if (!query.trim()) { setError('매장명이나 메뉴를 입력해 주세요.'); return; }
    setError(''); setBusy(true);
    try { setStores(await call<Store[]>(`/customer/stores?q=${encodeURIComponent(query.trim())}`)); }
    catch (e) { setError(String(e)); }
    finally { setBusy(false); }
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

  return <Box sx={{ minHeight: '100dvh', maxWidth: 480, mx: 'auto', bgcolor: '#fff', px: 2, pt: 2, pb: 9 }}>
    <Stack direction="row" justifyContent="space-between" alignItems="center" sx={{ mb: 2 }}>
      <CustomerBrand />
      <Button onClick={() => go('home')}>홈</Button>
    </Stack>
    {error && <Alert severity="error" sx={{ mb: 2 }} onClose={() => setError('')}>{error}</Alert>}
    {page === 'booking-list' ? <>
      <Typography variant="h6" fontWeight={800} gutterBottom>내 예약</Typography>
      {history.length === 0 && <Alert severity="info">예약 내역이 없습니다.</Alert>}
      {history.map(r => <Card key={r.id} variant="outlined" sx={{ mb: 1 }}><CardContent>
        <Typography fontWeight={700}>{r.store_name}</Typography><Typography variant="body2">{new Date(r.scheduled_start).toLocaleString('ko-KR')} · {r.party_size}명</Typography><Chip label={r.status} size="small" />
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
      <Typography variant="h6" fontWeight={800} gutterBottom>매장 찾기</Typography>
      <Stack direction="row" spacing={1} sx={{ mb: 2 }}><TextField fullWidth size="small" label="매장명 또는 메뉴" value={query} onChange={e => setQuery(e.target.value)} onKeyDown={e => { if (e.key === 'Enter') void search(); }} /><Button variant="contained" disabled={busy} onClick={() => void search()}>검색</Button></Stack>
      {stores.map(s => <Card key={s.id} variant="outlined" sx={{ mb: 1 }}><CardContent><Typography fontWeight={800}>{s.name}</Typography><Typography variant="body2" color="text.secondary">{s.address}</Typography><Button onClick={() => { setStore(s); go('detail'); }}>상세·예약</Button></CardContent></Card>)}
    </>}
    <CustomerBottomNav page={page} onNavigate={go} />
  </Box>;
}
