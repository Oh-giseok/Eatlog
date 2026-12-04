import React from 'react';
import {
  Alert, Box, Button, Card, CardContent, Chip, CircularProgress, Divider,
  MenuItem, Paper, Stack, TextField, Typography,
} from '@mui/material';
import type { StoreAccess } from './auth-client';

type Visit = { id: string; store_id: string; party_size: number; entry_channel: string; status: string; arrived_at: string; completed_at?: string | null };
type Customer = { id: string; display_name: string; visit_count: number | string; last_visited_at?: string | null; status: string };
type Note = { id: string; author_account_id: string; body: string; created_at: string; updated_at: string };
type VisitCustomer = { visit_customer_id: string; store_customer_id: string; display_name: string; party_role: string; personal_payments?: { currency: string; amount: string }[] };
type CrmVisit = { visit: Visit; customers: VisitCustomer[]; orders: { id: string; status: string; currency: string; net_amount: string; paid_amount: string }[]; payment_totals_by_currency: { currency: string; paid_amount: string; attributed_amount: string; unattributed_amount: string }[] };
type PosVisit = { visit: { visit_id: string; store_id: string; status: string; table_id: string; verified_store_customer_id?: string | null }; orders: PosOrder[] };
type PosOrder = { id: string; status: string; currency: string; net_amount: string; ordered_at: string; payments: { id: string; amount: string; currency: string; method_code: string; status: string; paid_at: string }[] };
type MenuLine = { menu_item_id: string; quantity: string };
type PosTable = { table_id: string; label: string; min_capacity: number; max_capacity: number };

class CrmApiError extends Error {
  constructor(public status: number, public code: string, message: string) { super(message); }
}

async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`/api${path}`, {
      ...init, credentials: 'include',
      headers: { 'Content-Type': 'application/json', ...init.headers },
    });
  } catch {
    throw new CrmApiError(0, 'NETWORK_ERROR', 'API 서버에 연결할 수 없습니다. 서버 실행 상태를 확인해 주세요.');
  }
  const payload = await response.json().catch(() => ({}));
  if (!response.ok) {
    const code = payload?.error?.code || payload?.detail?.code || `HTTP_${response.status}`;
    throw new CrmApiError(response.status, code, describeError(response.status, code));
  }
  return payload as T;
}

function describeError(status: number, code: string) {
  if (status === 401) return '로그인 세션이 만료됐습니다. 다시 로그인해 주세요.';
  if (status === 403) return `이 작업을 수행할 매장 권한이 없습니다. (${code})`;
  const known: Record<string, string> = {
    RESERVATION_NOT_STARTED: '예약 시간이 아직 시작되지 않았습니다.',
    RESERVATION_GRACE_ELAPSED: '예약 입장 가능 시간이 지났습니다. 좌석을 확인해 주세요.',
    RESERVATION_GRACE_ELAPSED_RETRY: '입장 가능 시간이 지났습니다. 다시 조회해 주세요.',
    RESERVATION_STATE_CONFLICT: '현재 예약 상태에서는 입장을 처리할 수 없습니다.',
    RESERVATION_NOT_FOUND: '예약을 찾을 수 없습니다. 예약 ID와 매장을 확인해 주세요.',
    RESERVATION_ALLOCATION_MISSING: '예약 좌석 배정을 찾을 수 없습니다. 매장 운영 상태를 확인해 주세요.',
    RESERVATION_SEAT_WINDOW_ENDED: '예약 좌석 이용 시간이 끝났습니다.',
    RESERVATION_ALREADY_ADMITTED: '이미 입장 처리된 예약입니다.',
    ORDER_HAS_PAYMENT: '결제가 시작된 주문은 수정하거나 취소할 수 없습니다.',
    ORDER_CHANGE_NOT_ALLOWED: '현재 주문 상태에서는 수정하거나 취소할 수 없습니다.',
    PAYMENT_EXCEEDS_ORDER: '결제 금액이 남은 주문 금액보다 큽니다.',
    PAYMENT_CUSTOMER_NOT_ON_VISIT: '선택한 고객이 이 방문의 참여자가 아닙니다.',
    PAYMENT_SOURCE_KEY_CONFLICT: '결제 재시도 정보가 달라졌습니다. 최신 내역을 새로고침해 주세요.',
    ORDER_SOURCE_KEY_CONFLICT: '주문 재시도 정보가 달라졌습니다. 최신 내역을 새로고침해 주세요.',
    MENU_ITEM_UNAVAILABLE: '해당 매장의 판매 중인 메뉴 ID인지 확인해 주세요.',
    ORDER_CURRENCY_MISMATCH: '통화가 다른 메뉴는 한 주문에 함께 담을 수 없습니다.',
    NOTE_BODY_REQUIRED: '메모 내용을 입력해 주세요.',
    STORE_CUSTOMER_NOT_FOUND: '이 매장의 고객을 찾을 수 없습니다.',
    NOTE_EDIT_DENIED: '다른 직원이 작성한 메모는 수정할 수 없습니다.',
  };
  return known[code] || `요청을 처리하지 못했습니다. (${code})`;
}

function errorText(error: unknown, permission: string) {
  if (error instanceof CrmApiError && error.status === 403) return `이 작업에는 ${permission} 권한이 필요합니다. 매장 관리자에게 권한을 확인해 주세요. (STORE_ACCESS_DENIED)`;
  return error instanceof Error ? error.message : '요청을 처리하지 못했습니다.';
}

const pathId = (value: string) => encodeURIComponent(value);
const toLocalTime = (value?: string | null) => value ? new Date(value).toLocaleString('ko-KR') : '—';
const currency = (amount: string | number, unit: string) => `${new Intl.NumberFormat('ko-KR').format(Number(amount) || 0)} ${unit}`;
const makeKey = () => crypto.randomUUID();

