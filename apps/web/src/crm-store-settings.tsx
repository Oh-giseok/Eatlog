import React from 'react';
import { Alert, Box, Button, Card, CardContent, Chip, Dialog, DialogActions, DialogContent, DialogTitle, Divider, MenuItem, Paper, Stack, TextField, Typography } from '@mui/material';
import type { StoreAccess } from './auth-client';
import { FreeFloorPlanDraft, type DraftTable } from './free-floor-plan-draft';
import { settingsRequest, uploadMenuImage } from './store-settings-client';
import type { FloorPlan, HoursException, StoreHours, StoreMenu, StorePolicy, StorePolicyState, StorePublicationReadiness, StoreSettings, StoreTable, WeeklyPeriod } from './store-settings-client';

type Step = '1A' | '1B' | '1C' | '1D' | '1E' | '1F';
type PolicyDraft = { reservation_enabled: '' | 'enabled' | 'disabled'; waitlist_enabled: '' | 'enabled' | 'disabled'; slot_minutes: string; occupancy_minutes: string; no_show_grace_minutes: string; waitlist_call_grace_minutes: string; activation: 'now' | 'scheduled'; effective_from: string };
type Day = { mode: 'unset' | 'open' | 'closed'; open: string; close: string; breakStart: string; breakEnd: string; overnight: boolean };
type MenuRow = StoreMenu & { localId: string };
type ExceptionRow = { localId: string; saved: boolean; date: string; is_closed: boolean; starts_at: string; ends_at: string; note: string };

