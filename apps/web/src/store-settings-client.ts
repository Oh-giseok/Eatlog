export type StoreSettings = {
  store_id: string; name: string; address: string; timezone: string; is_published: boolean;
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
  effective_to: string | null; placements: PlanPlacement[];
};
export type StoreMenu = {
  menu_item_id: string; name: string; description: string | null;
  current_price: string; currency: string; is_active: boolean;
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
    throw new Error(`요청 실패: ${code}`);
  }
  if (response.status === 204) return undefined as T;
  return response.json() as Promise<T>;
}

export async function uploadMenuImage(storeId: string, file: File): Promise<{ asset_id: string; preview_url: string }> {
  const allowed = ['image/jpeg', 'image/png', 'image/webp'];
  if (!allowed.includes(file.type)) throw new Error('JPEG·PNG·WebP 이미지만 올릴 수 있습니다.');
  if (file.size > 8 * 1024 * 1024) throw new Error('이미지는 8MiB 이하여야 합니다.');
  let response: Response;
  try {
    response = await fetch(`/api/stores/${encodeURIComponent(storeId)}/settings/menu-images`, {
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