export function CrmPosPages({ active, store }: { active: string; store: StoreAccess }) {
  const [demoMode, setDemoMode] = React.useState(false);
  const [visits, setVisits] = React.useState<Visit[]>([]);
  const [selectedVisitId, setSelectedVisitId] = React.useState('');
  const [crmVisit, setCrmVisit] = React.useState<CrmVisit | null>(null);
  const [posVisit, setPosVisit] = React.useState<PosVisit | null>(null);
  const [customers, setCustomers] = React.useState<Customer[]>([]);
  const [selectedCustomerId, setSelectedCustomerId] = React.useState('');
  const [notes, setNotes] = React.useState<Note[]>([]);
  const [posTables, setPosTables] = React.useState<PosTable[]>([]);
  const [walkInTable, setWalkInTable] = React.useState('');
  const [walkInParty, setWalkInParty] = React.useState(2);
  const walkInKey = React.useRef(makeKey());
  const [noteDraft, setNoteDraft] = React.useState('');
  const [lines, setLines] = React.useState<MenuLine[]>([{ menu_item_id: '', quantity: '1' }]);
  const [paymentAmounts, setPaymentAmounts] = React.useState<Record<string, string>>({});
  const [paymentMethods, setPaymentMethods] = React.useState<Record<string, string>>({});
  const [payerIds, setPayerIds] = React.useState<Record<string, string>>({});
  const [loading, setLoading] = React.useState(false);
  const [busy, setBusy] = React.useState(false);
  const [error, setError] = React.useState('');
  const [notice, setNotice] = React.useState('');
  const [customersDenied, setCustomersDenied] = React.useState(false);
  const orderKeys = React.useRef(new Map<string, string>());
  const paymentKeys = React.useRef(new Map<string, string>());
  const cancelKeys = React.useRef(new Map<string, string>());

  const loadVisits = React.useCallback(async () => {
    setLoading(true); setError('');
    try {
      const rows = await api<Visit[]>(`/stores/${pathId(store.store_id)}/crm/visits?limit=100`);
      setVisits(rows);
      setSelectedVisitId((current) => current && rows.some((row) => row.id === current) ? current : rows[0]?.id || '');
    } catch (cause) { setVisits([]); setError(errorText(cause, 'visits.read')); }
    finally { setLoading(false); }
  }, [store.store_id]);

  const loadCustomers = React.useCallback(async () => {
    setLoading(true); setError(''); setCustomersDenied(false);
    try {
      const rows = await api<Customer[]>(`/stores/${pathId(store.store_id)}/crm/customers?limit=100`);
      setCustomers(rows); setSelectedCustomerId((current) => current && rows.some((row) => row.id === current) ? current : rows[0]?.id || '');
    } catch (cause) {
      setCustomers([]); setSelectedCustomerId('');
      if (cause instanceof CrmApiError && cause.status === 403) setCustomersDenied(true);
      setError(errorText(cause, 'crm.customers.read'));
    } finally { setLoading(false); }
  }, [store.store_id]);

  React.useEffect(() => {
    setError(''); setNotice('');
    if (active === '방문·주문') {
      void loadVisits();
      void api<PosTable[]>(`/stores/${pathId(store.store_id)}/visits/tables`).then(setPosTables).catch(() => setPosTables([]));
    }
    if (active === '고객 CRM') void loadCustomers();
  }, [active, loadVisits, loadCustomers]);

  const createWalkIn = async () => {
    if (!walkInTable || walkInParty < 1) return;
    setBusy(true); setError(''); setNotice('');
    try {
      const visit = await api<{ visit_id: string }>(`/stores/${pathId(store.store_id)}/visits/walk-in`, {
        method: 'POST', body: JSON.stringify({ source_key: walkInKey.current, table_id: walkInTable, party_size: walkInParty }),
      });
      walkInKey.current = makeKey(); setWalkInTable('');
      await loadVisits(); setSelectedVisitId(visit.visit_id);
      setNotice('현장 방문을 등록했습니다. 같은 테이블의 예약은 차단됩니다.');
    } catch (cause) { setError(errorText(cause, 'seating.manage')); }
    finally { setBusy(false); }
  };

  React.useEffect(() => {
    if (active !== '방문·주문' || !selectedVisitId) { setCrmVisit(null); setPosVisit(null); return; }
    let alive = true;
    setLoading(true); setError(''); setCrmVisit(null); setPosVisit(null);
    const base = `/stores/${pathId(store.store_id)}`;
    Promise.allSettled([
      api<CrmVisit>(`${base}/crm/visits/${pathId(selectedVisitId)}`),
      api<PosVisit>(`${base}/visits/${pathId(selectedVisitId)}`),
    ]).then(([crmResult, posResult]) => {
      if (!alive) return;
      const messages: string[] = [];
      if (crmResult.status === 'fulfilled') { setCrmVisit(crmResult.value); setCustomersDenied(false); }
      else { setCrmVisit(null); if (crmResult.reason instanceof CrmApiError && crmResult.reason.status === 403) setCustomersDenied(true); messages.push(`방문 고객 상세: ${errorText(crmResult.reason, 'visits.read + crm.customers.read')}`); }
      if (posResult.status === 'fulfilled') setPosVisit(posResult.value);
      else { setPosVisit(null); messages.push(`주문·결제 상세: ${errorText(posResult.reason, 'visits.read')}`); }
      setError(messages.join(' ')); setLoading(false);
    });
    return () => { alive = false; };
  }, [active, selectedVisitId, store.store_id]);

  const loadNotes = React.useCallback(async (customerId: string) => {
    if (!customerId) { setNotes([]); return; }
    setLoading(true); setError('');
    try { setNotes(await api<Note[]>(`/stores/${pathId(store.store_id)}/crm/customers/${pathId(customerId)}/notes`)); }
    catch (cause) { setNotes([]); setError(errorText(cause, 'crm.notes.read')); }
    finally { setLoading(false); }
  }, [store.store_id]);

  React.useEffect(() => { if (active === '고객 CRM' && selectedCustomerId) void loadNotes(selectedCustomerId); }, [active, selectedCustomerId, loadNotes]);

  const createOrder = async () => {
    if (!selectedVisitId) return;
    const valid = lines.map((line) => ({ menu_item_id: line.menu_item_id.trim(), quantity: Number(line.quantity) })).filter((line) => line.menu_item_id && Number.isInteger(line.quantity) && line.quantity > 0);
    if (!valid.length) { setError('판매 중인 메뉴의 ID와 수량을 입력해 주세요.'); return; }
    const fingerprint = JSON.stringify({ visit: selectedVisitId, items: valid });
    const source_key = orderKeys.current.get(fingerprint) || makeKey(); orderKeys.current.set(fingerprint, source_key);
    setBusy(true); setError(''); setNotice('');
    try {
      const result = await api<{ order_id: string; net_amount: string; currency: string }>(`/stores/${pathId(store.store_id)}/visits/${pathId(selectedVisitId)}/orders`, { method: 'POST', body: JSON.stringify({ source_key, items: valid }) });
      setNotice(`주문을 저장했습니다. 서버 계산 금액 ${currency(result.net_amount, result.currency)}`);
      orderKeys.current.delete(fingerprint); setLines([{ menu_item_id: '', quantity: '1' }]); await refreshPos();
    } catch (cause) { setError(errorText(cause, 'pos.manage')); }
    finally { setBusy(false); }
  };

  const refreshPos = async () => {
    if (!selectedVisitId) return;
    const [pos, crm] = await Promise.allSettled([
      api<PosVisit>(`/stores/${pathId(store.store_id)}/visits/${pathId(selectedVisitId)}`),
      api<CrmVisit>(`/stores/${pathId(store.store_id)}/crm/visits/${pathId(selectedVisitId)}`),
    ]);
    if (pos.status === 'fulfilled') setPosVisit(pos.value);
    if (crm.status === 'fulfilled') setCrmVisit(crm.value);
  };

  const recordPayment = async (order: PosOrder) => {
    const amount = paymentAmounts[order.id]?.trim() || '';
    const method_code = paymentMethods[order.id] || 'card';
    if (!amount || !Number.isFinite(Number(amount)) || Number(amount) <= 0) { setError('결제 금액을 올바르게 입력해 주세요.'); return; }
    const visit_customer_id = payerIds[order.id] || null;
    const fingerprint = JSON.stringify({ order: order.id, amount, method_code, visit_customer_id });
    const source_key = paymentKeys.current.get(fingerprint) || makeKey(); paymentKeys.current.set(fingerprint, source_key);
    setBusy(true); setError(''); setNotice('');
    try {
      await api(`/stores/${pathId(store.store_id)}/visits/${pathId(selectedVisitId)}/orders/${pathId(order.id)}/payments`, { method: 'POST', body: JSON.stringify({ source_key, amount, method_code, visit_customer_id }) });
      paymentKeys.current.delete(fingerprint); setNotice('결제를 기록했습니다. 개인 귀속은 선택한 방문 고객에게, 미선택 결제는 미귀속으로 저장됩니다.');
      setPaymentAmounts((current) => ({ ...current, [order.id]: '' })); await refreshPos();
    } catch (cause) { setError(errorText(cause, 'pos.manage')); }
    finally { setBusy(false); }
  };

  const cancelOrder = async (order: PosOrder) => {
    if (!window.confirm('결제 전 주문을 취소할까요? 취소 기록은 남습니다.')) return;
    const source_key = cancelKeys.current.get(order.id) || makeKey(); cancelKeys.current.set(order.id, source_key);
    setBusy(true); setError(''); setNotice('');
    try {
      await api(`/stores/${pathId(store.store_id)}/visits/${pathId(selectedVisitId)}/orders/${pathId(order.id)}/cancel`, { method: 'POST', body: JSON.stringify({ source_key }) });
      cancelKeys.current.delete(order.id); setNotice('주문을 취소했습니다. 변경 기록이 저장됐습니다.'); await refreshPos();
    } catch (cause) { setError(errorText(cause, 'pos.manage')); }
    finally { setBusy(false); }
  };

  const createNote = async () => {
    const body = noteDraft.trim();
    if (!selectedCustomerId || !body) { setError('고객을 선택하고 메모를 입력해 주세요.'); return; }
    setBusy(true); setError(''); setNotice('');
    try {
      await api(`/stores/${pathId(store.store_id)}/crm/customers/${pathId(selectedCustomerId)}/notes`, { method: 'POST', body: JSON.stringify({ body }) });
      setNoteDraft(''); setNotice('고객 메모를 저장했습니다.'); await loadNotes(selectedCustomerId);
    } catch (cause) { setError(errorText(cause, 'crm.notes.write')); }
    finally { setBusy(false); }
  };

  const updateNote = async (note: Note, body: string) => {
    setBusy(true); setError(''); setNotice('');
    try {
      await api(`/stores/${pathId(store.store_id)}/crm/customers/${pathId(selectedCustomerId)}/notes/${pathId(note.id)}`, { method: 'PATCH', body: JSON.stringify({ body }) });
      setNotice('메모를 수정했습니다.'); await loadNotes(selectedCustomerId);
    } catch (cause) { setError(errorText(cause, 'crm.notes.write')); }
    finally { setBusy(false); }
  };

  if (active === '방문·주문' && demoMode) return <PosDemoPreview storeName={store.name} onShowLive={() => setDemoMode(false)} />;

  return <Stack spacing={2}>
    {error && <Alert severity="error" onClose={() => setError('')}>{error}</Alert>}
    {notice && <Alert severity="success" onClose={() => setNotice('')}>{notice}</Alert>}
    {loading && <Stack direction="row" spacing={1} alignItems="center"><CircularProgress size={18} /><Typography variant="body2">매장 권한으로 데이터를 불러오는 중…</Typography></Stack>}
    {active === '방문·주문' ? <>
      <Stack direction="row" justifyContent="flex-end"><Button size="small" variant="outlined" onClick={() => setDemoMode(true)}>가상 예시 화면 보기</Button></Stack>
      <Paper variant="outlined" sx={{ p: 1.5, borderRadius: 2, bgcolor: '#f5faf9', borderColor: '#dcebe8' }}>
        <Stack direction={{ xs: 'column', md: 'row' }} alignItems={{ xs: 'stretch', md: 'center' }} spacing={1.5}>
          {[['01', '방문 선택', '실제 도착한 방문을 선택'], ['02', '주문 입력', '메뉴와 수량을 등록'], ['03', '분할 결제', '결제 금액을 나눠 기록']].map(([number, title, caption], index) => <React.Fragment key={number}>
            <Stack direction="row" spacing={1.25} alignItems="center" sx={{ flex: 1 }}><Box sx={{ width: 42, height: 42, flexShrink: 0, display: 'grid', placeItems: 'center', borderRadius: 1.5, bgcolor: index === 0 ? '#087f78' : '#e9f1f0', color: index === 0 ? '#fff' : '#607875', fontWeight: 900, fontSize: 18 }}>{number}</Box><Box><Typography fontWeight={800}>{title}</Typography><Typography variant="caption" color="text.secondary">{caption}</Typography></Box></Stack>
            {index < 2 && <Typography aria-hidden sx={{ display: { xs: 'none', md: 'block' }, color: '#9aa8a6', fontSize: 22 }}>→</Typography>}
          </React.Fragment>)}
        </Stack>
      </Paper>
      <Card variant="outlined" sx={{ borderColor: '#d8e1e1' }}><CardContent>
        <Stack direction={{ xs: 'column', md: 'row' }} justifyContent="space-between" alignItems={{ xs: 'stretch', md: 'center' }} gap={1.5}>
          <Box><Typography variant="h6" fontWeight={800}>01　테이블 · 방문 선택</Typography><Typography variant="body2" color="text.secondary">실제 입장 처리된 방문을 선택해야 주문과 결제를 기록할 수 있습니다.</Typography></Box>
          <Button variant="outlined" disabled={loading} onClick={() => void loadVisits()}>새로고침</Button>
        </Stack>
        <Typography variant="caption" color="text.secondary" sx={{ display: 'block', mt: 1 }}>예약·좌석 또는 웨이팅에서 입장 처리한 방문이 여기에 표시됩니다.</Typography>
        <Stack direction={{ xs: 'column', sm: 'row' }} spacing={1} sx={{ mt: 2 }}>
          <TextField select size="small" label="현장 방문 테이블" value={walkInTable} onChange={event => setWalkInTable(event.target.value)} sx={{ minWidth: 170 }}>
            {posTables.filter(table => walkInParty >= table.min_capacity && walkInParty <= table.max_capacity).map(table => <MenuItem key={table.table_id} value={table.table_id}>{table.label} · {table.max_capacity}인</MenuItem>)}
          </TextField>
          <TextField size="small" type="number" label="인원" value={walkInParty} onChange={event => setWalkInParty(Number(event.target.value))} inputProps={{ min: 1 }} sx={{ width: 100 }} />
          <Button variant="contained" disabled={busy || !walkInTable || walkInParty < 1} onClick={() => void createWalkIn()}>현장 착석 등록</Button>
        </Stack>
      </CardContent></Card>
      {selectedVisitId && <Paper variant="outlined" sx={{ px: 2, py: 1.25, borderRadius: 2, bgcolor: '#eef7f6', borderColor: '#cbe3df' }}>
        <Stack direction={{ xs: 'column', sm: 'row' }} justifyContent="space-between" alignItems={{ xs: 'flex-start', sm: 'center' }} gap={1}><Stack direction="row" flexWrap="wrap" gap={1} alignItems="center"><Chip size="small" label="선택된 방문" sx={{ bgcolor: '#087f78', color: '#fff', fontWeight: 700 }} /><Typography fontWeight={800}>{posVisit?.visit?.table_id ? `테이블 ${posVisit.visit.table_id}` : '방문'} · {posVisit?.visit?.status === 'arrived' ? '이용 중' : posVisit?.visit?.status || '불러오는 중'}</Typography><Typography variant="body2" color="text.secondary">{crmVisit?.customers?.map((customer) => customer.display_name).join(', ') || '익명 방문'} · {selectedVisitId}</Typography></Stack><Button size="small" onClick={() => void refreshPos()}>방문 정보 새로고침</Button></Stack>
      </Paper>}
      <Box sx={{ display: 'grid', gridTemplateColumns: { xs: '1fr', xl: 'minmax(260px, .9fr) minmax(320px, 1.1fr) minmax(360px, 1.2fr)' }, gap: 2, alignItems: 'stretch' }}>
        <Card variant="outlined" sx={{ borderColor: '#d8e1e1' }}><CardContent>
          <Stack direction="row" justifyContent="space-between" alignItems="center" sx={{ mb: 1.5 }}><Typography variant="h6" fontWeight={800}>방문 목록</Typography><Chip size="small" label={`${visits.length}건`} /></Stack>
          {visits.length === 0 && !loading ? <Alert severity="info">아직 실제 방문이 없습니다. 예약 입장 또는 테이블 착석 처리가 완료되면 여기에 표시됩니다.</Alert> : visits.map((visit) => <Paper key={visit.id} variant="outlined" role="button" tabIndex={0} onClick={() => setSelectedVisitId(visit.id)} onKeyDown={(event) => { if (event.key === 'Enter' || event.key === ' ') setSelectedVisitId(visit.id); }} sx={{ p: 1.25, mb: 1, cursor: 'pointer', borderWidth: selectedVisitId === visit.id ? 2 : 1, borderColor: selectedVisitId === visit.id ? '#087f78' : 'divider', bgcolor: selectedVisitId === visit.id ? '#f3faf9' : '#fff' }}><Stack direction="row" justifyContent="space-between" gap={1}><Typography fontWeight={700}>{visit.entry_channel === 'reservation' ? '예약 방문' : visit.entry_channel} · {visit.party_size}명</Typography><Chip size="small" color={visit.status === 'arrived' ? 'success' : 'default'} label={visit.status === 'arrived' ? '이용 중' : visit.status} /></Stack><Typography variant="caption" color="text.secondary">{toLocalTime(visit.arrived_at)}</Typography><Typography variant="caption" display="block" color="text.secondary" sx={{ overflowWrap: 'anywhere' }}>방문번호 {visit.id}</Typography></Paper>)}
        </CardContent></Card>
        <Card variant="outlined" sx={{ borderColor: '#d8e1e1', opacity: selectedVisitId ? 1 : .76 }}><CardContent>
          <Typography variant="h6" fontWeight={800}>02　주문 입력</Typography><Typography variant="body2" color="text.secondary" sx={{ mb: 1.5 }}>주문 금액은 메뉴 가격을 기준으로 서버가 계산합니다.</Typography>
          {selectedVisitId ? <>
            <Alert severity="info" sx={{ mb: 1.25 }}>현재 메뉴 조회 API가 없어 판매 중인 메뉴 ID를 입력해야 합니다.</Alert>
            <Stack spacing={1}>{lines.map((line, index) => <Paper key={index} variant="outlined" sx={{ p: 1 }}><Stack direction="row" spacing={1} alignItems="center"><TextField fullWidth size="small" label="메뉴 ID" value={line.menu_item_id} onChange={(event) => setLines((current) => current.map((item, i) => i === index ? { ...item, menu_item_id: event.target.value } : item))} /><TextField size="small" type="number" label="수량" inputProps={{ min: 1, step: 1 }} value={line.quantity} onChange={(event) => setLines((current) => current.map((item, i) => i === index ? { ...item, quantity: event.target.value } : item))} sx={{ width: 94 }} /><Button color="inherit" disabled={lines.length === 1} onClick={() => setLines((current) => current.filter((_, i) => i !== index))}>삭제</Button></Stack></Paper>)}</Stack>
            <Stack direction="row" spacing={1} sx={{ mt: 1.5 }}><Button fullWidth variant="outlined" onClick={() => setLines((current) => [...current, { menu_item_id: '', quantity: '1' }])}>＋ 메뉴 추가</Button><Button fullWidth variant="contained" disabled={busy || posVisit?.visit?.status !== 'arrived'} onClick={() => void createOrder()} sx={{ bgcolor: '#087f78', '&:hover, &:active': { bgcolor: '#087f78' } }}>주문 등록</Button></Stack>
          </> : <Box sx={{ py: 5, textAlign: 'center', bgcolor: '#f7f9f9', borderRadius: 2 }}><Typography fontSize={28} sx={{ mb: 1 }}>🛒</Typography><Typography fontWeight={700}>방문을 먼저 선택해 주세요</Typography><Typography variant="caption" color="text.secondary">선택 후 주문을 입력할 수 있습니다.</Typography></Box>}
        </CardContent></Card>
        <Card variant="outlined" sx={{ borderColor: '#d8e1e1', opacity: selectedVisitId ? 1 : .76 }}><CardContent>
          <Stack direction="row" justifyContent="space-between" alignItems="center" sx={{ mb: 1 }}><Typography variant="h6" fontWeight={800}>03　분할 결제</Typography><Button size="small" disabled={!selectedVisitId} onClick={() => void refreshPos()}>내역 새로고침</Button></Stack>
          {!selectedVisitId ? <Box sx={{ py: 5, textAlign: 'center', bgcolor: '#f7f9f9', borderRadius: 2 }}><Typography fontSize={28} sx={{ mb: 1 }}>💳</Typography><Typography fontWeight={700}>방문과 주문을 선택해 주세요</Typography><Typography variant="caption" color="text.secondary">주문이 등록되면 결제를 나눠 기록할 수 있습니다.</Typography></Box> : posVisit?.orders?.length ? posVisit.orders.map((order) => {
            const paid = order.payments.filter((payment) => payment.status === 'paid').reduce((sum, payment) => sum + Number(payment.amount), 0);
            const remaining = Math.max(0, Number(order.net_amount) - paid);
            return <Paper key={order.id} variant="outlined" sx={{ p: 1.5, mt: 1.25, bgcolor: '#fbfcfc' }}>
              <Stack direction="row" justifyContent="space-between" gap={1}><Box><Typography fontWeight={800}>주문 합계</Typography><Typography variant="h6" fontWeight={900}>{currency(order.net_amount, order.currency)}</Typography></Box><Chip color={remaining === 0 ? 'success' : 'warning'} label={remaining === 0 ? '결제 완료' : `잔여 ${currency(remaining, order.currency)}`} /></Stack>
              <Typography variant="caption" color="text.secondary">{toLocalTime(order.ordered_at)} · 주문 ID {order.id}</Typography>
              {order.status === 'placed' && order.payments.length === 0 && <Button color="error" size="small" onClick={() => void cancelOrder(order)}>주문 취소</Button>}
              <Divider sx={{ my: 1.25 }} /><Typography variant="subtitle2" fontWeight={700}>결제 내역</Typography>
              {order.payments.length ? order.payments.map((payment) => <Stack key={payment.id} direction="row" justifyContent="space-between" sx={{ py: .6, borderBottom: '1px solid #edf0ef' }}><Typography variant="body2">{payment.method_code} · {payment.status}</Typography><Typography variant="body2" fontWeight={700}>{currency(payment.amount, payment.currency)}</Typography></Stack>) : <Typography variant="body2" color="text.secondary" sx={{ py: .75 }}>아직 결제 기록이 없습니다.</Typography>}
              {order.status !== 'cancelled' && remaining > 0 && <><Divider sx={{ my: 1.25 }} /><Typography variant="subtitle2" fontWeight={700}>결제 금액 추가</Typography><Stack spacing={1} sx={{ mt: 1 }}>
                <TextField fullWidth size="small" label={`결제 금액 · 최대 ${remaining.toFixed(2)}`} value={paymentAmounts[order.id] || ''} onChange={(event) => setPaymentAmounts((current) => ({ ...current, [order.id]: event.target.value }))} inputProps={{ inputMode: 'decimal' }} />
                <TextField fullWidth select size="small" label="결제 수단" value={paymentMethods[order.id] || 'card'} onChange={(event) => setPaymentMethods((current) => ({ ...current, [order.id]: event.target.value }))}><MenuItem value="card">카드</MenuItem><MenuItem value="cash">현금</MenuItem><MenuItem value="transfer">이체</MenuItem></TextField>
                <TextField fullWidth select size="small" label="결제자 귀속" value={payerIds[order.id] || ''} onChange={(event) => setPayerIds((current) => ({ ...current, [order.id]: event.target.value }))}><MenuItem value="">미귀속 · 단체 결제</MenuItem>{(crmVisit?.customers || []).map((customer) => <MenuItem key={customer.visit_customer_id} value={customer.visit_customer_id}>{customer.display_name}</MenuItem>)}</TextField>
                <Button fullWidth variant="contained" disabled={busy || !posVisit} onClick={() => void recordPayment(order)} sx={{ bgcolor: '#087f78', '&:hover, &:active': { bgcolor: '#087f78' } }}>결제 기록</Button>
              </Stack><Typography variant="caption" color="text.secondary" sx={{ display: 'block', mt: 1 }}>일행별 결제는 결제자에 고객을 지정하세요. 비워두면 미귀속 결제로 기록됩니다.</Typography></>}
            </Paper>;
          }) : <Alert severity="info">이 방문에 등록된 주문이 없습니다. 주문 입력 후 결제를 기록할 수 있습니다.</Alert>}
        </CardContent></Card>
      </Box>
    </> : <>
      <Stack direction={{ xs: 'column', md: 'row' }} spacing={2} alignItems="flex-start">
        <Card sx={{ width: { xs: '100%', md: 380 }, flexShrink: 0 }}><CardContent>
          <Typography fontWeight={800} sx={{ mb: 1 }}>매장 고객 ({customers.length})</Typography>
          {customers.length === 0 && !loading ? <Typography color="text.secondary">조회 가능한 고객이 없습니다.</Typography> : customers.map((customer) => <Paper key={customer.id} variant="outlined" onClick={() => setSelectedCustomerId(customer.id)} sx={{ p: 1.25, mb: 1, cursor: 'pointer', borderColor: selectedCustomerId === customer.id ? 'primary.main' : 'divider' }}><Stack direction="row" justifyContent="space-between"><Typography fontWeight={700}>{customer.display_name}</Typography><Chip size="small" label={`${customer.visit_count}회 방문`} /></Stack><Typography variant="caption" color="text.secondary">최근 방문 {toLocalTime(customer.last_visited_at)}</Typography></Paper>)}
        </CardContent></Card>
        <Card sx={{ flex: 1, width: '100%' }}><CardContent>
          <Typography variant="h6" fontWeight={800}>고객 메모</Typography>
          {selectedCustomerId ? <>
            <Stack direction="row" spacing={1} sx={{ mt: 1, mb: 2 }}><TextField fullWidth multiline minRows={2} maxRows={5} label="응대 메모" value={noteDraft} onChange={(event) => setNoteDraft(event.target.value)} inputProps={{ maxLength: 2000 }} /><Button variant="contained" disabled={busy || !noteDraft.trim()} onClick={() => void createNote()}>메모 저장</Button></Stack>
            {notes.length === 0 && !loading ? <Typography color="text.secondary">등록된 메모가 없습니다.</Typography> : notes.map((note) => <NoteEditor key={note.id} note={note} busy={busy} onSave={(body) => void updateNote(note, body)} />)}
          </> : customersDenied ? <Alert severity="warning">고객 목록 조회에 `crm.customers.read` 권한이 필요합니다.</Alert> : <Typography color="text.secondary">고객을 선택하면 메모를 불러옵니다.</Typography>}
        </CardContent></Card>
      </Stack>
    </>}
  </Stack>;
}