const stepInfo: { id: Step; title: string; summary: string }[] = [
  { id: '1A', title: '기본 정보', summary: '매장명 · 주소 · 시간대' },
  { id: '1B', title: '테이블·배치도', summary: '자유 배치 · 발행' },
  { id: '1C', title: '메뉴·가격', summary: '이미지 · 판매 상태' },
  { id: '1D', title: '영업시간·예외', summary: '주간 영업 · 날짜 예외' },
  { id: '1E', title: '예약·웨이팅 정책', summary: '사용 여부 · 간격 · 유예시간' },
  { id: '1F', title: '공개 준비', summary: '필수 설정 확인' },
];
const readinessLabels: Record<string, string> = {
  basic_info: '매장명·주소·시간대', active_tables: '활성 테이블',
  published_floor_plan: '발행된 배치도의 테이블', active_menu_items: '판매 중 메뉴',
  operating_hours: '주간 영업시간', effective_policy: '현재 적용 중인 운영 정책',
};
const blankPolicy = (): PolicyDraft => ({ reservation_enabled: '', waitlist_enabled: '', slot_minutes: '', occupancy_minutes: '', no_show_grace_minutes: '', waitlist_call_grace_minutes: '', activation: 'now', effective_from: '' });
const draftFromPolicy = (value: StorePolicy): PolicyDraft => ({ reservation_enabled: value.reservation_enabled ? 'enabled' : 'disabled', waitlist_enabled: value.waitlist_enabled ? 'enabled' : 'disabled', slot_minutes: value.slot_minutes === null ? '' : String(value.slot_minutes), occupancy_minutes: value.occupancy_minutes === null ? '' : String(value.occupancy_minutes), no_show_grace_minutes: value.no_show_grace_minutes === null ? '' : String(value.no_show_grace_minutes), waitlist_call_grace_minutes: value.waitlist_call_grace_minutes === null ? '' : String(value.waitlist_call_grace_minutes), activation: 'now', effective_from: '' });
function zonedParts(date: Date, timezone: string) {
  const parts = new Intl.DateTimeFormat('en-GB', { timeZone: timezone, year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hourCycle: 'h23' }).formatToParts(date);
  return Object.fromEntries(parts.map((part) => [part.type, part.value]));
}
function dateKeyInZone(date: Date, timezone: string) {
  const parts = zonedParts(date, timezone);
  return `${parts.year}-${parts.month}-${parts.day}`;
}
function zonedWallTimeToIso(value: string, timezone: string) {
  const match = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})$/.exec(value);
  if (!match) throw new Error('적용 날짜와 시간을 다시 선택해 주세요.');
  const target = Date.UTC(Number(match[1]), Number(match[2]) - 1, Number(match[3]), Number(match[4]), Number(match[5]));
  let guess = target;
  for (let i = 0; i < 4; i++) {
    const parts = zonedParts(new Date(guess), timezone);
    const actual = Date.UTC(Number(parts.year), Number(parts.month) - 1, Number(parts.day), Number(parts.hour), Number(parts.minute));
    guess += target - actual;
  }
  const check = zonedParts(new Date(guess), timezone);
  if (`${check.year}-${check.month}-${check.day}T${check.hour}:${check.minute}` !== value) throw new Error('매장 시간대에서 사용할 수 없는 시각입니다.');
  return new Date(guess).toISOString();
}
const policyTimeText = (value: string, timezone: string) => new Date(value).toLocaleString('ko-KR', { timeZone: timezone, year: 'numeric', month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit' });
const policyMinuteOptions = {
  reservationInterval: [15, 30, 60],
  occupancyDuration: [60, 90, 120, 150, 180],
  reservationGrace: [5, 10, 15, 20, 30],
  waitlistCallGrace: [3, 5, 10, 15],
};
const minuteChoices = (options: number[], selected: string) => {
  const value = Number(selected);
  return Number.isInteger(value) && selected !== '' && value >= 0 && !options.includes(value)
    ? [...options, value].sort((a, b) => a - b) : options;
};
const weekdays = ['월요일', '화요일', '수요일', '목요일', '금요일', '토요일', '일요일'];
const blankDay = (mode: Day['mode'] = 'unset'): Day => ({ mode, open: '', close: '', breakStart: '', breakEnd: '', overnight: false });
const shortTime = (value: string | null) => value?.slice(0, 5) ?? '';
const newMenuRow = (): MenuRow => ({ localId: crypto.randomUUID(), menu_item_id: '', name: '', description: '',
  current_price: '', currency: 'KRW', is_active: true, image_asset_id: null, image_url: null });
const newExceptionRow = (): ExceptionRow => ({ localId: crypto.randomUUID(), saved: false, date: '', is_closed: true,
  starts_at: '', ends_at: '', note: '' });

function weekFromServer(periods: WeeklyPeriod[]): { week: Day[]; unsupported: boolean } {
  const week = Array.from({ length: 7 }, () => blankDay(periods.length ? 'closed' : 'unset'));
  const counts = Array.from({ length: 7 }, () => ({ open: 0, break: 0 }));
  for (const period of periods) {
    const day = week[period.weekday];
    counts[period.weekday][period.period_kind]++;
    if (period.period_kind === 'open') {
      day.mode = 'open'; day.open = shortTime(period.starts_at); day.close = shortTime(period.ends_at);
      day.overnight = period.crosses_midnight;
    } else {
      day.breakStart = shortTime(period.starts_at); day.breakEnd = shortTime(period.ends_at);
    }
  }
  return { week, unsupported: counts.some(({ open, break: breaks }) => open > 1 || breaks > 1) };
}

function buildWeekly(week: Day[]): WeeklyPeriod[] {
  const periods: WeeklyPeriod[] = [];
  week.forEach((day, weekday) => {
    if (day.mode !== 'open') return;
    if (!day.open || !day.close) throw new Error(`${weekdays[weekday]} 영업 시작·종료 시각을 입력해 주세요.`);
    if (day.open === day.close || day.overnight !== (day.close < day.open)) throw new Error(`${weekdays[weekday]} 자정 넘김 설정을 확인해 주세요.`);
    periods.push({ weekday, period_kind: 'open', starts_at: day.open, ends_at: day.close, crosses_midnight: day.overnight });
    if (day.breakStart || day.breakEnd) {
      if (!day.breakStart || !day.breakEnd) throw new Error(`${weekdays[weekday]} 브레이크 시작·종료를 모두 입력해 주세요.`);
      periods.push({ weekday, period_kind: 'break', starts_at: day.breakStart, ends_at: day.breakEnd,
        crosses_midnight: day.breakEnd < day.breakStart });
    }
  });
  return periods;
}

export function CrmStoreSettings({ store, previewOnly = false, onStoreNameChange }: { store: StoreAccess | null; previewOnly?: boolean; onStoreNameChange?: (name: string) => void }) {
  const [active, setActive] = React.useState<Step>(() => {
    const requested = new URLSearchParams(window.location.search).get('step');
    return previewOnly && (requested === '1B' || requested === '1E') ? requested : '1A';
  });
  const [loading, setLoading] = React.useState(!previewOnly);
  const [busy, setBusy] = React.useState(false);
  const [error, setError] = React.useState('');
  const [notice, setNotice] = React.useState('');
  const [settings, setSettings] = React.useState<StoreSettings | null>(null);
  const [name, setName] = React.useState(store?.name ?? '');
  const [address, setAddress] = React.useState('');
  const [timezone, setTimezone] = React.useState('Asia/Seoul');
  const [tables, setTables] = React.useState<DraftTable[]>([]);
  const [plan, setPlan] = React.useState<FloorPlan | null>(null);
  const [canvasWidth, setCanvasWidth] = React.useState(800);
  const [canvasHeight, setCanvasHeight] = React.useState(500);
  const [menus, setMenus] = React.useState<MenuRow[]>([]);
  const [week, setWeek] = React.useState<Day[]>(() => Array.from({ length: 7 }, () => blankDay()));
  const [weekUnsupported, setWeekUnsupported] = React.useState(false);
  const [exceptions, setExceptions] = React.useState<ExceptionRow[]>([]);
  const [policy, setPolicy] = React.useState<PolicyDraft>(blankPolicy);
  const [policyState, setPolicyState] = React.useState<StorePolicyState | null>(null);
  const [readiness, setReadiness] = React.useState<StorePublicationReadiness | null>(null);
  const [policyReviewOpen, setPolicyReviewOpen] = React.useState(false);
  const [policyConfirmed, setPolicyConfirmed] = React.useState(false);
  const policyAttempt = React.useRef<{ fingerprint: string; key: string } | null>(null);
  const nextTableId = React.useRef(1);
  const base = store ? `/stores/${encodeURIComponent(store.store_id)}` : '';
  const policyTimezone = settings?.timezone || 'Asia/Seoul';

  React.useEffect(() => {
    setPolicy(blankPolicy()); setPolicyState(null); setReadiness(null); setPolicyReviewOpen(false);
    policyAttempt.current = null;
  }, [store?.store_id]);

  const reload = React.useCallback(async () => {
    if (!store || previewOnly) return;
    const [info, resources, plans, menu, hours, policies, publication] = await Promise.all([
      settingsRequest<StoreSettings>(`${base}/settings`),
      settingsRequest<StoreTable[]>(`${base}/settings/tables`),
      settingsRequest<FloorPlan[]>(`${base}/settings/floor-plans`),
      settingsRequest<StoreMenu[]>(`${base}/settings/menu`),
      settingsRequest<StoreHours>(`${base}/settings/hours`),
      settingsRequest<StorePolicyState>(`${base}/settings/policies`),
      settingsRequest<StorePublicationReadiness>(`${base}/settings/publication-readiness`),
    ]);
    const currentPlan = plans.find((item) => item.status === 'draft')
      ?? plans.find((item) => item.status === 'published' && item.effective_to === null)
      ?? plans[0] ?? null;
    const placements = new Map(currentPlan?.placements.map((item) => [item.table_id, item]));
    setSettings(info); setName(info.name); setAddress(info.address); setTimezone(info.timezone);
    setPolicyState(policies); setReadiness(publication);
    onStoreNameChange?.(info.name);
    setPlan(currentPlan); setCanvasWidth(currentPlan?.canvas_width ?? 800); setCanvasHeight(currentPlan?.canvas_height ?? 500);
    setTables(resources.map((item, index) => {
      const placement = placements.get(item.table_id);
      return { id: index + 1, tableId: item.table_id, name: item.label,
        minimum: String(item.min_capacity), maximum: String(item.max_capacity),
        status: item.is_active ? 'active' : 'inactive',
        x: placement ? Number(placement.x) : null, y: placement ? Number(placement.y) : null,
        width: placement ? Number(placement.width) : 100,
        height: placement ? Number(placement.height) : 70 };
    }));
    nextTableId.current = resources.length + 1;
    setMenus(menu.map((item) => ({ ...item, localId: item.menu_item_id })));
    const schedule = weekFromServer(hours.periods);
    setWeek(schedule.week); setWeekUnsupported(schedule.unsupported);
    setExceptions(hours.exceptions.map((item: HoursException) => ({
      localId: item.service_date, saved: true, date: item.service_date,
      is_closed: item.is_closed, starts_at: shortTime(item.starts_at),
      ends_at: shortTime(item.ends_at), note: item.note ?? '',
    })));
  }, [base, previewOnly, store, onStoreNameChange]);

  React.useEffect(() => {
    if (previewOnly) { setLoading(false); return; }
    setLoading(true); setError('');
    void reload().catch((cause) => setError(cause instanceof Error ? cause.message : '설정을 불러오지 못했습니다.'))
      .finally(() => setLoading(false));
  }, [reload, previewOnly]);

  const perform = async (action: () => Promise<unknown>, success: string) => {
    setBusy(true); setError(''); setNotice('');
    try { await action(); await reload(); setNotice(success); }
    catch (cause) { setError(cause instanceof Error ? cause.message : '요청을 처리하지 못했습니다.'); }
    finally { setBusy(false); }
  };

  const saveBasic = () => void perform(async () => {
    if (!name.trim() || !address.trim() || !timezone.trim()) throw new Error('매장명·주소·시간대를 입력해 주세요.');
    await settingsRequest(`${base}/settings`, { method: 'PATCH', body: JSON.stringify({ name: name.trim(), address: address.trim(), timezone }) });
  }, '기본 정보를 저장했습니다.');

  const saveTable = (table: DraftTable) => void perform(async () => {
    const min_capacity = Number(table.minimum), max_capacity = Number(table.maximum);
    if (!table.name.trim() || !Number.isInteger(min_capacity) || !Number.isInteger(max_capacity)
        || min_capacity < 1 || max_capacity < min_capacity || !table.status) throw new Error('테이블 이름·인원·사용 상태를 확인해 주세요.');
    if (table.tableId) {
      await settingsRequest(`${base}/settings/tables/${encodeURIComponent(table.tableId)}`, { method: 'PATCH',
        body: JSON.stringify({ label: table.name.trim(), min_capacity, max_capacity, is_active: table.status === 'active' }) });
    } else {
      const created = await settingsRequest<StoreTable>(`${base}/settings/tables`, { method: 'POST',
        body: JSON.stringify({ label: table.name.trim(), min_capacity, max_capacity }) });
      if (table.status === 'inactive') await settingsRequest(`${base}/settings/tables/${created.table_id}`, {
        method: 'PATCH', body: JSON.stringify({ is_active: false }),
      });
    }
  }, '테이블을 저장했습니다. 배치도 초안을 저장해 위치를 반영하세요.');

  const savePlan = () => void perform(async () => {
    const placed = tables.filter((table) => table.x !== null && table.y !== null);
    if (!placed.length) throw new Error('배치할 테이블이 없습니다.');
    if (placed.some((table) => !table.tableId || table.status !== 'active')) throw new Error('배치한 테이블을 먼저 사용 상태로 저장해 주세요.');
    let draft = plan?.status === 'draft' ? plan : null;
    if (!draft) draft = await settingsRequest<FloorPlan>(`${base}/settings/floor-plans/drafts`, {
      method: 'POST', body: JSON.stringify({ canvas_width: canvasWidth, canvas_height: canvasHeight }),
    });
    await settingsRequest(`${base}/settings/floor-plans/${draft.floor_plan_id}/placements`, { method: 'PUT',
      body: JSON.stringify({ placements: placed.map((table) => ({ table_id: table.tableId, x: table.x, y: table.y,
        width: table.width, height: table.height, rotation: 0, shape_code: 'rectangle' })) }),
    });
  }, '배치도 초안을 저장했습니다. POS 반영에는 발행이 필요합니다.');

  const publishPlan = () => void perform(async () => {
    if (!plan || plan.status !== 'draft') throw new Error('먼저 배치도 초안을 저장해 주세요.');
    await settingsRequest(`${base}/settings/floor-plans/${plan.floor_plan_id}/publish`, { method: 'POST' });
    const posTables = await settingsRequest<{ table_id: string }[]>(`${base}/visits/tables`);
    if (!plan.placements.every((item) => posTables.some((table) => table.table_id === item.table_id))) {
      throw new Error('발행은 완료됐지만 POS 조회 결과를 확인하지 못했습니다. 다시 조회해 주세요.');
    }
  }, '배치도를 발행했고 POS 테이블 조회도 확인했습니다.');

  const changeMenu = (localId: string, change: Partial<MenuRow>) => setMenus((rows) => rows.map((row) => row.localId === localId ? { ...row, ...change } : row));
  const saveMenu = (item: MenuRow) => void perform(async () => {
    if (!item.name.trim() || !Number.isFinite(Number(item.current_price)) || Number(item.current_price) <= 0) throw new Error('메뉴명과 0보다 큰 가격을 입력해 주세요.');
    const payload = { name: item.name.trim(), description: item.description || null, current_price: item.current_price,
      currency: item.currency, image_asset_id: item.image_asset_id };
    if (item.menu_item_id) {
      await settingsRequest(`${base}/settings/menu/${encodeURIComponent(item.menu_item_id)}`, {
        method: 'PATCH', body: JSON.stringify({ ...payload, is_active: item.is_active }),
      });
    } else {
      const created = await settingsRequest<StoreMenu>(`${base}/settings/menu`, { method: 'POST', body: JSON.stringify(payload) });
      if (!item.is_active) await settingsRequest(`${base}/settings/menu/${created.menu_item_id}`, {
        method: 'PATCH', body: JSON.stringify({ is_active: false }),
      });
    }
  }, '메뉴를 저장했습니다. 활성 메뉴는 POS 조회에 반영됩니다.');

  const deleteMenu = (item: MenuRow) => {
    if (!item.menu_item_id) { setMenus((rows) => rows.filter((row) => row.localId !== item.localId)); return; }
    if (!window.confirm(`${item.name} 메뉴를 영구 삭제할까요? 과거 주문 기록은 유지됩니다.`)) return;
    void perform(() => settingsRequest(`${base}/settings/menu/${encodeURIComponent(item.menu_item_id)}`, { method: 'DELETE' }), '메뉴를 영구 삭제했습니다.');
  };

  const uploadImage = (item: MenuRow, file: File | undefined) => {
    if (!store || !file) return;
    setBusy(true); setError('');
    void uploadMenuImage(store.store_id, file)
      .then((result) => { changeMenu(item.localId, { image_asset_id: result.asset_id, image_url: result.preview_url }); setNotice('이미지가 업로드됐습니다. 메뉴 저장을 눌러 연결하세요.'); })
      .catch((cause) => setError(cause instanceof Error ? cause.message : '이미지 업로드 실패'))
      .finally(() => setBusy(false));
  };

  const changeDay = (index: number, change: Partial<Day>) => setWeek((rows) => rows.map((row, i) => i === index ? { ...row, ...change } : row));
  const saveWeek = () => void perform(async () => {
    if (weekUnsupported) throw new Error('한 요일에 여러 영업/브레이크 구간이 있습니다. 이 화면에서는 덮어쓰지 않습니다.');
    await settingsRequest(`${base}/settings/hours`, { method: 'PUT', body: JSON.stringify({ periods: buildWeekly(week) }) });
  }, '주간 영업시간을 저장했습니다. 새 예약·웨이팅 가능 시간에 반영됩니다.');

  const changeException = (localId: string, change: Partial<ExceptionRow>) => setExceptions((rows) => rows.map((row) => row.localId === localId ? { ...row, ...change } : row));
  const saveException = (item: ExceptionRow) => void perform(async () => {
    if (!/^\d{4}-\d{2}-\d{2}$/.test(item.date)) throw new Error('날짜를 선택해 주세요.');
    if (exceptions.some((row) => row.localId !== item.localId && row.date === item.date)) throw new Error('같은 날짜의 예외가 이미 있습니다.');
    if (!item.is_closed && (!item.starts_at || !item.ends_at)) throw new Error('특별 영업의 시작·종료 시각을 입력해 주세요.');
    await settingsRequest(`${base}/settings/hours/exceptions/${item.date}`, { method: 'PUT', body: JSON.stringify({
      is_closed: item.is_closed, starts_at: item.is_closed ? null : item.starts_at,
      ends_at: item.is_closed ? null : item.ends_at, note: item.note || null,
    }) });
  }, '날짜별 영업 예외를 저장했습니다.');
  const deleteException = (item: ExceptionRow) => {
    if (!item.saved) { setExceptions((rows) => rows.filter((row) => row.localId !== item.localId)); return; }
    void perform(() => settingsRequest(`${base}/settings/hours/exceptions/${item.date}`, { method: 'DELETE' }), '날짜 예외를 삭제해 주간 일정으로 되돌렸습니다.');
  };

  const publishPolicy = async () => {
    if (!store || previewOnly || busy || !policyComplete(policy)) return;
    setBusy(true); setError(''); setNotice('');
    try {
      const effectiveFrom = policy.activation === 'scheduled' ? zonedWallTimeToIso(policy.effective_from, policyTimezone) : null;
      if (effectiveFrom && Date.parse(effectiveFrom) <= Date.now()) throw new Error('미래 적용 시각을 선택해 주세요.');
      const payload = {
        activation: policy.activation,
        ...(effectiveFrom ? { effective_from: effectiveFrom } : {}),
        reservation_enabled: policy.reservation_enabled === 'enabled',
        waitlist_enabled: policy.waitlist_enabled === 'enabled',
        confirmation_mode: 'instant', booking_unit: 'table',
        slot_minutes: policy.reservation_enabled === 'enabled' ? Number(policy.slot_minutes) : null,
        occupancy_minutes: policy.reservation_enabled === 'enabled' ? Number(policy.occupancy_minutes) : null,
        no_show_grace_minutes: policy.reservation_enabled === 'enabled' ? Number(policy.no_show_grace_minutes) : null,
        waitlist_call_grace_minutes: policy.waitlist_enabled === 'enabled' ? Number(policy.waitlist_call_grace_minutes) : null,
      };
      const fingerprint = JSON.stringify(payload);
      const key = policyAttempt.current?.fingerprint === fingerprint ? policyAttempt.current.key : crypto.randomUUID();
      policyAttempt.current = { fingerprint, key };
      const result = await settingsRequest<StorePolicyState>(`${base}/settings/policies`, { method: 'POST', body: JSON.stringify({ ...payload, request_key: key }) });
      setPolicyState(result);
      await reload();
      policyAttempt.current = null;
      setPolicy(blankPolicy()); setPolicyReviewOpen(false); setPolicyConfirmed(false);
      setNotice(payload.activation === 'now' ? '새 정책이 적용됐습니다.' : '새 정책이 예정 시각에 적용됩니다.');
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : '정책을 발행하지 못했습니다.');
    } finally { setBusy(false); }
  };

  const publishStore = async () => {
    if (!store || previewOnly || busy || settings?.role_code !== 'owner' || !readiness?.ready || readiness.is_published) return;
    if (!window.confirm(`${settings.name} 매장을 고객 검색에 공개할까요?`)) return;
    setBusy(true); setError(''); setNotice('');
    try {
      const result = await settingsRequest<StorePublicationReadiness>(`${base}/settings/publication`, { method: 'POST' });
      setReadiness(result);
      await reload();
      setNotice('매장을 공개했습니다. 이제 고객이 매장명이나 메뉴명으로 검색할 수 있습니다.');
    } catch (cause) {
      await reload().catch(() => undefined);
      setError(cause instanceof Error ? cause.message : '매장을 공개하지 못했습니다.');
    } finally { setBusy(false); }
  };

  return <Stack spacing={2}>
    {previewOnly && <Alert severity="warning">개발 미리보기입니다. 로그인한 매장이 없어 저장은 비활성화됩니다.</Alert>}
    {loading && <Alert severity="info">매장 설정을 불러오는 중입니다…</Alert>}
    {error && <Alert severity="error" onClose={() => setError('')}>{error}</Alert>}
    {notice && <Alert severity="success" onClose={() => setNotice('')}>{notice}</Alert>}
    <Card><CardContent>
      <Stack direction={{ xs: 'column', sm: 'row' }} justifyContent="space-between" gap={1}>
        <Box><Typography variant="h6" fontWeight={900}>매장 설정 진행</Typography><Typography variant="body2" color="text.secondary">{settings ? `${settings.name} · ${settings.is_published ? '고객 공개' : '고객 비공개'}` : store?.name ?? '매장 정보 없음'}</Typography></Box>
        <Stack direction="row" spacing={1} alignItems="center" flexWrap="wrap" useFlexGap>
          <Button variant="outlined" disabled={!store || busy || previewOnly} onClick={() => void reload().catch((cause) => setError(String(cause)))}>서버에서 다시 조회</Button>
          {readiness?.is_published ? <Chip color="success" label="고객에게 공개 중" /> : <Button variant="contained" disabled={!readiness?.ready || settings?.role_code !== 'owner' || busy || loading || previewOnly || !store} onClick={() => void publishStore()}>매장 공개</Button>}
        </Stack>
      </Stack>
      {readiness && !readiness.is_published && <Typography variant="body2" color="text.secondary" sx={{ mt: 1 }}>{readiness.ready ? '공개 준비 완료 · 점주가 매장 공개 버튼을 누르면 고객 검색에 표시됩니다.' : `공개 전 필수 설정 ${readiness.missing.length}개 미완료 · 1F 공개 준비에서 확인하세요.`}</Typography>}
      <Stack direction={{ xs: 'column', sm: 'row' }} spacing={1} sx={{ mt: 2 }}>
        {stepInfo.map((step) => <Button key={step.id} onClick={() => setActive(step.id)} variant={active === step.id ? 'contained' : 'outlined'} sx={{ flex: 1, justifyContent: 'flex-start', textAlign: 'left' }}>
          <Box><Typography fontWeight={800}>{step.id}　{step.title}</Typography><Typography variant="caption">{step.summary}</Typography></Box>
        </Button>)}
      </Stack>
      {settings && <Stack direction="row" flexWrap="wrap" gap={1} sx={{ mt: 2 }}>
        {Object.entries(settings.setup_progress).map(([key, done]) => <Chip key={key} size="small" color={done ? 'success' : 'default'} label={`${key}: ${done ? '저장됨' : '미설정'}`} />)}
      </Stack>}
    </CardContent></Card>

    {active === '1A' && <Card><CardContent><Stack spacing={2}>
      <Typography variant="h6" fontWeight={900}>1A 기본 정보</Typography><Divider />
      <TextField label="매장 이름" value={name} onChange={(event) => setName(event.target.value)} size="small" fullWidth />
      <TextField label="주소" value={address} onChange={(event) => setAddress(event.target.value)} size="small" fullWidth />
      <TextField label="시간대" value={timezone} onChange={(event) => setTimezone(event.target.value)} size="small" fullWidth helperText="현재 예약·웨이팅이 있으면 시간대 변경이 거부될 수 있습니다." />
      <Alert severity="info">신규 매장은 비공개입니다. 이 저장 버튼으로 고객 공개 상태는 바뀌지 않습니다.</Alert>
      <Box><Button variant="contained" disabled={busy || loading || !store || previewOnly} onClick={saveBasic}>기본 정보 저장</Button></Box>
    </Stack></CardContent></Card>}

    {active === '1B' && <FreeFloorPlanDraft tables={tables} setTables={setTables} onAdd={() => {
      setTables((rows) => [...rows, { id: nextTableId.current++, name: '', minimum: '1', maximum: '4', status: 'active', x: null, y: null, width: 100, height: 70 }]);
    }} onSaveTable={saveTable} onSaveDraft={savePlan} onPublish={publishPlan} busy={busy || loading}
      planStatus={plan?.status ?? 'none'} previewOnly={previewOnly || !store}
      canvasWidth={canvasWidth} canvasHeight={canvasHeight} />}

    {active === '1C' && <Card><CardContent><Stack spacing={2}>
      <Stack direction={{ xs: 'column', sm: 'row' }} justifyContent="space-between" gap={1}><Box><Typography variant="h6" fontWeight={900}>1C 메뉴·가격·이미지</Typography><Typography variant="body2" color="text.secondary">저장한 활성 메뉴는 같은 매장의 POS 목록에 반영됩니다.</Typography></Box><Button variant="outlined" onClick={() => setMenus((rows) => [...rows, newMenuRow()])}>＋ 메뉴 추가</Button></Stack>
      {menus.length === 0 && <Paper variant="outlined" sx={{ p: 3, textAlign: 'center' }}>등록된 메뉴가 없습니다.</Paper>}
      {menus.map((item) => <Paper key={item.localId} variant="outlined" sx={{ p: 2 }}><Stack spacing={1.5}>
        <Stack direction={{ xs: 'column', md: 'row' }} spacing={1}>
          <TextField label="메뉴명" size="small" value={item.name} onChange={(event) => changeMenu(item.localId, { name: event.target.value })} sx={{ flex: 2 }} />
          <TextField label="가격" type="number" size="small" value={item.current_price} onChange={(event) => changeMenu(item.localId, { current_price: event.target.value })} inputProps={{ min: 0.01, step: 0.01 }} sx={{ flex: 1 }} />
          <TextField label="통화" size="small" value={item.currency} onChange={(event) => changeMenu(item.localId, { currency: event.target.value.toUpperCase() })} sx={{ width: 100 }} />
          <TextField select label="판매 상태" size="small" value={item.is_active ? 'active' : 'inactive'} onChange={(event) => changeMenu(item.localId, { is_active: event.target.value === 'active' })} sx={{ minWidth: 120 }}><MenuItem value="active">판매</MenuItem><MenuItem value="inactive">판매 중지</MenuItem></TextField>
        </Stack>
        <TextField label="메뉴 설명" size="small" value={item.description ?? ''} onChange={(event) => changeMenu(item.localId, { description: event.target.value })} fullWidth />
        <Stack direction="row" spacing={1} alignItems="center" flexWrap="wrap" useFlexGap>
          {item.image_url && <Box component="img" src={`/api${item.image_url}`} alt={`${item.name || '메뉴'} 이미지`} sx={{ width: 72, height: 72, objectFit: 'cover', borderRadius: 1 }} />}
          <Button variant="outlined" component="label" disabled={busy || previewOnly || !store}>이미지 업로드<input hidden type="file" accept="image/jpeg,image/png,image/webp" onChange={(event) => uploadImage(item, event.target.files?.[0])} /></Button>
          {item.image_asset_id && <Button variant="text" onClick={() => changeMenu(item.localId, { image_asset_id: null, image_url: null })}>이미지 연결 해제</Button>}
          <Button variant="contained" disabled={busy || previewOnly || !store} onClick={() => saveMenu(item)}>{item.menu_item_id ? '메뉴 수정 저장' : '메뉴 등록'}</Button>
          <Button color="error" disabled={busy || previewOnly || !store} onClick={() => deleteMenu(item)}>{item.menu_item_id ? '영구 삭제' : '입력 취소'}</Button>
        </Stack>
      </Stack></Paper>)}
    </Stack></CardContent></Card>}

    {active === '1D' && <Stack spacing={2}>
      <Card><CardContent><Stack spacing={1.5}>
        <Box><Typography variant="h6" fontWeight={900}>1D 주간 영업시간</Typography><Typography variant="body2" color="text.secondary">매장 시간대의 현지 시각입니다. 저장 후 새 예약·웨이팅 가능 시간에 반영됩니다.</Typography></Box>
        {weekUnsupported && <Alert severity="warning">기존 설정에 한 요일의 복수 영업·브레이크 구간이 있습니다. 이 화면에서 저장하면 일부 구간이 사라질 수 있어 저장을 막았습니다.</Alert>}
        <Divider />
        {week.map((day, index) => <Paper key={weekdays[index]} variant="outlined" sx={{ p: 1.5 }}><Stack spacing={1}>
          <Stack direction={{ xs: 'column', sm: 'row' }} spacing={1} alignItems={{ sm: 'center' }}>
            <Typography fontWeight={800} sx={{ minWidth: 75 }}>{weekdays[index]}</Typography>
            <TextField select size="small" label="운영 상태" value={day.mode} onChange={(event) => changeDay(index, { mode: event.target.value as Day['mode'] })} sx={{ minWidth: 150 }}><MenuItem value="unset">미설정</MenuItem><MenuItem value="open">영업</MenuItem><MenuItem value="closed">휴무</MenuItem></TextField>
          </Stack>
          {day.mode === 'open' && <Stack direction={{ xs: 'column', md: 'row' }} spacing={1}>
            {([['영업 시작', 'open'], ['영업 종료', 'close'], ['브레이크 시작', 'breakStart'], ['브레이크 종료', 'breakEnd']] as const).map(([label, field]) => <TextField key={field} type="time" size="small" label={label} value={day[field]} onChange={(event) => changeDay(index, { [field]: event.target.value })} InputLabelProps={{ shrink: true }} sx={{ flex: 1 }} />)}
            <Button variant={day.overnight ? 'contained' : 'outlined'} onClick={() => changeDay(index, { overnight: !day.overnight })}>{day.overnight ? '다음 날 종료' : '자정 넘김'}</Button>
          </Stack>}
        </Stack></Paper>)}
        <Box><Button variant="contained" disabled={busy || loading || previewOnly || !store || weekUnsupported} onClick={saveWeek}>주간 영업시간 저장</Button></Box>
      </Stack></CardContent></Card>
      <Card><CardContent><Stack spacing={1.5}>
        <Stack direction={{ xs: 'column', sm: 'row' }} justifyContent="space-between" gap={1}><Box><Typography variant="h6" fontWeight={900}>날짜별 휴무·특별 영업</Typography><Typography variant="body2" color="text.secondary">해당 영업 시작일의 정규 일정 전체를 대체합니다. 특별 영업은 한 구간만 지원합니다.</Typography></Box><Button variant="outlined" onClick={() => setExceptions((rows) => [...rows, newExceptionRow()])}>＋ 날짜 예외 추가</Button></Stack>
        {exceptions.length === 0 && <Paper variant="outlined" sx={{ p: 3, textAlign: 'center' }}>등록된 날짜 예외가 없습니다.</Paper>}
        {exceptions.map((item) => <Paper key={item.localId} variant="outlined" sx={{ p: 1.5 }}><Stack spacing={1}>
          <Stack direction={{ xs: 'column', md: 'row' }} spacing={1} alignItems={{ md: 'center' }}>
            <TextField type="date" label="날짜" size="small" value={item.date} disabled={item.saved} onChange={(event) => changeException(item.localId, { date: event.target.value })} InputLabelProps={{ shrink: true }} sx={{ minWidth: 170 }} />
            <TextField select label="예외" size="small" value={item.is_closed ? 'closed' : 'special'} onChange={(event) => changeException(item.localId, { is_closed: event.target.value === 'closed' })} sx={{ minWidth: 140 }}><MenuItem value="closed">휴무</MenuItem><MenuItem value="special">특별 영업</MenuItem></TextField>
            {!item.is_closed && <><TextField type="time" label="영업 시작" size="small" value={item.starts_at} onChange={(event) => changeException(item.localId, { starts_at: event.target.value })} InputLabelProps={{ shrink: true }} /><TextField type="time" label="영업 종료" size="small" value={item.ends_at} onChange={(event) => changeException(item.localId, { ends_at: event.target.value })} InputLabelProps={{ shrink: true }} /></>}
            <TextField label="메모" size="small" value={item.note} onChange={(event) => changeException(item.localId, { note: event.target.value })} sx={{ flex: 1 }} />
          </Stack>
          <Stack direction="row" spacing={1}><Button variant="contained" disabled={busy || previewOnly || !store} onClick={() => saveException(item)}>예외 저장</Button><Button color="error" disabled={busy || previewOnly || !store} onClick={() => deleteException(item)}>{item.saved ? '예외 삭제' : '입력 취소'}</Button></Stack>
        </Stack></Paper>)}
      </Stack></CardContent></Card>
    </Stack>}

    {active === '1E' && <Stack spacing={2.5}>
      <Paper elevation={0} sx={{ p: { xs: 2, sm: 2.5 }, borderRadius: 3, border: '1px solid #dcebe3', background: 'linear-gradient(120deg, #edf7f1 0%, #f8fbf9 72%)' }}>
        <Stack direction={{ xs: 'column', sm: 'row' }} alignItems={{ sm: 'center' }} justifyContent="space-between" spacing={1.5}>
          <Stack direction="row" spacing={1.5} alignItems="center">
            <Box sx={{ width: 48, height: 48, borderRadius: 2.5, bgcolor: '#275f4f', color: '#fff', display: 'grid', placeItems: 'center', fontWeight: 900, fontSize: 18, flexShrink: 0 }}>1E</Box>
            <Box><Typography variant="h5" fontWeight={900} letterSpacing="-.04em">예약·웨이팅 정책</Typography><Typography variant="body2" color="text.secondary" sx={{ mt: .4 }}>매장 운영 방식에 맞게 예약 간격과 입장 기준을 설정해요.</Typography></Box>
          </Stack>
          <Chip label={policyState?.current_policy ? `적용 중 · 버전 ${policyState.current_policy.version}` : '현재 정책 없음'} size="small" sx={{ bgcolor: '#fff', color: '#55645d', fontWeight: 700, alignSelf: { xs: 'flex-start', sm: 'center' } }} />
        </Stack>
      </Paper>
      {policyState?.current_policy && <Alert severity="success" sx={{ borderRadius: 2 }}>현재 버전 {policyState.current_policy.version} · 예약 {policyState.current_policy.reservation_enabled ? '사용' : '중지'} · 웨이팅 {policyState.current_policy.waitlist_enabled ? '사용' : '중지'} · {policyTimeText(policyState.current_policy.effective_from, policyTimezone)}부터 적용 중</Alert>}
      {policyState?.pending_policy && <Alert severity="warning" sx={{ borderRadius: 2 }}>버전 {policyState.pending_policy.version}이 {policyTimeText(policyState.pending_policy.effective_from, policyTimezone)}에 적용될 예정입니다. 적용 전에는 새 버전을 발행할 수 없습니다.{!policyState.current_policy && ' 현재 적용 중인 정책이 없어 매장 공개 준비는 아직 완료되지 않습니다.'}</Alert>}
      {!policyState?.current_policy && !policyState?.pending_policy && <Alert severity="info" sx={{ borderRadius: 2 }}>현재 적용 중인 정책이 없습니다. 운영 기준을 선택한 뒤 새 버전을 발행해 주세요.</Alert>}

      <Box sx={{ display: 'grid', gridTemplateColumns: { xs: '1fr', lg: '1fr 1fr' }, gap: 2 }}>
        <Card variant="outlined" sx={{ borderRadius: 3, borderColor: '#e2e8e4', boxShadow: '0 3px 12px #20352b0a' }}><CardContent sx={{ p: { xs: 2, sm: 2.5 }, '&:last-child': { pb: { xs: 2, sm: 2.5 } } }}><Stack spacing={2}>
          <Stack direction="row" spacing={1.25} alignItems="center"><Box sx={{ width: 36, height: 36, borderRadius: 2, bgcolor: '#e9f4ee', color: '#275f4f', display: 'grid', placeItems: 'center', fontWeight: 900 }}>01</Box><Box><Typography variant="h6" fontWeight={900}>예약 운영</Typography><Typography variant="caption" color="text.secondary">예약 접수와 좌석 운영 기준</Typography></Box></Stack>
          <TextField select label="예약" value={policy.reservation_enabled} onChange={(event) => setPolicy((value) => ({ ...value, reservation_enabled: event.target.value as PolicyDraft['reservation_enabled'] }))} size="small" fullWidth>
            <MenuItem value="">선택해 주세요</MenuItem><MenuItem value="enabled">사용</MenuItem><MenuItem value="disabled">사용 안 함</MenuItem>
          </TextField>
          <Box sx={{ display: 'grid', gridTemplateColumns: { xs: '1fr', sm: '1fr 1fr' }, gap: 1.5 }}>
            <TextField select label="예약 간격" value={policy.slot_minutes} onChange={(event) => setPolicy((value) => ({ ...value, slot_minutes: event.target.value }))} size="small" fullWidth disabled={policy.reservation_enabled !== 'enabled'} helperText="고객이 선택할 시작 시간 간격">
              <MenuItem value="">간격 선택</MenuItem>{minuteChoices(policyMinuteOptions.reservationInterval, policy.slot_minutes).map((minutes) => <MenuItem key={minutes} value={String(minutes)}>{minutes}분</MenuItem>)}
            </TextField>
            <TextField select label="예상 체류시간" value={policy.occupancy_minutes} onChange={(event) => setPolicy((value) => ({ ...value, occupancy_minutes: event.target.value }))} size="small" fullWidth disabled={policy.reservation_enabled !== 'enabled'} helperText="좌석 점유 계산 기준">
              <MenuItem value="">체류시간 선택</MenuItem>{minuteChoices(policyMinuteOptions.occupancyDuration, policy.occupancy_minutes).map((minutes) => <MenuItem key={minutes} value={String(minutes)}>{minutes}분</MenuItem>)}
            </TextField>
          </Box>
          <TextField select label="예약 입장 유예시간" value={policy.no_show_grace_minutes} onChange={(event) => setPolicy((value) => ({ ...value, no_show_grace_minutes: event.target.value }))} size="small" fullWidth disabled={policy.reservation_enabled !== 'enabled'} helperText="유예 만료와 노쇼 확정은 별도 처리됩니다.">
            <MenuItem value="">유예시간 선택</MenuItem>{minuteChoices(policyMinuteOptions.reservationGrace, policy.no_show_grace_minutes).map((minutes) => <MenuItem key={minutes} value={String(minutes)}>{minutes}분</MenuItem>)}
          </TextField>
        </Stack></CardContent></Card>

        <Card variant="outlined" sx={{ borderRadius: 3, borderColor: '#e2e8e4', boxShadow: '0 3px 12px #20352b0a' }}><CardContent sx={{ p: { xs: 2, sm: 2.5 }, '&:last-child': { pb: { xs: 2, sm: 2.5 } } }}><Stack spacing={2}>
          <Stack direction="row" spacing={1.25} alignItems="center"><Box sx={{ width: 36, height: 36, borderRadius: 2, bgcolor: '#edf1fb', color: '#465d94', display: 'grid', placeItems: 'center', fontWeight: 900 }}>02</Box><Box><Typography variant="h6" fontWeight={900}>웨이팅 운영</Typography><Typography variant="caption" color="text.secondary">현장 대기와 호출 후 응답 기준</Typography></Box></Stack>
          <TextField select label="웨이팅" value={policy.waitlist_enabled} onChange={(event) => setPolicy((value) => ({ ...value, waitlist_enabled: event.target.value as PolicyDraft['waitlist_enabled'] }))} size="small" fullWidth>
            <MenuItem value="">선택해 주세요</MenuItem><MenuItem value="enabled">사용</MenuItem><MenuItem value="disabled">사용 안 함</MenuItem>
          </TextField>
          <TextField select label="호출 후 입장 유예시간" value={policy.waitlist_call_grace_minutes} onChange={(event) => setPolicy((value) => ({ ...value, waitlist_call_grace_minutes: event.target.value }))} size="small" fullWidth disabled={policy.waitlist_enabled !== 'enabled'} helperText="호출 후 고객 응답을 기다리는 시간">
            <MenuItem value="">유예시간 선택</MenuItem>{minuteChoices(policyMinuteOptions.waitlistCallGrace, policy.waitlist_call_grace_minutes).map((minutes) => <MenuItem key={minutes} value={String(minutes)}>{minutes}분</MenuItem>)}
          </TextField>
          <Paper variant="outlined" sx={{ p: 1.5, borderRadius: 2, bgcolor: '#f8f9fc', borderColor: '#e8ebf4' }}>
            <Typography variant="body2" fontWeight={800} sx={{ mb: .5 }}>호출 만료 안내</Typography><Typography variant="caption" color="text.secondary">호출 유예가 지나도 자동으로 노쇼 처리하지 않으며, 직원이 상태를 확인합니다.</Typography>
          </Paper>
        </Stack></CardContent></Card>
      </Box>

      <Card variant="outlined" sx={{ borderRadius: 3, borderColor: '#e2e8e4', boxShadow: '0 3px 12px #20352b0a' }}><CardContent sx={{ p: { xs: 2, sm: 2.5 }, '&:last-child': { pb: { xs: 2, sm: 2.5 } } }}><Stack spacing={2}>
        <Box><Typography variant="h6" fontWeight={900}>새 정책 적용</Typography><Typography variant="body2" color="text.secondary" sx={{ mt: .4 }}>적용 시각부터 신규 접수에 사용됩니다. 기존 예약은 예약 당시 정책을 유지합니다.</Typography></Box>
        {policyState?.current_policy && <Box><Button variant="outlined" disabled={busy || Boolean(policyState.pending_policy)} onClick={() => setPolicy(draftFromPolicy(policyState.current_policy!))}>현재 정책 값을 입력칸에 불러오기</Button></Box>}
        <TextField select label="적용 방식" size="small" value={policy.activation} onChange={(event) => setPolicy((value) => ({ ...value, activation: event.target.value as PolicyDraft['activation'] }))} sx={{ maxWidth: 240 }}><MenuItem value="now">즉시 적용</MenuItem><MenuItem value="scheduled">미래 시각에 적용</MenuItem></TextField>
        {policy.activation === 'scheduled' && <PolicyEffectiveDatePicker value={policy.effective_from} timezone={policyTimezone} onChange={(effective_from) => setPolicy((value) => ({ ...value, effective_from }))} />}
        <Alert severity="warning" sx={{ borderRadius: 2 }}>영업 종료만으로 예약을 노쇼 확정하거나 방문 처리하지 않습니다.</Alert>
        <Stack direction={{ xs: 'column', sm: 'row' }} justifyContent="space-between" alignItems={{ sm: 'center' }} gap={1.5}>
          <Stack spacing={.5}><Chip label={policyState?.current_policy ? `현재 정책 · 버전 ${policyState.current_policy.version}` : '현재 정책 없음'} size="small" variant="outlined" sx={{ alignSelf: 'flex-start', fontWeight: 700 }} /><Typography variant="caption" color="text.secondary">발행 후 서버의 정책 버전과 적용 시각을 다시 조회합니다.</Typography></Stack>
          <Button variant="contained" disabled={busy || loading || previewOnly || !store || Boolean(policyState?.pending_policy) || !policyComplete(policy)} onClick={() => { setPolicyConfirmed(false); setPolicyReviewOpen(true); }} sx={{ minHeight: 44, px: 2.5, borderRadius: 2, fontWeight: 800, boxShadow: '0 4px 10px #275f4f2b' }}>발행 내용 검토</Button>
        </Stack>
      </Stack></CardContent></Card>

      <Dialog open={policyReviewOpen} onClose={() => setPolicyReviewOpen(false)} fullWidth maxWidth="sm" PaperProps={{ sx: { borderRadius: 3, overflow: 'hidden' } }}>
        <DialogTitle sx={{ bgcolor: '#f1f7f3', fontWeight: 900 }}>새 정책 버전 발행 전 확인</DialogTitle>
        <DialogContent><Stack spacing={1.25} sx={{ pt: 2 }}>
          <Paper variant="outlined" sx={{ p: 2, borderRadius: 2, bgcolor: '#fbfcfb' }}><Typography variant="body2" fontWeight={700}>예약 {policy.reservation_enabled === 'enabled' ? `사용 · 간격 ${policy.slot_minutes}분 · 체류 ${policy.occupancy_minutes}분 · 입장 유예 ${policy.no_show_grace_minutes}분` : '사용 안 함'}</Typography><Typography variant="body2" fontWeight={700} sx={{ mt: 1 }}>웨이팅 {policy.waitlist_enabled === 'enabled' ? `사용 · 호출 유예 ${policy.waitlist_call_grace_minutes}분` : '사용 안 함'}</Typography><Typography variant="caption" color="text.secondary" sx={{ display: 'block', mt: 1 }}>적용 시각 · {policy.activation === 'now' ? '발행 즉시' : `${policy.effective_from.replace('T', ' ')} (${policyTimezone})`}</Typography></Paper>
          <Alert severity="info" sx={{ borderRadius: 2 }}>확인 후 새 정책 버전을 서버에 발행합니다. 기존 예약·웨이팅의 정책은 유지됩니다.</Alert>
          <Button variant={policyConfirmed ? 'contained' : 'outlined'} onClick={() => setPolicyConfirmed((value) => !value)} sx={{ justifyContent: 'flex-start', borderRadius: 2 }}>{policyConfirmed ? '✓ 기존 예약 정책 보존을 확인했습니다' : '기존 예약은 기존 정책으로 유지됨을 확인'}</Button>
        </Stack></DialogContent>
        <DialogActions sx={{ px: 3, pb: 2.5 }}><Button onClick={() => setPolicyReviewOpen(false)}>닫기</Button><Button variant="contained" disabled={!policyConfirmed || busy || previewOnly || !store || Boolean(policyState?.pending_policy)} onClick={() => void publishPolicy()}>정책 발행</Button></DialogActions>
      </Dialog>
    </Stack>}

    {active === '1F' && <Card><CardContent><Stack spacing={2}>
      <Box><Typography variant="h6" fontWeight={900}>1F 공개 준비 항목</Typography><Typography variant="body2" color="text.secondary">공개 버튼은 이 페이지 상단에 있습니다.</Typography></Box>
      {readiness ? <>
        <Alert severity={readiness.is_published ? 'success' : readiness.ready ? 'info' : 'warning'}>
          {readiness.is_published ? '현재 고객에게 공개 중입니다.' : readiness.ready ? '모든 필수 설정이 준비됐습니다. 공개 버튼을 누르면 고객 검색에 표시됩니다.' : '아직 공개할 수 없습니다. 아래 설정을 완료해 주세요.'}
        </Alert>
        <Stack direction={{ xs: 'column', sm: 'row' }} flexWrap="wrap" gap={1}>
          {readiness.checks.map((check) => <Chip key={check.key} color={check.complete ? 'success' : 'warning'} variant="outlined" label={`${check.step} ${readinessLabels[check.key] || check.key} · ${check.complete ? '완료' : '미완료'}`} />)}
        </Stack>
        {readiness.missing.length > 0 && <Typography variant="body2" color="text.secondary">필요한 설정: {readiness.missing.map((key) => readinessLabels[key] || key).join(', ')}</Typography>}
        <Button variant="outlined" disabled={busy || loading || previewOnly || !store} onClick={() => void reload().catch((cause) => setError(String(cause)))} sx={{ alignSelf: 'flex-start' }}>준비 상태 다시 확인</Button>
        {settings?.role_code !== 'owner' && <Typography variant="caption" color="text.secondary">매장 공개는 점주 계정만 할 수 있습니다.</Typography>}
      </> : <Alert severity="info">공개 준비 상태를 불러오는 중입니다.</Alert>}
    </Stack></CardContent></Card>}
  </Stack>;
}

function policyComplete(policy: PolicyDraft) {
  const positive = (value: string) => /^\d+$/.test(value) && Number(value) > 0;
  const nonNegative = (value: string) => /^\d+$/.test(value);
  return policy.reservation_enabled !== '' && policy.waitlist_enabled !== ''
    && (policy.reservation_enabled !== 'enabled' || (positive(policy.slot_minutes) && positive(policy.occupancy_minutes) && nonNegative(policy.no_show_grace_minutes)))
    && (policy.waitlist_enabled !== 'enabled' || nonNegative(policy.waitlist_call_grace_minutes))
    && (policy.activation === 'now' || Boolean(policy.effective_from));
}

function localDateKey(date: Date) {
  const pad = (value: number) => String(value).padStart(2, '0');
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`;
}

function PolicyEffectiveDatePicker({ value, timezone, onChange }: { value: string; timezone: string; onChange: (value: string) => void }) {
  const [open, setOpen] = React.useState(false);
  const [viewDate, setViewDate] = React.useState(() => new Date());
  const [draftDate, setDraftDate] = React.useState('');
  const [period, setPeriod] = React.useState<'오전' | '오후'>('오전');
  const [draftHour, setDraftHour] = React.useState('');
  const today = dateKeyInZone(new Date(), timezone);
  const firstDay = new Date(viewDate.getFullYear(), viewDate.getMonth(), 1);
  const offset = (firstDay.getDay() + 6) % 7;
  const days = Array.from({ length: 42 }, (_, index) => new Date(viewDate.getFullYear(), viewDate.getMonth(), index - offset + 1));
  const hour24 = draftHour ? (Number(draftHour) % 12) + (period === '오후' ? 12 : 0) : null;
  const selectedTime = hour24 === null ? '' : `${String(hour24).padStart(2, '0')}:00`;
  let selectedMoment: string | null = null;
  try { if (draftDate && selectedTime) selectedMoment = zonedWallTimeToIso(`${draftDate}T${selectedTime}`, timezone); } catch { /* Invalid local time during a DST jump. */ }
  const canApply = Boolean(selectedMoment && Date.parse(selectedMoment) > Date.now());
  const openPicker = () => {
    const nextDate = value.slice(0, 10) || today;
    const [year, month] = nextDate.split('-').map(Number);
    setViewDate(new Date(year, month - 1, 1));
    const currentHour = Number(value.slice(11, 13));
    setDraftDate(value.slice(0, 10));
    setPeriod(currentHour >= 12 ? '오후' : '오전');
    setDraftHour(value ? String(currentHour % 12 || 12) : '');
    setOpen(true);
  };
  const formattedValue = value ? `${value.replace('T', ' ')} (${timezone})` : '적용할 날짜와 시간을 선택해 주세요';
  return <>
    <Button variant="outlined" onClick={openPicker} sx={{ width: '100%', minHeight: 76, justifyContent: 'flex-start', textAlign: 'left', px: 2, py: 1.25, borderRadius: 2.5, borderColor: '#d5e2da', bgcolor: '#fbfdfb', color: 'text.primary', '&:hover': { borderColor: '#275f4f', bgcolor: '#f5faf6' } }}>
      <Box sx={{ width: 42, height: 42, mr: 1.5, borderRadius: 2, bgcolor: '#e9f4ee', color: '#275f4f', display: 'grid', placeItems: 'center', flexShrink: 0 }}><svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><rect x="3.5" y="5" width="17" height="16" rx="2"/><path d="M7.5 3v4M16.5 3v4M3.5 9.5h17"/></svg></Box>
      <Box sx={{ flex: 1, minWidth: 0 }}><Typography variant="caption" color="text.secondary" sx={{ display: 'block' }}>새 정책 적용 시각 · {timezone}</Typography><Typography fontWeight={800} sx={{ mt: .25, overflow: 'hidden', textOverflow: 'ellipsis' }}>{formattedValue}</Typography></Box>
      <Typography aria-hidden="true" sx={{ ml: 1, color: '#60746a', fontSize: 20 }}>›</Typography>
    </Button>
    <Dialog open={open} onClose={() => setOpen(false)} fullWidth maxWidth="xs" PaperProps={{ sx: { borderRadius: 3, overflow: 'hidden' } }}>
      <DialogTitle sx={{ bgcolor: '#275f4f', color: '#fff', py: 2 }}><Typography fontWeight={900}>적용 날짜와 시각</Typography><Typography variant="caption" sx={{ color: '#d9ebe1' }}>매장 시간대 · {timezone}</Typography></DialogTitle>
      <DialogContent sx={{ pt: 2.5 }}>
        <Stack direction="row" alignItems="center" justifyContent="space-between" sx={{ mb: 1.5 }}>
          <Button aria-label="이전 달" onClick={() => setViewDate((date) => new Date(date.getFullYear(), date.getMonth() - 1, 1))} sx={{ minWidth: 40, fontSize: 20 }}>‹</Button>
          <Typography fontWeight={900}>{viewDate.toLocaleDateString('ko-KR', { year: 'numeric', month: 'long' })}</Typography>
          <Button aria-label="다음 달" onClick={() => setViewDate((date) => new Date(date.getFullYear(), date.getMonth() + 1, 1))} sx={{ minWidth: 40, fontSize: 20 }}>›</Button>
        </Stack>
        <Box sx={{ display: 'grid', gridTemplateColumns: 'repeat(7, minmax(0, 1fr))', mb: .75 }}>{['월', '화', '수', '목', '금', '토', '일'].map((day) => <Typography key={day} variant="caption" align="center" color="text.secondary" fontWeight={800} sx={{ py: .75 }}>{day}</Typography>)}</Box>
        <Box sx={{ display: 'grid', gridTemplateColumns: 'repeat(7, minmax(0, 1fr))', gap: .5 }}>{days.map((date) => {
          const key = localDateKey(date); const inMonth = date.getMonth() === viewDate.getMonth(); const selected = key === draftDate;
          return <Button key={key} disabled={key < today || !inMonth} aria-label={key} aria-pressed={selected} onClick={() => setDraftDate(key)} sx={{ minWidth: 0, aspectRatio: '1 / 1', p: 0, borderRadius: 2, color: selected ? '#fff' : key === today ? '#275f4f' : 'text.primary', fontWeight: selected || key === today ? 900 : 500, bgcolor: selected ? '#275f4f' : 'transparent', '&:hover': { bgcolor: selected ? '#1e4c3e' : '#edf5ef' }, '&.Mui-disabled': { color: 'text.disabled' } }}>{date.getDate()}</Button>;
        })}</Box>
        <Stack spacing={1.25} sx={{ mt: 2 }}>
          <Box>
            <Typography variant="body2" fontWeight={800} sx={{ mb: .75 }}>적용 시간 · 1시간 단위</Typography>
            <Stack direction="row" spacing={1} sx={{ mb: 1.25 }}>
              {(['오전', '오후'] as const).map((item) => <Button key={item} fullWidth variant={period === item ? 'contained' : 'outlined'} onClick={() => setPeriod(item)} sx={{ minHeight: 40, borderRadius: 2, fontWeight: 800 }}>{item}</Button>)}
            </Stack>
            <Box sx={{ display: 'grid', gridTemplateColumns: 'repeat(4, minmax(0, 1fr))', gap: .75 }}>
              {Array.from({ length: 12 }, (_, index) => index + 1).map((hour) => {
                const as24Hour = (hour % 12) + (period === '오후' ? 12 : 0);
                let hourMoment: string | null = null;
                try { if (draftDate) hourMoment = zonedWallTimeToIso(`${draftDate}T${String(as24Hour).padStart(2, '0')}:00`, timezone); } catch { /* Invalid local time. */ }
                const disabled = Boolean(draftDate && (!hourMoment || Date.parse(hourMoment) <= Date.now()));
                return <Button key={hour} variant={draftHour === String(hour) ? 'contained' : 'outlined'} disabled={disabled} aria-pressed={draftHour === String(hour)} onClick={() => setDraftHour(String(hour))} sx={{ minWidth: 0, minHeight: 40, borderRadius: 2, fontWeight: 700 }}>{period} {hour}시</Button>;
              })}
            </Box>
          </Box>
          {draftDate && <Paper variant="outlined" sx={{ p: 1.25, borderRadius: 2, bgcolor: '#f7faf8', borderColor: '#e3ece6' }}><Typography variant="caption" color="text.secondary">선택한 적용 시각</Typography><Typography fontWeight={800}>{draftDate}{draftHour ? ` · ${period} ${draftHour}시` : ''}</Typography></Paper>}
        </Stack>
      </DialogContent>
      <DialogActions sx={{ px: 3, pb: 2.5 }}><Button onClick={() => setOpen(false)}>취소</Button><Button variant="contained" disabled={!canApply} onClick={() => { onChange(`${draftDate}T${selectedTime}`); setOpen(false); }} sx={{ borderRadius: 2, px: 2 }}>적용 시각 선택</Button></DialogActions>
    </Dialog>
  </>;
}
