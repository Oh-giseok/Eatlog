import React from 'react';
import { CrmEmptyState } from './crm-page-ui';
import {
  Alert, Box, Button, Card, CardContent, Chip, CircularProgress, Collapse, Dialog, DialogActions, DialogContent, DialogTitle, Divider,
  IconButton, MenuItem, Paper, Popover, Stack, TextField, Typography,
} from '@mui/material';
import type { StoreAccess } from './auth-client';
import type { StoreHours } from './store-settings-client';

type Visit = { id: string; store_id: string; party_size: number; entry_channel: string; status: string; arrived_at: string; completed_at?: string | null };
type Customer = { id: string; display_name: string; visit_count: number | string; last_visited_at?: string | null; status: string };
type Note = { id: string; author_account_id: string; body: string; created_at: string; updated_at: string };
type VisitCustomer = { visit_customer_id: string; store_customer_id: string; display_name: string; party_role: string; personal_payments?: { currency: string; amount: string }[] };
type CrmVisit = { visit: Visit; customers: VisitCustomer[]; orders: { id: string; status: string; currency: string; net_amount: string; paid_amount: string }[]; payment_totals_by_currency: { currency: string; paid_amount: string; attributed_amount: string; unattributed_amount: string }[] };
type PosVisit = { visit: { visit_id: string; store_id: string; status: string; table_id: string; verified_store_customer_id?: string | null }; orders: PosOrder[] };
type PosOrder = { id: string; status: string; currency: string; net_amount: string; ordered_at: string; payments: { id: string; amount: string; currency: string; method_code: string; status: string; paid_at: string }[] };
type MenuLine = { menu_item_id: string; quantity: string };
type PosTable = {
  table_id: string; label: string; min_capacity: number; max_capacity: number;
  canvas_width: number; canvas_height: number;
  x: number | string; y: number | string; width: number | string; height: number | string;
  is_blocked: boolean; is_occupied: boolean; visit_id: string | null; current_party_size: number | null;
};
type PosMenu = { menu_item_id: string; name: string; description: string | null; current_price: string; currency: string; image_url: string | null };
type PosHours = StoreHours & { timezone: string; local_date: string; current_status: 'open' | 'break' | 'closed' | 'unset' };
const hourWeekdays = ['월', '화', '수', '목', '금', '토', '일'];
const formatHours = (start: string, end: string, overnight = false) => `${start.slice(0, 5)}–${end.slice(0, 5)}${overnight ? ' (+1일)' : ''}`;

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
    STORE_NOT_OPEN_FOR_SEATING: '설정된 영업시간 밖입니다. 매장 설정의 영업시간을 확인해 주세요.',
    TABLE_UNAVAILABLE: '선택한 테이블은 현재 이용할 수 없습니다. 테이블 상태를 다시 확인해 주세요.',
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
const visitStatusLabel = (status: string) => status === 'arrived' ? '이용 중' : status === 'completed' ? '이용 완료' : status;
const currency = (amount: string | number, unit: string) => `${new Intl.NumberFormat('ko-KR').format(Number(amount) || 0)} ${unit}`;
const makeKey = () => crypto.randomUUID();