const demoTables = [
  { id: 'A1', seats: 4, status: '착석 중', visit: 'V-104' }, { id: 'A2', seats: 2, status: '이용 가능' }, { id: 'A3', seats: 4, status: '예약 보류', detail: '19:00' },
  { id: 'B1', seats: 4, status: '이용 가능' }, { id: 'B2', seats: 4, status: '착석 중', visit: 'V-103' }, { id: 'B3', seats: 6, status: '이용 가능' },
  { id: 'C1', seats: 2, status: '이용 가능' }, { id: 'C2', seats: 4, status: '이용 가능' }, { id: 'C3', seats: 4, status: '호출 보류', detail: '대기 2팀' },
];
const demoMenu = [
  { id: 'm1', name: '시그니처 스테이크', category: '메인', price: 28000, emoji: '🥩' },
  { id: 'm2', name: '해산물 파스타', category: '메인', price: 16000, emoji: '🍝' },
  { id: 'm3', name: '오늘의 샐러드', category: '사이드', price: 12000, emoji: '🥗' },
  { id: 'm4', name: '감자튀김', category: '사이드', price: 6000, emoji: '🍟' },
  { id: 'm5', name: '아이스 아메리카노', category: '음료', price: 4000, emoji: '🥤' },
  { id: 'm6', name: '레몬 에이드', category: '음료', price: 5500, emoji: '🍋' },
];

