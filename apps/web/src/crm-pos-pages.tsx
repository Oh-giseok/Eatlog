import { CrmNoticeBanner } from './crm-notice-banner';
import { FloorTableChairs, floorTablePosition, tableCorner } from './floor-table-chairs';
import { PublishedFloorElements, type FloorElement } from './floor-plan-elements';
import { PosEmpty, PosGlyph } from './pos-ui';
import React from 'react';
import { MessageDialog } from './site-message';
import { crmSearchAdornment } from './crm-page-ui';
import { CrmGlyph, CrmMetricCards, CrmReviewCard, CrmReviewEmpty, crmReviewColumns } from './crm-review-ui';
import {
  Alert, Box, Button, Card, CardContent, Checkbox, Chip, CircularProgress, Collapse, Dialog, DialogActions, DialogContent, DialogTitle, FormControlLabel,
  IconButton, InputAdornment, MenuItem, Pagination, Paper, Popover, Stack, TextField, Typography,
} from '@mui/material';
import type { StoreAccess } from './auth-client';
import type { StoreHours } from './store-settings-client';
import { ChevronIcon } from './chevron-icon';

type Visit = { id: string; store_id: string; party_size: number; entry_channel: string; status: string; arrived_at: string; completed_at?: string | null; receipt_number?: number; can_pay?: boolean; can_depart?: boolean; can_cancel?: boolean };
type PosArrival = { id: string; type: 'waitlist' | 'reservation' | 'walk_in'; status: string; name: string; party: number; time: string; tableId?: string | null; receiptNumber?: number; deadline?: number; canCall: boolean };
type ArrivalRow = { arrival_id: string; kind: PosArrival['type']; status: string; party_size: number; display_name?: string; receipt_label?: string; receipt_number?: number; registered_at: string; scheduled_start?: string; arrived_at?: string; visit_id?: string; waitlist_entry_id?: string; table_id?: string; server_now: string; call_expires_at?: string; can_call: boolean; can_pay: boolean; can_depart: boolean; can_cancel: boolean };
const tableStates = {
  empty: { label: '빈자리', color: '#fff' }, held: { label: '호출·입장 대기', color: '#FFF0CB' },
  reserved: { label: '예약 예정', color: '#FCE2CD' },
  occupied: { label: '이용 중', color: '#D7E7FF' }, paid: { label: '결제 완료', color: '#DCF2E3' },
};
const posClock = (value: string) => new Date(value).toLocaleTimeString('ko-KR', { hour: '2-digit', minute: '2-digit', hour12: false });
const stateButtonStyle = (color: string) => ({ bgcolor: color, '&.Mui-disabled': { bgcolor: color, color: '#102841' } });
const posDialogPaper = { bgcolor: '#F4F7FA', borderRadius: '18px', width: 'min(100% - 24px, 640px)', m: 1.5 };
const posDialogTitle = { display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 1, color: '#102841',
  fontWeight: 900, px: 2.5, py: 1.75, borderBottom: '1px solid #DCE2EA' };
const posDialogButton = { minHeight: 48, borderRadius: '10px', fontWeight: 800 };
type PosVisitTotals = { visit_count: number; visitor_count: number };
type Customer = { id: string; display_name: string; visit_count: number | string; last_visited_at?: string | null; status: string; app_linked?: boolean; membership_linked?: boolean };
type AnonymousVisit = { visit_id: string; arrived_at: string; party_size: number; table_label?: string | null; status: string; entry_channel: string };
type PhoneReservationCustomer = { display_name: string; phone: string; reservation_count: number | string; visit_count: number | string; last_visited_at: string | null; last_reserved_at: string };
const phoneReservationKey = (row: PhoneReservationCustomer) => `${row.phone}:${row.display_name.trim().toLocaleLowerCase()}`;
type Note = { id: string; author_account_id: string; body: string; created_at: string; updated_at: string };
type VisitCustomer = { visit_customer_id: string; store_customer_id: string; display_name: string; party_role: string; personal_payments?: { currency: string; amount: string }[] };
type CrmVisit = { visit: Visit; customers: VisitCustomer[]; orders: { id: string; status: string; currency: string; net_amount: string; paid_amount: string }[]; payment_totals_by_currency: { currency: string; paid_amount: string; attributed_amount: string; unattributed_amount: string }[] };
type PosVisit = { visit: { visit_id: string; store_id: string; status: string; table_id: string; verified_store_customer_id?: string | null }; orders: PosOrder[]; total_quantity: string };
type PosPayment = { id: string; amount: string; refunded_amount: string; refundable_amount: string; currency: string; method_code: string; status: string; paid_at: string; points_spent?: number; coupon_discount?: number };
type PosOrderItem = { id: string; name: string; quantity: string; unit_price: string; status: string; paid_cash_amount: string; refunded_cash_amount: string; refundable_amount: string; payment_allocations: unknown[] };
type PosOrder = { id: string; status: string; currency: string; net_amount: string; ordered_at: string; payments: PosPayment[]; revision: number; items: PosOrderItem[]; menu_refund_supported: boolean };
const orderOutstanding = (order: PosOrder) => Math.max(0, Math.round((Number(order.net_amount) -
  order.payments.reduce((sum, payment) => sum + (payment.status === 'paid' ? Number(payment.amount) : 0), 0)) * 100) / 100);
type PosMember = {
  membership_id: string; store_customer_id: string; name: string; status: string;
  points_balance: number; available_coupons: number;
  coupons: { coupon_id: string; name: string; discount_amount: number; minimum_payment_amount: number }[];
};
const benefitFieldRow = { '& .MuiInputBase-root': { height: 40 } };
type PosTable = {
  table_id: string; label: string; min_capacity: number; max_capacity: number;
  canvas_width: number; canvas_height: number;
  x: number | string; y: number | string; width: number | string; height: number | string; rotation?: number | string;
  shape_code?: string; floor_plan_elements?: FloorElement[] | null;
  is_blocked: boolean; is_occupied: boolean; visit_id: string | null; current_party_size: number | null;
  pos_state?: 'paid' | 'occupied' | 'held' | 'reserved' | 'empty';
  next_reservation_at?: string | null; reservation_setup_starts_at?: string | null;
};
type PosMenuKind = 'food' | 'side' | 'drink' | 'alcohol';
type PosMenuFilter = PosMenuKind | 'all';
const posMenuFilters: { value: PosMenuFilter; label: string }[] = [
  { value: 'all', label: '전체' }, { value: 'food', label: '음식' },
  { value: 'side', label: '사이드' }, { value: 'drink', label: '음료' },
  { value: 'alcohol', label: '주류' },
];
type PosMenu = { menu_item_id: string; name: string; description: string | null; current_price: string; currency: string; image_url: string | null; menu_kind?: PosMenuKind; menu_group?: string };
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
    RESERVATION_NOT_STARTED: '예약 테이블이 이용 중이면 좌석 확보 시작 시각 이후, 자리가 비었을 때 입장할 수 있습니다.',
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
    COUPON_MINIMUM_NOT_MET: '쿠폰의 최소 결제 금액을 충족해야 사용할 수 있습니다.',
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
const currency = (amount: string | number, unit: string) => `${new Intl.NumberFormat('ko-KR').format(Number(amount) || 0)}${unit === 'KRW' ? '원' : ' ' + unit}`;
const makeKey = () => crypto.randomUUID();

