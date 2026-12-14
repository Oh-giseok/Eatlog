export type Reservation = {
  reservation_id: string; status: string; party_size: number; scheduled_start: string;
  booked_by_account_id: string | null; account_name: string | null;
  contact_name_snapshot: string | null; contact_phone_snapshot: string | null;
  table_id: string | null; table_label: string | null; visit_id: string | null;
  grace_deadline: string | null;
  setup_starts_at: string; reservation_setup_minutes: number; early_occupied_at: string | null;
};

export type Waiting = {
  entry_id: string; status: string; party_size: number; queue_number: number; service_date: string;
  requested_by_account_id: string | null; display_name: string | null;
  contact_snapshot: string | null; table_id: string | null;
  table_label: string | null; visit_id: string | null;
};

export type LiveTable = {
  table_id: string; label: string; min_capacity: number; max_capacity: number;
  canvas_width: number; canvas_height: number; x: number | string; y: number | string;
  width: number | string; height: number | string; rotation: number | string;
  is_blocked: boolean; is_occupied: boolean; current_party_size: number | null; visit_id: string | null;
};

export type StoreDay = { local_date: string; timezone: string };

export async function bookingRequest<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`/api${path}`, {
    ...init, credentials: 'include', headers: { 'Content-Type': 'application/json', ...init?.headers },
  });
  const body = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(body?.error?.code || body?.detail?.code || body?.detail || `HTTP ${response.status}`);
  return body as T;
}

export function localDate(value: string, timezone?: string) {
  const parts = new Intl.DateTimeFormat('en', { timeZone: timezone, year: 'numeric', month: '2-digit', day: '2-digit' }).formatToParts(new Date(value));
  return ['year', 'month', 'day'].map((key) => parts.find((part) => part.type === key)?.value).join('-');
}

export const reservationName = (row: Reservation) => row.account_name || row.contact_name_snapshot || '예약 고객';
export const reservationStatus = (status: string) => ({
  pending: '접수', requested: '접수', confirmed: '확정', called: '호출 중', grace_expired: '유예 만료',
  arrived: '입장', completed: '완료', cancelled: '취소', no_show: '노쇼',
}[status] ?? status);

export const seatState = (table: LiveTable) => table.is_occupied ? '이용 중' : table.is_blocked ? '예약·호출 보류' : '이용 가능';
export const seatColor = (table: LiveTable) => table.is_occupied ? '#FBE6EB' : table.is_blocked ? '#FFF2CD' : '#E5EDF8';