function PosDemoPreview({ storeName, onShowLive }: { storeName: string; onShowLive: () => void }) {
  const [selectedTable, setSelectedTable] = React.useState('A1');
  const [category, setCategory] = React.useState('전체');
  const [cart, setCart] = React.useState<Record<string, number>>({ m1: 1, m2: 1, m5: 1 });
  const [paidAmount, setPaidAmount] = React.useState(20000);
  const [paymentInput, setPaymentInput] = React.useState('');
  const [method, setMethod] = React.useState('카드');
  const [notice, setNotice] = React.useState('');
  const total = demoMenu.reduce((sum, item) => sum + item.price * (cart[item.id] || 0), 0);
  const remaining = Math.max(0, total - paidAmount);
  const visibleMenu = category === '전체' ? demoMenu : demoMenu.filter((item) => item.category === category);
  const addMenu = (id: string) => setCart((current) => ({ ...current, [id]: (current[id] || 0) + 1 }));
  const addPayment = () => {
    const amount = Number(paymentInput);
    if (!amount || amount <= 0 || amount > remaining) { setNotice(`결제 금액은 1원 이상, 잔여 금액 ${remaining.toLocaleString('ko-KR')}원 이하여야 합니다.`); return; }
    setPaidAmount((current) => current + amount); setPaymentInput(''); setNotice(`${amount.toLocaleString('ko-KR')}원을 ${method} 시안 결제로 추가했습니다. 서버에는 저장되지 않습니다.`);
  };

  return <Stack spacing={2}>
    <Alert severity="warning" icon={<span>◉</span>} sx={{ alignItems: 'center' }}><Typography fontWeight={800}>가상 POS 시안 데이터</Typography><Typography variant="body2">화면 구성을 확인하기 위한 예시입니다. 테이블·고객·메뉴·주문·결제는 실제 매장 데이터가 아니며 서버에 저장되지 않습니다.</Typography></Alert>
    <Paper variant="outlined" sx={{ p: 1.5, borderRadius: 2, bgcolor: '#f4faf9', borderColor: '#d5e9e6' }}><Stack direction={{ xs: 'column', md: 'row' }} alignItems={{ xs: 'stretch', md: 'center' }} spacing={1.5}>{[['01', '방문 생성', '테이블과 방문 선택'], ['02', '주문 입력', '메뉴 담기'], ['03', '분할 결제', '나눠서 결제']].map(([n, title, sub], index) => <React.Fragment key={n}><Stack direction="row" spacing={1.25} alignItems="center" sx={{ flex: 1 }}><Box sx={{ width: 42, height: 42, display: 'grid', placeItems: 'center', borderRadius: 1.5, bgcolor: index === 0 ? '#087f78' : '#e4efed', color: index === 0 ? '#fff' : '#496d69', fontSize: 18, fontWeight: 900 }}>{n}</Box><Box><Typography fontWeight={800}>{title}</Typography><Typography variant="caption" color="text.secondary">{sub}</Typography></Box></Stack>{index < 2 && <Typography sx={{ display: { xs: 'none', md: 'block' }, color: '#9aacaa', fontSize: 22 }}>→</Typography>}</React.Fragment>)}</Stack></Paper>
    <Stack direction={{ xs: 'column', sm: 'row' }} justifyContent="space-between" alignItems={{ xs: 'flex-start', sm: 'center' }} gap={1}><Box><Typography variant="h6" fontWeight={900}>가상 POS</Typography><Typography variant="body2" color="text.secondary">{storeName} · 방문 기반 주문 · 금액 기준 분할 결제</Typography></Box><Button variant="outlined" onClick={onShowLive}>실제 방문 데이터 보기</Button></Stack>
    <Box sx={{ display: 'grid', gridTemplateColumns: { xs: '1fr', xl: 'minmax(270px, .85fr) minmax(360px, 1.2fr) minmax(330px, 1fr)' }, gap: 2, alignItems: 'stretch' }}>
      <Card variant="outlined" sx={{ borderColor: '#d7e1e1' }}><CardContent>
        <Stack direction="row" justifyContent="space-between" alignItems="center"><Typography variant="h6" fontWeight={900}>01　테이블 · 방문</Typography><Chip size="small" color="success" label="영업 중" /></Stack><Typography variant="body2" color="text.secondary" sx={{ mb: 1.5 }}>테이블을 선택해 방문 정보를 확인하세요.</Typography>
        <Stack direction="row" spacing={1} sx={{ mb: 1 }}><Chip size="small" label="이용 가능" sx={{ bgcolor: '#e7f5f2' }} /><Chip size="small" label="착석 중" sx={{ bgcolor: '#c8eeea' }} /><Chip size="small" label="예약·호출 보류" sx={{ bgcolor: '#f4e8fb' }} /></Stack>
        <Box sx={{ display: 'grid', gridTemplateColumns: 'repeat(3,minmax(0,1fr))', gap: .8 }}>{demoTables.map((table) => <Button key={table.id} variant="outlined" onClick={() => setSelectedTable(table.id)} sx={{ minWidth: 0, minHeight: 76, px: .5, display: 'flex', flexDirection: 'column', bgcolor: selectedTable === table.id ? '#087f78' : table.status === '착석 중' ? '#d9f2ef' : table.status.includes('보류') ? '#f7edfc' : '#f8faf9', color: selectedTable === table.id ? '#fff' : '#20332f', borderColor: selectedTable === table.id ? '#087f78' : '#dce5e3', '&:hover, &:active': { bgcolor: selectedTable === table.id ? '#087f78' : table.status === '착석 중' ? '#d9f2ef' : table.status.includes('보류') ? '#f7edfc' : '#f8faf9' } }}><Typography fontWeight={900}>{table.id}</Typography><Typography variant="caption">{table.visit || `${table.seats}인`}</Typography><Typography variant="caption" sx={{ opacity: .8 }}>{table.status === '이용 가능' ? '이용 가능' : table.detail || table.status}</Typography></Button>)}</Box>
        <Paper variant="outlined" sx={{ mt: 1.5, p: 1.25, bgcolor: '#f7faf9' }}><Stack direction="row" justifyContent="space-between" alignItems="center"><Box><Typography variant="subtitle2" fontWeight={900}>테이블 {selectedTable} · 착석 중</Typography><Typography variant="caption" color="text.secondary">방문 V-104 · 4명 · 18:24 입장</Typography></Box><Chip size="small" label="회원 확인" color="success" /></Stack><Divider sx={{ my: 1 }} /><Typography variant="body2">방문 고객　홍길동 외 3명</Typography><Typography variant="caption" color="text.secondary">요청 사항　창가 자리 · 탄산수 먼저 주세요</Typography></Paper>
      </CardContent></Card>
      <Card variant="outlined" sx={{ borderColor: '#d7e1e1' }}><CardContent>
        <Stack direction="row" justifyContent="space-between" alignItems="center"><Typography variant="h6" fontWeight={900}>02　주문 입력</Typography><Chip size="small" label="메뉴 6개" /></Stack><Typography variant="body2" color="text.secondary" sx={{ mb: 1 }}>메뉴를 눌러 주문에 담으세요.</Typography>
        <Stack direction="row" spacing={.5} sx={{ mb: 1.25 }}>{['전체', '메인', '사이드', '음료'].map((item) => <Button key={item} size="small" variant={category === item ? 'contained' : 'outlined'} onClick={() => setCategory(item)} sx={category === item ? { bgcolor: '#087f78', '&:hover, &:active': { bgcolor: '#087f78' } } : {}}>{item}</Button>)}</Stack>
        <Stack spacing={.8}>{visibleMenu.map((item) => <Paper key={item.id} variant="outlined" sx={{ p: 1, display: 'flex', alignItems: 'center', gap: 1 }}><Box sx={{ width: 42, height: 42, flexShrink: 0, display: 'grid', placeItems: 'center', bgcolor: '#f1f5f4', borderRadius: 1, fontSize: 22 }}>{item.emoji}</Box><Box sx={{ flex: 1, minWidth: 0 }}><Typography variant="body2" fontWeight={800} noWrap>{item.name}</Typography><Typography variant="caption" color="text.secondary">{item.price.toLocaleString('ko-KR')}원</Typography></Box>{cart[item.id] ? <Chip size="small" label={`${cart[item.id]}개 담김`} /> : null}<Button size="small" variant="outlined" onClick={() => addMenu(item.id)}>＋ 담기</Button></Paper>)}</Stack>
      </CardContent></Card>
      <Card variant="outlined" sx={{ borderColor: '#d7e1e1' }}><CardContent>
        <Typography variant="h6" fontWeight={900}>03　주문 · 분할 결제</Typography><Paper variant="outlined" sx={{ p: 1.25, mt: 1, bgcolor: '#f7faf9' }}><Typography variant="subtitle2" fontWeight={900}>주문 내역 · V-104</Typography>{demoMenu.filter((item) => cart[item.id]).map((item) => <Stack key={item.id} direction="row" justifyContent="space-between" alignItems="center" sx={{ py: .7, borderBottom: '1px solid #e8eeec' }}><Box><Typography variant="body2">{item.name}</Typography><Typography variant="caption" color="text.secondary">{item.price.toLocaleString('ko-KR')}원 × {cart[item.id]}</Typography></Box><Stack direction="row" alignItems="center" spacing={.4}><Button size="small" onClick={() => setCart((current) => ({ ...current, [item.id]: Math.max(0, current[item.id] - 1) }))}>−</Button><Typography variant="body2" fontWeight={700}>{(item.price * cart[item.id]).toLocaleString('ko-KR')}원</Typography><Button size="small" onClick={() => addMenu(item.id)}>＋</Button></Stack></Stack>)}<Stack direction="row" justifyContent="space-between" sx={{ pt: 1 }}><Typography fontWeight={900}>주문 합계</Typography><Typography fontWeight={900}>{total.toLocaleString('ko-KR')}원</Typography></Stack></Paper>
        <Stack direction="row" spacing={1} sx={{ mt: 1.25 }}><Button fullWidth variant="outlined" onClick={() => setNotice('가상 주문이 화면에 반영됐습니다. 서버에는 저장되지 않습니다.')}>주문 저장 시안</Button><Button fullWidth variant="contained" onClick={() => setNotice('예시 주문을 수정했습니다. 서버에는 저장되지 않습니다.')} sx={{ bgcolor: '#087f78', '&:hover, &:active': { bgcolor: '#087f78' } }}>주문 수정 시안</Button></Stack>
        <Divider sx={{ my: 1.5 }} /><Typography variant="subtitle2" fontWeight={900}>분할 결제</Typography><Stack direction="row" spacing={1} sx={{ my: 1 }}><Paper variant="outlined" sx={{ p: 1, flex: 1, textAlign: 'center', bgcolor: '#f7faf9' }}><Typography variant="caption" color="text.secondary">기결제 금액</Typography><Typography fontWeight={900}>{paidAmount.toLocaleString('ko-KR')}원</Typography></Paper><Paper variant="outlined" sx={{ p: 1, flex: 1, textAlign: 'center', bgcolor: '#e9f7f5' }}><Typography variant="caption" color="text.secondary">잔여 결제 금액</Typography><Typography fontWeight={900} color="#087f78">{remaining.toLocaleString('ko-KR')}원</Typography></Paper></Stack>
        <Stack spacing={1}><TextField fullWidth size="small" label="이번 결제 금액" value={paymentInput} onChange={(event) => setPaymentInput(event.target.value)} inputProps={{ inputMode: 'numeric' }} /><TextField fullWidth size="small" select label="결제 수단" value={method} onChange={(event) => setMethod(event.target.value)}><MenuItem value="카드">카드</MenuItem><MenuItem value="현금">현금</MenuItem><MenuItem value="간편결제">간편결제</MenuItem></TextField><Button fullWidth variant="contained" disabled={remaining <= 0} onClick={addPayment} sx={{ bgcolor: '#087f78', '&:hover, &:active': { bgcolor: '#087f78' } }}>결제 추가 시안</Button></Stack>
        <Divider sx={{ my: 1.25 }} /><Typography variant="caption" fontWeight={800}>결제 기록</Typography><Stack direction="row" justifyContent="space-between" sx={{ mt: .6 }}><Typography variant="body2">1차 결제 · 카드 · 홍길동</Typography><Typography variant="body2" fontWeight={700}>{Math.min(20000, total).toLocaleString('ko-KR')}원</Typography></Stack>{paidAmount > 20000 && <Stack direction="row" justifyContent="space-between"><Typography variant="body2">추가 결제 · {method}</Typography><Typography variant="body2" fontWeight={700}>{(paidAmount - 20000).toLocaleString('ko-KR')}원</Typography></Stack>}
      </CardContent></Card>
    </Box>
    {notice && <Alert severity="info" onClose={() => setNotice('')}>{notice}</Alert>}
  </Stack>;
}

function NoteEditor({ note, busy, onSave }: { note: Note; busy: boolean; onSave: (body: string) => void }) {
  const [body, setBody] = React.useState(note.body);
  React.useEffect(() => setBody(note.body), [note.body]);
  return <Paper variant="outlined" sx={{ p: 1.5, mb: 1.25 }}><Typography variant="caption" color="text.secondary">작성 {toLocalTime(note.created_at)} · 수정 {toLocalTime(note.updated_at)}</Typography><TextField fullWidth multiline minRows={2} value={body} onChange={(event) => setBody(event.target.value)} inputProps={{ maxLength: 2000 }} sx={{ mt: 1 }} /><Stack direction="row" justifyContent="flex-end" sx={{ mt: 1 }}><Button disabled={busy || !body.trim() || body === note.body} onClick={() => onSave(body.trim())}>메모 수정</Button></Stack></Paper>;
}