export function CrmPosPages({ active, store, focusVisitId = null, refresh = 0, onEditLayout }: { onEditLayout?: () => void; active: string; store: StoreAccess; focusVisitId?: string | null; refresh?: number }) {
  const [showHelp, setShowHelp] = React.useState(false);
  const [confirmDepart, setConfirmDepart] = React.useState(false);
  const [cancelVisitReason, setCancelVisitReason] = React.useState<string | null>(null);
  const [registration, setRegistration] = React.useState<{ name: string; count: string; key: string }>();
  const [clock, setClock] = React.useState(Date.now);
  React.useEffect(() => {
    const timer = window.setInterval(() => setClock(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, []);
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
  const [anonymousVisits, setAnonymousVisits] = React.useState<AnonymousVisit[]>([]);
  const [phoneReservations, setPhoneReservations] = React.useState<PhoneReservationCustomer[]>([]);
  const [customerTypeFilter, setCustomerTypeFilter] = React.useState('all');
  const [customerPage, setCustomerPage] = React.useState(1);
  const [selectedAnonymousVisitId, setSelectedAnonymousVisitId] = React.useState('');
  const [selectedPhoneReservationKey, setSelectedPhoneReservationKey] = React.useState('');
  const [memberDialogOpen, setMemberDialogOpen] = React.useState(false);
  const [noteToDelete, setNoteToDelete] = React.useState<Note | null>(null);
  const [memberName, setMemberName] = React.useState('');
  const [memberPhone, setMemberPhone] = React.useState('');
  const [memberConfirmed, setMemberConfirmed] = React.useState(false);
  const [customerQuery, setCustomerQuery] = React.useState('');
  const [visitFilter, setVisitFilter] = React.useState('');
  const [periodFilter, setPeriodFilter] = React.useState('');
  const [selectedCustomerId, setSelectedCustomerId] = React.useState('');
  const [notes, setNotes] = React.useState<Note[]>([]);
  const [notePage, setNotePage] = React.useState(1);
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
  const [benefits, setBenefits] = React.useState<Record<string, { points: string; couponId: string }>>({});
  const [discountedOrders, setDiscountedOrders] = React.useState<Record<string, boolean>>({});
  const [refundTarget, setRefundTarget] = React.useState<{ orderId: string; path: string; refundable: string; currency: string } | null>(null);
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
  const canOrder = posVisit?.visit.visit_id === selectedVisitId && posVisit.visit.status === 'arrived';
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
    setMenuQuantities({});
    setSplitOrders({});
    setAppendOrderId('');
    setPayerIds({});
  }, [store.store_id, selectedVisitId]);

  const selectMember = (member: PosMember) => {
    if (!canAssignMember) return;
    const key = `${store.store_id}:${member.store_customer_id}`;
    knownMembers.current.set(key, member);
    setMemberChoice({ scope: memberScope, member });
    setParticipantChoice(undefined);
    setBenefits({});
    if (selectedVisitId) setPayerIds({});
    else setWalkInCustomerId(member.store_customer_id);
    setMemberPicker('');
  };

  const connectMember = async (member: PosMember) => {
    if (selectedVisitId && canAssignMember) {
      await api(`/stores/${pathId(store.store_id)}/visits/${pathId(selectedVisitId)}/members`, {
        method: 'POST', body: JSON.stringify({ membership_id: member.membership_id }),
      });
      await Promise.all([refreshPos(), loadVisits(true), loadPosTables()]);
    }
    if (latestScope.current === memberScope) selectMember(member);
  };

  const registerSelection = async (member: PosMember) => {
    if (selectedVisitId && canAssignMember) {
      try {
        await connectMember(member);
      } catch (cause) {
        throw new Error(`회원가입은 완료됐습니다. 방문 연결을 다시 시도해 주세요. ${errorText(cause, 'pos.manage')}`);
      }
      if (latestScope.current !== memberScope) return;
      setNotice('회원가입을 완료하고 방문에 연결했습니다.');
    } else if (canAssignMember) {
      selectMember(member);
      setNotice('회원가입을 완료했습니다. 이용 시작 시 이 회원을 연결합니다.');
    } else {
      setMemberPicker('');
      setNotice('회원가입을 완료했습니다.');
    }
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
      selectMember(member);
    } catch (cause) { setError(errorText(cause, 'crm.customers.read')); }
    finally { setBusy(false); }
  };

  const refreshMember = async () => {
    if (!selectedMember) return;
    try {
      const member = await api<PosMember>(`${memberBase}/${pathId(selectedMember.membership_id)}`);
      setMemberChoice(choice => choice?.scope === memberScope && choice.member.membership_id === member.membership_id
        ? { ...choice, member } : choice);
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
      const endpoint = `/stores/${pathId(store.store_id)}/visits/arrivals`;
      const listing = (await Promise.all([api<ArrivalRow[]>(endpoint), api<ArrivalRow[]>(`${endpoint}?scope=completed`)])).flat();
      const rows: Visit[] = listing.flatMap(row => row.visit_id && row.arrived_at ? [{
        ...row, id: row.visit_id, store_id: store.store_id, entry_channel: row.kind, arrived_at: row.arrived_at,
      }] : []);
      setVisits(rows);
      setVisitReferences(Object.fromEntries(listing.flatMap(row => row.visit_id
        ? [[row.visit_id, [row.receipt_label?.split(' | ')[1], row.display_name].filter(Boolean).join(' · ')]] : [])));
      setArrivals(listing.filter(row => !row.visit_id).map(row => ({
        id: row.kind === 'waitlist' ? row.waitlist_entry_id ?? row.arrival_id : row.arrival_id,
        type: row.kind, status: row.status, party: row.party_size, time: row.scheduled_start ?? row.registered_at,
        name: [row.receipt_label?.split(' | ')[1], row.display_name].filter(Boolean).join(' · ') ||
          ({ walk_in: '현장 방문', waitlist: '웨이팅', reservation: '예약 고객' })[row.kind],
        tableId: row.table_id, receiptNumber: row.receipt_number, canCall: row.can_call,
        deadline: row.call_expires_at ? Date.now() + Date.parse(row.call_expires_at) - Date.parse(row.server_now) : undefined,
      })));
      setSelectedVisitId((current) => quiet && !current ? '' : current && (rows.some((row) => row.id === current) || current === focusVisitId) ? current : rows[0]?.id || '');
    } catch (cause) { setVisits([]); setError(errorText(cause, 'visits.read')); }
    finally { if (!quiet) setLoading(false); }
  }, [store.store_id, focusVisitId]);

  const loadTodayTotals = React.useCallback(async (signal?: AbortSignal) => {
    try {
      const totals = await api<PosVisitTotals>(`/stores/${pathId(store.store_id)}/crm/daily-report?days=1`, { signal });
      if (!signal?.aborted) setTodayTotals(totals);
    } catch { if (!signal?.aborted) setTodayTotals(null); }
  }, [store.store_id]);

  const handleArrival = async (arrival: PosArrival, action: 'call' | 'admit' | 'call-expire', tableId?: string) => {
    setBusy(true); setError(''); setNotice('');
    try {
      const collection = arrival.type === 'waitlist' ? 'waitlist' : 'visits/arrivals';
      const result = await api<{ visit_id?: string; deferred?: boolean }>(`/stores/${pathId(store.store_id)}/${collection}/${pathId(arrival.id)}/${action}`, {
        method: 'POST', ...(action === 'call' || arrival.type === 'reservation' ? { body: JSON.stringify(action === 'call' ? { table_id: tableId } : {}) } : {}),
      });
      setCallTargetId('');
      if (result.deferred) setNotice('예약 테이블이 이용 중입니다. 확보 시간이 시작되고 자리가 비면 입장 처리할 수 있습니다.');
      if (result.visit_id) setSelectedVisitId(result.visit_id);
      await Promise.all([loadVisits(true), loadPosTables(), loadTodayTotals()]);
    } catch (cause) { setError(errorText(cause, 'seating.manage')); }
    finally { setBusy(false); }
  };

  const registerArrival = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!registration || !Number.isSafeInteger(Number(registration.count)) || Number(registration.count) < 1 || busy) return;
    setBusy(true); setError('');
    try {
      await api(`/stores/${pathId(store.store_id)}/visits/arrivals`, { method: 'POST',
        body: JSON.stringify({ source_key: registration.key, party_size: Number(registration.count), display_name: registration.name.trim() || null }) });
      setRegistration(undefined);
      await loadVisits(true);
    } catch (cause) { setError(errorText(cause, 'seating.manage')); }
    finally { setBusy(false); }
  };

  const cancelVisit = async () => {
    if (!selectedVisitId || !cancelVisitReason?.trim()) return;
    setBusy(true); setError('');
    try {
      await api(`/stores/${pathId(store.store_id)}/visits/${pathId(selectedVisitId)}/cancel`, { method: 'POST',
        body: JSON.stringify({ reason: cancelVisitReason.trim() }) });
      setCancelVisitReason(null);
      setSelectedVisitId(''); setCheckoutVisitId('');
      await Promise.all([loadVisits(true), loadPosTables(), loadTodayTotals()]);
      setNotice('방문을 취소하고 좌석을 해제했습니다.');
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
      const [rows, visits, phoneRows] = await Promise.all([
        api<Customer[]>(`/stores/${pathId(store.store_id)}/crm/customers?limit=100&identified_only=true`),
        api<AnonymousVisit[]>(`/stores/${pathId(store.store_id)}/crm/anonymous-visits?limit=100`),
        api<PhoneReservationCustomer[]>(`/stores/${pathId(store.store_id)}/crm/phone-reservation-customers?limit=100`),
      ]);
      const identified = rows.filter((row) => row.app_linked || row.membership_linked);
      setCustomers(rows); setAnonymousVisits(visits); setPhoneReservations(phoneRows);
      setSelectedAnonymousVisitId((current) => current && visits.some((visit) => visit.visit_id === current) ? current : '');
      setSelectedPhoneReservationKey((current) => current && phoneRows.some((row) => phoneReservationKey(row) === current) ? current : '');
      setSelectedCustomerId((current) => current && identified.some((row) => row.id === current) ? current : '');
    } catch (cause) {
      setCustomers([]); setAnonymousVisits([]); setPhoneReservations([]); setSelectedCustomerId(''); setSelectedPhoneReservationKey('');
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
  }, [active, loadVisits, loadPosTables, loadPosMenu, loadPosHours, loadPosCustomers]);

  React.useEffect(() => {
    if (active === '고객 CRM') void loadCustomers();
  }, [active, loadCustomers, refresh]);

  React.useEffect(() => {
    if (active !== '방문·주문') return;
    const controller = new AbortController();
    setTodayTotals(null);
    void loadTodayTotals(controller.signal);
    const timer = window.setInterval(() => { void loadPosTables(); void loadPosMenu(); void loadPosHours(); void loadVisits(true); }, 4000);
    const totalsTimer = window.setInterval(() => void loadTodayTotals(controller.signal), 15000);
    return () => { controller.abort(); window.clearInterval(timer); window.clearInterval(totalsTimer); };
  }, [active, loadPosTables, loadPosMenu, loadPosHours, loadVisits, loadTodayTotals]);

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

  React.useEffect(() => { setNotePage(1); if (active === '고객 CRM' && selectedCustomerId) void loadNotes(selectedCustomerId); }, [active, selectedCustomerId, loadNotes]);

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
        setMenuQuantities(current => ({ ...current, [item.menu_item_id]: 1 }));
      }
      await Promise.all([refreshPos(), loadVisits(true), loadPosTables()]);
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
    if (!Number.isFinite(Number(amount)) || Number(amount) <= 0 || Number(amount) > Number(refundTarget.refundable) || !reason) {
      setError('환불 가능 금액 이내로 금액을 입력하고 사유를 작성해 주세요.'); return;
    }
    const fingerprint = JSON.stringify({ visit: selectedVisitId, order: refundTarget.orderId, path: refundTarget.path, amount, reason });
    const source_key = refundKeys.current.get(fingerprint) || makeKey(); refundKeys.current.set(fingerprint, source_key);
    setBusy(true); setError(''); setNotice('');
    try {
      await api(`/stores/${pathId(store.store_id)}/visits/${pathId(selectedVisitId)}/orders/${pathId(refundTarget.orderId)}/${refundTarget.path}/refunds`, { method: 'POST', body: JSON.stringify({ source_key, amount, reason }) });
      refundKeys.current.delete(fingerprint); setRefundTarget(null); setRefundAmount(''); setRefundReason('');
      await Promise.all([refreshPos(), refreshMember(), loadPosTables(), loadVisits(true)]); setNotice('환불을 기록했습니다. 방문 결제 내역을 새로 조회했습니다.');
    } catch (cause) { setError(errorText(cause, 'pos.manage')); }
    finally { setBusy(false); }
  };

  const lineKeys = React.useRef(new Map<string, string>());
  const changeOrderLine = async (order: PosOrder, line: PosOrderItem, quantity: number) => {
    if (busy || !selectedVisitId || !Number.isSafeInteger(quantity) || quantity < 0) return;
    const fingerprint = JSON.stringify([order.id, line.id, order.revision, quantity]);
    const source_key = lineKeys.current.get(fingerprint) ?? makeKey();
    lineKeys.current.set(fingerprint, source_key);
    setBusy(true); setError('');
    try {
      await api(`/stores/${pathId(store.store_id)}/visits/${pathId(selectedVisitId)}/orders/${pathId(order.id)}/items/${pathId(line.id)}`, {
        method: 'PATCH', body: JSON.stringify({ source_key, expected_revision: order.revision, quantity }),
      });
      lineKeys.current.delete(fingerprint);
      await Promise.all([refreshPos(), loadPosTables(), loadVisits(true)]);
    } catch (cause) {
      if (cause instanceof CrmApiError && cause.code === 'ORDER_REVISION_CONFLICT') await refreshPos();
      setError(errorText(cause, 'pos.manage'));
    } finally { setBusy(false); }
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
    const remaining = [...scheduledTotals.values()].reduce((sum, value) => sum + value, 0);
    const enteredAmount = full ? remaining.toFixed(2) : paymentAmounts[selectedVisitId]?.trim() || '';
    const visit_customer_id = checkoutPayer;
    const points_to_use = canUseBenefit ? Number(benefit?.points || 0) : 0;
    const coupon = chosenCoupon;
    const coupon_id = coupon?.coupon_id;
    const gross = Number(enteredAmount);
    const discount = (coupon?.discount_amount ?? 0) + points_to_use;
    if (!Number.isSafeInteger(points_to_use) || points_to_use < 0 || points_to_use % 100 !== 0 || points_to_use > (selectedMember?.points_balance ?? 0) && points_to_use > 0
      || points_to_use > Math.floor((gross - (coupon?.discount_amount ?? 0)) / 10) && points_to_use > 0
      || (coupon && gross < coupon.minimum_payment_amount)) {
      setError('포인트는 100P 단위로, 보유 잔액과 이번 결제분의 10% 이내에서 사용할 수 있습니다. 쿠폰은 할인 전 1만원 이상 결제분에 사용할 수 있습니다.'); return;
    }
    const amount = discount ? (gross - discount).toFixed(2) : enteredAmount;
    if (!amount || !Number.isFinite(Number(amount)) || Number(amount) <= 0) { setError('결제 금액을 올바르게 입력해 주세요.'); return; }
    if (gross > remaining) { setError('할인 전 결제 금액이 남은 주문 금액보다 큽니다.'); return; }
    const target = openOrders.find(candidate => !discountedOrders[candidate.id] && !candidate.payments.some(payment => payment.points_spent || payment.coupon_discount)
      && orderOutstanding(candidate) > discount && (!coupon || orderOutstanding(candidate) >= coupon.minimum_payment_amount));
    if (discount && !target) { setError('선택한 혜택을 적용할 수 있는 주문이 없습니다.'); return; }
    const payment = { amount: full ? undefined : amount, mode: full ? 'full' : 'split', method_code,
      visit_customer_id: visit_customer_id || null, points_to_use, coupon_id, benefit_order_id: discount ? target?.id : undefined };
    const fingerprint = JSON.stringify({ visit: selectedVisitId, ...payment });
    const source_key = paymentKeys.current.get(fingerprint) || makeKey(); paymentKeys.current.set(fingerprint, source_key);
    setBusy(true); setError(''); setNotice('');
    try {
      await api(`/stores/${pathId(store.store_id)}/visits/${pathId(selectedVisitId)}/checkout`, { method: 'POST', body: JSON.stringify({ source_key, ...payment }) });
      paymentKeys.current.delete(fingerprint);
      setBenefits(current => ({ ...current, [selectedVisitId]: { points: '', couponId: '' } }));
      setPaymentAmounts((current) => ({ ...current, [selectedVisitId]: '' }));
      await Promise.all([refreshPos(), refreshMember(), loadPosTables(), loadVisits(true)]);
      setNotice('결제를 기록했습니다.');
    } catch (cause) {
      if (cause instanceof CrmApiError && cause.code === 'ORDER_BENEFIT_ALREADY_APPLIED') {
        setDiscountedOrders(current => ({ ...current, [order.id]: true }));
        setBenefits(current => ({ ...current, [order.id]: { points: '', couponId: '' } }));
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
      await api(`/stores/${pathId(store.store_id)}/visits/${pathId(selectedVisitId)}/orders/${pathId(order.id)}/cancel`, { method: 'POST', body: JSON.stringify({ source_key, expected_revision: order.revision }) });
      cancelKeys.current.delete(order.id); setNotice('주문을 취소했습니다. 변경 기록이 저장됐습니다.');
      await Promise.all([refreshPos(), loadVisits(true), loadPosTables()]);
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

  const registerSelectedMember = async () => {
    if (!selectedCustomerId || !memberConfirmed) return;
    setBusy(true); setError(''); setNotice('');
    try {
      await api(`/stores/${pathId(store.store_id)}/memberships`, { method: 'POST', body: JSON.stringify({
        name: memberName.trim(), phone: memberPhone.trim(), store_customer_id: selectedCustomerId,
        customer_confirmed: true,
      }) });
      setMemberDialogOpen(false); setMemberPhone(''); setMemberConfirmed(false);
      setNotice('같은 매장 고객 기록에 멤버십을 연결했습니다.');
      await loadCustomers();
    } catch (cause) { setError(errorText(cause, 'crm.memberships.write')); }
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

  const deleteNote = async () => {
    if (!noteToDelete || !selectedCustomerId) return;
    setBusy(true); setError(''); setNotice('');
    try {
      await api(`/stores/${pathId(store.store_id)}/crm/customers/${pathId(selectedCustomerId)}/notes/${pathId(noteToDelete.id)}`, { method: 'DELETE' });
      setNoteToDelete(null); setNotice('메모를 삭제했습니다.'); await loadNotes(selectedCustomerId);
    } catch (cause) { setError(errorText(cause, 'crm.notes.write')); }
    finally { setBusy(false); }
  };

  const selectedTable = posTables.find((table) => table.table_id === walkInTable);
  const [zoom, setZoom] = React.useState(100);
  const [expanded, setExpanded] = React.useState(false);
  const [showMenu, setShowMenu] = React.useState(false);
  const [posMenuFilter, setPosMenuFilter] = React.useState<PosMenuFilter>('all');
  const visiblePosMenu = posMenu.filter(item => posMenuFilter === 'all' || (item.menu_kind ?? 'food') === posMenuFilter);
  const [posVisitFilter, setPosVisitFilter] = React.useState('all');
  const visibleVisits = visits.filter(visit => posVisitFilter === 'completed' ? visit.status === 'completed'
    : ['arrived', 'paid'].includes(visit.status) && (posVisitFilter === 'all' || posVisitFilter === 'arrived' || visit.entry_channel === posVisitFilter));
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
  const checkoutId = selectedVisitId;
  const remaining = [...scheduledTotals.values()].reduce((sum, value) => sum + value, 0);
  const isSplit = Boolean(splitOrders[checkoutId]);
  const splitAmount = Number(paymentAmounts[checkoutId] || 0);
  const checkoutPayer = payerIds[checkoutId] ?? selectedParticipant?.visit_customer_id ?? '';
  const benefit = benefits[checkoutId];
  const canUseBenefit = checkoutOpen && Boolean(checkoutOrder && memberParticipant && checkoutPayer === memberParticipant.visit_customer_id &&
    checkoutOrder.currency === 'KRW' && openOrders.some(order => !order.payments.some(payment => payment.points_spent || payment.coupon_discount)));
  const grossPayment = isSplit ? splitAmount : remaining;
  const availableCoupons = selectedMember?.coupons ?? [];
  const canUseCoupon = canUseBenefit && availableCoupons.length > 0;
  const chosenCoupon = canUseCoupon ? availableCoupons.find(item => item.coupon_id === benefit?.couponId) : undefined;
  const couponDiscount = chosenCoupon && grossPayment >= chosenCoupon.minimum_payment_amount ? chosenCoupon.discount_amount : 0;
  const requestedPoints = Number(benefit?.points || 0);
  const discount = couponDiscount + (canUseBenefit && requestedPoints % 100 === 0
    && requestedPoints <= Math.min(selectedMember?.points_balance ?? 0, Math.floor((grossPayment - couponDiscount) / 10)) ? requestedPoints : 0);
  const canPay = checkoutOpen && Boolean(checkoutOrder && scheduledTotals.size === 1 && remaining > 0 && posVisit?.visit.status === 'arrived') && !busy
    && (!isSplit || splitAmount > 0 && splitAmount <= remaining);
  const visibleVisitRows = [
    ...visibleArrivals.map(arrival => ({ time: arrival.time, arrival } as const)),
    ...visibleVisits.map(visit => ({ time: visit.arrived_at, visit } as const)),
  ].sort((a, b) => Number('arrival' in a) - Number('arrival' in b) || Date.parse(a.time) - Date.parse(b.time));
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
  const identifiedCustomers = customers.filter((customer) => customer.app_linked || customer.membership_linked);
  const visibleCustomers = identifiedCustomers.filter((customer) =>
    (customer.display_name ?? '').toLocaleLowerCase().includes(customerQuery.trim().toLocaleLowerCase())
    && (customerTypeFilter === 'all' || customerTypeFilter === 'app' && customer.app_linked || customerTypeFilter === 'membership' && customer.membership_linked)
    && (!visitFilter || Number(customer.visit_count) >= Number(visitFilter))
    && (!periodFilter || isRecent(customer)));
  const visibleAnonymousVisits = anonymousVisits.filter((visit) =>
    (customerTypeFilter === 'all' || customerTypeFilter === 'anonymous')
    && (!customerQuery.trim() || '익명 방문'.includes(customerQuery.trim()))
    && (!visitFilter || Number(visitFilter) <= 1)
    && (!periodFilter || Date.parse(visit.arrived_at) >= recentThreshold));
  const visiblePhoneReservations = phoneReservations.filter((row) =>
    (customerTypeFilter === 'all' || customerTypeFilter === 'phone')
    && (!customerQuery.trim() || `${row.display_name} ${row.phone}`.toLocaleLowerCase().includes(customerQuery.trim().toLocaleLowerCase()))
    && (!visitFilter || Number(row.visit_count) >= Number(visitFilter))
    && (!periodFilter || !!row.last_visited_at && Date.parse(row.last_visited_at) >= recentThreshold));
  const filteredDirectoryRows = [
    ...visibleCustomers.map((customer) => ({ kind: 'customer' as const, customer, timestamp: customer.last_visited_at })),
    ...visibleAnonymousVisits.map((visit) => ({ kind: 'anonymous' as const, visit, timestamp: visit.arrived_at })),
    ...visiblePhoneReservations.map((phone) => ({ kind: 'phone' as const, phone, timestamp: phone.last_visited_at || phone.last_reserved_at })),
  ].sort((a, b) => (b.timestamp ? Date.parse(b.timestamp) : 0) - (a.timestamp ? Date.parse(a.timestamp) : 0));
  const customerPageCount = Math.max(1, Math.ceil(filteredDirectoryRows.length / 10));
  const activeCustomerPage = Math.min(customerPage, customerPageCount);
  const pageDirectoryRows = filteredDirectoryRows.slice((activeCustomerPage - 1) * 10, activeCustomerPage * 10);
  const notePageCount = Math.max(1, Math.ceil(notes.length / 10));
  const activeNotePage = Math.min(notePage, notePageCount);
  const pageNotes = notes.slice((activeNotePage - 1) * 10, activeNotePage * 10);
  const clearCustomerSelection = () => {
    setSelectedCustomerId(''); setSelectedAnonymousVisitId(''); setSelectedPhoneReservationKey(''); setNotes([]); setNoteDraft('');
  };
  const selectedAnonymousVisit = anonymousVisits.find((visit) => visit.visit_id === selectedAnonymousVisitId);
  const selectedPhoneReservation = phoneReservations.find((row) => phoneReservationKey(row) === selectedPhoneReservationKey);
  const selectedCustomer = selectedAnonymousVisitId || selectedPhoneReservationKey ? undefined : identifiedCustomers.find((customer) => customer.id === selectedCustomerId);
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
            action={onEditLayout && <Button variant="outlined" onClick={onEditLayout} endIcon={<ChevronIcon size={14} />}>테이블·배치도 설정하기</Button>} /> :
          <Box sx={{ position: 'relative', width: `calc(min(100%, 45dvh * ${planWidth / planHeight}) * ${zoom / 100})`, mx: zoom <= 100 ? 'auto' : 0, aspectRatio: `${planWidth} / ${planHeight}` }}>
            <PublishedFloorElements elements={posTables[0]?.floor_plan_elements} width={planWidth} height={planHeight} />
            {posTables.map((table) => {
              const occupied = table.is_occupied;
              const held = table.is_blocked && !occupied;
              const selected = walkInTable === table.table_id;
              const angle = Number(table.rotation) || 0;
              const ownReservation = callTarget?.type === 'reservation' && table.table_id === callTarget.tableId;
              const blocked = Boolean(callTarget && ((occupied && !ownReservation) || (held && !ownReservation) || callTarget.party < table.min_capacity || callTarget.party > table.max_capacity));
              const status = tableStates[table.pos_state ?? (occupied ? 'occupied' : held ? 'held' : 'empty')];
              const customer = table.visit_id ? visitNames[table.visit_id] || visitReferences[table.visit_id]
                : held ? arrivals.find(item => item.tableId === table.table_id && (item.status === 'called' || Date.parse(item.time) <= Date.now()))?.name : undefined;
              return <Box key={table.table_id} sx={{ ...floorTablePosition(table, planWidth, planHeight), zIndex: selected ? 2 : 1 }}>
              <FloorTableChairs capacity={table.max_capacity} />
              <Button aria-pressed={selected} disabled={blocked || busy} title={[table.label, status.label, table.next_reservation_at ? `예약 ${posClock(table.next_reservation_at)}` : '', customer].filter(Boolean).join(' · ')} variant="outlined" onClick={() => {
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
              }} sx={{ position: 'absolute', inset: 0, minWidth: 0, p: .25, borderRadius: tableCorner(table.shape_code), bgcolor: status.color, borderColor: selected ? '#102841' : '#858D98', boxShadow: selected ? 'inset 0 0 0 1.5px #102841' : undefined, '&:hover': { bgcolor: status.color, borderColor: '#102841' }, '&.Mui-disabled': { opacity: .5, color: '#102841' } }}>
                <Stack alignItems="center" justifyContent="center" sx={{ width: '100%', minWidth: 0, gap: 'clamp(2px, 4cqw, 5px)',
                  textAlign: 'center', overflowWrap: 'anywhere', transform: `rotate(${-angle}deg)` }}>
                  <Typography fontWeight={900} fontSize={`clamp(6px, ${Math.min(20, 140 / Math.max(6, table.label.length))}cqw, 18px)`} lineHeight={1.1}>{table.label}</Typography>
                  <Typography fontWeight={750} fontSize="clamp(9px, 15cqw, 14px)" lineHeight={1.1}>{status.label}</Typography>
                  {table.next_reservation_at && !occupied && <Typography noWrap fontWeight={700} fontSize="clamp(8px, 12cqw, 12px)" lineHeight={1.1}>{posClock(table.next_reservation_at)} {Date.now() >= Date.parse(table.next_reservation_at) ? '입장 대기' : '예약'}</Typography>}
                  {customer && <Typography noWrap fontWeight={650} fontSize="clamp(8px, 13cqw, 13px)" lineHeight={1.1} sx={{ maxWidth: '100%' }}>{customer}</Typography>}
                </Stack>
              </Button></Box>;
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
            <Button size="small" variant="outlined" disabled={busy} onClick={() => setRegistration({ name: '', count: '1', key: makeKey() })}>+ 현장 방문</Button>
          </Stack>
          <Box sx={{ flex: 1, display: 'flex', flexDirection: 'column', bgcolor: '#F3F6FC', borderRadius: '12px' }}>
          <Box sx={{ flex: 1, overflowX: 'auto', ...(!visibleVisitRows.length && { display: 'grid', placeItems: 'center', minHeight: 152 }) }}>
            {!visibleVisitRows.length && !loading && <PosEmpty icon="clip" minHeight={0} title="표시할 방문이 없습니다." />}
            {visibleVisitRows.map(row => {
              if ('arrival' in row) {
                const { arrival } = row;
                const called = arrival.status === 'called';
                const expired = called && arrival.deadline != null && clock >= arrival.deadline;
                const canAdmit = called && !expired;
                return <Box key={arrival.id} sx={rowLayout}>
                  <Typography variant="caption" textAlign="center">{arrival.receiptNumber ?? '—'}</Typography>
                  <Typography variant="body2" fontWeight={800} noWrap title={arrival.name}>{arrival.name}</Typography>
                  <Typography variant="caption">{arrival.party}명</Typography><Typography variant="caption">{posClock(arrival.time)}</Typography>
                  <Button variant="outlined" color={expired ? 'error' : 'primary'} disabled={busy || (!expired && !arrival.canCall)}
                    sx={called && !expired ? stateButtonStyle(tableStates.held.color) : undefined}
                    onClick={() => expired ? void handleArrival(arrival, 'call-expire') : setCallTargetId(arrival.id)}>{expired ? '호출 만료' : called ? '호출 완료' : '호출'}</Button>
                  <Button variant="outlined" disabled={busy || !canAdmit} onClick={() => void handleArrival(arrival, 'admit')}>이용 중</Button>
                  <Button variant="outlined" disabled>결제</Button><Button variant="outlined" disabled>이용 완료</Button>
                </Box>;
              }
              const { visit } = row;
              const selected = selectedVisitId === visit.id;
              const arrived = visit.status === 'arrived' || visit.status === 'paid';
              const paid = visit.status === 'paid';
              const select = () => {
                setCallTargetId(''); setCheckoutVisitId(''); setSelectedVisitId(visit.id);
                setWalkInTable(posTables.find(table => table.visit_id === visit.id)?.table_id ?? '');
              };
              const display = visitNames[visit.id] || visitReferences[visit.id] || (visit.entry_channel === 'walk_in' ? '현장 방문' : visit.entry_channel === 'waitlist' ? '웨이팅 방문' : '예약 방문');
              return <Box key={visit.id} sx={{ ...rowLayout, bgcolor: selected ? '#E4EDFA' : undefined, cursor: busy ? 'default' : 'pointer' }}
                onClick={event => { if (!busy && !(event.target as HTMLElement).closest('button')) select(); }}>
                <Typography variant="caption" textAlign="center">{visit.receipt_number ?? '—'}</Typography>
                <Button color="inherit" aria-pressed={selected} disabled={busy} onClick={select} sx={{ justifyContent: 'flex-start' }}>
                  <Typography variant="body2" fontWeight={800} noWrap title={display}>{display}</Typography>
                </Button>
                <Typography variant="caption">{visit.party_size}명</Typography><Typography variant="caption">{posClock(visit.arrived_at)}</Typography>
                <Button variant="outlined" disabled>호출</Button>
                <Button variant="outlined" disabled sx={arrived && !paid ? stateButtonStyle(tableStates.occupied.color) : undefined}>이용 중</Button>
                <Button variant="outlined" disabled={busy || !visit.can_pay} onClick={() => focusPayment(visit.id)}
                  sx={paid ? stateButtonStyle(tableStates.paid.color) : undefined}>{paid ? '결제 완료' : '결제'}</Button>
                <Button variant="outlined" disabled={busy || (!visit.can_depart && !visit.can_cancel)}
                  onClick={() => { setSelectedVisitId(visit.id); if (visit.can_cancel) setCancelVisitReason(''); else setConfirmDepart(true); }}>{visit.can_cancel ? '방문 취소' : arrived ? '이용 완료' : '완료'}</Button>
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
            {!canAssignMember && <Typography variant="caption" color="text.secondary">회원 조회·가입은 바로 할 수 있습니다. 결제 고객 지정은 테이블이나 이용 중인 방문을 선택해 주세요.</Typography>}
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
          {showMenu ? <Box sx={{ flex: 1, minHeight: 0, display: 'flex', flexDirection: 'column' }}>
            <Stack direction="row" flexWrap="wrap" gap={.75} sx={{ mb: 1.25, flexShrink: 0 }} aria-label="POS 메뉴 분류">
              {posMenuFilters.map(filter => {
                const count = filter.value === 'all' ? posMenu.length : posMenu.filter(item => (item.menu_kind ?? 'food') === filter.value).length;
                const selected = posMenuFilter === filter.value;
                return <Button key={filter.value} size="small" variant={selected ? 'contained' : 'outlined'}
                  aria-pressed={selected} disabled={count === 0} onClick={() => setPosMenuFilter(filter.value)}
                  sx={{ minWidth: 0, borderRadius: 6, px: 1.5, fontWeight: 800,
                    ...(selected ? { bgcolor: '#102841', '&:hover': { bgcolor: '#173654' } } : { color: '#102841', borderColor: '#B9C7D8' }) }}>
                  {filter.label} {count}
                </Button>;
              })}
            </Stack>
            <Box sx={{ flex: 1, minHeight: 0, maxHeight: { xs: '50dvh', lg: '40dvh' }, overflowY: 'auto' }}>
            {!posMenu.length && <Typography variant="body2" color="text.secondary">판매 중인 메뉴가 없습니다.</Typography>}
            {posMenu.length > 0 && !visiblePosMenu.length && <Typography variant="body2" color="text.secondary">이 분류에 판매 중인 메뉴가 없습니다.</Typography>}
            {visiblePosMenu.map(item => {
              const quantity = menuQuantities[item.menu_item_id] ?? 1;
              const adjust = (change: number) => setMenuQuantities(current => ({ ...current, [item.menu_item_id]: quantity + change }));
              return <Box key={item.menu_item_id} sx={menuRow}>
                <Box sx={{ minWidth: 0 }}>
                  <Typography variant="body2" fontWeight={800} sx={{ overflowWrap: 'anywhere' }}>{item.name}</Typography>
                  {item.menu_group && <Typography variant="caption" color="text.secondary">{item.menu_group}</Typography>}
                </Box>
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
            </Box>
          </Box> : <>
            <Box sx={{ flex: 1, minHeight: 125, maxHeight: { xs: '42dvh', lg: '30dvh' }, overflowY: 'auto', display: 'flex', flexDirection: 'column' }}>
            <Box sx={{ my: 'auto', flexShrink: 0 }}>
            {!pendingOrders.some(order => order.items.some(item => item.status !== 'cancelled')) && <PosEmpty icon="tray" roundIcon minHeight={0} title="메뉴를 선택해 주문을 시작하세요."
              action={<Button variant="outlined" onClick={() => setShowMenu(true)}>메뉴 선택하기</Button>} />}
            {pendingOrders.flatMap(order => order.items.filter(line => line.status !== 'cancelled').map(line => {
              const unpaid = order.status === 'placed' && !line.payment_allocations.length && (!order.payments.length || order.menu_refund_supported);
              const editable = posVisit?.visit.status === 'arrived' && unpaid && !busy;
              return <Box key={line.id} sx={menuRow}>
                <Typography variant="body2" fontWeight={800}>{line.name}</Typography>
                <Typography variant="body2">{currency(line.unit_price, order.currency)}</Typography>
                <Stack direction="row" justifyContent="center" alignItems="center">
                  <IconButton size="small" aria-label={line.name + ' 수량 감소'} disabled={!editable || Number(line.quantity) <= 1} onClick={() => void changeOrderLine(order, line, Number(line.quantity) - 1)}>−</IconButton>
                  <Typography variant="body2">{Number(line.quantity)}</Typography>
                  <IconButton size="small" aria-label={line.name + ' 수량 증가'} disabled={!editable} onClick={() => void changeOrderLine(order, line, Number(line.quantity) + 1)}>+</IconButton>
                </Stack>
                {unpaid ? <Button size="small" color="error" disabled={!editable} onClick={() => void changeOrderLine(order, line, 0)}>삭제</Button>
                  : <Button size="small" color="error" disabled={busy || Number(line.refundable_amount) <= 0} onClick={() => {
                    setRefundTarget({ orderId: order.id, path: `items/${pathId(line.id)}`, refundable: line.refundable_amount, currency: order.currency });
                    setRefundAmount(line.refundable_amount); setRefundReason('');
                  }}>{Number(line.refundable_amount) <= 0 && Number(line.refunded_cash_amount) > 0 ? '환불 완료' : '환불'}</Button>}
              </Box>;
            }))}
            </Box></Box>
            <Stack sx={{ mt: 'auto', pt: 1.5 }} gap={.5}>
              <Stack direction="row" justifyContent="space-between"><Typography>주문 수량</Typography><Typography fontWeight={800}>{posVisit ? `${Number(posVisit.total_quantity)}개` : '—'}</Typography></Stack>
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
                disabled={busy || !canUseBenefit || (selectedMember?.points_balance ?? 0) < 100}
                onChange={event => {
                  const points = event.target.value.replaceAll(',', '');
                  if (/^\d{0,10}$/.test(points)) setBenefits(current => ({ ...current, [checkoutId]: { points, couponId: current[checkoutId]?.couponId ?? '' } }));
                }}
                InputProps={{ endAdornment: <InputAdornment position="end" sx={{ ml: '10px' }}>P</InputAdornment> }}
                inputProps={{ inputMode: 'numeric', 'aria-label': '포인트 사용' }} sx={{ '& input': { textAlign: benefit?.points ? 'right' : 'left' }, '& input.MuiInputBase-inputAdornedEnd': { pr: 0 } }} />
              <TextField fullWidth select size="small" value={chosenCoupon?.coupon_id ?? ''}
                SelectProps={{ displayEmpty: true, SelectDisplayProps: { 'aria-label': '쿠폰 선택' },
                  renderValue: () => chosenCoupon ? `${chosenCoupon.name} · ${chosenCoupon.discount_amount.toLocaleString('ko-KR')}원 할인` : '쿠폰 선택' }}
                disabled={busy || !canUseCoupon} onChange={event => setBenefits(current => ({
                  ...current, [checkoutId]: { points: current[checkoutId]?.points ?? '', couponId: event.target.value },
                }))}><MenuItem value="">사용 안 함</MenuItem>{availableCoupons.map(coupon =>
                  <MenuItem key={coupon.coupon_id} value={coupon.coupon_id}>{coupon.name} · {coupon.discount_amount.toLocaleString('ko-KR')}원 할인</MenuItem>)}</TextField>
            </Box>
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
                  onClick={() => { setRefundTarget({ orderId: order.id, path: `payments/${pathId(payment.id)}`, refundable: payment.refundable_amount, currency: payment.currency }); setRefundAmount(payment.refundable_amount); setRefundReason(''); }}>환불</Button>}
              </Stack>)}
            </Box>)}
          </Collapse>
          {checkoutOpen && checkoutOrder ? <Stack spacing={1.15}>
            <Stack direction="row" justifyContent="space-between"><Typography>주문 합계</Typography><Typography>{currency(pendingOrders.reduce((sum, order) => sum + Number(order.net_amount), 0), checkoutOrder.currency)}</Typography></Stack>
            <Stack direction="row" justifyContent="space-between"><Typography>남은 결제 금액</Typography><Typography>{scheduledTotal}</Typography></Stack>
            <Stack direction="row" justifyContent="space-between"><Typography>할인 금액</Typography><Typography>{currency(-discount, checkoutOrder.currency)}</Typography></Stack>
            <Stack direction="row" justifyContent="space-between" alignItems="center" sx={{ px: 1.5, py: 1.15, bgcolor: '#DEE9FC', borderRadius: 2 }}>
              <Typography fontWeight={900}>결제 금액</Typography>
              <Typography variant="h5" fontWeight={900}>{currency(Math.max(0, grossPayment - discount), checkoutOrder.currency)}</Typography>
            </Stack>
            {participants.length > 0 && <TextField fullWidth select size="small" label="결제자 귀속" value={checkoutPayer} disabled={busy}
              onChange={event => {
                setPayerIds(current => ({ ...current, [checkoutId]: event.target.value }));
                setBenefits(current => ({ ...current, [checkoutId]: { points: '', couponId: '' } }));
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
            {checkoutOrder.payments.length === 0 && <Button color="error" size="small" disabled={busy}
              sx={{ alignSelf: 'flex-start' }} onClick={() => setOrderToCancel(checkoutOrder)}>주문 취소</Button>}
          </Stack> : <Typography variant="body2" color="text.secondary" sx={{ py: 2 }}>{checkoutOpen && pendingOrders.length && pendingOrders.every(order => order.status === 'paid')
            ? '결제가 완료되었습니다.' : '주문 입력에서 결제하기를 누르면 금액이 표시됩니다.'}</Typography>}
        </CardContent></Card>
      </Box>
      <Dialog open={Boolean(registration)} onClose={() => !busy && setRegistration(undefined)} fullWidth maxWidth="xs">
        <Box component="form" onSubmit={registerArrival}>
          <DialogTitle>현장 방문 등록</DialogTitle>
          <DialogContent><Stack spacing={2} sx={{ pt: 1 }}>
            <TextField label="고객 이름 또는 호칭" value={registration?.name ?? ''} inputProps={{ maxLength: 120 }}
              onChange={event => setRegistration(current => current && { ...current, name: event.target.value })} />
            <TextField label="방문 인원" value={registration?.count ?? ''} type="number" required inputProps={{ min: 1, step: 1 }}
              onChange={event => setRegistration(current => current && { ...current, count: event.target.value })} />
            {error && <Alert severity="error">{error}</Alert>}
          </Stack></DialogContent>
          <DialogActions><Button disabled={busy} onClick={() => setRegistration(undefined)}>취소</Button><Button type="submit" disabled={busy} variant="contained">등록</Button></DialogActions>
        </Box>
      </Dialog>
      <Dialog open={cancelVisitReason !== null} onClose={() => !busy && setCancelVisitReason(null)} fullWidth maxWidth="xs">
        <DialogTitle>방문 취소</DialogTitle>
        <DialogContent><TextField autoFocus fullWidth label="취소 사유" value={cancelVisitReason ?? ''} inputProps={{ maxLength: 500 }}
          onChange={event => setCancelVisitReason(event.target.value)} />{error && <Alert severity="error">{error}</Alert>}</DialogContent>
        <DialogActions><Button disabled={busy} onClick={() => setCancelVisitReason(null)}>닫기</Button>
          <Button disabled={busy || !cancelVisitReason?.trim()} color="error" variant="contained" onClick={() => void cancelVisit()}>방문 취소</Button></DialogActions>
      </Dialog>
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
        onClose={() => setMemberPicker('')} onSelect={connectMember} onRegistered={registerSelection} />}
      <Dialog open={Boolean(refundTarget)} onClose={() => { if (!busy) setRefundTarget(null); }} fullWidth maxWidth="xs">
        <DialogTitle>결제 환불</DialogTitle>
        <DialogContent><Stack spacing={1.5} sx={{ pt: 1 }}>
          <Typography variant="body2" color="text.secondary">환불 가능 금액: {refundTarget && currency(refundTarget.refundable, refundTarget.currency)}</Typography>
          <TextField autoFocus fullWidth size="small" type="number" label="환불 금액" value={refundAmount} onChange={(event) => setRefundAmount(event.target.value)} inputProps={{ min: 0.01, max: refundTarget?.refundable, step: '0.01' }} />
          <TextField fullWidth size="small" label="환불 사유" value={refundReason} onChange={(event) => setRefundReason(event.target.value)} inputProps={{ maxLength: 500 }} multiline minRows={2} />
        </Stack></DialogContent>
        <DialogActions><Button disabled={busy} onClick={() => setRefundTarget(null)}>닫기</Button><Button color="error" variant="contained" disabled={busy || !refundAmount || !refundReason.trim()} onClick={() => void refundPayment()}>{busy ? '처리 중…' : '환불 기록'}</Button></DialogActions>
      </Dialog>
    </> : <>
      <CrmMetricCards items={[
        { label: '고객·전화예약 기록', value: customerMetric(identifiedCustomers.length + phoneReservations.length), detail: '앱·매장 멤버십 고객과 전화예약 묶음', icon: 'people' },
        { label: '재방문 고객', value: customerMetric(identifiedCustomers.filter((customer) => Number(customer.visit_count) >= 2).length), detail: '앱·멤버십 고객 중 2회 이상 방문', icon: 'refresh' },
        { label: '최근 방문', value: customerMetric(identifiedCustomers.filter(isRecent).length), detail: '앱·멤버십 고객 중 최근 7일 방문', icon: 'calendar' },
      ]} />
      <Stack direction="row" gap={1.25} flexWrap="wrap">
        <TextField size="small" label="고객명·전화번호 검색" value={customerQuery} onChange={(event) => { setCustomerQuery(event.target.value); setCustomerPage(1); clearCustomerSelection(); }} InputProps={crmSearchAdornment} sx={{ flex: '0 1 345px' }} />
        <TextField size="small" select label="고객 유형" value={customerTypeFilter} onChange={(event) => { setCustomerTypeFilter(event.target.value); setCustomerPage(1); clearCustomerSelection(); }} sx={{ minWidth: 150 }}>
          <MenuItem value="all">전체</MenuItem><MenuItem value="app">앱 이용자</MenuItem><MenuItem value="membership">매장 멤버십</MenuItem><MenuItem value="phone">전화예약</MenuItem><MenuItem value="anonymous">익명 방문</MenuItem>
        </TextField>
        <TextField size="small" select label="방문 기간" value={periodFilter} onChange={(event) => { setPeriodFilter(event.target.value); setCustomerPage(1); clearCustomerSelection(); }} InputLabelProps={{ shrink: true }} sx={{ minWidth: 145 }}>
          <MenuItem value="">전체</MenuItem><MenuItem value="recent">최근 7일 방문</MenuItem>
        </TextField>
        <TextField size="small" select label="방문 횟수" value={visitFilter} onChange={(event) => { setVisitFilter(event.target.value); setCustomerPage(1); clearCustomerSelection(); }} InputLabelProps={{ shrink: true }} sx={{ minWidth: 130 }}>
          <MenuItem value="">전체</MenuItem><MenuItem value="1">1회 이상</MenuItem><MenuItem value="2">2회 이상</MenuItem>
        </TextField>
        <Button variant="outlined" disabled startIcon={<CrmGlyph name="note" />}>메모 유무</Button>
      </Stack>
      <Box sx={crmReviewColumns}>
        <CrmReviewCard title={`매장 고객 (${customerMetric(visibleCustomers.length + visiblePhoneReservations.length + visibleAnonymousVisits.length)})`} stretch>
          {!loading && !error && !visibleCustomers.length && !visiblePhoneReservations.length && !visibleAnonymousVisits.length ? <CrmReviewEmpty icon="people" height={310} title={identifiedCustomers.length || phoneReservations.length || anonymousVisits.length ? '조건에 맞는 기록이 없습니다.' : '조회 가능한 고객과 방문이 없습니다.'} detail="앱·멤버십 고객, 전화예약 기록과 익명 방문 건을 이곳에서 확인합니다." /> : <>
            {pageDirectoryRows.map((row) => row.kind === 'customer' ? <Button key={row.customer.id} variant="outlined" aria-pressed={!selectedAnonymousVisitId && !selectedPhoneReservationKey && selectedCustomerId === row.customer.id} onClick={() => { setSelectedAnonymousVisitId(''); setSelectedPhoneReservationKey(''); setSelectedCustomerId(row.customer.id); }} sx={{ justifyContent: 'space-between', textAlign: 'left', gap: 2, py: 1, bgcolor: !selectedAnonymousVisitId && !selectedPhoneReservationKey && selectedCustomerId === row.customer.id ? 'background.default' : 'white' }}>
              <Box component="span"><Typography component="span" fontWeight={800} display="block">{row.customer.display_name || '이름 미등록'}</Typography><Typography component="span" variant="caption" color="text.secondary">최근 방문 {toLocalTime(row.customer.last_visited_at)}</Typography><Stack component="span" direction="row" gap={0.5} mt={0.5}>{row.customer.app_linked && <Chip component="span" size="small" label="앱 이용자" sx={{ bgcolor: '#E4EEFF', color: '#174A8B', fontWeight: 800 }} />}{row.customer.membership_linked && <Chip component="span" size="small" variant="outlined" label="매장 멤버십" sx={{ bgcolor: '#FFF5DD', borderColor: '#E8B954', color: '#805500', fontWeight: 800 }} />}</Stack></Box><Chip component="span" size="small" label={`${row.customer.visit_count}회 방문`} />
            </Button> : row.kind === 'phone' ? <Button key={phoneReservationKey(row.phone)} variant="outlined" aria-pressed={selectedPhoneReservationKey === phoneReservationKey(row.phone)} onClick={() => { setSelectedPhoneReservationKey(phoneReservationKey(row.phone)); setSelectedAnonymousVisitId(''); setSelectedCustomerId(''); setNotes([]); }} sx={{ justifyContent: 'space-between', textAlign: 'left', gap: 2, py: 1, bgcolor: selectedPhoneReservationKey === phoneReservationKey(row.phone) ? 'background.default' : 'white' }}>
              <Box component="span"><Typography component="span" fontWeight={800} display="block">{row.phone.display_name}</Typography><Typography component="span" variant="caption" color="text.secondary">{row.phone.phone} · 예약 {row.phone.reservation_count}건 · 방문 {row.phone.visit_count}회</Typography></Box><Chip component="span" size="small" label="전화예약" sx={{ bgcolor: '#EAF1E4', color: '#365B23', fontWeight: 800 }} />
            </Button> : <Button key={row.visit.visit_id} variant="outlined" aria-pressed={selectedAnonymousVisitId === row.visit.visit_id} onClick={() => { setSelectedAnonymousVisitId(row.visit.visit_id); setSelectedPhoneReservationKey(''); setSelectedCustomerId(''); setNotes([]); }} sx={{ justifyContent: 'space-between', textAlign: 'left', gap: 2, py: 1, bgcolor: selectedAnonymousVisitId === row.visit.visit_id ? 'background.default' : 'white' }}>
              <Box component="span"><Typography component="span" fontWeight={800} display="block">익명 방문</Typography><Typography component="span" variant="caption" color="text.secondary">{toLocalTime(row.visit.arrived_at)} · {row.visit.table_label || '테이블 미확인'} · {row.visit.party_size}명</Typography></Box><Chip component="span" size="small" label="방문 기록" />
            </Button>)}
            {filteredDirectoryRows.length > 10 && <Stack alignItems="center" spacing={0.75} sx={{ pt: 1 }}>
              <Pagination count={customerPageCount} page={activeCustomerPage} showFirstButton showLastButton color="primary" onChange={(_, page) => { setCustomerPage(page); clearCustomerSelection(); }} aria-label="매장 고객 목록 페이지" />
            </Stack>}
            {(customers.length === 100 || phoneReservations.length === 100 || anonymousVisits.length === 100) && <Typography variant="caption" color="text.secondary">고객·전화예약·익명 방문은 각 최대 100건까지 표시합니다.</Typography>}
          </>}
        </CrmReviewCard>
        <Stack spacing={2}>
        <CrmReviewCard title="고객 메모">
          {selectedPhoneReservation ? <CrmReviewEmpty icon="note" title="전화예약 기록은 고객 메모를 작성할 수 없습니다." detail="활성 매장 멤버십과 연결되지 않은 전화예약입니다. 멤버십 고객의 기록은 해당 고객 카드에서 확인합니다." /> : selectedAnonymousVisit ? <CrmReviewEmpty icon="note" title="익명 방문은 고객 메모를 작성할 수 없습니다." detail="확인된 앱 계정이나 매장 멤버십이 연결된 고객만 메모를 관리합니다." /> : selectedCustomer ? <>
            <Stack direction="row" spacing={1} sx={{ mt: 1, mb: 2 }}><TextField fullWidth multiline minRows={2} maxRows={5} label="응대 메모" value={noteDraft} onChange={(event) => setNoteDraft(event.target.value)} inputProps={{ maxLength: 2000 }} /><Button variant="contained" disabled={busy || !noteDraft.trim()} onClick={() => void createNote()}>메모 저장</Button></Stack>
            {notes.length === 0 && !loading ? <Typography color="text.secondary">등록된 메모가 없습니다.</Typography> : pageNotes.map((note) => <NoteEditor key={note.id} note={note} busy={busy} onSave={(body) => void updateNote(note, body)} onDelete={() => setNoteToDelete(note)} />)}
            {notes.length > 10 && <Stack alignItems="center" spacing={0.75} sx={{ pt: 1 }}>
              <Pagination count={notePageCount} page={activeNotePage} showFirstButton showLastButton color="primary" onChange={(_, page) => setNotePage(page)} aria-label="고객 메모 페이지" />
            </Stack>}
          </> : customersDenied ? <CrmNoticeBanner noticeId="crm-customer-permission" severity="warning">고객 목록 조회에 `crm.customers.read` 권한이 필요합니다.</CrmNoticeBanner> : <CrmReviewEmpty icon="note" title="고객을 선택하면 메모를 확인할 수 있습니다." detail="목록에서 고객을 선택해 메모를 관리하세요." />}
        </CrmReviewCard>
        <CrmReviewCard title="고객 방문 요약">
          {selectedCustomer ? <Stack spacing={1}><Typography fontWeight={800}>{selectedCustomer.display_name || '이름 미등록'}</Typography><Typography>방문 {selectedCustomer.visit_count}회</Typography><Typography color="text.secondary">최근 방문 {toLocalTime(selectedCustomer.last_visited_at)}</Typography>{selectedCustomer.app_linked && !selectedCustomer.membership_linked && <Button variant="outlined" onClick={() => { setMemberName(selectedCustomer.display_name || ''); setMemberPhone(''); setMemberConfirmed(false); setMemberDialogOpen(true); }}>매장 멤버십 연결</Button>}</Stack> : selectedPhoneReservation ? <Stack spacing={1}><Typography fontWeight={800}>{selectedPhoneReservation.display_name} · 전화예약</Typography><Typography>{selectedPhoneReservation.phone}</Typography><Typography>예약 {selectedPhoneReservation.reservation_count}건 · 실제 방문 {selectedPhoneReservation.visit_count}회</Typography><Typography color="text.secondary">최근 방문 {selectedPhoneReservation.last_visited_at ? toLocalTime(selectedPhoneReservation.last_visited_at) : '없음'}</Typography><Typography variant="caption" color="text.secondary">같은 매장에 입력된 전화번호·이름 기준의 기록 묶음이며, 본인 확인된 고객 계정은 아닙니다.</Typography></Stack> : selectedAnonymousVisit ? <Stack spacing={1}><Typography fontWeight={800}>익명 방문</Typography><Typography>방문 {toLocalTime(selectedAnonymousVisit.arrived_at)}</Typography><Typography>테이블 {selectedAnonymousVisit.table_label || '미확인'} · {selectedAnonymousVisit.party_size}명</Typography></Stack> :
            <CrmReviewEmpty icon="chart" title="고객을 선택하면 방문 요약을 확인할 수 있습니다." detail="방문 횟수와 최근 방문 시각을 확인하세요." />}
        </CrmReviewCard>
        </Stack>
      </Box>
    </>}
    <Dialog open={memberDialogOpen} onClose={() => !busy && setMemberDialogOpen(false)}>
      <DialogTitle>매장 멤버십 연결</DialogTitle>
      <DialogContent><Stack spacing={2} sx={{ pt: 1, minWidth: { sm: 360 } }}>
        <Typography variant="body2">선택한 앱 고객의 매장 고객 ID에 멤버십을 연결합니다. 고객에게 이름과 전화번호를 직접 확인하세요.</Typography>
        <TextField label="확인한 이름" value={memberName} onChange={(event) => setMemberName(event.target.value)} inputProps={{ maxLength: 120 }} />
        <TextField label="확인한 전화번호" value={memberPhone} onChange={(event) => setMemberPhone(event.target.value)} inputProps={{ maxLength: 20 }} />
        <FormControlLabel control={<Checkbox checked={memberConfirmed} onChange={(event) => setMemberConfirmed(event.target.checked)} />} label="고객에게 가입 정보를 확인했습니다" />
      </Stack></DialogContent>
      <DialogActions><Button disabled={busy} onClick={() => setMemberDialogOpen(false)}>취소</Button><Button variant="contained" disabled={busy || !memberConfirmed || !memberName.trim() || memberPhone.replace(/\D/g, '').length < 10} onClick={() => void registerSelectedMember()}>연결</Button></DialogActions>
    </Dialog>
    <Dialog open={!!noteToDelete} onClose={() => !busy && setNoteToDelete(null)}>
      <DialogTitle>고객 메모를 삭제할까요?</DialogTitle>
      <DialogContent><Typography>삭제한 메모는 다시 볼 수 없습니다.</Typography></DialogContent>
      <DialogActions><Button disabled={busy} onClick={() => setNoteToDelete(null)}>취소</Button><Button color="error" variant="contained" disabled={busy} onClick={() => void deleteNote()}>메모 삭제</Button></DialogActions>
    </Dialog>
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

function PosMemberPicker({ base, canAssignMember, existingVisit, participants, preferredCustomerId, walkInCustomer, onSelect, onRegistered, onClose }: {
  base: string;
  canAssignMember: boolean;
  existingVisit: boolean;
  participants: VisitCustomer[];
  preferredCustomerId: string;
  walkInCustomer?: Customer;
  onSelect: (member: PosMember) => Promise<void>;
  onRegistered: (member: PosMember) => Promise<void>;
  onClose: () => void;
}) {
  const [phone, setPhone] = React.useState('');
  const [name, setName] = React.useState('');
  const [customerId, setCustomerId] = React.useState(preferredCustomerId || walkInCustomer?.id || (participants.length === 1 ? participants[0].store_customer_id : ''));
  const [member, setMember] = React.useState<PosMember>();
  const [registered, setRegistered] = React.useState<PosMember>();
  const [phase, setPhase] = React.useState<'lookup' | 'missing' | 'register'>('lookup');
  const [confirmed, setConfirmed] = React.useState(false);
  const [busy, setBusy] = React.useState(false);
  const [error, setError] = React.useState('');
  const [invalidPhone, setInvalidPhone] = React.useState(false);
  const selectable = canAssignMember && member?.status === 'active';
  const selectFoundMember = async (found: PosMember) => {
    setBusy(true); setError('');
    try { await onSelect(found); }
    catch (cause) { setError(errorText(cause, 'pos.manage')); }
    finally { setBusy(false); }
  };
  const matchedName = participants.find(customer => customer.store_customer_id === customerId)?.display_name ?? walkInCustomer?.display_name;

  const submit = async (event: React.FormEvent) => {
    event.preventDefault();
    if (busy) return;
    if (phase === 'register' && !registered && (!confirmed || !name.trim())) return;
    const normalized = phone.trim().replace(/[\s()-]/g, '');
    if (!/^01[016789]\d{7,8}$/.test(normalized)) {
      setInvalidPhone(true);
      return;
    }
    setError(''); setInvalidPhone(false); setBusy(true);
    try {
      const result = registered ?? await api<PosMember>(phase === 'register' ? base : `${base}/lookup`, {
        method: 'POST',
        body: JSON.stringify(phase === 'register'
          ? { phone: normalized, name: name.trim(), customer_confirmed: true, store_customer_id: customerId || undefined }
          : { phone: normalized }),
      });
      if (phase === 'register') {
        setRegistered(result);
        await onRegistered(result);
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
            <Typography variant="body2" sx={{ mt: .5 }}>신규 회원으로 등록하시겠습니까?</Typography>
          </Box>}
          {phase === 'register' && <>
            {existingVisit && participants.length > 0 && <TextField select fullWidth size="small" label="연결할 방문 고객" value={customerId} disabled={busy || Boolean(registered) || Boolean(preferredCustomerId)}
              onChange={event => {
                const id = event.target.value;
                setCustomerId(id); setName(participants.find(customer => customer.store_customer_id === id)?.display_name ?? '');
                setConfirmed(false);
              }}>
              <MenuItem value="">신규 고객으로 연결</MenuItem>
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
              member.status !== 'active' ? '비활성 회원은 선택할 수 없습니다.' : '회원 정보를 조회했습니다.'}</Typography>
          </Paper>}
          {error && <Alert severity="error">{error}</Alert>}
          {phase === 'missing' ? <>
            <Button fullWidth variant="contained" sx={{ ...posDialogButton, bgcolor: '#102841' }} disabled={busy} onClick={() => {
              setPhase('register'); setConfirmed(false); setName(matchedName ?? '');
            }}>회원가입</Button>
            <Button fullWidth variant="outlined" sx={posDialogButton} disabled={busy} onClick={resetLookup}>다시 조회</Button>
          </> : phase === 'register' ? <>
            <Button fullWidth type="submit" variant="contained" sx={{ ...posDialogButton, bgcolor: '#102841' }}
              disabled={busy || (!registered && (!confirmed || !name.trim()))}>{registered ? '방문 연결 다시 시도' : '회원가입'}</Button>
            <Button fullWidth variant="outlined" sx={posDialogButton} disabled={busy} onClick={onClose}>취소</Button>
          </> : member ? <Button fullWidth variant="contained" sx={{ ...posDialogButton, bgcolor: '#102841' }}
            disabled={busy || !selectable} onClick={() => void selectFoundMember(member)}>이 고객 선택</Button>
            : <Button fullWidth type="submit" variant="contained" sx={{ ...posDialogButton, bgcolor: '#102841' }} disabled={busy}>고객 조회</Button>}
        </Stack>
      </DialogContent>
    </Box>
  </Dialog>;
}

function NoteEditor({ note, busy, onSave, onDelete }: { note: Note; busy: boolean; onSave: (body: string) => void; onDelete: () => void }) {
  const [body, setBody] = React.useState(note.body);
  React.useEffect(() => setBody(note.body), [note.body]);
  return <Paper variant="outlined" sx={{ p: 1.5, mb: 1.25 }}><Typography variant="caption" color="text.secondary">작성 {toLocalTime(note.created_at)} · 수정 {toLocalTime(note.updated_at)}</Typography><TextField fullWidth multiline minRows={2} value={body} onChange={(event) => setBody(event.target.value)} inputProps={{ maxLength: 2000 }} sx={{ mt: 1 }} /><Stack direction="row" justifyContent="flex-end" sx={{ mt: 1 }}><Button color="error" disabled={busy} onClick={onDelete}>메모 삭제</Button><Button disabled={busy || !body.trim() || body === note.body} onClick={() => onSave(body.trim())}>메모 수정</Button></Stack></Paper>;
}