export function CrmPosPages({ active, store, focusVisitId = null }: { active: string; store: StoreAccess; focusVisitId?: string | null }) {
  const [showHelp, setShowHelp] = React.useState(false);
  const [confirmDepart, setConfirmDepart] = React.useState(false);
  const [visits, setVisits] = React.useState<Visit[]>([]);
  const [selectedVisitId, setSelectedVisitId] = React.useState(focusVisitId || '');
  const [crmVisit, setCrmVisit] = React.useState<CrmVisit | null>(null);
  const [posVisit, setPosVisit] = React.useState<PosVisit | null>(null);
  const [customers, setCustomers] = React.useState<Customer[]>([]);
  const [selectedCustomerId, setSelectedCustomerId] = React.useState('');
  const [notes, setNotes] = React.useState<Note[]>([]);
  const [posTables, setPosTables] = React.useState<PosTable[]>([]);
  const [posMenu, setPosMenu] = React.useState<PosMenu[]>([]);
  const [posHours, setPosHours] = React.useState<PosHours | null>(null);
  const [hoursAnchor, setHoursAnchor] = React.useState<HTMLElement | null>(null);
  const [walkInTable, setWalkInTable] = React.useState('');
  const [walkInParty, setWalkInParty] = React.useState(2);
  const [walkInCustomerId, setWalkInCustomerId] = React.useState('');
  const walkInKey = React.useRef(makeKey());
  const [noteDraft, setNoteDraft] = React.useState('');
  const [lines, setLines] = React.useState<MenuLine[]>([]);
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

  const loadVisits = React.useCallback(async (quiet = false) => {
    if (!quiet) { setLoading(true); setError(''); }
    try {
      const rows = await api<Visit[]>(`/stores/${pathId(store.store_id)}/crm/visits?limit=100`);
      setVisits(rows);
      setSelectedVisitId((current) => quiet && !current ? '' : current && (rows.some((row) => row.id === current) || current === focusVisitId) ? current : rows[0]?.id || '');
    } catch (cause) { setVisits([]); setError(errorText(cause, 'visits.read')); }
    finally { if (!quiet) setLoading(false); }
  }, [store.store_id, focusVisitId]);

  const loadPosTables = React.useCallback(async () => {
    try { setPosTables(await api<PosTable[]>(`/stores/${pathId(store.store_id)}/visits/tables`)); }
    catch (cause) { setPosTables([]); setError(errorText(cause, 'seating.manage')); }
  }, [store.store_id]);

  const loadPosMenu = React.useCallback(async () => {
    try {
      const rows = await api<PosMenu[]>(`/stores/${pathId(store.store_id)}/pos/menu`);
      setPosMenu(rows);
      setLines((current) => current.filter((line) => rows.some((item) => item.menu_item_id === line.menu_item_id)));
    } catch (cause) { setPosMenu([]); setError(errorText(cause, 'pos.manage')); }
  }, [store.store_id]);

  const loadPosHours = React.useCallback(async () => {
    try { setPosHours(await api<PosHours>(`/stores/${pathId(store.store_id)}/pos/hours`)); }
    catch (cause) { setPosHours(null); setError(errorText(cause, 'pos.manage')); }
  }, [store.store_id]);

  const loadPosCustomers = React.useCallback(async () => {
    try { setCustomers(await api<Customer[]>(`/stores/${pathId(store.store_id)}/crm/customers?limit=100`)); }
    catch { setCustomers([]); }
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
      void loadPosTables();
      void loadPosMenu();
      void loadPosHours();
      void loadPosCustomers();
    }
    if (active === '고객 CRM') void loadCustomers();
  }, [active, loadVisits, loadCustomers, loadPosTables, loadPosMenu, loadPosHours, loadPosCustomers]);

  React.useEffect(() => {
    if (active !== '방문·주문') return;
    const timer = window.setInterval(() => { void loadPosTables(); void loadPosMenu(); void loadPosHours(); void loadVisits(true); }, 4000);
    return () => window.clearInterval(timer);
  }, [active, loadPosTables, loadPosMenu, loadPosHours, loadVisits]);

  const createWalkIn = async () => {
    if (!walkInTable || walkInParty < 1) return;
    setBusy(true); setError(''); setNotice('');
    try {
      const visit = await api<{ visit_id: string }>(`/stores/${pathId(store.store_id)}/visits/walk-in`, {
        method: 'POST', body: JSON.stringify({ source_key: walkInKey.current, table_id: walkInTable,
          party_size: walkInParty, verified_store_customer_id: walkInCustomerId || null }),
      });
      walkInKey.current = makeKey(); setWalkInTable(''); setWalkInCustomerId('');
      await Promise.all([loadVisits(), loadPosTables()]); setSelectedVisitId(visit.visit_id);
      setNotice('선택한 테이블에 인원을 기록했습니다. 주문을 입력할 수 있습니다.');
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
    if (!valid.length) { setError('판매 중인 메뉴와 수량을 선택해 주세요.'); return; }
    const fingerprint = JSON.stringify({ visit: selectedVisitId, items: valid });
    const source_key = orderKeys.current.get(fingerprint) || makeKey(); orderKeys.current.set(fingerprint, source_key);
    setBusy(true); setError(''); setNotice('');
    try {
      const result = await api<{ order_id: string; net_amount: string; currency: string }>(`/stores/${pathId(store.store_id)}/visits/${pathId(selectedVisitId)}/orders`, { method: 'POST', body: JSON.stringify({ source_key, items: valid }) });
      setNotice(`주문을 저장했습니다. 서버 계산 금액 ${currency(result.net_amount, result.currency)}`);
      orderKeys.current.delete(fingerprint); setLines([]); await refreshPos();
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

  const departVisit = async () => {
    if (!selectedVisitId || posVisit?.visit?.status !== 'arrived') return;
    setBusy(true); setError(''); setNotice('');
    try {
      await api(`/stores/${pathId(store.store_id)}/visits/${pathId(selectedVisitId)}/depart`, { method: 'POST' });
      await Promise.all([refreshPos(), loadPosTables(), loadVisits(true)]);
      setNotice('방문을 종료하고 테이블 점유를 해제했습니다. 배치도 발행이 보류 중이면 매장 설정에서 다시 발행해 주세요.');
    } catch (cause) { setError(errorText(cause, 'seating.manage')); }
    finally { setBusy(false); setConfirmDepart(false); }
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
      const result = await api<{ visit_completed: boolean }>(`/stores/${pathId(store.store_id)}/visits/${pathId(selectedVisitId)}/orders/${pathId(order.id)}/payments`, { method: 'POST', body: JSON.stringify({ source_key, amount, method_code, visit_customer_id }) });
      paymentKeys.current.delete(fingerprint);
      setPaymentAmounts((current) => ({ ...current, [order.id]: '' }));
      await Promise.all([refreshPos(), loadPosTables(), loadVisits(true)]);
      setNotice(result.visit_completed
        ? '방문의 모든 주문 결제가 완료되어 테이블 이용을 종료하고 좌석을 비웠습니다.'
        : '결제를 기록했습니다. 방문에 남은 미결제 주문이 있으면 테이블 이용이 유지됩니다.');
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

  const selectedTable = posTables.find((table) => table.table_id === walkInTable);
  const planWidth = posTables[0]?.canvas_width || 800;
  const planHeight = posTables[0]?.canvas_height || 500;
  const addMenuLine = (menuItemId: string) => setLines((current) => {
    const existing = current.find((line) => line.menu_item_id === menuItemId);
    return existing
      ? current.map((line) => line.menu_item_id === menuItemId ? { ...line, quantity: String(Number(line.quantity || 0) + 1) } : line)
      : [...current, { menu_item_id: menuItemId, quantity: '1' }];
  });
  const selectedCurrencies = new Set(lines.map((line) => posMenu.find((item) => item.menu_item_id === line.menu_item_id)?.currency).filter(Boolean));
  const orderCurrency = selectedCurrencies.values().next().value || 'KRW';
  const estimatedTotal = lines.reduce((sum, line) => {
    const item = posMenu.find((menu) => menu.menu_item_id === line.menu_item_id);
    return sum + (item?.currency === orderCurrency ? Number(item.current_price) * Number(line.quantity || 0) : 0);
  }, 0);
  const mixedCurrencies = selectedCurrencies.size > 1;
  const localWeekday = posHours?.local_date
    ? (new Date(`${posHours.local_date}T12:00:00Z`).getUTCDay() + 6) % 7 : -1;
  const todayException = posHours?.exceptions.find((item) => item.service_date === posHours.local_date);
  const todayOpen = posHours?.periods.filter((item) => item.weekday === localWeekday && item.period_kind === 'open') ?? [];
  const todayBreaks = todayException ? [] : posHours?.periods.filter((item) => item.weekday === localWeekday && item.period_kind === 'break') ?? [];
  const todayHours = !posHours ? '불러오는 중' : todayException?.is_closed ? '휴무'
    : todayException?.starts_at && todayException.ends_at
      ? formatHours(todayException.starts_at, todayException.ends_at, todayException.ends_at < todayException.starts_at)
      : todayOpen.length ? todayOpen.map((item) => formatHours(item.starts_at, item.ends_at, item.crosses_midnight)).join(', ')
      : '영업시간 미설정';
  const statusText = posHours?.current_status === 'open' ? '영업 중' : posHours?.current_status === 'break' ? '브레이크 중'
    : posHours?.current_status === 'closed' ? '영업 종료' : '미설정';

  return <Stack spacing={2}>
    {error && <Alert severity="error" onClose={() => setError('')}>{error}</Alert>}
    {notice && <Alert severity="success" onClose={() => setNotice('')}>{notice}</Alert>}
    {loading && <Stack direction="row" spacing={1} alignItems="center"><CircularProgress size={18} /><Typography variant="body2">매장 권한으로 데이터를 불러오는 중…</Typography></Stack>}
    {active === '방문·주문' ? <>
      <Stack direction="row" justifyContent="flex-end"><IconButton aria-label="POS 사용 방법" aria-expanded={showHelp} onClick={() => setShowHelp((visible) => !visible)} sx={{ width: 36, height: 36, border: '1px solid', borderColor: 'divider', fontWeight: 800, fontSize: 18 }}>?</IconButton></Stack>
      <Collapse in={showHelp} unmountOnExit><Paper variant="outlined" sx={{ p: 1.5, borderRadius: 2, bgcolor: '#f5faf9', borderColor: '#dcebe8' }}>
        <Stack direction={{ xs: 'column', md: 'row' }} alignItems={{ xs: 'stretch', md: 'center' }} spacing={1.5}>
          {[['01', '테이블 선택', '배치도에서 인원과 이용 상태 확인'], ['02', '주문 입력', '메뉴와 수량을 등록'], ['03', '분할 결제', '결제 금액을 나눠 기록']].map(([number, title, caption], index) => <React.Fragment key={number}>
            <Stack direction="row" spacing={1.25} alignItems="center" sx={{ flex: 1 }}><Box sx={{ width: 42, height: 42, flexShrink: 0, display: 'grid', placeItems: 'center', borderRadius: 1.5, bgcolor: index === 0 ? '#087f78' : '#e9f1f0', color: index === 0 ? '#fff' : '#607875', fontWeight: 900, fontSize: 18 }}>{number}</Box><Box><Typography fontWeight={800}>{title}</Typography><Typography variant="caption" color="text.secondary">{caption}</Typography></Box></Stack>
            {index < 2 && <Typography aria-hidden sx={{ display: { xs: 'none', md: 'block' }, color: '#9aa8a6', fontSize: 22 }}>→</Typography>}
          </React.Fragment>)}
        </Stack>
      </Paper></Collapse>
      <Paper variant="outlined" sx={{ p: 1.5, borderRadius: 2, bgcolor: '#edf7f4', borderColor: '#d8eae5' }}>
        <Stack direction={{ xs: 'column', sm: 'row' }} alignItems={{ xs: 'flex-start', sm: 'center' }} gap={1.5}>
          <Stack direction="row" alignItems="center" gap={1}><Typography aria-hidden fontSize={22}>◷</Typography><Typography fontWeight={900}>오늘 영업시간</Typography></Stack>
          <Typography variant="h6" fontWeight={900}>{todayHours}</Typography>
          {todayBreaks.length > 0 && <Typography variant="body2" color="text.secondary">브레이크 {todayBreaks.map((item) => formatHours(item.starts_at, item.ends_at, item.crosses_midnight)).join(', ')}</Typography>}
          {posHours && <Chip size="small" color={posHours.current_status === 'open' ? 'success' : 'default'} label={statusText} />}
          <Box sx={{ flex: 1 }} />
          <Button size="small" variant="outlined" disabled={!posHours} onClick={(event) => setHoursAnchor(event.currentTarget)}>전체 일정 보기</Button>
        </Stack>
      </Paper>
      <Popover open={Boolean(hoursAnchor)} anchorEl={hoursAnchor} onClose={() => setHoursAnchor(null)} anchorOrigin={{ vertical: 'bottom', horizontal: 'right' }} transformOrigin={{ vertical: 'top', horizontal: 'right' }}>
        <Box sx={{ p: 2, width: { xs: 280, sm: 330 }, maxHeight: '65vh', overflowY: 'auto' }}>
          <Typography variant="caption" color="text.secondary">매장 현지 시각 기준 · {posHours?.timezone}</Typography>
          {hourWeekdays.map((day, index) => {
            const periods = posHours?.periods.filter((item) => item.weekday === index) ?? [];
            const opens = periods.filter((item) => item.period_kind === 'open');
            const breaks = periods.filter((item) => item.period_kind === 'break');
            return <Stack key={day} direction="row" gap={1} sx={{ py: .8, borderBottom: '1px solid', borderColor: 'divider' }}><Typography fontWeight={800} sx={{ minWidth: 32 }}>{day}</Typography><Box><Typography variant="body2">{opens.length ? opens.map((item) => formatHours(item.starts_at, item.ends_at, item.crosses_midnight)).join(', ') : '휴무'}</Typography>{breaks.length > 0 && <Typography variant="caption" color="text.secondary">브레이크 {breaks.map((item) => formatHours(item.starts_at, item.ends_at, item.crosses_midnight)).join(', ')}</Typography>}</Box></Stack>;
          })}
          <Typography variant="subtitle2" fontWeight={800} sx={{ mt: 1.5 }}>날짜별 예외</Typography>
          {posHours?.exceptions.length ? posHours.exceptions.map((item) => <Stack key={item.service_date} direction="row" justifyContent="space-between" gap={1} sx={{ py: .6 }}><Typography variant="body2">{item.service_date}</Typography><Typography variant="body2" fontWeight={700}>{item.is_closed ? '휴무' : item.starts_at && item.ends_at ? `특별 영업 ${formatHours(item.starts_at, item.ends_at, item.ends_at < item.starts_at)}` : '미설정'}</Typography></Stack>) : <Typography variant="body2" color="text.secondary">등록된 예외가 없습니다.</Typography>}
        </Box>
      </Popover>
      <Box sx={{ display: 'grid', gridTemplateColumns: { xs: 'minmax(0,1fr)', md: 'minmax(0,1fr) minmax(0,1fr)' }, gap: 2, alignItems: 'start' }}>
      <Card variant="outlined" sx={{ borderColor: '#d8e1e1' }}><CardContent>
        <Stack direction={{ xs: 'column', md: 'row' }} justifyContent="space-between" alignItems={{ xs: 'stretch', md: 'center' }} gap={1.5}>
          <Box><Typography variant="h6" fontWeight={800}>01　매장 테이블</Typography><Typography variant="body2" color="text.secondary">설정에서 발행한 배치도입니다. 빈 테이블을 누르고 인원을 입력하세요.</Typography></Box>
          <Button variant="outlined" disabled={loading} onClick={() => { void loadVisits(); void loadPosTables(); }}>새로고침</Button>
        </Stack>
        {posTables.length === 0 ? <Alert severity="info" sx={{ mt: 2 }}>발행된 테이블 배치도가 없습니다. 매장 설정에서 테이블을 배치하고 발행해 주세요.</Alert> : <>
          <Stack direction="row" spacing={1} flexWrap="wrap" useFlexGap sx={{ mt: 1.5, mb: 1 }}><Chip size="small" label="이용 가능" color="success" variant="outlined" /><Chip size="small" label="이용 중 · 인원 표시" color="primary" /><Chip size="small" label="예약·호출 보류" color="warning" variant="outlined" /></Stack>
          <Box sx={{ position: 'relative', width: '100%', aspectRatio: `${planWidth} / ${planHeight}`, border: '1px dashed', borderColor: 'divider', borderRadius: 1, bgcolor: '#f7faf9', overflow: 'hidden' }}>
            {posTables.map((table) => {
              const occupied = table.is_occupied;
              const held = table.is_blocked && !occupied;
              const selected = walkInTable === table.table_id;
              return <Button key={table.table_id} variant="outlined" onClick={() => {
                setWalkInTable(table.table_id);
                setWalkInParty(Math.max(table.min_capacity, Math.min(walkInParty, table.max_capacity)));
                setSelectedVisitId(table.visit_id || '');
              }} sx={{ position: 'absolute', left: `${Number(table.x) / planWidth * 100}%`, top: `${Number(table.y) / planHeight * 100}%`, width: `${Number(table.width) / planWidth * 100}%`, height: `${Number(table.height) / planHeight * 100}%`, minWidth: 0, p: .5, display: 'flex', flexDirection: 'column', color: selected ? '#fff' : '#20332f', bgcolor: selected ? '#087f78' : occupied ? '#d9f2ef' : held ? '#f7edfc' : '#fff', borderColor: selected ? '#087f78' : 'divider', '&:hover': { bgcolor: selected ? '#087f78' : occupied ? '#d9f2ef' : held ? '#f7edfc' : '#eef7f4' } }}>
                <Typography fontWeight={800} fontSize={{ xs: 11, sm: 14 }} noWrap>{table.label}</Typography>
                <Typography variant="caption" noWrap>{occupied ? `${table.current_party_size}명 이용 중` : held ? '예약·호출 보류' : `${table.min_capacity}~${table.max_capacity}명`}</Typography>
              </Button>;
            })}
          </Box>
          {selectedTable && <Paper variant="outlined" sx={{ mt: 1.5, p: 1.5 }}><Stack direction={{ xs: 'column', sm: 'row' }} spacing={1} alignItems={{ sm: 'center' }}>
            <Typography fontWeight={800} sx={{ minWidth: 140 }}>{selectedTable.label}</Typography>
            {selectedTable.is_occupied ? <Typography>현재 {selectedTable.current_party_size}명 이용 중 · 주문과 결제를 확인할 수 있습니다.</Typography>
              : selectedTable.is_blocked ? <Typography>예약 또는 웨이팅 호출로 보류 중입니다. CRM에서 해당 고객의 입장을 확인해 주세요.</Typography>
              : <><TextField size="small" type="number" label="앉은 인원" value={walkInParty} onChange={event => setWalkInParty(Number(event.target.value))} inputProps={{ min: selectedTable.min_capacity, max: selectedTable.max_capacity }} sx={{ width: 120 }} /><TextField select size="small" label="확인된 매장 고객 (선택)" value={walkInCustomerId} onChange={(event) => setWalkInCustomerId(event.target.value)} sx={{ minWidth: 170 }}><MenuItem value="">익명·미확인</MenuItem>{customers.map((customer) => <MenuItem key={customer.id} value={customer.id}>{customer.display_name}</MenuItem>)}</TextField><Button variant="contained" disabled={busy || walkInParty < selectedTable.min_capacity || walkInParty > selectedTable.max_capacity || !Number.isInteger(walkInParty)} onClick={() => void createWalkIn()}>이용 시작</Button></>}
          </Stack></Paper>}
        </>}
      </CardContent></Card>
      <Stack spacing={2} sx={{ minWidth: 0 }}>
        <Card variant="outlined" sx={{ borderColor: '#d8e1e1', opacity: selectedVisitId ? 1 : .76 }}><CardContent>
          <Typography variant="h6" fontWeight={800}>02　주문 입력</Typography><Typography variant="body2" color="text.secondary" sx={{ mb: 1.5 }}>주문 금액은 메뉴 가격을 기준으로 서버가 계산합니다.</Typography>
          <Stack direction="row" justifyContent="space-between" alignItems="center" sx={{ mb: 1.5 }}><Typography variant="subtitle2" fontWeight={800}>판매 중인 메뉴 {posMenu.length}개</Typography><Button size="small" onClick={() => void loadPosMenu()}>메뉴 새로고침</Button></Stack>
          {posMenu.length === 0 ? <Alert severity="info">판매 중인 메뉴가 없습니다. 매장 설정에서 메뉴를 등록하고 ‘판매’ 상태로 저장해 주세요.</Alert> : <Box sx={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill,minmax(150px,1fr))', gap: 1 }}>
            {posMenu.map((item) => <Paper key={item.menu_item_id} variant="outlined" sx={{ p: 1, display: 'flex', flexDirection: 'column', gap: .75, minWidth: 0 }}>
              {item.image_url && <Box component="img" src={`/api${item.image_url}`} alt={`${item.name} 이미지`} sx={{ width: '100%', height: 90, objectFit: 'cover', borderRadius: 1 }} />}
              <Typography fontWeight={800} variant="body2" sx={{ overflowWrap: 'anywhere' }}>{item.name}</Typography>
              {item.description && <Typography variant="caption" color="text.secondary" sx={{ overflowWrap: 'anywhere' }}>{item.description}</Typography>}
              <Typography fontWeight={800} color="primary.main">{currency(item.current_price, item.currency)}</Typography>
              <Button size="small" variant="outlined" disabled={busy || posVisit?.visit?.status !== 'arrived'} onClick={() => addMenuLine(item.menu_item_id)}>＋ 주문에 담기</Button>
            </Paper>)}
          </Box>}
          {!selectedVisitId && <Alert severity="info" sx={{ mt: 1.5 }}>주문을 담으려면 먼저 이용 중인 테이블을 선택하거나 빈 테이블에서 인원을 입력해 주세요.</Alert>}
          {lines.length > 0 && <Stack spacing={1} sx={{ mt: 1.5 }}><Typography fontWeight={800}>선택한 메뉴</Typography>{lines.map((line) => {
            const item = posMenu.find((menu) => menu.menu_item_id === line.menu_item_id);
            if (!item) return null;
            return <Paper key={line.menu_item_id} variant="outlined" sx={{ p: 1 }}><Stack direction="row" spacing={1} alignItems="center"><Box sx={{ flex: 1, minWidth: 0 }}><Typography fontWeight={700} variant="body2">{item.name}</Typography><Typography variant="caption" color="text.secondary">{currency(item.current_price, item.currency)} / 개</Typography></Box><TextField size="small" type="number" label="수량" inputProps={{ min: 1, step: 1 }} value={line.quantity} onChange={(event) => setLines((current) => current.map((row) => row.menu_item_id === line.menu_item_id ? { ...row, quantity: event.target.value } : row))} sx={{ width: 94 }} /><Button color="inherit" onClick={() => setLines((current) => current.filter((row) => row.menu_item_id !== line.menu_item_id))}>삭제</Button></Stack></Paper>;
          })}{!mixedCurrencies && <Typography textAlign="right" fontWeight={800}>예상 합계 {currency(estimatedTotal, orderCurrency || 'KRW')}</Typography>}</Stack>}
          <Button fullWidth variant="contained" disabled={busy || posVisit?.visit?.status !== 'arrived' || lines.length === 0 || lines.some((line) => !Number.isInteger(Number(line.quantity)) || Number(line.quantity) < 1)} onClick={() => void createOrder()} sx={{ mt: 1.5, bgcolor: '#087f78', '&:hover, &:active': { bgcolor: '#087f78' } }}>주문 등록 · 서버 가격으로 계산</Button>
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
      </Stack>
      </Box>
      <Box sx={{ display: 'grid', gridTemplateColumns: { xs: 'minmax(0,1fr)', md: 'minmax(0,1fr) minmax(0,1fr)' }, gap: 2 }}>
        <Card variant="outlined" sx={{ borderColor: '#d8e1e1' }}><CardContent>
          <Stack direction="row" justifyContent="space-between" alignItems="center" sx={{ mb: 1.5 }}><Typography variant="h6" fontWeight={800}>방문 상태</Typography><Chip size="small" label={`${visits.length}건`} /></Stack>
          {selectedVisitId && <Paper variant="outlined" sx={{ px: 2, py: 1.25, borderRadius: 2, bgcolor: '#eef7f6', borderColor: '#cbe3df' }}>
        <Stack direction={{ xs: 'column', sm: 'row' }} justifyContent="space-between" alignItems={{ xs: 'flex-start', sm: 'center' }} gap={1}><Stack direction="row" flexWrap="wrap" gap={1} alignItems="center" sx={{ minWidth: 0 }}><Chip size="small" label="선택된 방문" sx={{ bgcolor: '#087f78', color: '#fff', fontWeight: 700 }} /><Typography fontWeight={800}>{posTables.find((table) => table.table_id === posVisit?.visit?.table_id)?.label || '방문'} · {posVisit?.visit?.status ? visitStatusLabel(posVisit.visit.status) : '불러오는 중'}</Typography><Typography variant="body2" color="text.secondary" sx={{ overflowWrap: 'anywhere' }}>{crmVisit?.customers?.map((customer) => customer.display_name).join(', ') || '익명 방문'} · 방문번호 {selectedVisitId.slice(0, 8)}</Typography></Stack><Stack direction="row" spacing={1}>{posVisit?.visit?.status === 'arrived' && <Button size="small" color="warning" disabled={busy} onClick={() => setConfirmDepart(true)}>이용 종료</Button>}<Button size="small" onClick={() => void refreshPos()}>방문 정보 새로고침</Button></Stack></Stack>
      </Paper>}
          {visits.length === 0 && !loading ? <Alert severity="info">아직 실제 방문이 없습니다. 예약 입장 또는 테이블 이용 시작 후 여기에 표시됩니다.</Alert> : visits.map((visit) => <Paper key={visit.id} variant="outlined" role="button" tabIndex={0} onClick={() => setSelectedVisitId(visit.id)} onKeyDown={(event) => { if (event.key === 'Enter' || event.key === ' ') setSelectedVisitId(visit.id); }} sx={{ p: 1.25, mb: 1, cursor: 'pointer', borderWidth: selectedVisitId === visit.id ? 2 : 1, borderColor: selectedVisitId === visit.id ? '#087f78' : 'divider', bgcolor: selectedVisitId === visit.id ? '#f3faf9' : '#fff' }}><Stack direction="row" justifyContent="space-between" gap={1}><Typography fontWeight={700}>{visit.entry_channel === 'reservation' ? '예약 방문' : visit.entry_channel === 'walk_in' ? '현장 방문' : visit.entry_channel === 'waitlist' ? '웨이팅 방문' : visit.entry_channel} · {visit.party_size}명</Typography><Chip size="small" color={visit.status === 'arrived' ? 'success' : 'default'} label={visitStatusLabel(visit.status)} /></Stack><Typography variant="caption" color="text.secondary">{toLocalTime(visit.arrived_at)}</Typography><Typography variant="caption" display="block" color="text.secondary">방문번호 {visit.id.slice(0, 8)}</Typography></Paper>)}
        </CardContent></Card>
      </Box>
    </> : <>
      <Stack direction={{ xs: 'column', md: 'row' }} spacing={2} alignItems="flex-start">
        <Card sx={{ width: { xs: '100%', md: 380 }, flexShrink: 0 }}><CardContent>
          <Typography fontWeight={800} sx={{ mb: 1 }}>매장 고객 ({customers.length})</Typography>
          {customers.length === 0 && !loading ? <CrmEmptyState title="조회 가능한 고객이 없습니다." /> : customers.map((customer) => <Paper key={customer.id} variant="outlined" onClick={() => setSelectedCustomerId(customer.id)} sx={{ p: 1.25, mb: 1, cursor: 'pointer', borderColor: selectedCustomerId === customer.id ? 'primary.main' : 'divider' }}><Stack direction="row" justifyContent="space-between"><Typography fontWeight={700}>{customer.display_name}</Typography><Chip size="small" label={`${customer.visit_count}회 방문`} /></Stack><Typography variant="caption" color="text.secondary">최근 방문 {toLocalTime(customer.last_visited_at)}</Typography></Paper>)}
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
    <Dialog open={confirmDepart} onClose={() => !busy && setConfirmDepart(false)}>
      <DialogTitle>이 방문을 종료할까요?</DialogTitle>
      <DialogContent>방문을 종료하면 현재 테이블의 점유가 해제됩니다. 주문·결제 내역은 보존됩니다.</DialogContent>
      <DialogActions><Button disabled={busy} onClick={() => setConfirmDepart(false)}>취소</Button><Button color="warning" variant="contained" disabled={busy} onClick={() => void departVisit()}>이용 종료</Button></DialogActions>
    </Dialog>
  </Stack>;
}

function NoteEditor({ note, busy, onSave }: { note: Note; busy: boolean; onSave: (body: string) => void }) {
  const [body, setBody] = React.useState(note.body);
  React.useEffect(() => setBody(note.body), [note.body]);
  return <Paper variant="outlined" sx={{ p: 1.5, mb: 1.25 }}><Typography variant="caption" color="text.secondary">작성 {toLocalTime(note.created_at)} · 수정 {toLocalTime(note.updated_at)}</Typography><TextField fullWidth multiline minRows={2} value={body} onChange={(event) => setBody(event.target.value)} inputProps={{ maxLength: 2000 }} sx={{ mt: 1 }} /><Stack direction="row" justifyContent="flex-end" sx={{ mt: 1 }}><Button disabled={busy || !body.trim() || body === note.body} onClick={() => onSave(body.trim())}>메모 수정</Button></Stack></Paper>;
}
