import { CrmNoticeBanner } from './crm-notice-banner';
import { FloorTableChairs, seatHeight, seatWidth } from './floor-table-chairs';
import { PosEmpty, PosGlyph } from './pos-ui';
import React from 'react';
import { MessageDialog } from './site-message';
import { crmSearchAdornment } from './crm-page-ui';
import { CrmGlyph, CrmMetricCards, CrmReviewCard, CrmReviewEmpty, crmReviewColumns } from './crm-review-ui';
import {
  Alert, Box, Button, Card, CardContent, Chip, CircularProgress, Collapse, Dialog, DialogActions, DialogContent, DialogTitle,
  IconButton, InputAdornment, MenuItem, Paper, Popover, Stack, TextField, Typography,
} from '@mui/material';
import type { StoreAccess } from './auth-client';
import type { StoreHours } from './store-settings-client';

type Visit = { id: string; store_id: string; party_size: number; entry_channel: string; status: string; arrived_at: string; completed_at?: string | null };
type PosArrival = { id: string; type: 'waitlist' | 'reservation'; status: string; name: string; party: number; time: string; tableId?: string | null };
type WaitingArrival = { entry_id: string; status: string; party_size: number; queue_number: number; registered_at: string; display_name?: string; contact_snapshot?: string; table_id?: string; visit_id?: string };
type ReservedArrival = { reservation_id: string; status: string; party_size: number; scheduled_start: string; contact_name_snapshot?: string; account_name?: string; table_id?: string; visit_id?: string };
const tableStates = {
  empty: { label: '빈자리', color: '#fff' }, held: { label: '호출·입장 대기', color: '#FFF0CB' },
  occupied: { label: '이용 중', color: '#D7E7FF' }, paid: { label: '결제 완료', color: '#DCF2E3' },
};
const posClock = (value: string) => new Date(value).toLocaleTimeString('ko-KR', { hour: '2-digit', minute: '2-digit', hour12: false });
const stateButtonStyle = (color: string) => ({ bgcolor: color, '&.Mui-disabled': { bgcolor: color, color: '#102841' } });
const posDialogPaper = { bgcolor: '#F4F7FA', borderRadius: '18px', width: 'min(100% - 24px, 640px)', m: 1.5 };
const posDialogTitle = { display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 1, color: '#102841',
  fontWeight: 900, px: 2.5, py: 1.75, borderBottom: '1px solid #DCE2EA' };
const posDialogButton = { minHeight: 48, borderRadius: '10px', fontWeight: 800 };
type PosVisitTotals = { visit_count: number; visitor_count: number };
type Customer = { id: string; display_name: string; visit_count: number | string; last_visited_at?: string | null; status: string };
type Note = { id: string; author_account_id: string; body: string; created_at: string; updated_at: string };
type VisitCustomer = { visit_customer_id: string; store_customer_id: string; display_name: string; party_role: string; personal_payments?: { currency: string; amount: string }[] };
type CrmVisit = { visit: Visit; customers: VisitCustomer[]; orders: { id: string; status: string; currency: string; net_amount: string; paid_amount: string }[]; payment_totals_by_currency: { currency: string; paid_amount: string; attributed_amount: string; unattributed_amount: string }[] };
type PosVisit = { visit: { visit_id: string; store_id: string; status: string; table_id: string; verified_store_customer_id?: string | null }; orders: PosOrder[] };
type PosPayment = { id: string; amount: string; refunded_amount: string; refundable_amount: string; currency: string; method_code: string; status: string; paid_at: string };
type PosOrder = { id: string; status: string; currency: string; net_amount: string; ordered_at: string; payments: PosPayment[] };
const orderOutstanding = (order: PosOrder) => Math.max(0, Math.round((Number(order.net_amount) -
  order.payments.reduce((sum, payment) => sum + (payment.status === 'paid' ? Number(payment.amount) : 0), 0)) * 100) / 100);
