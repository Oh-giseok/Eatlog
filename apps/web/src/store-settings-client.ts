import type { FloorElement } from './floor-plan-elements';

export type StoreSettings = {
  store_id: string; name: string; address: string; timezone: string; is_published: boolean;
  food_category: string | null;
  visit_purposes?: string[];
  representative_image_asset_id: string | null; representative_image_url: string | null;
  role_code: string;
  setup_progress: Record<string, boolean>;
};
export type StoreTable = {
  table_id: string; label: string; min_capacity: number; max_capacity: number; is_active: boolean;
};
export type PlanPlacement = {
  table_id: string; x: number | string; y: number | string; width: number | string; height: number | string;
  rotation: number | string; shape_code: string;
};
export type FloorPlan = {
  floor_plan_id: string; version: number; status: 'draft' | 'published';
  canvas_width: number; canvas_height: number; effective_from: string | null;
  effective_to: string | null; placements: PlanPlacement[]; elements?: FloorElement[] | null;
};
export type StoreMenu = {
  menu_item_id: string; name: string; description: string | null;
  current_price: string; currency: string; is_active: boolean; is_representative: boolean;
  menu_kind: 'food' | 'side' | 'drink' | 'alcohol'; menu_group: string; is_best: boolean;
  image_asset_id: string | null; image_url: string | null;
};
export type WeeklyPeriod = {
  weekday: number; period_kind: 'open' | 'break'; starts_at: string;
  ends_at: string; crosses_midnight: boolean;
};
export type HoursException = {
  service_date: string; is_closed: boolean; starts_at: string | null;
  ends_at: string | null; note: string | null;
};
export type StoreHours = { store_id: string; periods: WeeklyPeriod[]; exceptions: HoursException[] };
export type StorePolicy = {
  id: string; version: number; reservation_enabled: boolean; waitlist_enabled: boolean;
  slot_minutes: number | null; occupancy_minutes: number | null;
  reservation_setup_minutes: number;
  no_show_grace_minutes: number | null; waitlist_call_grace_minutes: number | null;
  effective_from: string; effective_to: string | null;
};
export type StorePolicyState = {
  store_id: string; current_policy: StorePolicy | null; pending_policy: StorePolicy | null;
  versions: StorePolicy[];
};
export type StorePublicationReadiness = {
  store_id: string; is_published: boolean; ready: boolean; missing: string[];
  checks: { key: string; step: string; count: number; required_min: number; complete: boolean }[];
  evaluated_at: string;
};

export class StoreSettingsRequestError extends Error {
  constructor(public code: string, message: string) { super(message); }
}

export async function settingsRequest<T>(path: string, init: RequestInit = {}): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`/api${path}`, {
      ...init,
      credentials: 'include',
      headers: { 'Content-Type': 'application/json', ...init.headers },
    });
  } catch {
    throw new Error('API 서버에 연결할 수 없습니다.');
  }
  if (!response.ok) {
    const payload = await response.json().catch(() => ({}));
    const code = payload?.error?.code || `HTTP_${response.status}`;
    const messages: Record<string, string> = {
      POLICY_PENDING_EXISTS: '이미 적용 예정인 정책이 있습니다. 적용 후 새 버전을 발행해 주세요.',
      POLICY_EFFECTIVE_TIME_PAST: '적용 시각이 지났습니다. 미래 시각을 다시 선택해 주세요.',
      POLICY_VERSION_CONFLICT: '정책 버전이 변경됐습니다. 서버에서 다시 조회해 주세요.',
      POLICY_REQUEST_KEY_CONFLICT: '발행 요청 내용이 달라졌습니다. 다시 검토해 주세요.',
      STORE_ACCESS_DENIED: '이 매장 정책을 변경할 권한이 없습니다.',
      STORE_PUBLICATION_NOT_READY: '매장 공개에 필요한 설정이 부족합니다. 준비 상태를 확인해 주세요.',
      TABLE_HAS_ACTIVE_ALLOCATION: '이 테이블에 진행 중인 방문이나 미래 예약이 있어 인원·사용 상태를 바꿀 수 없습니다. POS에서 방문을 종료하고 예약을 처리한 뒤 다시 저장해 주세요.',
      FLOOR_PLAN_HAS_ACTIVE_ALLOCATION: '진행 중인 방문 또는 미래 예약에 기존 테이블이 배정돼 있습니다. POS에서 방문을 종료하고 예약을 처리한 뒤 배치도를 발행해 주세요. 초안은 보존됩니다.',
      FLOOR_ELEMENT_OUT_OF_BOUNDS: '배치도 밖에 있는 도면 요소를 안쪽으로 이동한 뒤 다시 저장해 주세요.',
    };
    throw new StoreSettingsRequestError(code, messages[code] || `요청 실패: ${code}`);
  }
  if (response.status === 204) return undefined as T;
  return response.json() as Promise<T>;
}

export async function uploadMenuImage(storeId: string, file: File): Promise<{ asset_id: string; preview_url: string }> {
  return uploadSettingsImage(storeId, file, 'menu-images');
}

export async function uploadStoreImage(storeId: string, file: File): Promise<{ asset_id: string; preview_url: string }> {
  return uploadSettingsImage(storeId, file, 'store-images');
}

async function uploadSettingsImage(storeId: string, file: File, kind: 'menu-images' | 'store-images'): Promise<{ asset_id: string; preview_url: string }> {
  const allowed = ['image/jpeg', 'image/png', 'image/webp'];
  if (!allowed.includes(file.type)) throw new Error('JPEG·PNG·WebP 이미지만 올릴 수 있습니다.');
  if (file.size > 8 * 1024 * 1024) throw new Error('이미지는 8MiB 이하여야 합니다.');
  let response: Response;
  try {
    response = await fetch(`/api/stores/${encodeURIComponent(storeId)}/settings/${kind}`, {
      method: 'POST', credentials: 'include',
      headers: { 'Content-Type': file.type, 'X-File-Name': encodeURIComponent(file.name) }, body: file,
    });
  } catch {
    throw new Error('이미지 업로드 서버에 연결할 수 없습니다.');
  }
  const payload = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(`이미지 업로드 실패: ${payload?.error?.code || `HTTP_${response.status}`}`);
  return payload;
}