type PosMember = {
  membership_id: string; store_customer_id: string; name: string; status: string;
  points_balance: number; available_coupons: number; welcome_coupon_id?: string;
};
const benefitFieldRow = { '& .MuiInputBase-root': { height: 40 } };
type MenuLine = { menu_item_id: string; quantity: string };
type PosTable = {
  table_id: string; label: string; min_capacity: number; max_capacity: number;
  canvas_width: number; canvas_height: number;
  x: number | string; y: number | string; width: number | string; height: number | string; rotation?: number | string;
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
    MEMBER_PHONE_ALREADY_REGISTERED: '이미 가입된 전화번호입니다. 다시 조회해 기존 회원을 선택해 주세요.',
    CUSTOMER_ALREADY_MEMBER: '이미 멤버십에 연결된 고객입니다. 가입할 때 사용한 전화번호로 조회해 주세요.',
    STORE_CUSTOMER_PHONE_CONFLICT: '선택한 고객 기록에 다른 전화번호가 등록되어 있습니다. 고객에게 기존 번호를 확인한 뒤 다시 조회해 주세요.',
    ORDER_BENEFIT_ALREADY_APPLIED: '이 주문에는 이미 포인트 또는 쿠폰이 적용됐습니다.',
    POINTS_EXCEED_PAYMENT_LIMIT: '포인트는 이번 결제분의 10%까지 사용할 수 있습니다.',
    INSUFFICIENT_POINTS: '사용할 수 있는 포인트가 부족합니다.',
    COUPON_UNAVAILABLE: '이미 사용했거나 만료된 쿠폰입니다.',
    COUPON_MINIMUM_NOT_MET: '가입 쿠폰은 할인 전 1만원 이상 결제분에 사용할 수 있습니다.',
    MEMBERSHIP_REQUIRED_FOR_BENEFIT: '이 방문에 연결된 활성 회원을 결제자로 선택해 주세요.',
    PAYMENT_SOURCE_KEY_CONFLICT: '결제 재시도 정보가 달라졌습니다. 최신 내역을 새로고침해 주세요.',
    ORDER_SOURCE_KEY_CONFLICT: '주문 재시도 정보가 달라졌습니다. 최신 내역을 새로고침해 주세요.',
    ORDER_CHANGE_SOURCE_KEY_CONFLICT: '추가 주문 재시도 정보가 달라졌습니다. 최신 내역을 새로고침해 주세요.',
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
const currency = (amount: string | number, unit: string) => `${new Intl.NumberFormat('ko-KR').format(Number(amount) || 0)} ${unit}`;
const makeKey = () => crypto.randomUUID();

export function CrmPosPages({ active, store, focusVisitId = null, refresh = 0, onEditLayout }: { onEditLayout?: () => void; active: string; store: StoreAccess; focusVisitId?: string | null; refresh?: number }) {
  const [showHelp, setShowHelp] = React.useState(false);
  const [confirmDepart, setConfirmDepart] = React.useState(false);
  const [visits, setVisits] = React.useState<Visit[]>([]);
  const [todayTotals, setTodayTotals] = React.useState<PosVisitTotals | null>(null);
  const [arrivals, setArrivals] = React.useState<PosArrival[]>([]);
  const [callTargetId, setCallTargetId] = React.useState('');
  const [visitNames, setVisitNames] = React.useState<Record<string, string>>({});
  const [visitReferences, setVisitReferences] = React.useState<Record<string, string>>({});
  const [showPaymentHistory, setShowPaymentHistory] = React.useState(false);
  const paymentPanel = React.useRef<HTMLElement | null>(null);
  const [selectedVisitId, setSelectedVisitId] = React.useState(focusVisitId || '');
  const [crmVisit, setCrmVisit] = React.useState<CrmVisit | null>(null);
  const [posVisit, setPosVisit] = React.useState<PosVisit | null>(null);
  const [customers, setCustomers] = React.useState<Customer[]>([]);
  const [customerQuery, setCustomerQuery] = React.useState('');
  const [visitFilter, setVisitFilter] = React.useState('');
  const [periodFilter, setPeriodFilter] = React.useState('');
  const [selectedCustomerId, setSelectedCustomerId] = React.useState('');
  const [notes, setNotes] = React.useState<Note[]>([]);
  const [posTables, setPosTables] = React.useState<PosTable[]>([]);
  const [posMenu, setPosMenu] = React.useState<PosMenu[]>([]);
  const [posHours, setPosHours] = React.useState<PosHours | null>(null);
  const [hoursAnchor, setHoursAnchor] = React.useState<HTMLElement | null>(null);
  const [walkInTable, setWalkInTable] = React.useState('');
  const [walkInOpen, setWalkInOpen] = React.useState(false);
  const [walkInParty, setWalkInParty] = React.useState(2);
  const [walkInCustomerId, setWalkInCustomerId] = React.useState('');
  const walkInKey = React.useRef(makeKey());
  const [noteDraft, setNoteDraft] = React.useState('');
  const [lines, setLines] = React.useState<MenuLine[]>([]);
  const [menuQuantities, setMenuQuantities] = React.useState<Record<string, number>>({});
  const [checkoutVisitId, setCheckoutVisitId] = React.useState('');
  const [splitOrders, setSplitOrders] = React.useState<Record<string, boolean>>({});
  const [appendOrderId, setAppendOrderId] = React.useState('');
  const [paymentAmounts, setPaymentAmounts] = React.useState<Record<string, string>>({});
  const [payerIds, setPayerIds] = React.useState<Record<string, string>>({});
  const [memberPicker, setMemberPicker] = React.useState('');
  const [pickerCustomerId, setPickerCustomerId] = React.useState('');
  const [memberChoice, setMemberChoice] = React.useState<{ scope: string; member: PosMember }>();
  const [participantChoice, setParticipantChoice] = React.useState<{ scope: string; customerId: string }>();
  const knownMembers = React.useRef(new Map<string, PosMember>());
  const [benefits, setBenefits] = React.useState<Record<string, { points: string; useCoupon: boolean }>>({});
  const [discountedOrders, setDiscountedOrders] = React.useState<Record<string, boolean>>({});
  const [refundTarget, setRefundTarget] = React.useState<{ orderId: string; payment: PosPayment } | null>(null);
  const [refundAmount, setRefundAmount] = React.useState('');
  const [refundReason, setRefundReason] = React.useState('');
  const [loading, setLoading] = React.useState(false);
  const [busy, setBusy] = React.useState(false);
  const [orderToCancel, setOrderToCancel] = React.useState<PosOrder | null>(null);
  const [error, setError] = React.useState('');
  const [notice, setNotice] = React.useState('');
  const [customersDenied, setCustomersDenied] = React.useState(false);
  const memberBase = `/stores/${pathId(store.store_id)}/memberships`;
  const memberScope = `${store.store_id}:${selectedVisitId ? 'visit:' + selectedVisitId : 'table:' + walkInTable}`;
  const latestScope = React.useRef(memberScope);
  latestScope.current = memberScope;
  const selectedMember = memberChoice?.scope === memberScope ? memberChoice.member : undefined;
  const participants = crmVisit?.visit.id === selectedVisitId ? crmVisit.customers : [];
  const memberParticipant = participants.find(customer => customer.store_customer_id === selectedMember?.store_customer_id);
  const selectedParticipant = participantChoice?.scope === memberScope
    ? participants.find(customer => customer.store_customer_id === participantChoice.customerId) : memberParticipant;
  const currentOrders = posVisit?.visit.visit_id === selectedVisitId ? posVisit.orders : [];
  const pendingOrders = currentOrders.filter(order => order.status !== 'cancelled');
  const appendableOrders = pendingOrders.filter(order => order.status === 'placed' && order.payments.length === 0);
  const appendTarget = appendableOrders.length === 1 ? appendableOrders[0] : appendableOrders.find(order => order.id === appendOrderId);
  const canOrder = posVisit?.visit.visit_id === selectedVisitId && posVisit.visit.status === 'arrived'
    && (!pendingOrders.length || Boolean(appendTarget));
  const canAssignMember = selectedVisitId
    ? posVisit?.visit.visit_id === selectedVisitId && posVisit.visit.status === 'arrived'
    : posTables.some(table => table.table_id === walkInTable && !table.is_blocked && !table.is_occupied);

  React.useEffect(() => {
    setMemberPicker('');
    setPickerCustomerId('');
    setMemberChoice(choice => choice?.scope === memberScope ? choice : undefined);
    setParticipantChoice(choice => choice?.scope === memberScope ? choice : undefined);
    setBenefits({});
  }, [memberScope]);

  React.useEffect(() => {
    setLines([]);
    setMenuQuantities({});
    setSplitOrders({});
    setAppendOrderId('');
    setPayerIds({});
  }, [store.store_id, selectedVisitId]);

  const selectMember = (member: PosMember) => {
    if (!canAssignMember) return;
    const key = `${store.store_id}:${member.store_customer_id}`;
    const previous = knownMembers.current.get(key);
    const verified = { ...member, welcome_coupon_id: member.welcome_coupon_id
      ?? (previous?.membership_id === member.membership_id ? previous?.welcome_coupon_id : undefined) };
    knownMembers.current.set(key, verified);
    setMemberChoice({ scope: memberScope, member: verified });
    setParticipantChoice(undefined);
    setBenefits({});
    if (selectedVisitId) setPayerIds({});
    else setWalkInCustomerId(member.store_customer_id);
    setMemberPicker('');
  };

  const selectVisitCustomer = async (customer: VisitCustomer) => {
    if (!canAssignMember || busy) return;
    setParticipantChoice({ scope: memberScope, customerId: customer.store_customer_id });
    setMemberChoice(undefined); setBenefits({}); setPayerIds({});
    const key = `${store.store_id}:${customer.store_customer_id}`;
    const known = knownMembers.current.get(key);
    setPickerCustomerId(customer.store_customer_id);
    if (!known) { setMemberPicker(memberScope); return; }
    setBusy(true); setError('');
    try {
      const member = await api<PosMember>(`${memberBase}/${pathId(known.membership_id)}`);
      if (latestScope.current !== memberScope) return;
      if (member.status !== 'active' || member.store_customer_id !== customer.store_customer_id) {
        setMemberPicker(memberScope);
        return;
      }
      selectMember({ ...member, welcome_coupon_id: known.welcome_coupon_id });
    } catch (cause) { setError(errorText(cause, 'crm.customers.read')); }
    finally { setBusy(false); }
  };

  const refreshMember = async () => {
    if (!selectedMember) return;
    try {
      const member = await api<PosMember>(`${memberBase}/${pathId(selectedMember.membership_id)}`);
      setMemberChoice(choice => choice?.scope === memberScope && choice.member.membership_id === member.membership_id
        ? { ...choice, member: { ...member, welcome_coupon_id: choice.member.welcome_coupon_id } } : choice);
    } catch {
      setMemberChoice(choice => choice?.scope === memberScope ? undefined : choice);
      if (latestScope.current === memberScope) {
        setBenefits({});
        setError('최신 멤버십 정보를 확인하지 못했습니다. 다음 결제 전에 고객을 다시 조회해 주세요.');
      }
    }
  };
  const orderKeys = React.useRef(new Map<string, { sourceKey: string; targetOrderId: string | null }>());
  const paymentKeys = React.useRef(new Map<string, string>());
  const refundKeys = React.useRef(new Map<string, string>());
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

  const loadArrivals = React.useCallback(async () => {
    const base = `/stores/${pathId(store.store_id)}`;
    const [waiting, reserved] = await Promise.allSettled([
      api<WaitingArrival[]>(`${base}/waitlist`), api<ReservedArrival[]>(`${base}/reservations`),
    ]);
    const waitingRows: PosArrival[] = waiting.status === 'fulfilled' ? waiting.value
      .filter(row => !row.visit_id && ['waiting', 'called'].includes(row.status))
      .map(row => {
        const name = row.contact_snapshot || row.display_name;
        const number = `웨이팅 ${String(row.queue_number).padStart(2, '0')}`;
        return { id: row.entry_id, type: 'waitlist', status: row.status, party: row.party_size, time: row.registered_at,
          name: name ? `${number} · ${name}` : number, tableId: row.status === 'called' ? row.table_id : null };
      }) : [];
    const reservedRows: PosArrival[] = reserved.status === 'fulfilled' ? reserved.value
      .filter(row => !row.visit_id && row.status === 'confirmed')
      .map(row => ({ id: row.reservation_id, type: 'reservation', status: row.status, party: row.party_size, time: row.scheduled_start,
        name: row.contact_name_snapshot || row.account_name || '예약 고객', tableId: row.table_id })) : [];
    const references: Record<string, string> = {};
    if (waiting.status === 'fulfilled') for (const row of waiting.value) {
      if (row.visit_id) references[row.visit_id] = `웨이팅 ${String(row.queue_number).padStart(2, '0')}`;
    }
    if (reserved.status === 'fulfilled') for (const row of reserved.value) {
      if (row.visit_id && (row.contact_name_snapshot || row.account_name)) references[row.visit_id] = row.contact_name_snapshot || row.account_name || '';
    }
    setVisitReferences(references);
    setArrivals([...waitingRows, ...reservedRows]);
  }, [store.store_id]);

  const loadTodayTotals = React.useCallback(async (signal?: AbortSignal) => {
    try {
      const totals = await api<PosVisitTotals>(`/stores/${pathId(store.store_id)}/crm/daily-report?days=1`, { signal });
      if (!signal?.aborted) setTodayTotals(totals);
    } catch { if (!signal?.aborted) setTodayTotals(null); }
  }, [store.store_id]);

  const handleArrival = async (arrival: PosArrival, action: 'call' | 'admit', tableId?: string) => {
    setBusy(true); setError(''); setNotice('');
    try {
      const collection = arrival.type === 'waitlist' ? 'waitlist' : 'reservations';
      const result = await api<{ visit_id?: string }>(`/stores/${pathId(store.store_id)}/${collection}/${pathId(arrival.id)}/${action}`, {
        method: 'POST', ...(action === 'call' || arrival.type === 'reservation' ? { body: JSON.stringify(action === 'call' ? { table_id: tableId } : {}) } : {}),
      });
      setCallTargetId('');
      if (result.visit_id) setSelectedVisitId(result.visit_id);
      await Promise.all([loadArrivals(), loadVisits(true), loadPosTables(), loadTodayTotals()]);
    } catch (cause) { setError(errorText(cause, 'seating.manage')); }
    finally { setBusy(false); }
  };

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
      void loadArrivals();
      void loadPosTables();
      void loadPosMenu();
      void loadPosHours();
      void loadPosCustomers();
    }
  }, [active, loadVisits, loadArrivals, loadPosTables, loadPosMenu, loadPosHours, loadPosCustomers]);

  React.useEffect(() => {
    if (active === '고객 CRM') void loadCustomers();
  }, [active, loadCustomers, refresh]);

  React.useEffect(() => {
    if (active !== '방문·주문') return;
    const controller = new AbortController();
    setTodayTotals(null);
    void loadTodayTotals(controller.signal);
    const timer = window.setInterval(() => { void loadPosTables(); void loadPosMenu(); void loadPosHours(); void loadVisits(true); void loadArrivals(); }, 4000);
    const totalsTimer = window.setInterval(() => void loadTodayTotals(controller.signal), 15000);
    return () => { controller.abort(); window.clearInterval(timer); window.clearInterval(totalsTimer); };
  }, [active, loadPosTables, loadPosMenu, loadPosHours, loadVisits, loadArrivals, loadTodayTotals]);

  const createWalkIn = async () => {
    if (!walkInTable || walkInParty < 1) return;
    setBusy(true); setError(''); setNotice('');
    try {
      const visit = await api<{ visit_id: string }>(`/stores/${pathId(store.store_id)}/visits/walk-in`, {
        method: 'POST', body: JSON.stringify({ source_key: walkInKey.current, table_id: walkInTable,
          party_size: walkInParty, verified_store_customer_id: walkInCustomerId || null }),
      });
      walkInKey.current = makeKey(); setWalkInOpen(false); setWalkInTable(''); setWalkInCustomerId(''); setSelectedVisitId(visit.visit_id);
      if (selectedMember && selectedMember.store_customer_id === walkInCustomerId) {
        setMemberChoice({ scope: `${store.store_id}:visit:${visit.visit_id}`, member: selectedMember });
      }
      await Promise.all([loadVisits(true), loadPosTables(), loadTodayTotals()]);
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
      if (crmResult.status === 'fulfilled') {
        setCrmVisit(crmResult.value); setCustomersDenied(false);
        const name = crmResult.value.customers.map(customer => customer.display_name).join(', ');
        if (name) setVisitNames(current => ({ ...current, [selectedVisitId]: name }));
      }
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

  const orderFingerprint = (menuItemId: string, quantity: number) => JSON.stringify({ store: store.store_id, visit: selectedVisitId, menuItemId, quantity });
  const createOrder = async (item: PosMenu, quantity: number) => {
    if (busy) return;
    if (!Number.isInteger(quantity) || quantity < 1 || quantity > 100) return;
    const valid = [{ menu_item_id: item.menu_item_id, quantity }];
    const fingerprint = orderFingerprint(item.menu_item_id, quantity);
    const retry = orderKeys.current.get(fingerprint);
    if (!retry && (!canOrder || (appendTarget && appendTarget.currency !== item.currency))) return;
    const pending = retry ?? { sourceKey: makeKey(), targetOrderId: appendTarget?.id ?? null };
    orderKeys.current.set(fingerprint, pending);
    setBusy(true); setError(''); setNotice('');
    try {
      const ordersPath = `/stores/${pathId(store.store_id)}/visits/${pathId(selectedVisitId)}/orders`;
      const result = await api<{ order_id: string; net_amount: string; currency: string }>(
        pending.targetOrderId ? `${ordersPath}/${pathId(pending.targetOrderId)}/items` : ordersPath,
        { method: 'POST', body: JSON.stringify({ source_key: pending.sourceKey, items: valid }) });
      setNotice(`${pending.targetOrderId ? '추가 주문을 저장했습니다. 누적 주문 금액' : '주문을 저장했습니다. 서버 계산 금액'} ${currency(result.net_amount, result.currency)}`);
      orderKeys.current.delete(fingerprint);
      if (latestScope.current === memberScope) {
        setLines(current => {
          const existing = current.find(line => line.menu_item_id === item.menu_item_id);
          return existing ? current.map(line => line === existing ? { ...line, quantity: String(Number(line.quantity) + quantity) } : line)
            : [...current, { menu_item_id: item.menu_item_id, quantity: String(quantity) }];
        });
        setMenuQuantities(current => ({ ...current, [item.menu_item_id]: 1 }));
      }
      await refreshPos();
    } catch (cause) {
      if (cause instanceof CrmApiError && ['ORDER_HAS_PAYMENT', 'ORDER_CHANGE_NOT_ALLOWED'].includes(cause.code)) await refreshPos();
      setError(errorText(cause, 'pos.manage'));
    }
    finally { setBusy(false); }
  };

  const refreshPos = async () => {
    if (!selectedVisitId) return;
    const [pos, crm] = await Promise.allSettled([
      api<PosVisit>(`/stores/${pathId(store.store_id)}/visits/${pathId(selectedVisitId)}`),
      api<CrmVisit>(`/stores/${pathId(store.store_id)}/crm/visits/${pathId(selectedVisitId)}`),
    ]);
    if (latestScope.current !== memberScope) return;
    setPosVisit(pos.status === 'fulfilled' ? pos.value : null);
    setCrmVisit(crm.status === 'fulfilled' ? crm.value : null);
    if (pos.status === 'rejected') setError(`방문 주문 내역을 다시 조회해 주세요. ${errorText(pos.reason, 'visits.read')}`);
  };

  const refundPayment = async () => {
    if (!selectedVisitId || !refundTarget) return;
    const amount = refundAmount.trim(); const reason = refundReason.trim();
    if (!Number.isFinite(Number(amount)) || Number(amount) <= 0 || Number(amount) > Number(refundTarget.payment.refundable_amount) || !reason) {
      setError('환불 가능 금액 이내로 금액을 입력하고 사유를 작성해 주세요.'); return;
    }
    const fingerprint = JSON.stringify({ visit: selectedVisitId, order: refundTarget.orderId, payment: refundTarget.payment.id, amount, reason });
    const source_key = refundKeys.current.get(fingerprint) || makeKey(); refundKeys.current.set(fingerprint, source_key);
    setBusy(true); setError(''); setNotice('');
    try {
      await api(`/stores/${pathId(store.store_id)}/visits/${pathId(selectedVisitId)}/orders/${pathId(refundTarget.orderId)}/payments/${pathId(refundTarget.payment.id)}/refunds`, { method: 'POST', body: JSON.stringify({ source_key, amount, reason }) });
      refundKeys.current.delete(fingerprint); setRefundTarget(null); setRefundAmount(''); setRefundReason('');
      await Promise.all([refreshPos(), refreshMember()]); setNotice('환불을 기록했습니다. 방문 결제 내역을 새로 조회했습니다.');
    } catch (cause) { setError(errorText(cause, 'pos.manage')); }
    finally { setBusy(false); }
  };

  const departVisit = async () => {
    if (!selectedVisitId || posVisit?.visit.visit_id !== selectedVisitId || posVisit.visit.status !== 'arrived') return;
    setBusy(true); setError(''); setNotice('');
    try {
      await api(`/stores/${pathId(store.store_id)}/visits/${pathId(selectedVisitId)}/depart`, { method: 'POST' });
      await Promise.all([refreshPos(), loadPosTables(), loadVisits(true)]);
      setNotice('방문을 종료하고 테이블 점유를 해제했습니다. 배치도 발행이 보류 중이면 매장 설정에서 다시 발행해 주세요.');
    } catch (cause) { setError(errorText(cause, 'seating.manage')); }
    finally { setBusy(false); setConfirmDepart(false); }
  };

  const recordPayment = async (order: PosOrder, method_code: 'cash' | 'card', full: boolean) => {
    if (busy || posVisit?.visit.visit_id !== selectedVisitId || !posVisit.orders.some(item => item.id === order.id)) return;
    const remaining = orderOutstanding(order);
    const enteredAmount = full ? remaining.toFixed(2) : paymentAmounts[order.id]?.trim() || '';
    const visit_customer_id = payerIds[order.id] ?? selectedParticipant?.visit_customer_id ?? null;
    const appliesToMember = Boolean(memberParticipant && visit_customer_id === memberParticipant.visit_customer_id && !discountedOrders[order.id] && order.currency === 'KRW');
    const points_to_use = appliesToMember ? Number(benefits[order.id]?.points || 0) : 0;
    const coupon_id = appliesToMember && benefits[order.id]?.useCoupon && selectedMember?.available_coupons
      ? selectedMember.welcome_coupon_id : undefined;
    const gross = Number(enteredAmount);
    const discount = coupon_id ? 1000 : points_to_use;
    if (!Number.isSafeInteger(points_to_use) || points_to_use < 0 || points_to_use % 100 !== 0 || points_to_use > (selectedMember?.points_balance ?? 0) && points_to_use > 0
      || points_to_use > Math.floor(gross / 10) && points_to_use > 0 || (coupon_id && gross < 10000)) {
      setError('포인트는 100P 단위로, 보유 잔액과 이번 결제분의 10% 이내에서 사용할 수 있습니다. 쿠폰은 할인 전 1만원 이상 결제분에 사용할 수 있습니다.'); return;
    }
    const amount = discount ? (gross - discount).toFixed(2) : enteredAmount;
    if (!amount || !Number.isFinite(Number(amount)) || Number(amount) <= 0) { setError('결제 금액을 올바르게 입력해 주세요.'); return; }
    if (gross > remaining) { setError('할인 전 결제 금액이 남은 주문 금액보다 큽니다.'); return; }
    const payment = { amount, method_code, visit_customer_id: visit_customer_id || null, points_to_use, coupon_id };
    const fingerprint = JSON.stringify({ order: order.id, ...payment });
    const source_key = paymentKeys.current.get(fingerprint) || makeKey(); paymentKeys.current.set(fingerprint, source_key);
    setBusy(true); setError(''); setNotice('');
    try {
      const result = await api<{ visit_completed: boolean }>(`/stores/${pathId(store.store_id)}/visits/${pathId(selectedVisitId)}/orders/${pathId(order.id)}/payments`, { method: 'POST', body: JSON.stringify({ source_key, ...payment }) });
      paymentKeys.current.delete(fingerprint);
      if (discount) setDiscountedOrders(current => ({ ...current, [order.id]: true }));
      setBenefits(current => ({ ...current, [order.id]: { points: '', useCoupon: false } }));
      setPaymentAmounts((current) => ({ ...current, [order.id]: '' }));
      await Promise.all([refreshPos(), refreshMember(), loadPosTables(), loadVisits(true)]);
      setNotice(result.visit_completed
        ? '방문의 모든 주문 결제가 완료되어 테이블 이용을 종료하고 좌석을 비웠습니다.'
        : '결제를 기록했습니다. 방문에 남은 미결제 주문이 있으면 테이블 이용이 유지됩니다.');
    } catch (cause) {
      if (cause instanceof CrmApiError && cause.code === 'ORDER_BENEFIT_ALREADY_APPLIED') {
        setDiscountedOrders(current => ({ ...current, [order.id]: true }));
        setBenefits(current => ({ ...current, [order.id]: { points: '', useCoupon: false } }));
        await Promise.all([refreshPos(), refreshMember()]);
      }
      setError(errorText(cause, 'pos.manage'));
    }
    finally { setBusy(false); }
  };

  const cancelOrder = async (order: PosOrder) => {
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
  const [zoom, setZoom] = React.useState(100);
  const [expanded, setExpanded] = React.useState(false);
  const [showMenu, setShowMenu] = React.useState(false);
  const [posVisitFilter, setPosVisitFilter] = React.useState('all');
  const visibleVisits = visits.filter(visit => posVisitFilter === 'completed' ? visit.status === 'completed'
    : visit.status === 'arrived' && (posVisitFilter === 'all' || posVisitFilter === 'arrived' || visit.entry_channel === posVisitFilter));
  const visibleArrivals = arrivals.filter(arrival => posVisitFilter === 'all' || arrival.type === posVisitFilter);
  const callTarget = arrivals.find(arrival => arrival.id === callTargetId && arrival.status === 'waiting');
  const focusPayment = (visitId: string) => {
    setSelectedVisitId(visitId);
    setCheckoutVisitId(visitId);
    paymentPanel.current?.scrollIntoView({ block: 'nearest' });
  };
  const closeWalkIn = () => {
    if (busy) return;
    setWalkInOpen(false);
    setWalkInTable('');
    setWalkInCustomerId('');
  };
  const posCard = { borderColor: '#D1DCF1', borderRadius: '16px', bgcolor: '#F9FBFF' };
  const planWidth = posTables[0]?.canvas_width || 800;
  const planHeight = posTables[0]?.canvas_height || 500;
  const checkoutOpen = Boolean(selectedVisitId && checkoutVisitId === selectedVisitId);
  const openOrders = currentOrders.filter(order => order.status === 'placed');
  const scheduledTotals = new Map<string, number>();
  for (const order of openOrders) {
    scheduledTotals.set(order.currency, (scheduledTotals.get(order.currency) ?? 0) + orderOutstanding(order));
  }
  const scheduledTotal = Array.from(scheduledTotals, ([unit, amount]) => currency(amount, unit)).join(' · ');
  const checkoutOrder = openOrders.find(order => order.id === appendOrderId) ?? openOrders[0];
  const checkoutId = checkoutOrder?.id ?? '';
  const remaining = checkoutOrder ? orderOutstanding(checkoutOrder) : 0;
  const isSplit = Boolean(splitOrders[checkoutId]);
  const splitAmount = Number(paymentAmounts[checkoutId] || 0);
  const checkoutPayer = payerIds[checkoutId] ?? selectedParticipant?.visit_customer_id ?? '';
  const benefit = benefits[checkoutId];
  const canUseBenefit = checkoutOpen && Boolean(checkoutOrder && memberParticipant && checkoutPayer === memberParticipant.visit_customer_id &&
    checkoutOrder.currency === 'KRW' && !discountedOrders[checkoutId]);
  const canUseCoupon = canUseBenefit && Boolean(selectedMember?.available_coupons && selectedMember.welcome_coupon_id);
  const grossPayment = isSplit ? splitAmount : remaining;
  const requestedPoints = Number(benefit?.points || 0);
  const discount = canUseCoupon && benefit?.useCoupon && grossPayment >= 10000 ? 1000
    : canUseBenefit && requestedPoints % 100 === 0 && requestedPoints <= Math.min(selectedMember?.points_balance ?? 0, Math.floor(grossPayment / 10)) ? requestedPoints : 0;
  const canPay = checkoutOpen && Boolean(checkoutOrder && remaining > 0 && posVisit?.visit.status === 'arrived') && !busy
    && (!isSplit || splitAmount > 0 && splitAmount <= remaining);
  const visibleVisitRows = [
    ...visibleArrivals.map(arrival => ({ time: arrival.time, arrival } as const)),
    ...visibleVisits.map(visit => ({ time: visit.arrived_at, visit } as const)),
  ].sort((a, b) => Date.parse(a.time) - Date.parse(b.time));
  const rowLayout = { display: 'grid', gridTemplateColumns: '24px minmax(98px, 1fr) 36px 42px repeat(4, minmax(56px, 72px))',
    alignItems: 'center', gap: { xs: .4, sm: .75 }, minWidth: 470, px: .75, py: .75, borderBottom: '1px solid #D1DCF1',
    '& .MuiButton-root': { minWidth: 0, whiteSpace: 'nowrap', borderRadius: 99, px: .4, fontSize: 11 } } as const;
  const menuRow = { display: 'grid', gridTemplateColumns: 'minmax(0, 1.35fr) minmax(64px, 1fr) minmax(76px, 1.15fr) minmax(40px, .65fr)',
    alignItems: 'center', textAlign: 'center', gap: .5, py: .8, px: .5, '& + &': { borderTop: '1px solid #D1DCF1' } } as const;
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

  const recentThreshold = Date.now() - 7 * 86400000;
  const isRecent = (customer: Customer) => !!customer.last_visited_at && Date.parse(customer.last_visited_at) >= recentThreshold;
  const visibleCustomers = customers.filter((customer) =>
    (customer.display_name ?? '').toLocaleLowerCase().includes(customerQuery.trim().toLocaleLowerCase())
    && (!posVisitFilter || Number(customer.visit_count) >= Number(posVisitFilter))
    && (!periodFilter || isRecent(customer)));
  const selectedCustomer = customers.find((customer) => customer.id === selectedCustomerId);
  const customerMetric = (count: number) => (loading || customersDenied || (!customers.length && error)) ? '—' : count;

  return <Stack spacing={2}>
    {error && <Alert severity="error">{error}</Alert>}
    {notice && <Alert severity="success">{notice}</Alert>}
    {loading && <Stack direction="row" spacing={1} alignItems="center"><CircularProgress size={18} /><Typography variant="body2">매장 권한으로 데이터를 불러오는 중…</Typography></Stack>}
    {active === '방문·주문' ? <>
      <Box sx={{
        display: 'grid', gap: 2,
        gridTemplateColumns: { xs: 'minmax(0,1fr)', lg: expanded ? 'minmax(0,1fr)' : 'minmax(0,1.83fr) minmax(0,1fr)' },
        gridTemplateAreas: { xs: 'none', lg: expanded ? 'none' : '"hours ." "layout order" "visits payments"' },
      }}>
      <Paper variant="outlined" sx={{ gridArea: { lg: expanded ? 'auto' : 'hours' }, p: 1.25, borderRadius: '13px', bgcolor: '#E5EDFC', borderColor: '#D1DCF1' }}>
        <Stack direction={{ xs: 'column', sm: 'row' }} alignItems={{ xs: 'flex-start', sm: 'center' }} gap={1.5}>
          <Chip size="small" label={posHours ? statusText : '영업시간 미설정'} sx={{ bgcolor: '#D7E7FF', color: '#194E99', fontWeight: 800 }} />
          <Typography fontWeight={800}>오늘 영업시간</Typography>
          <Typography variant="h6" fontWeight={900}>{todayHours}</Typography>
          {todayBreaks.length > 0 && <Typography variant="body2" color="text.secondary">브레이크 {todayBreaks.map((item) => formatHours(item.starts_at, item.ends_at, item.crosses_midnight)).join(', ')}</Typography>}
          <Box sx={{ flex: 1 }} />
          <Button size="small" variant="outlined" startIcon={<CrmGlyph name="calendar" />} disabled={!posHours} onClick={(event) => setHoursAnchor(event.currentTarget)}>전체 일정 보기</Button>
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
      <Card component="article" variant="outlined" sx={{ ...posCard, gridArea: { lg: expanded ? 'auto' : 'layout' }, display: 'flex', flexDirection: 'column' }}><CardContent sx={{ display: 'flex', flexDirection: 'column', flex: 1, p: 1.75, '&:last-child': { pb: 1.75 } }}>
        <Stack direction="row" justifyContent="space-between" alignItems="center" flexWrap="wrap" gap={1} sx={{ mb: 1.5 }}>
          <Stack direction="row" alignItems="center" gap={1}><PosGlyph name="table" /><Typography component="h2" variant="h6" fontWeight={900}>매장 테이블 배치도</Typography></Stack>
          <Stack direction="row" flexWrap="wrap" gap={1.25} alignItems="center">
            {Object.values(tableStates).map(({ label, color }) => <Stack key={label} direction="row" gap={.5} alignItems="center"><Box sx={{ width: 16, height: 16, border: '1px solid #8195B5', borderRadius: '4px', bgcolor: color }} /><Typography variant="body2" fontWeight={700}>{label}</Typography></Stack>)}
            <IconButton size="small" aria-label="배치도 축소" disabled={!posTables.length || zoom === 75} onClick={() => setZoom(zoom - 25)}>−</IconButton>
            <Typography variant="body2" fontWeight={800}>{zoom}%</Typography>
            <IconButton size="small" aria-label="배치도 확대" disabled={!posTables.length || zoom === 175} onClick={() => setZoom(zoom + 25)}>+</IconButton>
            <IconButton size="small" aria-label="배치도 영역 확장" aria-pressed={expanded} onClick={() => setExpanded(!expanded)}><PosGlyph name="expand" size={18} /></IconButton>
            <IconButton size="small" aria-label="POS 사용 방법" aria-expanded={showHelp} onClick={() => setShowHelp(!showHelp)}>?</IconButton>
          </Stack>
        </Stack>
      <Collapse in={showHelp} unmountOnExit><Paper variant="outlined" sx={{ p: 1.5, borderRadius: 2, bgcolor: '#F0F5FE', borderColor: '#D1DCF1' }}>
        <Stack direction={{ xs: 'column', md: 'row' }} alignItems={{ xs: 'stretch', md: 'center' }} spacing={1.5}>
          {[['01', '테이블 선택', '배치도에서 인원과 이용 상태 확인'], ['02', '주문 입력', '메뉴와 수량을 등록'], ['03', '분할 결제', '결제 금액을 나눠 기록']].map(([number, title, caption], index) => <React.Fragment key={number}>
            <Stack direction="row" spacing={1.25} alignItems="center" sx={{ flex: 1 }}><Box sx={{ width: 42, height: 42, flexShrink: 0, display: 'grid', placeItems: 'center', borderRadius: 1.5, bgcolor: index === 0 ? '#102841' : '#E5EDFC', color: index === 0 ? '#fff' : '#516479', fontWeight: 900, fontSize: 18 }}>{number}</Box><Box><Typography fontWeight={800}>{title}</Typography><Typography variant="caption" color="text.secondary">{caption}</Typography></Box></Stack>
            {index < 2 && <Typography aria-hidden sx={{ display: { xs: 'none', md: 'block' }, color: '#9aa8a6', fontSize: 22 }}>→</Typography>}
          </React.Fragment>)}
        </Stack>
      </Paper></Collapse>
          {callTarget && <Alert severity="info" sx={{ mb: 1 }} action={<Button size="small" onClick={() => setCallTargetId('')}>취소</Button>}>
            {callTarget.name} 고객을 호출할 빈 테이블을 선택해 주세요.
          </Alert>}
        <Box sx={{
          flexGrow: 1, minHeight: { lg: expanded ? undefined : 'clamp(320px, 51dvh, 540px)' },
          display: posTables.length ? 'block' : 'flex', flexDirection: 'column', justifyContent: 'center',
          border: '1px solid #8398BF', borderRadius: '16px', bgcolor: '#F3F6FC', overflow: 'auto',
        }}>
          {posTables.length === 0 ? <PosEmpty large icon="table" minHeight="clamp(300px, 44vh, 475px)"
            title={loading ? '테이블을 불러오는 중입니다.' : error ? '테이블 조회 상태를 확인해 주세요.' : '등록된 테이블이 없습니다.'}
            detail={!loading && !error ? '매장 설정에서 테이블과 배치도를 등록하고 발행하면 여기에 표시됩니다.' : undefined}
            action={onEditLayout && <Button variant="outlined" onClick={onEditLayout}>테이블·배치도 설정하기　›</Button>} /> :
          <Box sx={{ position: 'relative', width: `calc(min(100%, 45dvh * ${planWidth / planHeight}) * ${zoom / 100})`, mx: zoom <= 100 ? 'auto' : 0, aspectRatio: `${planWidth} / ${planHeight}` }}>
            {posTables.map((table) => {
              const occupied = table.is_occupied;
              const held = table.is_blocked && !occupied;
              const selected = walkInTable === table.table_id;
              const angle = Number(table.rotation) || 0;
              const blocked = Boolean(callTarget && (occupied || held || callTarget.party < table.min_capacity || callTarget.party > table.max_capacity));
              const paid = occupied && table.visit_id === selectedVisitId && pendingOrders.length > 0 && pendingOrders.every(order => order.status === 'paid');
              const status = tableStates[paid ? 'paid' : occupied ? 'occupied' : held ? 'held' : 'empty'];
              const customer = table.visit_id ? visitNames[table.visit_id] || visitReferences[table.visit_id]
                : held ? arrivals.find(item => item.tableId === table.table_id && (item.status === 'called' || Date.parse(item.time) <= Date.now()))?.name : undefined;
              return <Box key={table.table_id} sx={{ position: 'absolute', left: `${Number(table.x) / planWidth * 100}%`, top: `${Number(table.y) / planHeight * 100}%`, width: `${Number(table.width) / planWidth * 100}%`, height: `${Number(table.height) / planHeight * 100}%`, display: 'grid', placeItems: 'center', zIndex: selected ? 2 : 1 }}>
              <Box sx={{ position: 'relative', width: `min(100%, ${seatWidth(table.max_capacity) * zoom / 100}px)`, height: `min(100%, ${seatHeight(table.max_capacity) * zoom / 100}px)`, containerType: 'inline-size', transform: `rotate(${angle}deg)` }}>
              <FloorTableChairs capacity={table.max_capacity} />
              <Button aria-pressed={selected} disabled={blocked || busy} title={[table.label, status.label, customer].filter(Boolean).join(' · ')} variant="outlined" onClick={() => {
                if (busy) return;
                if (callTarget) { void handleArrival(callTarget, 'call', table.table_id); return; }
                if (held) return;
                if (walkInTable !== table.table_id) setWalkInCustomerId('');
                setWalkInTable(table.table_id);
                setCheckoutVisitId('');
                setWalkInParty(Math.max(table.min_capacity, Math.min(walkInParty, table.max_capacity)));
                setSelectedVisitId(table.visit_id || '');
                if (!occupied) {
                  setError('');
                  setWalkInOpen(true);
                }
              }} sx={{ position: 'absolute', inset: 0, minWidth: 0, p: .25, borderRadius: '11px', bgcolor: status.color, borderColor: selected ? '#102841' : '#858D98', boxShadow: selected ? 'inset 0 0 0 1.5px #102841' : undefined, '&:hover': { bgcolor: status.color, borderColor: '#102841' }, '&.Mui-disabled': { opacity: .5, color: '#102841' } }}>
                <Stack alignItems="center" justifyContent="center" sx={{ width: '100%', minWidth: 0, gap: 'clamp(2px, 4cqw, 5px)',
                  textAlign: 'center', overflowWrap: 'anywhere', transform: `rotate(${-angle}deg)` }}>
                  <Typography fontWeight={900} fontSize={`clamp(6px, ${Math.min(20, 140 / Math.max(6, table.label.length))}cqw, 18px)`} lineHeight={1.1}>{table.label}</Typography>
                  <Typography fontWeight={750} fontSize="clamp(9px, 15cqw, 14px)" lineHeight={1.1}>{status.label}</Typography>
                  {customer && <Typography noWrap fontWeight={650} fontSize="clamp(8px, 13cqw, 13px)" lineHeight={1.1} sx={{ maxWidth: '100%' }}>{customer}</Typography>}
                </Stack>
              </Button></Box></Box>;
            })}
          </Box>}
        </Box>

      </CardContent></Card>
        <Card component="article" variant="outlined" sx={{ ...posCard, gridArea: { lg: expanded ? 'auto' : 'visits' }, display: 'flex', flexDirection: 'column' }}><CardContent sx={{ flex: 1, display: 'flex', flexDirection: 'column' }}>
          <Stack direction="row" justifyContent="space-between" alignItems="center" flexWrap="wrap" gap={1} sx={{ mb: 1.5 }}>
            <Stack direction="row" alignItems="center" gap={1}><CrmGlyph name="people" /><Typography component="h2" variant="h6" fontWeight={900}>방문 상태</Typography></Stack>
            <Stack direction="row" gap={.75} flexWrap="wrap">
              {[['all', '실시간'], ['arrived', '이용 중'], ['reservation', '예약'], ['waitlist', '웨이팅'], ['completed', '완료']].map(([value, label]) => <Button key={value} size="small" variant={posVisitFilter === value ? 'contained' : 'outlined'} aria-pressed={posVisitFilter === value} onClick={() => setPosVisitFilter(value)} sx={{ borderRadius: 8 }}>{label}</Button>)}
              <IconButton size="small" aria-label="방문 및 테이블 새로고침" disabled={loading} onClick={() => { void loadVisits(); void loadPosTables(); }}><CrmGlyph name="refresh" size={19} /></IconButton>
            </Stack>
          </Stack>
          <Stack direction="row" alignItems="center" justifyContent="space-between" gap={1} sx={{ mb: 1 }}>
            <Typography variant="body2" fontWeight={800} sx={{ flex: 1, px: 1.25, py: .8, bgcolor: '#E4ECF8', borderRadius: 1 }}>
              {todayTotals ? `오늘 방문 ${todayTotals.visitor_count.toLocaleString('ko-KR')}명 · ${todayTotals.visit_count.toLocaleString('ko-KR')}팀` : '오늘 방문 —'}
            </Typography>
            <Button size="small" variant="outlined" disabled>+ 현장 방문</Button>
          </Stack>
          <Box sx={{ flex: 1, display: 'flex', flexDirection: 'column', bgcolor: '#F3F6FC', borderRadius: '12px' }}>
          <Box sx={{ flex: 1, overflowX: 'auto', ...(!visibleVisitRows.length && { display: 'grid', placeItems: 'center', minHeight: 152 }) }}>
            {!visibleVisitRows.length && !loading && <PosEmpty icon="clip" minHeight={0} title="표시할 방문이 없습니다." />}
            {visibleVisitRows.map(row => {
              if ('arrival' in row) {
                const { arrival } = row;
                const called = arrival.status === 'called';
                const waiting = arrival.type === 'waitlist';
                const canAdmit = waiting ? called : Boolean(arrival.tableId && Date.parse(arrival.time) <= Date.now());
                return <Box key={arrival.id} sx={rowLayout}>
                  <Typography variant="caption" aria-label="전체 방문 순번 미제공" textAlign="center">—</Typography>
                  <Typography variant="body2" fontWeight={800} noWrap title={arrival.name}>{arrival.name}</Typography>
                  <Typography variant="caption">{arrival.party}명</Typography><Typography variant="caption">{posClock(arrival.time)}</Typography>
                  <Button variant="outlined" disabled={busy || !waiting || called} sx={called ? stateButtonStyle(tableStates.held.color) : undefined}
                    onClick={() => setCallTargetId(arrival.id)}>{called ? '입장 대기' : '호출'}</Button>
                  <Button variant="outlined" disabled={busy || !canAdmit} onClick={() => void handleArrival(arrival, 'admit')}>이용 중</Button>
                  <Button variant="outlined" disabled>결제</Button><Button variant="outlined" disabled>이용 완료</Button>
                </Box>;
              }
              const { visit } = row;
              const selected = selectedVisitId === visit.id;
              const arrived = visit.status === 'arrived';
              const paid = selected && pendingOrders.length > 0 && pendingOrders.every(order => order.status === 'paid');
              const select = () => {
                setCallTargetId(''); setCheckoutVisitId(''); setSelectedVisitId(visit.id);
                setWalkInTable(posTables.find(table => table.visit_id === visit.id)?.table_id ?? '');
              };
              const display = visitNames[visit.id] || visitReferences[visit.id] || (visit.entry_channel === 'walk_in' ? '현장 방문' : visit.entry_channel === 'waitlist' ? '웨이팅 방문' : '예약 방문');
              return <Box key={visit.id} sx={{ ...rowLayout, bgcolor: selected ? '#E4EDFA' : undefined, cursor: busy ? 'default' : 'pointer' }}
                onClick={event => { if (!busy && !(event.target as HTMLElement).closest('button')) select(); }}>
                <Typography variant="caption" aria-label="전체 방문 순번 미제공" textAlign="center">—</Typography>
                <Button color="inherit" aria-pressed={selected} disabled={busy} onClick={select} sx={{ justifyContent: 'flex-start' }}>
                  <Typography variant="body2" fontWeight={800} noWrap title={display}>{display}</Typography>
                </Button>
                <Typography variant="caption">{visit.party_size}명</Typography><Typography variant="caption">{posClock(visit.arrived_at)}</Typography>
                <Button variant="outlined" disabled>호출</Button>
                <Button variant="outlined" disabled sx={arrived && !paid ? stateButtonStyle(tableStates.occupied.color) : undefined}>이용 중</Button>
                <Button variant="outlined" disabled={busy || !arrived} onClick={() => focusPayment(visit.id)}
                  sx={paid ? stateButtonStyle(tableStates.paid.color) : undefined}>{paid ? '결제 완료' : '결제'}</Button>
                <Button variant="outlined" disabled={busy || !arrived || !selected || posVisit?.visit.visit_id !== visit.id}
                  onClick={() => setConfirmDepart(true)}>{arrived ? '이용 완료' : '완료'}</Button>
              </Box>;
            })}
          </Box>
          </Box>
        </CardContent></Card>
        <Card component="article" variant="outlined" sx={{ ...posCard, gridArea: { lg: expanded ? 'auto' : 'order' }, display: 'flex', flexDirection: 'column', minWidth: 0 }}>
        <CardContent sx={{ flex: 1, display: 'flex', flexDirection: 'column', minHeight: 0 }}>
          <Stack direction="row" gap={.5} sx={{ mb: 1.5, '& .MuiButton-root': { minHeight: 48, borderRadius: '12px', fontSize: '1rem' } }}>
            <Button fullWidth variant={showMenu ? 'outlined' : 'contained'} aria-pressed={!showMenu} startIcon={<PosGlyph name="cart" />} onClick={() => setShowMenu(false)}>주문 입력</Button>
            <Button fullWidth variant={showMenu ? 'contained' : 'outlined'} aria-pressed={showMenu} startIcon={<PosGlyph name="menu" />} onClick={() => setShowMenu(true)}>메뉴</Button>
          </Stack>
          {!showMenu && <Paper variant="outlined" sx={{ mb: 1.5, p: 1.25, borderColor: '#8398BF', bgcolor: '#F0F5FE', borderRadius: 2 }}>
            <Stack direction="row" alignItems="center" spacing={1}>
              <CrmGlyph name="people" /><Typography component="h2" fontWeight={900}>결제 고객</Typography>
            </Stack>
            <Stack direction="row" alignItems="center" justifyContent="space-between" gap={1} flexWrap="wrap">
              <Typography variant="body2" color="text.secondary">{selectedMember?.name ?? (selectedParticipant ? `${selectedParticipant.display_name} · 멤버십 미확인` : '회원 미선택')}</Typography>
              <Stack direction="row" gap={.5}>
                {(selectedMember || selectedParticipant) && <Button size="small" disabled={busy} onClick={() => {
                  setMemberChoice(undefined); setParticipantChoice(undefined); setBenefits({}); setPayerIds({});
                  if (!selectedVisitId) setWalkInCustomerId('');
                }}>선택 해제</Button>}
                <Button size="small" variant="outlined" disabled={busy} onClick={() => {
                  setPickerCustomerId(''); setMemberPicker(memberScope);
                }}>고객 조회·선택</Button>
              </Stack>
            </Stack>
            {!canAssignMember && <Typography variant="caption" color="text.secondary">결제 고객으로 지정하려면 빈 테이블 또는 이용 중인 방문을 선택해 주세요.</Typography>}
          </Paper>}
          {!showMenu && participants.length > 0 && <Stack direction="row" flexWrap="wrap" gap={.5} sx={{ mb: 1 }}>
            {participants.map(customer => <Button key={customer.visit_customer_id} size="small" disabled={busy || !canAssignMember}
              aria-pressed={selectedParticipant?.visit_customer_id === customer.visit_customer_id}
              onClick={() => void selectVisitCustomer(customer)}>{customer.display_name} 결제 고객 선택</Button>)}
          </Stack>}
          {!showMenu && appendableOrders.length > 1 && <TextField select fullWidth size="small" label="추가 주문 대상" value={appendTarget?.id ?? ''}
            onChange={event => setAppendOrderId(event.target.value)} sx={{ mb: 1 }}>
            {appendableOrders.map(order => <MenuItem key={order.id} value={order.id}>{toLocalTime(order.ordered_at)} · {currency(order.net_amount, order.currency)}</MenuItem>)}
          </TextField>}
          {showMenu ? <Box sx={{ flex: 1, minHeight: 0, maxHeight: { xs: '50dvh', lg: '40dvh' }, overflowY: 'auto' }}>
            {!posMenu.length && <Typography variant="body2" color="text.secondary">판매 중인 메뉴가 없습니다.</Typography>}
            {posMenu.map(item => {
              const quantity = menuQuantities[item.menu_item_id] ?? 1;
              const adjust = (change: number) => setMenuQuantities(current => ({ ...current, [item.menu_item_id]: quantity + change }));
              return <Box key={item.menu_item_id} sx={menuRow}>
                <Typography variant="body2" fontWeight={800} sx={{ overflowWrap: 'anywhere' }}>{item.name}</Typography>
                <Typography variant="body2" whiteSpace="nowrap">{currency(item.current_price, item.currency)}</Typography>
                <Stack direction="row" alignItems="center" justifyContent="center">
                  <IconButton size="small" aria-label={item.name + ' 수량 감소'} disabled={busy || quantity <= 1} onClick={() => adjust(-1)}>−</IconButton>
                  <Typography variant="body2">{quantity}</Typography>
                  <IconButton size="small" aria-label={item.name + ' 수량 증가'} disabled={busy || quantity >= 100} onClick={() => adjust(1)}>+</IconButton>
                </Stack>
                <Button size="small" sx={{ minWidth: 0, px: .5 }} disabled={busy || (!orderKeys.current.has(orderFingerprint(item.menu_item_id, quantity)) &&
                  (!canOrder || Boolean(appendTarget && appendTarget.currency !== item.currency)))}
                  onClick={() => void createOrder(item, quantity)}>담기</Button>
              </Box>;
            })}
          </Box> : <>
            <Box sx={{ flex: 1, minHeight: 125, maxHeight: { xs: '42dvh', lg: '30dvh' }, overflowY: 'auto', display: 'flex', flexDirection: 'column' }}>
            <Box sx={{ my: 'auto', flexShrink: 0 }}>
            {!currentOrders.length && !lines.length && <PosEmpty icon="tray" roundIcon minHeight={0} title="메뉴를 선택해 주문을 시작하세요."
              action={<Button variant="outlined" onClick={() => setShowMenu(true)}>메뉴 선택하기</Button>} />}
            {lines.map(line => {
              const item = posMenu.find(menu => menu.menu_item_id === line.menu_item_id);
              return item && <Box key={line.menu_item_id} sx={menuRow}>
                <Typography variant="body2" fontWeight={800}>{item.name}</Typography>
                <Typography variant="body2">{currency(item.current_price, item.currency)}</Typography>
                <Stack direction="row" justifyContent="center" alignItems="center">
                  <IconButton size="small" aria-label={item.name + ' 수량 감소'} disabled>−</IconButton>
                  <Typography variant="body2">{line.quantity}</Typography>
                  <IconButton size="small" aria-label={item.name + ' 수량 증가'} disabled>+</IconButton>
                </Stack>
                <Button size="small" color="error" disabled>삭제</Button>
              </Box>;
            })}
            </Box></Box>
            <Stack sx={{ mt: 'auto', pt: 1.5 }} gap={.5}>
              <Stack direction="row" justifyContent="space-between"><Typography>주문 수량</Typography><Typography fontWeight={800}>{posVisit && !currentOrders.length ? '0개' : '—'}</Typography></Stack>
              <Stack direction="row" justifyContent="space-between" sx={{ mt: .75, p: 1.25, borderRadius: '10px', bgcolor: '#DEE9FC' }}>
                <Typography fontWeight={900}>결제 예정 금액</Typography><Typography fontWeight={900}>{scheduledTotal || '—'}</Typography>
              </Stack>
            </Stack>
            <Button fullWidth variant="contained" disabled={busy || !checkoutOrder || posVisit?.visit.status !== 'arrived'}
              onClick={() => focusPayment(selectedVisitId)} sx={{ mt: 1.5 }}>결제하기</Button>
          </>}
        </CardContent></Card>
        <Card ref={paymentPanel} component="article" variant="outlined" sx={{ ...posCard, gridArea: { lg: expanded ? 'auto' : 'payments' } }}><CardContent>
          <Stack spacing={1} sx={{ mb: 1.75, pb: 1.75, borderBottom: '1px solid #D1DCF1' }}>
            <Typography component="h2" variant="h6" fontWeight={900}>멤버십 혜택</Typography>
            <Stack direction="row" justifyContent="space-between"><Typography variant="body2">보유 포인트</Typography><Typography variant="body2">{selectedMember ? `${selectedMember.points_balance.toLocaleString('ko-KR')} P` : '—'}</Typography></Stack>
            <Stack direction="row" justifyContent="space-between"><Typography variant="body2">사용 가능 쿠폰</Typography><Typography variant="body2">{selectedMember ? `${selectedMember.available_coupons}장` : '—'}</Typography></Stack>
            <Box sx={{ ...benefitFieldRow, display: 'grid', gap: 1, gridTemplateColumns: 'repeat(2, minmax(0, 1fr))' }}>
              <TextField fullWidth size="small" value={benefit?.points ? Number(benefit.points).toLocaleString('ko-KR') : ''} placeholder="포인트 사용"
                disabled={busy || !canUseBenefit || (selectedMember?.points_balance ?? 0) < 100 || benefit?.useCoupon}
                onChange={event => {
                  const points = event.target.value.replaceAll(',', '');
                  if (/^\d{0,10}$/.test(points)) setBenefits(current => ({ ...current, [checkoutId]: { points, useCoupon: false } }));
                }}
                InputProps={{ endAdornment: <InputAdornment position="end" sx={{ ml: '10px' }}>P</InputAdornment> }}
                inputProps={{ inputMode: 'numeric', 'aria-label': '포인트 사용' }} sx={{ '& input': { textAlign: benefit?.points ? 'right' : 'left' }, '& input.MuiInputBase-inputAdornedEnd': { pr: 0 } }} />
              <TextField fullWidth select size="small" value={canUseCoupon && benefit?.useCoupon ? 'welcome' : ''}
                SelectProps={{ displayEmpty: true, SelectDisplayProps: { 'aria-label': '쿠폰 선택' },
                  renderValue: value => value === 'welcome' ? '가입 쿠폰 · 1,000원 할인' : '쿠폰 선택' }}
                disabled={busy || !canUseCoupon} onChange={event => setBenefits(current => ({
                  ...current, [checkoutId]: { points: '', useCoupon: event.target.value === 'welcome' },
                }))}><MenuItem value="">사용 안 함</MenuItem><MenuItem value="welcome">가입 쿠폰 · 1,000원 할인</MenuItem></TextField>
            </Box>
            {Boolean(selectedMember?.available_coupons && !selectedMember.welcome_coupon_id) &&
              <Typography variant="caption" color="text.secondary">현재 조회 API는 기존 쿠폰의 수량만 제공합니다.</Typography>}
          </Stack>
          <Stack direction="row" justifyContent="space-between" alignItems="center" sx={{ mb: 1 }}>
            <Stack direction="row" alignItems="center" gap={1}><PosGlyph name="card" /><Typography component="h2" variant="h6" fontWeight={900}>결제</Typography></Stack>
            <Button size="small" disabled={!currentOrders.length} aria-expanded={showPaymentHistory} onClick={() => setShowPaymentHistory(open => !open)}>결제 내역</Button>
          </Stack>
          <Collapse in={showPaymentHistory} unmountOnExit>
            {currentOrders.map(order => <Box key={order.id} sx={{ py: 1, borderBottom: '1px solid #D1DCF1' }}>
              <Typography variant="caption">{toLocalTime(order.ordered_at)} · 주문 ID {order.id}</Typography>
              {!order.payments.length && <Typography variant="body2">아직 결제 기록이 없습니다.</Typography>}
              {order.payments.map(payment => <Stack key={payment.id} direction="row" flexWrap="wrap" justifyContent="space-between" alignItems="center" gap={.5} sx={{ py: .75 }}>
                <Box><Typography variant="body2">{payment.method_code} · {payment.status} · {currency(payment.amount, payment.currency)}</Typography>
                <Typography variant="caption" color="text.secondary">환불 {currency(payment.refunded_amount ?? '0', payment.currency)} · 환불 가능 {currency(payment.refundable_amount ?? payment.amount, payment.currency)}</Typography></Box>
                {Number(payment.refundable_amount ?? 0) > 0 && payment.status === 'paid' && <Button size="small" color="error" variant="outlined"
                  onClick={() => { setRefundTarget({ orderId: order.id, payment }); setRefundAmount(payment.refundable_amount); setRefundReason(''); }}>환불</Button>}
              </Stack>)}
            </Box>)}
          </Collapse>
          {checkoutOpen && checkoutOrder ? <Stack spacing={1.15}>
            {openOrders.length > 1 && <TextField select size="small" label="결제할 주문" value={checkoutId} disabled={busy}
              onChange={event => setAppendOrderId(event.target.value)}>
              {openOrders.map(order => <MenuItem key={order.id} value={order.id}>{posClock(order.ordered_at)} · {currency(order.net_amount, order.currency)}</MenuItem>)}
            </TextField>}
            <Stack direction="row" justifyContent="space-between"><Typography>주문 합계</Typography><Typography>{currency(checkoutOrder.net_amount, checkoutOrder.currency)}</Typography></Stack>
            <Stack direction="row" justifyContent="space-between"><Typography>할인 금액</Typography><Typography>{currency(-discount, checkoutOrder.currency)}</Typography></Stack>
            <Stack direction="row" justifyContent="space-between" alignItems="center" sx={{ px: 1.5, py: 1.15, bgcolor: '#DEE9FC', borderRadius: 2 }}>
              <Typography fontWeight={900}>결제 금액</Typography>
              <Typography variant="h5" fontWeight={900}>{currency(Math.max(0, remaining - discount), checkoutOrder.currency)}</Typography>
            </Stack>
            {participants.length > 0 && <TextField fullWidth select size="small" label="결제자 귀속" value={checkoutPayer} disabled={busy}
              onChange={event => {
                setPayerIds(current => ({ ...current, [checkoutId]: event.target.value }));
                setBenefits(current => ({ ...current, [checkoutId]: { points: '', useCoupon: false } }));
              }}><MenuItem value="">미귀속 · 단체 결제</MenuItem>{participants.map(customer =>
                <MenuItem key={customer.visit_customer_id} value={customer.visit_customer_id}>{customer.display_name}</MenuItem>)}</TextField>}
            {isSplit && <TextField fullWidth size="small" placeholder="이번 결제 금액 (할인 전)" value={paymentAmounts[checkoutId] || ''}
              inputProps={{ inputMode: 'decimal', 'aria-label': '이번 분할 결제 금액' }} disabled={busy}
              onChange={event => setPaymentAmounts(current => ({ ...current, [checkoutId]: event.target.value }))} />}
            <Box sx={{ display: 'grid', gridTemplateColumns: '1fr 1fr 3fr', gap: .75, '& .MuiButton-root': { minWidth: 0, height: 46, px: .5, whiteSpace: 'nowrap' } }}>
              <Button variant={isSplit ? 'contained' : 'outlined'} aria-pressed={isSplit} disabled={busy}
                onClick={() => setSplitOrders(current => ({ ...current, [checkoutId]: !isSplit }))}>분할 결제</Button>
              <Button variant="outlined" disabled={!canPay} onClick={() => void recordPayment(checkoutOrder, 'cash', !isSplit)}>현금 결제</Button>
              <Button variant="contained" disabled={!canPay} onClick={() => void recordPayment(checkoutOrder, 'card', !isSplit)}
                sx={{ bgcolor: '#102841' }}>카드 결제</Button>
            </Box>
            {discountedOrders[checkoutId] && <Typography variant="caption">이 주문에는 혜택이 이미 적용됐습니다.</Typography>}
            <Typography variant="caption" color="text.secondary">현재 서버는 마지막 미결제 주문을 결제하면 방문과 좌석 이용도 종료합니다.</Typography>
            {checkoutOrder.payments.length === 0 && <Button color="error" size="small" disabled={busy}
              sx={{ alignSelf: 'flex-start' }} onClick={() => setOrderToCancel(checkoutOrder)}>주문 취소</Button>}
          </Stack> : <Typography variant="body2" color="text.secondary" sx={{ py: 2 }}>{checkoutOpen && pendingOrders.length && pendingOrders.every(order => order.status === 'paid')
            ? '결제가 완료되었습니다.' : '주문 입력에서 결제하기를 누르면 금액이 표시됩니다.'}</Typography>}
        </CardContent></Card>
      </Box>
      <Dialog open={walkInOpen && Boolean(selectedTable)} onClose={closeWalkIn} maxWidth={false} PaperProps={{ sx: posDialogPaper }} aria-labelledby="pos-walk-in-title">
        <DialogTitle id="pos-walk-in-title" sx={posDialogTitle}>
          <Stack direction="row" alignItems="center" gap={1}><PosGlyph name="table" />{selectedTable?.label} 이용 시작</Stack>
          <IconButton aria-label="이용 시작 창 닫기" size="small" disabled={busy} onClick={closeWalkIn}><PosGlyph name="close" size={18} /></IconButton>
        </DialogTitle>
        <DialogContent sx={{ p: 2.5 }}>
          <Stack spacing={1.5} sx={{ pt: 2 }}>
            <Typography fontWeight={800}>방문 인원</Typography>
            <Stack direction="row" alignItems="center" justifyContent="center" gap={2} sx={{ pb: 2, borderBottom: '1px solid #DCE2EA' }}>
              <IconButton aria-label="방문 인원 줄이기" disabled={busy || !selectedTable || walkInParty <= selectedTable.min_capacity}
                sx={{ border: '1px solid #D1D9E3', width: 38, height: 38 }} onClick={() => setWalkInParty(count => count - 1)}>−</IconButton>
              <Typography aria-live="polite" variant="h4" fontWeight={900}>{walkInParty}명</Typography>
              <IconButton aria-label="방문 인원 늘리기" disabled={busy || !selectedTable || walkInParty >= selectedTable.max_capacity}
                sx={{ border: '1px solid #D1D9E3', width: 38, height: 38 }} onClick={() => setWalkInParty(count => count + 1)}>+</IconButton>
            </Stack>
            <Stack direction="row" justifyContent="space-between" gap={1}>
              <Typography fontWeight={800}>방문 고객</Typography>
              <Typography color="text.secondary">{selectedMember?.name ?? '회원 미선택'}</Typography>
            </Stack>
            <Button fullWidth variant="outlined" startIcon={<CrmGlyph name="people" size={18} />} sx={posDialogButton}
              disabled={busy || !canAssignMember} onClick={() => {
              setPickerCustomerId(''); setMemberPicker(memberScope);
            }}>고객 조회·선택</Button>
            {selectedTable?.is_blocked && <Alert severity="warning">이 테이블은 이미 배정됐습니다. 다른 테이블을 선택해 주세요.</Alert>}
            {error && <Alert severity="error">{error}</Alert>}
            <Button fullWidth variant="contained" sx={{ ...posDialogButton, bgcolor: '#102841' }}
              disabled={busy || !selectedTable || selectedTable.is_blocked || selectedTable.is_occupied
                || walkInParty < selectedTable.min_capacity || walkInParty > selectedTable.max_capacity}
              onClick={() => void createWalkIn()}>이용 시작</Button>
          </Stack>
        </DialogContent>
      </Dialog>
      {memberPicker === memberScope && <PosMemberPicker base={memberBase} canAssignMember={canAssignMember} existingVisit={Boolean(selectedVisitId)} preferredCustomerId={pickerCustomerId}
        participants={participants} walkInCustomer={customers.find(customer => customer.id === walkInCustomerId)}
        onClose={() => setMemberPicker('')} onSelect={selectMember} />}
      <Dialog open={Boolean(refundTarget)} onClose={() => { if (!busy) setRefundTarget(null); }} fullWidth maxWidth="xs">
        <DialogTitle>결제 환불</DialogTitle>
        <DialogContent><Stack spacing={1.5} sx={{ pt: 1 }}>
          <Typography variant="body2" color="text.secondary">환불 가능 금액: {refundTarget && currency(refundTarget.payment.refundable_amount, refundTarget.payment.currency)}</Typography>
          <TextField autoFocus fullWidth size="small" type="number" label="환불 금액" value={refundAmount} onChange={(event) => setRefundAmount(event.target.value)} inputProps={{ min: 0.01, max: refundTarget?.payment.refundable_amount, step: '0.01' }} />
          <TextField fullWidth size="small" label="환불 사유" value={refundReason} onChange={(event) => setRefundReason(event.target.value)} inputProps={{ maxLength: 500 }} multiline minRows={2} />
        </Stack></DialogContent>
        <DialogActions><Button disabled={busy} onClick={() => setRefundTarget(null)}>닫기</Button><Button color="error" variant="contained" disabled={busy || !refundAmount || !refundReason.trim()} onClick={() => void refundPayment()}>{busy ? '처리 중…' : '환불 기록'}</Button></DialogActions>
      </Dialog>
    </> : <>
      <CrmMetricCards items={[
        { label: '전체 고객', value: customerMetric(customers.length), detail: customers.length === 100 ? '최근 조회 최대 100명' : '조회 가능한 매장 고객', icon: 'people' },
        { label: '재방문 고객', value: customerMetric(customers.filter((customer) => Number(customer.visit_count) >= 2).length), detail: '조회 고객 중 2회 이상 방문', icon: 'refresh' },
        { label: '최근 방문', value: customerMetric(customers.filter(isRecent).length), detail: '조회 고객 중 최근 7일 내 방문', icon: 'calendar' },
      ]} />
      <Stack direction="row" gap={1.25} flexWrap="wrap">
        <TextField size="small" label="고객명 검색" value={customerQuery} onChange={(event) => setCustomerQuery(event.target.value)} InputProps={crmSearchAdornment} sx={{ flex: '0 1 345px' }} />
        <TextField size="small" select label="방문 기간" value={periodFilter} onChange={(event) => setPeriodFilter(event.target.value)} InputLabelProps={{ shrink: true }} sx={{ minWidth: 145 }}>
          <MenuItem value="">전체</MenuItem><MenuItem value="recent">최근 7일 방문</MenuItem>
        </TextField>
        <TextField size="small" select label="방문 횟수" value={visitFilter} onChange={(event) => setVisitFilter(event.target.value)} InputLabelProps={{ shrink: true }} sx={{ minWidth: 130 }}>
          <MenuItem value="">전체</MenuItem><MenuItem value="1">1회 이상</MenuItem><MenuItem value="2">2회 이상</MenuItem>
        </TextField>
        <Button variant="outlined" disabled startIcon={<CrmGlyph name="note" />}>메모 유무</Button>
      </Stack>
      <Box sx={crmReviewColumns}>
        <CrmReviewCard title={`매장 고객 (${customerMetric(visibleCustomers.length)})`} stretch>
          {!loading && !error && !visibleCustomers.length ? <CrmReviewEmpty icon="people" height={310} title={customers.length ? '조건에 맞는 고객이 없습니다.' : '조회 가능한 고객이 없습니다.'} detail={customers.length ? undefined : '매장 고객이 연결되면 목록에 표시됩니다.'}>
            {!customers.length && <Button variant="outlined" disabled>고객 등록하기</Button>}
          </CrmReviewEmpty> : visibleCustomers.map((customer) => <Button key={customer.id} variant="outlined" aria-pressed={selectedCustomerId === customer.id} onClick={() => setSelectedCustomerId(customer.id)} sx={{ justifyContent: 'space-between', textAlign: 'left', gap: 2, py: 1, bgcolor: selectedCustomerId === customer.id ? 'background.default' : 'white' }}>
            <Box component="span"><Typography component="span" fontWeight={800} display="block">{customer.display_name || '이름 미등록'}</Typography><Typography component="span" variant="caption" color="text.secondary">최근 방문 {toLocalTime(customer.last_visited_at)}</Typography></Box><Chip component="span" size="small" label={`${customer.visit_count}회 방문`} />
          </Button>)}
        </CrmReviewCard>
        <Stack spacing={2}>
        <CrmReviewCard title="고객 메모">
          {selectedCustomerId ? <>
            <Stack direction="row" spacing={1} sx={{ mt: 1, mb: 2 }}><TextField fullWidth multiline minRows={2} maxRows={5} label="응대 메모" value={noteDraft} onChange={(event) => setNoteDraft(event.target.value)} inputProps={{ maxLength: 2000 }} /><Button variant="contained" disabled={busy || !noteDraft.trim()} onClick={() => void createNote()}>메모 저장</Button></Stack>
            {notes.length === 0 && !loading ? <Typography color="text.secondary">등록된 메모가 없습니다.</Typography> : notes.map((note) => <NoteEditor key={note.id} note={note} busy={busy} onSave={(body) => void updateNote(note, body)} />)}
          </> : customersDenied ? <CrmNoticeBanner noticeId="crm-customer-permission" severity="warning">고객 목록 조회에 `crm.customers.read` 권한이 필요합니다.</CrmNoticeBanner> : <CrmReviewEmpty icon="note" title="고객을 선택하면 메모를 확인할 수 있습니다." detail="목록에서 고객을 선택해 메모를 관리하세요." />}
        </CrmReviewCard>
        <CrmReviewCard title="고객 방문 요약">
          {selectedCustomer ? <Stack spacing={1}><Typography fontWeight={800}>{selectedCustomer.display_name || '이름 미등록'}</Typography><Typography>방문 {selectedCustomer.visit_count}회</Typography><Typography color="text.secondary">최근 방문 {toLocalTime(selectedCustomer.last_visited_at)}</Typography></Stack> :
            <CrmReviewEmpty icon="chart" title="고객을 선택하면 방문 요약을 확인할 수 있습니다." detail="방문 횟수와 최근 방문 시각을 확인하세요." />}
        </CrmReviewCard>
        </Stack>
      </Box>
    </>}
    <Dialog open={confirmDepart} onClose={() => !busy && setConfirmDepart(false)}>
      <DialogTitle>이 방문을 종료할까요?</DialogTitle>
      <DialogContent>방문을 종료하면 현재 테이블의 점유가 해제됩니다. 주문·결제 내역은 보존됩니다.</DialogContent>
      <DialogActions><Button disabled={busy} onClick={() => setConfirmDepart(false)}>취소</Button><Button color="warning" variant="contained" disabled={busy} onClick={() => void departVisit()}>이용 종료</Button></DialogActions>
    </Dialog>
    <MessageDialog open={Boolean(orderToCancel)} onClose={() => setOrderToCancel(null)} tone="delete"
      title="결제 전 주문을 취소할까요?" description="취소 기록은 남습니다.">
      <Button autoFocus variant="outlined" onClick={() => setOrderToCancel(null)}>닫기</Button>
      <Button variant="contained" color="error" onClick={() => {
        const order = orderToCancel;
        setOrderToCancel(null);
        if (order) void cancelOrder(order);
      }}>주문 취소</Button>
    </MessageDialog>
  </Stack>;
}

function PosMemberPicker({ base, canAssignMember, existingVisit, participants, preferredCustomerId, walkInCustomer, onSelect, onClose }: {
  base: string;
  canAssignMember: boolean;
  existingVisit: boolean;
  participants: VisitCustomer[];
  preferredCustomerId: string;
  walkInCustomer?: Customer;
  onSelect: (member: PosMember) => void;
  onClose: () => void;
}) {
  const [phone, setPhone] = React.useState('');
  const [name, setName] = React.useState('');
  const [customerId, setCustomerId] = React.useState(preferredCustomerId || walkInCustomer?.id || (participants.length === 1 ? participants[0].store_customer_id : ''));
  const [member, setMember] = React.useState<PosMember>();
  const [phase, setPhase] = React.useState<'lookup' | 'missing' | 'register'>('lookup');
  const [confirmed, setConfirmed] = React.useState(false);
  const [busy, setBusy] = React.useState(false);
  const [error, setError] = React.useState('');
  const [invalidPhone, setInvalidPhone] = React.useState(false);
  const selectable = canAssignMember && member?.status === 'active' && (!preferredCustomerId || member.store_customer_id === preferredCustomerId)
    && (!existingVisit || participants.some(customer => customer.store_customer_id === member.store_customer_id));
  const canRegister = canAssignMember && (!existingVisit || participants.length > 0);
  const matchedName = participants.find(customer => customer.store_customer_id === customerId)?.display_name ?? walkInCustomer?.display_name;

  const submit = async (event: React.FormEvent) => {
    event.preventDefault();
    if (busy) return;
    if (phase === 'register' && (!canRegister || !confirmed || !name.trim() || (existingVisit && !customerId))) return;
    const normalized = phone.trim().replace(/[\s()-]/g, '');
    if (!/^01[016789]\d{7,8}$/.test(normalized)) {
      setInvalidPhone(true);
      return;
    }
    setError(''); setInvalidPhone(false); setBusy(true);
    try {
      const result = await api<PosMember>(phase === 'register' ? base : `${base}/lookup`, {
        method: 'POST',
        body: JSON.stringify(phase === 'register'
          ? { phone: normalized, name: name.trim(), customer_confirmed: true, store_customer_id: customerId || undefined }
          : { phone: normalized }),
      });
      if (phase === 'register' && result.status === 'active' && (!existingVisit || result.store_customer_id === customerId)) {
        onSelect(result);
        return;
      }
      setMember(result); setPhase('lookup');
    } catch (cause) {
      if (phase !== 'register' && cause instanceof CrmApiError && cause.code === 'MEMBERSHIP_NOT_FOUND') {
        setMember(undefined); setPhase('missing');
      } else {
        if (cause instanceof CrmApiError && ['MEMBER_PHONE_ALREADY_REGISTERED', 'CUSTOMER_ALREADY_MEMBER', 'STORE_CUSTOMER_PHONE_CONFLICT'].includes(cause.code)) {
          setPhase('lookup');
          setConfirmed(false);
        }
        setError(errorText(cause, phase === 'register' ? 'crm.memberships.write' : 'crm.customers.read'));
      }
    } finally { setBusy(false); }
  };

  const resetLookup = () => { setPhase('lookup'); setMember(undefined); setError(''); setInvalidPhone(false); };
  return <Dialog open onClose={() => { if (!busy) onClose(); }} maxWidth={false} PaperProps={{ sx: posDialogPaper }} aria-labelledby="pos-member-picker-title">
    <Box component="form" onSubmit={submit}>
      <DialogTitle id="pos-member-picker-title" sx={posDialogTitle}>
        <Stack direction="row" alignItems="center" gap={1}><CrmGlyph name="people" />{phase === 'register' ? '회원가입' : '고객 조회·선택'}</Stack>
        <IconButton aria-label="고객 조회 창 닫기" size="small" disabled={busy} onClick={onClose}><PosGlyph name="close" size={18} /></IconButton>
      </DialogTitle>
      <DialogContent sx={{ p: 2.5 }}>
        <Stack spacing={1.5} sx={{ pt: 2 }}>
          {phase === 'register' && <Typography variant="body2" color="text.secondary">휴대전화 번호</Typography>}
          <TextField autoFocus fullWidth size="small" placeholder="휴대전화 번호 입력" type="tel" value={phone} required disabled={busy}
            inputProps={{ 'aria-label': '휴대전화 번호', readOnly: phase === 'register' }}
            InputProps={{ startAdornment: <InputAdornment position="start"><PosGlyph name="phone" size={18} /></InputAdornment>,
              endAdornment: phase === 'missing' ? <InputAdornment position="end">
                <IconButton type="submit" size="small" disabled={busy} aria-label="휴대전화 번호로 조회">{crmSearchAdornment.startAdornment}</IconButton>
              </InputAdornment> : undefined }}
            sx={{ '& .MuiInputBase-root': { bgcolor: '#fff', minHeight: 48 } }}
            error={invalidPhone} helperText={invalidPhone ? '올바른 휴대전화 번호를 입력해 주세요.' : undefined}
            onChange={event => {
              setPhone(event.target.value); setMember(undefined); setPhase('lookup'); setInvalidPhone(false); setError('');
            }} />
          {phase === 'missing' && <Box sx={{ py: 3, textAlign: 'center', color: '#536478' }}>
            <CrmGlyph name="people" size={34} />
            <Typography fontWeight={900} color="text.primary" sx={{ mt: .5 }}>조회된 회원이 없습니다.</Typography>
            <Typography variant="body2" sx={{ mt: .5 }}>{canRegister ? '신규 회원으로 등록하시겠습니까?' : '현재 방문에는 새 회원을 연결할 수 없습니다.'}</Typography>
          </Box>}
          {!canAssignMember && <Typography variant="body2" color="text.secondary">결제 고객 지정이나 회원 등록을 하려면 빈 테이블 또는 이용 중인 방문을 선택해 주세요.</Typography>}
          {phase === 'register' && <>
            {existingVisit && <TextField select fullWidth required size="small" label="연결할 방문 고객" value={customerId} disabled={busy || Boolean(preferredCustomerId)}
              onChange={event => {
                const id = event.target.value;
                setCustomerId(id); setName(participants.find(customer => customer.store_customer_id === id)?.display_name ?? '');
                setConfirmed(false);
              }}>
              {participants.map(customer => <MenuItem key={customer.store_customer_id} value={customer.store_customer_id}>{customer.display_name}</MenuItem>)}
            </TextField>}
            <Typography variant="body2" color="text.secondary">고객 이름</Typography>
            <TextField fullWidth required size="small" placeholder="이름 입력" value={name} disabled={busy}
              InputProps={{ startAdornment: <InputAdornment position="start"><CrmGlyph name="people" size={18} /></InputAdornment> }}
              sx={{ '& .MuiInputBase-root': { bgcolor: '#fff', minHeight: 48 } }}
              inputProps={{ maxLength: 120, 'aria-label': '고객 이름' }} onChange={event => { setName(event.target.value); setConfirmed(false); }} />
            <Box component="label" sx={{ display: 'flex', gap: 1, alignItems: 'center', typography: 'body2' }}>
              <input type="checkbox" required checked={confirmed} disabled={busy} onChange={event => setConfirmed(event.target.checked)} />
              고객에게 이름, 전화번호 및 기존 가입 여부를 확인했습니다.
            </Box>
          </>}
          {member && <Paper variant="outlined" sx={{ p: 1.5, bgcolor: '#F0F5FE' }}>
            <Typography fontWeight={800}>{member.name}</Typography>
            <Typography variant="body2" color="text.secondary">{selectable ? '고객 이름을 확인한 뒤 선택해 주세요.' :
              member.status !== 'active' ? '비활성 회원은 선택할 수 없습니다.' :
                preferredCustomerId && member.store_customer_id !== preferredCustomerId ? '조회한 회원이 선택한 방문 고객과 다릅니다.' :
                canAssignMember ? '이 회원은 현재 방문에 연결되어 있지 않습니다.' : '회원 정보를 조회했습니다.'}</Typography>
          </Paper>}
          {error && <Alert severity="error">{error}</Alert>}
          {phase === 'missing' ? <>
            <Button fullWidth variant="contained" sx={{ ...posDialogButton, bgcolor: '#102841' }} disabled={busy || !canRegister} onClick={() => {
              setPhase('register'); setConfirmed(false); setName(matchedName ?? '');
            }}>회원가입</Button>
            <Button fullWidth variant="outlined" sx={posDialogButton} disabled={busy} onClick={resetLookup}>다시 조회</Button>
          </> : phase === 'register' ? <>
            <Button fullWidth type="submit" variant="contained" sx={{ ...posDialogButton, bgcolor: '#102841' }}
              disabled={busy || !canRegister || !confirmed || !name.trim() || (existingVisit && !customerId)}>회원가입</Button>
            <Button fullWidth variant="outlined" sx={posDialogButton} disabled={busy} onClick={() => { setError(''); setPhase('missing'); }}>이전으로</Button>
          </> : member ? <Button fullWidth variant="contained" sx={{ ...posDialogButton, bgcolor: '#102841' }}
            disabled={busy || !selectable} onClick={() => onSelect(member)}>이 고객 선택</Button>
            : <Button fullWidth type="submit" variant="contained" sx={{ ...posDialogButton, bgcolor: '#102841' }} disabled={busy}>고객 조회</Button>}
        </Stack>
      </DialogContent>
    </Box>
  </Dialog>;
}

function NoteEditor({ note, busy, onSave }: { note: Note; busy: boolean; onSave: (body: string) => void }) {
  const [body, setBody] = React.useState(note.body);
  React.useEffect(() => setBody(note.body), [note.body]);
  return <Paper variant="outlined" sx={{ p: 1.5, mb: 1.25 }}><Typography variant="caption" color="text.secondary">작성 {toLocalTime(note.created_at)} · 수정 {toLocalTime(note.updated_at)}</Typography><TextField fullWidth multiline minRows={2} value={body} onChange={(event) => setBody(event.target.value)} inputProps={{ maxLength: 2000 }} sx={{ mt: 1 }} /><Stack direction="row" justifyContent="flex-end" sx={{ mt: 1 }}><Button disabled={busy || !body.trim() || body === note.body} onClick={() => onSave(body.trim())}>메모 수정</Button></Stack></Paper>;
}
