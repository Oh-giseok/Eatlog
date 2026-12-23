import { PurposeChoices } from './visit-purposes';
import { CrmNoticeBanner } from './crm-notice-banner';
import React from 'react';
import { MessageDialog } from './site-message';
import { loadFloorElements, type FloorElement } from './floor-plan-elements';
import { CrmEmptyState, CrmPageHeading, crmPagePadding, crmSearchAdornment } from './crm-page-ui';
import { Alert, Box, Button, Card, CardContent, Checkbox, Chip, Dialog, DialogActions, DialogContent, DialogTitle, Divider, FormControlLabel, InputAdornment, MenuItem, Paper, Stack, Switch, Tab, Tabs, Table, TableBody, TableCell, TableContainer, TableHead, TableRow, TextField, Typography } from '@mui/material';
import { ThemeProvider } from '@mui/material/styles';
import { settingsColors, settingsFont, settingsTheme } from './crm-settings-theme';
import type { StoreAccess } from './auth-client';
import { FreeFloorPlanDraft, type DraftTable } from './free-floor-plan-draft';
import { settingsRequest, StoreSettingsRequestError, uploadMenuImage, uploadStoreImage } from './store-settings-client';
import type { FloorPlan, HoursException, StoreHours, StoreMenu, StorePolicy, StorePolicyState, StorePublicationReadiness, StoreSettings, StoreTable, WeeklyPeriod } from './store-settings-client';
import { ChevronIcon } from './chevron-icon';

type Step = '1A' | '1B' | '1C' | '1D' | '1E' | '1F';
type PolicyDraft = { reservation_enabled: '' | 'enabled' | 'disabled'; waitlist_enabled: '' | 'enabled' | 'disabled'; slot_minutes: string; occupancy_minutes: string; reservation_setup_minutes: string; no_show_grace_minutes: string; waitlist_call_grace_minutes: string; activation: 'now' | 'scheduled'; effective_from: string };
type Day = { mode: 'unset' | 'open' | 'closed'; open: string; close: string; breakStart: string; breakEnd: string; overnight: boolean };
type MenuRow = StoreMenu & { localId: string };
type ExceptionRow = { localId: string; saved: boolean; date: string; is_closed: boolean; starts_at: string; ends_at: string; note: string };

const stepInfo: { id: Step; title: string; summary: string }[] = [
  { id: '1A', title: '기본 정보', summary: '매장명 · 주소 · 시간대 · 음식 카테고리' },
  { id: '1B', title: '테이블·배치도', summary: '자유 배치 · 발행' },
  { id: '1C', title: '메뉴·가격', summary: '이미지 · 판매 상태' },
  { id: '1D', title: '영업시간·예외', summary: '주간 영업 · 날짜 예외' },
  { id: '1E', title: '예약·웨이팅 정책', summary: '사용 여부 · 간격 · 유예시간' },
  { id: '1F', title: '매장 공개', summary: '필수 설정 확인 → 미리보기 → 매장 공개' },
];
const readinessLabels: Record<string, string> = {
  basic_info: '매장명·주소·시간대', food_category: '음식 카테고리', active_tables: '활성 테이블',
  published_floor_plan: '발행된 배치도의 테이블', active_menu_items: '판매 중 메뉴',
  operating_hours: '주간 영업시간', effective_policy: '현재 적용 중인 운영 정책',
};
const blankPolicy = (): PolicyDraft => ({ reservation_enabled: '', waitlist_enabled: '', slot_minutes: '', occupancy_minutes: '', reservation_setup_minutes: '30', no_show_grace_minutes: '', waitlist_call_grace_minutes: '', activation: 'now', effective_from: '' });
const draftFromPolicy = (value: StorePolicy): PolicyDraft => ({ reservation_enabled: value.reservation_enabled ? 'enabled' : 'disabled', waitlist_enabled: value.waitlist_enabled ? 'enabled' : 'disabled', slot_minutes: value.slot_minutes === null ? '' : String(value.slot_minutes), occupancy_minutes: value.occupancy_minutes === null ? '' : String(value.occupancy_minutes), reservation_setup_minutes: String(value.reservation_setup_minutes), no_show_grace_minutes: value.no_show_grace_minutes === null ? '' : String(value.no_show_grace_minutes), waitlist_call_grace_minutes: value.waitlist_call_grace_minutes === null ? '' : String(value.waitlist_call_grace_minutes), activation: 'now', effective_from: '' });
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
  reservationSetup: [15, 30, 45, 60],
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
  current_price: '', currency: 'KRW', is_active: true, is_representative: false,
  menu_kind: 'food', menu_group: '기본 메뉴', is_best: false, image_asset_id: null, image_url: null });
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

type NavigationGuard = React.MutableRefObject<((next: () => void) => void) | null>;
type Feedback = { title: string; message: string; retry?: () => void; onDismiss?: () => void };

function MembershipEarnRate({ base }: { base: string }) {
  const [draft, setDraft] = React.useState('');
  const [busy, setBusy] = React.useState(Boolean(base));
  const [feedback, setFeedback] = React.useState<{ text: string; failed: boolean }>();
  const endpoint = `${base}/memberships/settings`;
  const valid = /^\d{1,2}(?:\.\d{1,2})?$/.test(draft) && Number(draft) <= 30;

  React.useEffect(() => {
    if (!base) return;
    const controller = new AbortController();
    void settingsRequest<{ earn_rate_bps: number }>(endpoint, { signal: controller.signal })
      .then(result => { if (!controller.signal.aborted) setDraft(String(result.earn_rate_bps / 100)); })
      .catch(() => { if (!controller.signal.aborted) setFeedback({ text: '적립률을 불러오지 못했습니다.', failed: true }); })
      .finally(() => { if (!controller.signal.aborted) setBusy(false); });
    return () => controller.abort();
  }, [base, endpoint]);

  const save = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!valid || busy || !base) return;
    setBusy(true); setFeedback(undefined);
    try {
      const result = await settingsRequest<{ earn_rate_bps: number }>(endpoint, {
        method: 'PATCH', body: JSON.stringify({ earn_rate_bps: Math.round(Number(draft) * 100) }),
      });
      setDraft(String(result.earn_rate_bps / 100));
      setFeedback({ text: '포인트 적립률을 저장했습니다.', failed: false });
    } catch (error) {
      setFeedback({ text: error instanceof Error ? error.message : '적립률을 저장하지 못했습니다.', failed: true });
    } finally { setBusy(false); }
  };

  return <Stack component="form" onSubmit={save} spacing={1.25}>
    <Typography component="h2" variant="h6" fontWeight={800}>멤버십 포인트 적립률</Typography>
    <TextField size="small" value={draft} placeholder="포인트 적립률" disabled={busy || !base}
      onChange={event => {
        const value = event.target.value.replace(',', '.');
        if (/^\d{0,2}(?:\.\d{0,2})?$/.test(value)) { setDraft(value); setFeedback(undefined); }
      }}
      error={Boolean(draft) && !valid}
      helperText={draft && !valid ? '0~30%를 소수점 둘째 자리까지 입력해 주세요.' : undefined}
      inputProps={{ inputMode: 'decimal', 'aria-label': '포인트 적립률' }}
      InputProps={{ endAdornment: draft ? <InputAdornment position="end">%</InputAdornment> : undefined }}
      sx={{ maxWidth: 240, '& input': { textAlign: draft ? 'right' : 'left' } }} />
    <Button type="submit" variant="outlined" disabled={busy || !base || !valid} sx={{ alignSelf: 'flex-start' }}>적립률 저장</Button>
    {feedback && <Alert severity={feedback.failed ? 'error' : 'success'}>{feedback.text}</Alert>}
  </Stack>;
}

export function CrmStoreSettings({ store, previewOnly = false, initialStep = '1A', onStoreNameChange, navigationGuard, onStart }: { store: StoreAccess | null; previewOnly?: boolean; initialStep?: '1A' | '1B'; onStoreNameChange?: (name: string) => void; navigationGuard?: NavigationGuard; onStart?: () => void }) {
  const [active, setActive] = React.useState<Step>(() => {
    const requested = new URLSearchParams(window.location.search).get('step');
    return previewOnly && (requested === '1B' || requested === '1E') ? requested : initialStep;
  });
  const [loading, setLoading] = React.useState(!previewOnly);
  const [busy, setBusy] = React.useState(false);
  const [menuToDelete, setMenuToDelete] = React.useState<MenuRow | null>(null);
  const [error, setError] = React.useState('');
  const [notice, setNotice] = React.useState('');
  const [editing, setEditing] = React.useState(false);
  const [menuSelection, setMenuSelection] = React.useState<string | null>(null);
  const [menuQuery, setMenuQuery] = React.useState('');
  const [exceptionSelection, setExceptionSelection] = React.useState<string | null>(null);
  const [publication, setPublication] = React.useState<'check' | 'preview' | 'complete'>('check');
  const [readyDialog, setReadyDialog] = React.useState(false);
  const previousReadiness = React.useRef<StorePublicationReadiness | null>(null);
  const [feedback, setFeedback] = React.useState<Feedback | null>(null);
  const [leave, setLeave] = React.useState<(() => void) | null>(null);
  const editSnapshot = React.useRef<{ value: string; tables: DraftTable[]; elements: FloorElement[]; restore: () => void } | null>(null);
  const [settings, setSettings] = React.useState<StoreSettings | null>(null);
  const [name, setName] = React.useState(store?.name ?? '');
  const [address, setAddress] = React.useState('');
  const [timezone, setTimezone] = React.useState('Asia/Seoul');
  const [purposes, setPurposes] = React.useState<string[]>([]);
  const [foodCategory, setFoodCategory] = React.useState('');
  const [tables, setTables] = React.useState<DraftTable[]>([]);
  const [elements, setElements] = React.useState<FloorElement[]>([]);
  const [legacyBackup, setLegacyBackup] = React.useState<FloorElement[]>([]);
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
  const persistedTables = React.useRef<StoreTable[]>([]);
  const pendingPlan = React.useRef<FloorPlan | null>(null);
  const legacyElementsPending = React.useRef(false);
  const base = store ? `/stores/${encodeURIComponent(store.store_id)}` : '';
  const policyTimezone = settings?.timezone || 'Asia/Seoul';
  const editorValue = (policyValue = policy, menuRows = menus, exceptionRows = exceptions) =>
    JSON.stringify([name, address, timezone, foodCategory, purposes, tables, menuRows, week, exceptionRows, policyValue, elements]);
  const dirty = editSnapshot.current !== null && editSnapshot.current.value !== editorValue();
  const beginEditing = () => startEditor();
  const startEditor = (policyValue = policy, menuRows = menus, exceptionRows = exceptions) => {
    editSnapshot.current = { value: editorValue(policyValue, menuRows, exceptionRows), tables, elements, restore: () => {
      setName(name); setAddress(address); setTimezone(timezone); setFoodCategory(foodCategory); setPurposes(purposes); setTables(tables);
      setMenus(menus); setWeek(week); setExceptions(exceptions); setPolicy(policy); setElements(elements);
    } };
    setPolicy(policyValue); setMenus(menuRows); setExceptions(exceptionRows);
    setEditing(true);
  };
  const closeEditor = () => {
    editSnapshot.current = null;
    setEditing(false); setMenuSelection(null); setExceptionSelection(null);
  };
  const requestLeave = (next: () => void) => {
    if (busy) return;
    const discard = () => { editSnapshot.current?.restore(); closeEditor(); setPolicyReviewOpen(false); next(); };
    if (dirty) setLeave(() => discard);
    else discard();
  };
  React.useEffect(() => {
    if (navigationGuard) navigationGuard.current = requestLeave;
    return () => { if (navigationGuard) navigationGuard.current = null; };
  });
  React.useEffect(() => {
    if (!dirty) return;
    const preventUnload = (event: BeforeUnloadEvent) => event.preventDefault();
    window.addEventListener('beforeunload', preventUnload);
    return () => window.removeEventListener('beforeunload', preventUnload);
  }, [dirty]);

  React.useEffect(() => {
    setPolicy(blankPolicy()); setPolicyState(null); setReadiness(null); setPolicyReviewOpen(false);
    const backup = store ? loadFloorElements(store.store_id) : [];
    setElements(backup);
    setLegacyBackup(backup);
    legacyElementsPending.current = false;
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
    persistedTables.current = resources;
    pendingPlan.current = currentPlan?.status === 'draft' ? currentPlan : null;
    const savedElements = currentPlan?.elements;
    const legacyElements = savedElements == null ? loadFloorElements(store.store_id) : [];
    setElements(savedElements ?? legacyElements);
    legacyElementsPending.current = savedElements == null && legacyElements.length > 0;
    setSettings(info); setName(info.name); setAddress(info.address); setTimezone(info.timezone); setFoodCategory(info.food_category ?? ''); setPurposes(info.visit_purposes ?? []);
    setPolicyState(policies); setReadiness(publication);
    const previous = previousReadiness.current;
    previousReadiness.current = publication;
    setReadyDialog(previous?.store_id === store.store_id && !previous.ready &&
      publication.ready && !publication.is_published && info.role_code === 'owner');
    onStoreNameChange?.(info.name);
    setPlan(currentPlan); setCanvasWidth(currentPlan?.canvas_width ?? 800); setCanvasHeight(currentPlan?.canvas_height ?? 500);
    setTables(resources.map((item, index) => {
      const placement = placements.get(item.table_id);
      return { id: index + 1, tableId: item.table_id, name: item.label,
        minimum: String(item.min_capacity), maximum: String(item.max_capacity),
        status: item.is_active ? 'active' : 'inactive',
        x: placement ? Number(placement.x) : null, y: placement ? Number(placement.y) : null,
        width: placement ? Number(placement.width) : 100,
        height: placement ? Number(placement.height) : 70, rotation: placement ? Number(placement.rotation) : 0,
        shapeCode: placement?.shape_code ?? 'rectangle' };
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

  const perform = async (action: () => Promise<unknown>, success: string | ((result: unknown) => string)) => {
    setBusy(true); setError(''); setNotice('');
    try {
      const result = await action();
      setFeedback({ title: '저장이 완료되었습니다.', message: typeof success === 'string' ? success : success(result), onDismiss: refreshAfterSave });
    }
    catch (cause) {
      setFeedback({ title: '저장에 실패했습니다.', message: cause instanceof Error ? cause.message : '요청을 처리하지 못했습니다.', retry: () => void perform(action, success) });
    }
    finally { setBusy(false); }
  };
  const refreshAfterSave = () => {
    closeEditor();
    setLoading(true);
    void reload().catch(() => setError('저장은 완료됐지만 최신 정보를 불러오지 못했습니다. 서버에서 다시 조회해 주세요.'))
      .finally(() => setLoading(false));
  };

  const saveBasic = () => void perform(async () => {
    if (!name.trim() || !address.trim() || !timezone.trim() || !foodCategory) throw new Error('매장명·주소·시간대·음식 카테고리를 입력해 주세요.');
    await settingsRequest(`${base}/settings`, { method: 'PATCH', body: JSON.stringify({ name: name.trim(), address: address.trim(), timezone, food_category: foodCategory, visit_purposes: purposes }) });
  }, '기본 정보를 저장했습니다.');

  const saveRepresentativeImage = (file?: File) => {
    if (!file || !store || !canWrite) return;
    void perform(async () => {
      const uploaded = await uploadStoreImage(store.store_id, file);
      await settingsRequest(`${base}/settings/representative-image`, {
        method: 'PUT', body: JSON.stringify({ asset_id: uploaded.asset_id }),
      });
    }, '매장 대표 사진을 저장했습니다. 고객용 매장 상세에도 표시됩니다.');
  };
  const removeRepresentativeImage = () => void perform(async () => {
    await settingsRequest(`${base}/settings/representative-image`, { method: 'DELETE' });
  }, '매장 대표 사진을 삭제했습니다.');

  const saveTable = async (table: DraftTable, rememberId: (id: string) => void) => {
    const min_capacity = Number(table.minimum), max_capacity = Number(table.maximum);
    if (!table.name.trim() || !Number.isInteger(min_capacity) || !Number.isInteger(max_capacity)
        || min_capacity < 1 || max_capacity < min_capacity || !table.status) throw new Error('테이블 이름·인원·사용 상태를 확인해 주세요.');
    const payload = { label: table.name.trim(), min_capacity, max_capacity, is_active: table.status === 'active' };
    let tableId = table.tableId;
    if (!tableId) {
      const created = await settingsRequest<StoreTable>(`${base}/settings/tables`, { method: 'POST',
        body: JSON.stringify({ label: payload.label, min_capacity, max_capacity }) });
      tableId = created.table_id;
      rememberId(tableId);
      setTables((rows) => rows.map((row) => row.id === table.id ? { ...row, tableId } : row));
      persistedTables.current.push(created);
    }
    const server = persistedTables.current.find((item) => item.table_id === tableId);
    if (!server || server.label !== payload.label || server.min_capacity !== min_capacity || server.max_capacity !== max_capacity || server.is_active !== payload.is_active) {
      await settingsRequest(`${base}/settings/tables/${encodeURIComponent(tableId)}`, { method: 'PATCH', body: JSON.stringify(payload) });
      persistedTables.current = [...persistedTables.current.filter((item) => item.table_id !== tableId), { table_id: tableId, ...payload }];
    }
    return tableId;
  };

  const savePlan = () => {
    const elementsChanged = legacyElementsPending.current || elements !== editSnapshot.current?.elements;
    const tablesChanged = tables !== editSnapshot.current?.tables;
    const savedIds = new Map<number, string>();
    void perform(async () => {
    if (!tablesChanged && !elementsChanged) return;
    const placed = tables.filter((table) => table.x !== null && table.y !== null);
    if (placed.some((table) => table.status !== 'active')) throw new Error('배치한 테이블은 사용 상태여야 합니다.');
    for (const table of tablesChanged ? tables : []) {
      if (!table.name.trim() || !Number.isInteger(Number(table.minimum)) || !Number.isInteger(Number(table.maximum))
          || Number(table.minimum) < 1 || Number(table.maximum) < Number(table.minimum) || !table.status) {
        throw new Error('테이블 이름·인원·사용 상태를 확인해 주세요.');
      }
    }
    if (!placed.length && plan?.placements.length) throw new Error('배치도에 테이블이 한 개 이상 필요합니다.');
    for (const table of tablesChanged ? tables : []) {
      const tableId = await saveTable({ ...table, tableId: savedIds.get(table.id) ?? table.tableId }, (id) => savedIds.set(table.id, id));
      savedIds.set(table.id, tableId);
    }
    if (!placed.length && !elementsChanged) return 'saved';
    let draft = pendingPlan.current;
    if (!draft) draft = pendingPlan.current = await settingsRequest<FloorPlan>(`${base}/settings/floor-plans/drafts`, {
      method: 'POST', body: JSON.stringify({ canvas_width: canvasWidth, canvas_height: canvasHeight }),
    });
    await settingsRequest(`${base}/settings/floor-plans/${draft.floor_plan_id}/placements`, { method: 'PUT',
      body: JSON.stringify({ placements: placed.map((table) => ({ table_id: savedIds.get(table.id) ?? table.tableId, x: table.x, y: table.y,
        width: table.width, height: table.height, rotation: table.rotation, shape_code: table.shapeCode ?? 'rectangle' })), elements }),
    });
    legacyElementsPending.current = false;
    if (!placed.length) return 'saved';
    try {
      await settingsRequest(`${base}/settings/floor-plans/${draft.floor_plan_id}/publish`, { method: 'POST' });
      pendingPlan.current = null;
      return 'published';
    } catch (cause) {
      if (cause instanceof StoreSettingsRequestError && cause.code === 'FLOOR_PLAN_HAS_ACTIVE_ALLOCATION') return 'pending';
      throw cause;
    }
    }, (result) => {
      if (result === undefined) return '저장할 변경사항이 없습니다.';
      const message = result === 'published'
      ? '테이블과 배치도를 저장·발행했습니다. POS와 고객 예약 화면에 새 배치가 반영됩니다.'
      : result === 'pending'
        ? '변경사항은 초안으로 저장됐습니다. 진행 중인 방문이나 미래 예약의 기존 테이블 배정이 끝나야 발행할 수 있습니다. POS 방문 종료와 CRM 예약 처리를 확인한 뒤 배치도 발행을 눌러 주세요.'
        : '테이블 설정을 저장했습니다. 배치할 테이블을 추가하면 POS 배치도를 발행할 수 있습니다.';
      return message;
    });
  };

  const publishPlan = () => {
    let published = false;
    void perform(async () => {
      if (!plan || plan.status !== 'draft') throw new Error('먼저 배치도 초안을 저장해 주세요.');
      if (!published) {
        await settingsRequest(`${base}/settings/floor-plans/${plan.floor_plan_id}/publish`, { method: 'POST' });
        published = true;
      }
      const posTables = await settingsRequest<{ table_id: string; floor_plan_id: string }[]>(`${base}/visits/tables`);
      if (!plan.placements.every((item) => posTables.some((table) => table.floor_plan_id === plan.floor_plan_id && table.table_id === item.table_id))) {
        throw new Error('발행은 완료됐지만 POS 조회 결과를 확인하지 못했습니다. 다시 조회해 주세요.');
      }
    }, '배치도를 발행했고 POS 테이블 조회도 확인했습니다.');
  };

  const changeMenu = (localId: string, change: Partial<MenuRow>) => setMenus((rows) => rows.map((row) => row.localId === localId ? { ...row, ...change } : row));
  const saveMenu = (item: MenuRow) => void perform(async () => {
    if (!item.name.trim() || !Number.isFinite(Number(item.current_price)) || Number(item.current_price) <= 0) throw new Error('메뉴명과 0보다 큰 가격을 입력해 주세요.');
    const payload = { name: item.name.trim(), description: item.description || null, current_price: item.current_price,
      currency: item.currency, image_asset_id: item.image_asset_id,
      menu_kind: item.menu_kind, menu_group: item.menu_group.trim(), is_best: item.is_best && item.is_active,
      is_representative: item.is_representative && item.is_active && item.currency === 'KRW' && ['food','side'].includes(item.menu_kind) };
    if (!payload.menu_group) throw new Error('메뉴 카테고리를 입력해 주세요.');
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
    setMenuToDelete(item);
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
        reservation_setup_minutes: Number(policy.reservation_setup_minutes),
        no_show_grace_minutes: policy.reservation_enabled === 'enabled' ? Number(policy.no_show_grace_minutes) : null,
        waitlist_call_grace_minutes: policy.waitlist_enabled === 'enabled' ? Number(policy.waitlist_call_grace_minutes) : null,
      };
      const fingerprint = JSON.stringify(payload);
      const key = policyAttempt.current?.fingerprint === fingerprint ? policyAttempt.current.key : crypto.randomUUID();
      policyAttempt.current = { fingerprint, key };
      const result = await settingsRequest<StorePolicyState>(`${base}/settings/policies`, { method: 'POST', body: JSON.stringify({ ...payload, request_key: key }) });
      setPolicyState(result);
      policyAttempt.current = null;
      setPolicyReviewOpen(false); setPolicyConfirmed(false);
      setFeedback({ title: '저장이 완료되었습니다.', message: payload.activation === 'now' ? '새 정책이 적용됐습니다.' : '새 정책이 예정 시각에 적용됩니다.', onDismiss: () => { setPolicy(blankPolicy()); refreshAfterSave(); } });
    } catch (cause) {
      setPolicyReviewOpen(false);
      setFeedback({ title: '저장에 실패했습니다.', message: cause instanceof Error ? cause.message : '정책을 발행하지 못했습니다.', retry: () => void publishPolicy() });
    } finally { setBusy(false); }
  };

  const publishStore = async () => {
    if (!store || previewOnly || busy || settings?.role_code !== 'owner' || !readiness?.ready || readiness.is_published) return;
    setBusy(true); setError(''); setNotice('');
    try {
      const result = await settingsRequest<StorePublicationReadiness>(`${base}/settings/publication`, { method: 'POST' });
      setReadiness(result);
      if (result.is_published) setPublication('complete');
      await reload().catch(() => setError('매장은 공개됐지만 최신 상태를 다시 조회하지 못했습니다.'));
    } catch (cause) {
      await reload().catch(() => undefined);
      setFeedback({ title: '공개에 실패했습니다.', message: cause instanceof Error ? cause.message : '매장을 공개하지 못했습니다.', retry: () => void publishStore() });
    } finally { setBusy(false); }
  };

  const stage = stepInfo.find((step) => step.id === active)!;
  const heading = active === '1A' ? '매장 정보' : active === '1C' ? '메뉴 관리' : stage.title;
  const selectedMenu = menus.find((item) => item.localId === menuSelection);
  const title = active === '1F' && publication !== 'check' ? (publication === 'complete' ? '매장 공개 완료' : '매장 공개')
    : active === '1C' && selectedMenu ? `1C. 메뉴 ${selectedMenu.menu_item_id ? '수정' : '추가'}`
    : `${active}. ${heading}${active === '1F' || active === '1C' ? '' : editing && exceptionSelection === null ? ' 수정' : ' 조회'}`;
  const canWrite = !busy && !loading && !previewOnly && Boolean(store);
  const unpublishedOwner = settings?.role_code === 'owner' && readiness?.store_id === store?.store_id && readiness?.is_published === false;
  const previewStore = () => {
    setReadyDialog(false);
    setActive('1F');
    setPublication('preview');
  };
  const cancel = () => requestLeave(() => {});
  const selectStep = (step: Step) => {
    if (step !== active) requestLeave(() => { setActive(step); setPublication('check'); });
  };
  const shownMenus = menus.filter((item) => item.menu_item_id && `${item.name} ${item.description ?? ''}`.toLocaleLowerCase().includes(menuQuery.trim().toLocaleLowerCase()));
  const readinessSteps = stepInfo.flatMap((step) => {
    const checks = readiness?.checks.filter((check) => check.step === step.id) ?? [];
    return checks.length ? [{ ...step, complete: checks.every((check) => check.complete), missing: checks.filter((check) => !check.complete) }] : [];
  });
  const editMenu = (item?: MenuRow) => {
    const row = item ?? newMenuRow();
    startEditor(policy, item ? menus : [...menus, row]);
    setMenuSelection(row.localId);
  };
  const editException = (item?: ExceptionRow) => {
    const row = item ?? newExceptionRow();
    startEditor(policy, menus, item ? exceptions : [...exceptions, row]);
    setExceptionSelection(row.localId);
  };

  return <ThemeProvider theme={settingsTheme}><Stack component="section" spacing={2} sx={{ p: crmPagePadding, minWidth: 0, fontFamily: settingsFont, color: settingsColors.navy, bgcolor: settingsColors.background }}>
    <CrmPageHeading title={title} description={stage.summary}>
      {!editing && <Stack direction="row" gap={1} flexWrap="wrap" alignItems="center">
        {readiness?.is_published && <Chip size="small" label="고객 공개 중" />}
        {unpublishedOwner && <Chip size="small" label="고객 비공개" />}
        {unpublishedOwner && active !== '1F' && <Button variant="contained" disabled={!canWrite}
          onClick={() => readiness.ready ? previewStore() : selectStep('1F')}>
          {readiness.ready ? '매장 공개 미리보기' : '공개 조건 확인'}
        </Button>}
        <Button variant="outlined" disabled={!canWrite} onClick={() => void reload().catch((cause) => setError(String(cause)))}>서버에서 다시 조회</Button>
      </Stack>}
    </CrmPageHeading>
    {previewOnly && <CrmNoticeBanner noticeId="settings-preview" severity="warning">개발 미리보기입니다. 로그인한 매장이 없어 저장은 비활성화됩니다.</CrmNoticeBanner>}
    {loading && <Alert severity="info">매장 설정을 불러오는 중입니다…</Alert>}
    {error && <Alert severity="error">{error}</Alert>}
    {notice && <Alert severity="success">{notice}</Alert>}
    <Tabs value={active} onChange={(_, step: Step) => selectStep(step)} variant="scrollable" scrollButtons="auto"
      aria-label="매장 설정 단계" sx={{ borderBottom: '2px solid #C8D4E2', minHeight: 48,
        '& .MuiTabs-indicator': { display: 'none' },
        '& .MuiTabs-flexContainer': { alignItems: 'flex-end', gap: '3px' },
        '& .MuiTab-root': { minHeight: 46, minWidth: 136, px: 2.5, textTransform: 'none', fontWeight: 800,
          color: settingsColors.navy, bgcolor: '#E7EDF5', border: '1px solid #C8D4E2', borderBottom: 0,
          borderRadius: '18px 18px 0 0',
          '&:hover': { bgcolor: '#D7E2EF' } },
        '& .MuiTab-root.Mui-selected': { color: '#fff', bgcolor: settingsColors.navy, '&:hover': { bgcolor: settingsColors.navy } },
      }}>
      {stepInfo.filter((step) => step.id !== '1F' || !readiness?.is_published || active === '1F').map((step) =>
        <Tab key={step.id} value={step.id} label={`${step.id} ${step.title}`} />)}
    </Tabs>

    {active === '1A' && <><Card><CardContent><Box sx={{ display: 'grid', gridTemplateColumns: { xs: '1fr', md: 'minmax(0, 1fr) minmax(0, 2.7fr)' }, gap: 3 }}>
      <Stack spacing={1}>
        <Box sx={{ minHeight: 150, aspectRatio: '1.2', bgcolor: settingsColors.background, borderRadius: 2, display: 'grid', placeItems: 'center', overflow: 'hidden' }}>
          {settings?.representative_image_url
            ? <Box component="img" decoding="async" loading="lazy" src={`/api${settings.representative_image_url}`} alt={`${settings.name} 대표 사진`} sx={{ width: '100%', height: '100%', objectFit: 'cover' }} />
            : <CrmEmptyState title="대표 사진을 등록해 주세요" />}
        </Box>
        <Typography variant="h6" fontWeight={900}>{settings?.name || store?.name || '등록된 매장 정보 없음'}</Typography>
        <Stack direction="row" gap={1} flexWrap="wrap">
          <Button variant="outlined" component="label" disabled={!canWrite}>사진 {settings?.representative_image_url ? '변경' : '등록'}
            <input hidden type="file" accept="image/jpeg,image/png,image/webp" onChange={(event) => { saveRepresentativeImage(event.target.files?.[0]); event.target.value = ''; }} />
          </Button>
          {settings?.representative_image_url && <Button variant="outlined" color="error" disabled={!canWrite} onClick={removeRepresentativeImage}>사진 삭제</Button>}
        </Stack>
        <Typography variant="caption" color="text.secondary">JPEG·PNG·WebP, 최대 8MB</Typography>
      </Stack>
      <Stack spacing={2}>
      {editing ? <>
      <TextField label="매장 이름" value={name} onChange={(event) => setName(event.target.value)} size="small" fullWidth />
      <TextField label="주소" value={address} onChange={(event) => setAddress(event.target.value)} size="small" fullWidth />
      <TextField label="시간대" value={timezone} onChange={(event) => setTimezone(event.target.value)} size="small" fullWidth helperText="현재 예약·웨이팅이 있으면 시간대 변경이 거부될 수 있습니다." />
      <TextField select required label="음식 카테고리" value={foodCategory} onChange={(event) => setFoodCategory(event.target.value)} size="small" fullWidth>
        <MenuItem value="" disabled>카테고리를 선택해 주세요</MenuItem>
        {['한식', '중식', '일식', '양식', '분식'].map((category) => <MenuItem key={category} value={category}>{category}</MenuItem>)}
      </TextField>
      <PurposeChoices store value={purposes} onChange={setPurposes} disabled={!canWrite} />
      </> : <>
        <Button variant="outlined" sx={{ alignSelf: 'flex-end' }} onClick={beginEditing} disabled={loading}>수정하기</Button>
        <Stack component="dl" spacing={1.5} sx={{ m: 0 }}>
          {([['매장명', settings?.name], ['주소', settings?.address], ['시간대', settings?.timezone], ['음식 카테고리', settings?.food_category], ['방문 목적 (선택 사항)', settings?.visit_purposes?.join(' · ') || '미설정']]).map(([label, value]) =>
            <Box key={label} sx={{ pb: 1.5, borderBottom: '1px solid', borderColor: 'divider', overflowWrap: 'anywhere' }}><Typography component="dt" variant="body2" color="text.secondary">{label}</Typography><Typography component="dd" sx={{ m: 0 }}>{value || '—'}</Typography></Box>)}
        </Stack>
      </>}
      </Stack>
    </Box></CardContent></Card>
    {editing && <Stack direction="row" justifyContent="flex-end" gap={1}><Button variant="outlined" disabled={busy} onClick={cancel}>취소</Button><Button variant="contained" disabled={!canWrite} onClick={saveBasic}>저장하기</Button></Stack>}
    <Card variant="outlined"><CardContent>
      <MembershipEarnRate key={base} base={previewOnly ? '' : base} />
    </CardContent></Card></>}

    {active === '1B' && <FreeFloorPlanDraft tables={tables} setTables={setTables} elements={elements} setElements={setElements} editing={editing} onEdit={beginEditing} onCancel={cancel}
      onRestoreLocalElements={legacyBackup.some((item) => !elements.some((row) => row.id === item.id)) ? () => {
        setElements((current) => [...current, ...legacyBackup.filter((item) => !current.some((row) => row.id === item.id))]);
      } : undefined}
      onAdd={(width, height) => {
      const id = nextTableId.current++;
      setTables((rows) => [...rows, { id, name: '', minimum: '1', maximum: '4', status: 'active', x: null, y: null, width, height, rotation: 0 }]);
      return id;
    }} onSave={savePlan} onPublish={publishPlan} busy={busy || loading}
      planStatus={plan?.status ?? 'none'} previewOnly={previewOnly || !store}
      canvasWidth={canvasWidth} canvasHeight={canvasHeight} />}

    {active === '1C' && <Card><CardContent><Stack spacing={2}>
      {menuSelection === null ? <>
        <Stack direction="row" justifyContent="space-between" gap={1}><Typography variant="h6" fontWeight={800}>메뉴 목록</Typography><Button variant="contained" disabled={busy || loading} onClick={() => editMenu()}>＋ 메뉴 추가</Button></Stack>
        <TextField label="메뉴 검색" size="small" value={menuQuery} onChange={(event) => setMenuQuery(event.target.value)} InputProps={crmSearchAdornment} sx={{ maxWidth: 320 }} />
        <TableContainer><Table size="small" aria-label="메뉴 목록"><TableHead sx={{ bgcolor: settingsColors.background }}><TableRow>
          {['메뉴명', '설명', '가격', '판매 상태', '관리'].map((label) => <TableCell key={label}>{label}</TableCell>)}
        </TableRow></TableHead><TableBody>
          {shownMenus.map((item) => <TableRow key={item.localId}><TableCell><Stack direction="row" gap={1} alignItems="center">
            {item.image_url && <Box component="img" decoding="async" loading="lazy" src={`/api${item.image_url}`} alt="" sx={{ width: 40, height: 40, objectFit: 'cover', borderRadius: 0.5 }} />}
            {item.name}{item.is_representative && <Chip size="small" label="대표 메뉴" sx={{ bgcolor: '#102841', color: '#fff' }} />}
            {item.is_best && <Chip size="small" label="BEST" sx={{ bgcolor: '#FFEBD8', color: '#934611' }} />}
          </Stack></TableCell><TableCell>{item.description}</TableCell><TableCell>{Number(item.current_price).toLocaleString('ko-KR')} {item.currency}</TableCell><TableCell>{item.is_active ? '판매 중' : '판매 중지'}</TableCell><TableCell><Button variant="outlined" size="small" onClick={() => editMenu(item)}>수정</Button></TableCell></TableRow>)}
          {!shownMenus.length && <TableRow><TableCell colSpan={5} align="center"><CrmEmptyState title={menuQuery ? '검색 결과가 없습니다.' : '등록된 메뉴가 없습니다.'} /></TableCell></TableRow>}
        </TableBody></Table></TableContainer>
      </> : menus.filter((item) => item.localId === menuSelection).map((item) => <Box key={item.localId} sx={{ display: 'grid', gridTemplateColumns: { xs: '1fr', md: 'minmax(0, 1fr) minmax(0, 2.7fr)' }, gap: 3 }}>
        <Stack spacing={1}>
          {item.image_url ? <Box component="img" decoding="async" loading="lazy" src={`/api${item.image_url}`} alt={`${item.name || '메뉴'} 이미지`} sx={{ width: '100%', aspectRatio: '1.2', objectFit: 'cover', borderRadius: 1 }} /> : <Box sx={{ aspectRatio: '1.2', bgcolor: settingsColors.selected, display: 'grid', placeItems: 'center', borderRadius: 1 }}><Typography color="text.secondary">메뉴 사진</Typography></Box>}
          <Button variant="outlined" component="label" disabled={!canWrite}>사진 변경<input hidden type="file" accept="image/jpeg,image/png,image/webp" onChange={(event) => uploadImage(item, event.target.files?.[0])} /></Button>
          {item.image_asset_id && <Button onClick={() => changeMenu(item.localId, { image_asset_id: null, image_url: null })}>이미지 연결 해제</Button>}
        </Stack>
        <Stack spacing={2}>
          <TextField label="메뉴명" size="small" value={item.name} onChange={(event) => changeMenu(item.localId, { name: event.target.value })} sx={{ flex: 2 }} />
          <Stack direction={{ xs: 'column', sm: 'row' }} gap={1}>
          <TextField label="가격" type="number" size="small" value={item.current_price} onChange={(event) => changeMenu(item.localId, { current_price: event.target.value })} inputProps={{ min: 0.01, step: 0.01 }} sx={{ flex: 1 }} />
          <TextField label="통화" size="small" value={item.currency} onChange={(event) => changeMenu(item.localId, { currency: event.target.value.toUpperCase() })} sx={{ flex: 1 }} />
          </Stack>
          <TextField label="메뉴 설명" multiline minRows={3} size="small" value={item.description ?? ''} onChange={(event) => changeMenu(item.localId, { description: event.target.value })} fullWidth />
          <TextField select label="판매 상태" size="small" value={item.is_active ? 'active' : 'inactive'} onChange={(event) => changeMenu(item.localId, { is_active: event.target.value === 'active' })} sx={{ minWidth: 120 }}><MenuItem value="active">판매</MenuItem><MenuItem value="inactive">판매 중지</MenuItem></TextField>
          <Stack direction={{ xs: 'column', sm: 'row' }} gap={1}>
            <TextField select label="메뉴 유형" size="small" value={item.menu_kind} sx={{ flex: 1 }} onChange={(event) => {
              const kind = event.target.value as StoreMenu['menu_kind'];
              changeMenu(item.localId, { menu_kind: kind, menu_group: { food: '기본 메뉴', side: '사이드', drink: '음료', alcohol: '주류' }[kind] });
            }}>
              <MenuItem value="food">음식</MenuItem><MenuItem value="side">사이드</MenuItem>
              <MenuItem value="drink">음료</MenuItem><MenuItem value="alcohol">주류</MenuItem>
            </TextField>
            <TextField label="메뉴 카테고리" size="small" value={item.menu_group} inputProps={{ maxLength: 40 }} sx={{ flex: 1 }}
              onChange={(event) => changeMenu(item.localId, { menu_group: event.target.value })} />
          </Stack>
          <FormControlLabel label="대표 메뉴로 지정" control={<Switch checked={item.is_representative && item.is_active && item.currency === 'KRW' && ['food','side'].includes(item.menu_kind)}
            disabled={!canWrite || !item.is_active || item.currency !== 'KRW' || !['food','side'].includes(item.menu_kind)}
            onChange={(_, checked) => changeMenu(item.localId, { is_representative: checked })} />} />
          <FormControlLabel label="이 카테고리의 BEST 메뉴로 지정" control={<Switch checked={item.is_best && item.is_active}
            disabled={!canWrite || !item.is_active} onChange={(_, checked) => changeMenu(item.localId, { is_best: checked })} />} />
          <Stack direction="row" justifyContent="flex-end" gap={1} flexWrap="wrap">
            {item.menu_item_id && <Button color="error" sx={{ mr: 'auto' }} disabled={!canWrite} onClick={() => deleteMenu(item)}>메뉴 삭제</Button>}
            <Button variant="outlined" disabled={busy} onClick={cancel}>취소</Button>
            <Button variant="contained" disabled={!canWrite} onClick={() => saveMenu(item)}>저장하기</Button>
          </Stack>
        </Stack>
      </Box>)}
    </Stack></CardContent></Card>}

    {active === '1D' && <Stack spacing={2}>
      <Card><CardContent><Stack spacing={1.5}>
        <Stack direction="row" justifyContent="space-between" gap={1}><Typography variant="h6" fontWeight={800}>주간 영업시간</Typography>
          {(!editing || exceptionSelection !== null) && <Button variant="outlined" disabled={loading || editing} onClick={beginEditing}>수정하기</Button>}
        </Stack>
        {weekUnsupported && <CrmNoticeBanner noticeId="settings-unsupported-hours" severity="warning">기존 설정에 한 요일의 복수 영업·브레이크 구간이 있습니다. 이 화면에서 저장하면 일부 구간이 사라질 수 있어 저장을 막았습니다.</CrmNoticeBanner>}
        <Divider />
        {(!editing || exceptionSelection !== null) ? <TableContainer><Table size="small" aria-label="주간 영업시간"><TableHead sx={{ bgcolor: settingsColors.background }}><TableRow>
          {['요일', '영업', '시작', '종료', '휴게시간', '자정 넘김'].map((value) => <TableCell key={value}>{value}</TableCell>)}
        </TableRow></TableHead><TableBody>{week.map((day, i) => <TableRow key={weekdays[i]}>
          {[weekdays[i], day.mode === 'open' ? '영업' : day.mode === 'closed' ? '휴무' : '미설정', day.open || '—', day.close || '—', day.breakStart && day.breakEnd ? `${day.breakStart} ~ ${day.breakEnd}` : '—', day.overnight ? '예' : '아니요'].map((value, column) => <TableCell key={column} sx={{ whiteSpace: 'nowrap' }}>{value}</TableCell>)}
        </TableRow>)}</TableBody></Table></TableContainer> : <>
        <TableContainer><Table size="small" aria-label="주간 영업시간 수정" sx={{ minWidth: 700 }}>
          <TableHead sx={{ bgcolor: settingsColors.background }}><TableRow>{['요일', '운영 상태', '영업 시작', '영업 종료', '브레이크 시작', '브레이크 종료', '자정 넘김'].map((label) => <TableCell key={label}>{label}</TableCell>)}</TableRow></TableHead>
          <TableBody>{week.map((day, index) => <TableRow key={weekdays[index]}>
            <TableCell component="th" scope="row" sx={{ whiteSpace: 'nowrap' }}>{weekdays[index]}</TableCell>
            <TableCell><TextField select size="small" label={`${weekdays[index]} 운영 상태`} value={day.mode} onChange={(event) => changeDay(index, { mode: event.target.value as Day['mode'] })} sx={{ minWidth: 95 }}><MenuItem value="unset">미설정</MenuItem><MenuItem value="open">영업</MenuItem><MenuItem value="closed">휴무</MenuItem></TextField></TableCell>
            {([['영업 시작', 'open'], ['영업 종료', 'close'], ['브레이크 시작', 'breakStart'], ['브레이크 종료', 'breakEnd']] as const).map(([label, field]) => <TableCell key={field}><SettingsTimeField label={`${weekdays[index]} ${label}`} value={day[field]} disabled={day.mode !== 'open'} onChange={(value) => changeDay(index, { [field]: value })} /></TableCell>)}
            <TableCell><Switch checked={day.overnight} disabled={day.mode !== 'open'} onChange={(_, checked) => changeDay(index, { overnight: checked })} inputProps={{ 'aria-label': `${weekdays[index]} 자정 넘김` }} /></TableCell>
          </TableRow>)}</TableBody>
        </Table></TableContainer>
        <Stack direction="row" justifyContent="flex-end" gap={1}><Button variant="outlined" disabled={busy} onClick={cancel}>취소</Button><Button variant="contained" disabled={!canWrite || weekUnsupported} onClick={saveWeek}>일괄 저장</Button></Stack>
        </>}
      </Stack></CardContent></Card>
      <Card><CardContent><Stack spacing={1.5}>
        <Stack direction={{ xs: 'column', sm: 'row' }} justifyContent="space-between" gap={1}><Typography variant="h6" fontWeight={800}>날짜별 예외 영업</Typography><Button variant="outlined" disabled={editing || loading} onClick={() => editException()}>＋ 예외 추가</Button></Stack>
        {exceptions.length === 0 && <Paper variant="outlined" sx={{ p: 3, textAlign: 'center' }}>등록된 날짜 예외가 없습니다.</Paper>}
        {exceptions.filter((item) => item.saved).map((item) => <Stack key={item.localId} direction="row" alignItems="center" justifyContent="space-between" gap={1} sx={{ borderBottom: '1px solid', borderColor: 'divider', py: 1 }}>
          <Typography>{item.date} · {item.is_closed ? '휴무' : `${item.starts_at} ~ ${item.ends_at}`}{item.note ? ` · ${item.note}` : ''}</Typography>
          <Button variant="outlined" disabled={editing} onClick={() => editException(item)}>수정</Button>
        </Stack>)}
        {exceptions.filter((item) => item.localId === exceptionSelection).map((item) => <Dialog key={item.localId} open onClose={cancel} fullWidth maxWidth="sm" aria-labelledby="exception-editor">
          <DialogTitle id="exception-editor">예외 일정 추가 / 수정</DialogTitle>
          <DialogContent><Stack spacing={2} sx={{ pt: 1 }}>
            <TextField type="date" label="날짜" size="small" value={item.date} disabled={item.saved} onChange={(event) => changeException(item.localId, { date: event.target.value })} InputLabelProps={{ shrink: true }} sx={{ minWidth: 170 }} />
            <TextField select label="예외" size="small" value={item.is_closed ? 'closed' : 'special'} onChange={(event) => changeException(item.localId, { is_closed: event.target.value === 'closed' })} sx={{ minWidth: 140 }}><MenuItem value="closed">휴무</MenuItem><MenuItem value="special">특별 영업</MenuItem></TextField>
            {!item.is_closed && <Stack direction={{ xs: 'column', sm: 'row' }} gap={2}>
              <Stack spacing={0.5}><Typography variant="body2">영업 시작</Typography><SettingsTimeField label="예외 영업 시작" value={item.starts_at} onChange={(value) => changeException(item.localId, { starts_at: value })} /></Stack>
              <Stack spacing={0.5}><Typography variant="body2">영업 종료</Typography><SettingsTimeField label="예외 영업 종료" value={item.ends_at} onChange={(value) => changeException(item.localId, { ends_at: value })} /></Stack>
            </Stack>}
            <TextField label="메모" size="small" value={item.note} onChange={(event) => changeException(item.localId, { note: event.target.value })} sx={{ flex: 1 }} />
          </Stack></DialogContent>
          <DialogActions>{item.saved && <Button color="error" disabled={!canWrite} sx={{ mr: 'auto' }} onClick={() => deleteException(item)}>예외 삭제</Button>}<Button variant="outlined" disabled={busy} onClick={cancel}>취소</Button><Button variant="contained" disabled={!canWrite} onClick={() => saveException(item)}>저장하기</Button></DialogActions>
        </Dialog>)}
      </Stack></CardContent></Card>
    </Stack>}

    {active === '1E' && <Stack spacing={2}>
      {!editing && <Stack direction="row" justifyContent="flex-end"><Button variant="outlined" disabled={loading || Boolean(policyState?.pending_policy)} onClick={() => startEditor(policyState?.current_policy ? draftFromPolicy(policyState.current_policy) : { ...blankPolicy(), reservation_enabled: 'disabled', waitlist_enabled: 'disabled' })}>수정하기</Button></Stack>}

      {policyState?.current_policy && <CrmNoticeBanner noticeId="settings-current-policy" severity="success" sx={{ borderRadius: 2 }}>현재 버전 {policyState.current_policy.version} · 예약 {policyState.current_policy.reservation_enabled ? '사용' : '중지'} · 웨이팅 {policyState.current_policy.waitlist_enabled ? '사용' : '중지'} · {policyTimeText(policyState.current_policy.effective_from, policyTimezone)}부터 적용 중</CrmNoticeBanner>}
      {policyState?.pending_policy && <CrmNoticeBanner noticeId="settings-pending-policy" severity="warning" sx={{ borderRadius: 2 }}>버전 {policyState.pending_policy.version}이 {policyTimeText(policyState.pending_policy.effective_from, policyTimezone)}에 적용될 예정입니다. 적용 전에는 새 버전을 발행할 수 없습니다.{!policyState.current_policy && ' 현재 적용 중인 정책이 없어 매장 공개 준비는 아직 완료되지 않습니다.'}</CrmNoticeBanner>}
      {!policyState?.current_policy && !policyState?.pending_policy && <CrmNoticeBanner noticeId="settings-no-policy" severity="info" sx={{ borderRadius: 2 }}>현재 적용 중인 정책이 없습니다. 운영 기준을 선택한 뒤 새 버전을 발행해 주세요.</CrmNoticeBanner>}

      {!editing ? <Box sx={{ display: 'grid', gridTemplateColumns: { xs: '1fr', md: 'repeat(2, minmax(0, 1fr))' }, gap: 2 }}>
        <Card><CardContent><PolicyDetails title="예약 운영" rows={[
          ['예약 사용', policyState?.current_policy ? policyState.current_policy.reservation_enabled ? '사용' : '사용 안 함' : '—'],
          ['예약 간격', minutesText(policyState?.current_policy?.slot_minutes)],
          ['예상 체류시간', minutesText(policyState?.current_policy?.occupancy_minutes)],
          ['예약 전 좌석 확보', minutesText(policyState?.current_policy?.reservation_setup_minutes)],
          ['예약 입장 유예시간', minutesText(policyState?.current_policy?.no_show_grace_minutes)],
        ]} /></CardContent></Card>
        <Card><CardContent><PolicyDetails title="웨이팅 운영" rows={[
          ['웨이팅 사용', policyState?.current_policy ? policyState.current_policy.waitlist_enabled ? '사용' : '사용 안 함' : '—'],
          ['호출 후 입장 유예시간', minutesText(policyState?.current_policy?.waitlist_call_grace_minutes)],
        ]} /><CrmNoticeBanner noticeId="settings-call-grace" severity="info" sx={{ mt: 2 }}>호출 유예가 지나면 직원이 상태를 확인합니다.</CrmNoticeBanner></CardContent></Card>
      </Box> : <>
      <Box sx={{ display: 'grid', gridTemplateColumns: { xs: '1fr', md: 'repeat(2, minmax(0, 1fr))' }, gap: 2 }}>
        <Card variant="outlined" sx={{ borderRadius: 3, borderColor: '#E2E8F0' }}><CardContent sx={{ p: { xs: 2, sm: 2.5 }, '&:last-child': { pb: { xs: 2, sm: 2.5 } } }}><Stack spacing={2}>
          <Stack direction="row" spacing={1.25} alignItems="center"><Box sx={{ width: 36, height: 36, borderRadius: 2, bgcolor: '#E5EBF2', color: '#102841', display: 'grid', placeItems: 'center', fontWeight: 900 }}>01</Box><Box><Typography variant="h6" fontWeight={900}>예약 운영</Typography><Typography variant="caption" color="text.secondary">예약 접수와 좌석 운영 기준</Typography></Box></Stack>
          <FormControlLabel label="예약 사용" control={<Switch checked={policy.reservation_enabled === 'enabled'} onChange={(_, checked) => setPolicy((value) => ({ ...value, reservation_enabled: checked ? 'enabled' : 'disabled' }))} />} />
          <Box sx={{ display: 'grid', gridTemplateColumns: { xs: '1fr', sm: '1fr 1fr' }, gap: 1.5 }}>
            <TextField select label="예약 간격" value={policy.slot_minutes} onChange={(event) => setPolicy((value) => ({ ...value, slot_minutes: event.target.value }))} size="small" fullWidth disabled={policy.reservation_enabled !== 'enabled'} helperText="고객이 선택할 시작 시간 간격">
              <MenuItem value="">간격 선택</MenuItem>{minuteChoices(policyMinuteOptions.reservationInterval, policy.slot_minutes).map((minutes) => <MenuItem key={minutes} value={String(minutes)}>{minutes}분</MenuItem>)}
            </TextField>
            <TextField select label="예상 체류시간" value={policy.occupancy_minutes} onChange={(event) => setPolicy((value) => ({ ...value, occupancy_minutes: event.target.value }))} size="small" fullWidth disabled={policy.reservation_enabled !== 'enabled'} helperText="좌석 점유 계산 기준">
              <MenuItem value="">체류시간 선택</MenuItem>{minuteChoices(policyMinuteOptions.occupancyDuration, policy.occupancy_minutes).map((minutes) => <MenuItem key={minutes} value={String(minutes)}>{minutes}분</MenuItem>)}
            </TextField>
          </Box>
          <TextField select label="예약 전 좌석 확보 시간" value={policy.reservation_setup_minutes} onChange={(event) => setPolicy((value) => ({ ...value, reservation_setup_minutes: event.target.value }))} size="small" fullWidth disabled={policy.reservation_enabled !== 'enabled'} helperText="이 시간 전부터 새 착석을 막습니다. 빈 테이블은 예약자가 먼저 도착하면 즉시 입장할 수 있습니다.">
            {policyMinuteOptions.reservationSetup.map((minutes) => <MenuItem key={minutes} value={String(minutes)}>{minutes}분</MenuItem>)}
          </TextField>
          <TextField select label="예약 입장 유예시간" value={policy.no_show_grace_minutes} onChange={(event) => setPolicy((value) => ({ ...value, no_show_grace_minutes: event.target.value }))} size="small" fullWidth disabled={policy.reservation_enabled !== 'enabled'} helperText="유예 만료와 노쇼 확정은 별도 처리됩니다.">
            <MenuItem value="">유예시간 선택</MenuItem>{minuteChoices(policyMinuteOptions.reservationGrace, policy.no_show_grace_minutes).map((minutes) => <MenuItem key={minutes} value={String(minutes)}>{minutes}분</MenuItem>)}
          </TextField>
        </Stack></CardContent></Card>

        <Card variant="outlined" sx={{ borderRadius: 3, borderColor: '#E2E8F0' }}><CardContent sx={{ p: { xs: 2, sm: 2.5 }, '&:last-child': { pb: { xs: 2, sm: 2.5 } } }}><Stack spacing={2}>
          <Stack direction="row" spacing={1.25} alignItems="center"><Box sx={{ width: 36, height: 36, borderRadius: 2, bgcolor: '#edf1fb', color: '#465d94', display: 'grid', placeItems: 'center', fontWeight: 900 }}>02</Box><Box><Typography variant="h6" fontWeight={900}>웨이팅 운영</Typography><Typography variant="caption" color="text.secondary">현장 대기와 호출 후 응답 기준</Typography></Box></Stack>
          <FormControlLabel label="웨이팅 사용" control={<Switch checked={policy.waitlist_enabled === 'enabled'} onChange={(_, checked) => setPolicy((value) => ({ ...value, waitlist_enabled: checked ? 'enabled' : 'disabled' }))} />} />
          <TextField select label="호출 후 입장 유예시간" value={policy.waitlist_call_grace_minutes} onChange={(event) => setPolicy((value) => ({ ...value, waitlist_call_grace_minutes: event.target.value }))} size="small" fullWidth disabled={policy.waitlist_enabled !== 'enabled'} helperText="호출 후 고객 응답을 기다리는 시간">
            <MenuItem value="">유예시간 선택</MenuItem>{minuteChoices(policyMinuteOptions.waitlistCallGrace, policy.waitlist_call_grace_minutes).map((minutes) => <MenuItem key={minutes} value={String(minutes)}>{minutes}분</MenuItem>)}
          </TextField>
          <Paper variant="outlined" sx={{ p: 1.5, borderRadius: 2, bgcolor: '#f8f9fc', borderColor: '#E2E8F0' }}>
            <Typography variant="body2" fontWeight={800} sx={{ mb: .5 }}>호출 만료 안내</Typography><Typography variant="caption" color="text.secondary">호출 유예가 지나도 자동으로 노쇼 처리하지 않으며, 직원이 상태를 확인합니다.</Typography>
          </Paper>
        </Stack></CardContent></Card>
      </Box>

      <Card variant="outlined" sx={{ borderRadius: 3, borderColor: '#E2E8F0' }}><CardContent sx={{ p: { xs: 2, sm: 2.5 }, '&:last-child': { pb: { xs: 2, sm: 2.5 } } }}><Stack spacing={2}>
        <Box><Typography variant="h6" fontWeight={900}>새 정책 적용</Typography><Typography variant="body2" color="text.secondary" sx={{ mt: .4 }}>적용 시각부터 신규 접수에 사용됩니다. 기존 예약은 예약 당시 정책을 유지합니다.</Typography></Box>
        {policyState?.current_policy && <Box><Button variant="outlined" disabled={busy || Boolean(policyState.pending_policy)} onClick={() => setPolicy(draftFromPolicy(policyState.current_policy!))}>현재 정책 값을 입력칸에 불러오기</Button></Box>}
        <TextField select label="적용 방식" size="small" value={policy.activation} onChange={(event) => setPolicy((value) => ({ ...value, activation: event.target.value as PolicyDraft['activation'] }))} sx={{ maxWidth: 240 }}><MenuItem value="now">즉시 적용</MenuItem><MenuItem value="scheduled">미래 시각에 적용</MenuItem></TextField>
        {policy.activation === 'scheduled' && <PolicyEffectiveDatePicker value={policy.effective_from} timezone={policyTimezone} onChange={(effective_from) => setPolicy((value) => ({ ...value, effective_from }))} />}
        <CrmNoticeBanner noticeId="settings-end-of-day" severity="warning" sx={{ borderRadius: 2 }}>영업 종료만으로 예약을 노쇼 확정하거나 방문 처리하지 않습니다.</CrmNoticeBanner>
        <Stack direction={{ xs: 'column', sm: 'row' }} justifyContent="space-between" alignItems={{ sm: 'center' }} gap={1.5}>
          <Stack spacing={.5}><Chip label={policyState?.current_policy ? `현재 정책 · 버전 ${policyState.current_policy.version}` : '현재 정책 없음'} size="small" variant="outlined" sx={{ alignSelf: 'flex-start', fontWeight: 700 }} /><Typography variant="caption" color="text.secondary">발행 후 서버의 정책 버전과 적용 시각을 다시 조회합니다.</Typography></Stack>
          <Stack direction="row" gap={1}><Button variant="outlined" disabled={busy} onClick={cancel}>취소</Button><Button variant="contained" disabled={!canWrite || Boolean(policyState?.pending_policy) || !policyComplete(policy)} onClick={() => { setPolicyConfirmed(false); setPolicyReviewOpen(true); }}>발행 내용 검토</Button></Stack>
        </Stack>
      </Stack></CardContent></Card>

      <Dialog open={policyReviewOpen} onClose={() => setPolicyReviewOpen(false)} fullWidth maxWidth="sm" PaperProps={{ sx: { borderRadius: 3, overflow: 'hidden' } }}>
        <DialogTitle sx={{ bgcolor: '#F5F7FA', fontWeight: 900 }}>새 정책 버전 발행 전 확인</DialogTitle>
        <DialogContent><Stack spacing={1.25} sx={{ pt: 2 }}>
          <Paper variant="outlined" sx={{ p: 2, borderRadius: 2, bgcolor: '#fbfcfb' }}><Typography variant="body2" fontWeight={700}>예약 {policy.reservation_enabled === 'enabled' ? `사용 · 간격 ${policy.slot_minutes}분 · 체류 ${policy.occupancy_minutes}분 · 입장 유예 ${policy.no_show_grace_minutes}분` : '사용 안 함'}</Typography><Typography variant="body2" fontWeight={700} sx={{ mt: 1 }}>웨이팅 {policy.waitlist_enabled === 'enabled' ? `사용 · 호출 유예 ${policy.waitlist_call_grace_minutes}분` : '사용 안 함'}</Typography><Typography variant="caption" color="text.secondary" sx={{ display: 'block', mt: 1 }}>적용 시각 · {policy.activation === 'now' ? '발행 즉시' : `${policy.effective_from.replace('T', ' ')} (${policyTimezone})`}</Typography></Paper>
          <Alert severity="info" sx={{ borderRadius: 2 }}>확인 후 새 정책 버전을 서버에 발행합니다. 기존 예약·웨이팅의 정책은 유지됩니다.</Alert>
          <FormControlLabel
            control={<Checkbox checked={policyConfirmed} onChange={(_, checked) => setPolicyConfirmed(checked)} required />}
            label="기존 예약에는 기존 정책이 유지됨을 확인했습니다."
            sx={{ m: 0, p: 0.5, borderRadius: 2, border: '1px solid', borderColor: policyConfirmed ? 'primary.main' : 'divider' }}
          />
        </Stack></DialogContent>
        <DialogActions sx={{ px: 3, pb: 2.5 }}><Button onClick={() => setPolicyReviewOpen(false)}>닫기</Button><Button variant="contained" disabled={!policyConfirmed || busy || previewOnly || !store || Boolean(policyState?.pending_policy)} onClick={() => void publishPolicy()}>정책 발행</Button></DialogActions>
      </Dialog></>}
    </Stack>}

    {active === '1F' && (publication === 'complete' ? <Card><CardContent>
      <Stack alignItems="center" justifyContent="center" spacing={2} sx={{ minHeight: 400, textAlign: 'center' }}>
        <Box aria-hidden sx={{ borderRadius: '50%', bgcolor: '#EAF4EF', color: '#21694E', width: 56, height: 56, display: 'grid', placeItems: 'center', fontSize: 28 }}>✓</Box>
        <Typography variant="h5" fontWeight={900}>매장이 공개되었습니다.</Typography>
        <Typography color="text.secondary">이제 고객 화면에서 매장을 찾을 수 있습니다.</Typography>
        <Button variant="contained" onClick={() => { if (onStart) onStart(); else selectStep('1A'); }}>매장 운영 시작하기</Button>
      </Stack>
    </CardContent></Card> : publication === 'preview' ? <Box sx={{ display: 'grid', gridTemplateColumns: { xs: '1fr', md: 'minmax(0, 2fr) minmax(0, 1fr)' }, gap: 2 }}>
      <Card><CardContent><Typography variant="h6" fontWeight={800}>고객 상세 미리보기</Typography>
        <Paper variant="outlined" sx={{ maxWidth: 480, mx: 'auto', mt: 2, p: 2 }}>
          <Stack spacing={1.5}><Typography fontWeight={900}>EatLog</Typography><Typography variant="h6" fontWeight={800}>{settings?.name}</Typography>
            <Typography color="text.secondary">{settings?.address}</Typography>
            <Typography fontWeight={800}>메뉴</Typography>
            {menus.filter((item) => item.is_active).map((item) => <Stack key={item.localId} direction="row" justifyContent="space-between" gap={1}><Typography>{item.name}</Typography><Typography>{Number(item.current_price).toLocaleString('ko-KR')} {item.currency}</Typography></Stack>)}
            <Typography fontWeight={800}>영업시간</Typography>
            {week.map((day, i) => <Typography key={weekdays[i]} variant="body2">{weekdays[i]} · {day.mode === 'open' ? `${day.open} ~ ${day.close}${day.overnight ? ' (다음 날)' : ''}` : day.mode === 'closed' ? '휴무' : '미설정'}</Typography>)}
          </Stack>
        </Paper>
      </CardContent></Card>
      <Card><CardContent><Stack spacing={2}><Typography variant="h6" fontWeight={800}>공개 안내</Typography><Typography color="text.secondary">매장 정보를 확인한 뒤 고객용 화면에 공개합니다.</Typography>
        <Button variant="contained" disabled={!canWrite || !readiness?.ready || readiness.is_published || settings?.role_code !== 'owner'} onClick={() => void publishStore()}>매장 공개</Button>
        <Button variant="outlined" disabled={busy} onClick={() => setPublication('check')}>이전 단계</Button>
      </Stack></CardContent></Card>
    </Box> : <Card><CardContent><Stack spacing={2}>
      <Typography variant="h6" fontWeight={800}>운영에 필요한 설정을 완료해 주세요.</Typography>
      {readiness ? <>
        {readinessSteps.map((step) => <Paper key={step.id} variant="outlined" sx={{ p: 1.5 }}>
          <Stack direction="row" alignItems="center" justifyContent="space-between" flexWrap="wrap" gap={1}>
            <Box><Typography fontWeight={700}><Box component="span" aria-hidden sx={{ mr: 1 }}>{step.complete ? '☑' : '☐'}</Box>{step.title} · {step.complete ? '완료' : '미완료'}</Typography>
              {!step.complete && <Typography variant="caption" color="text.secondary">{step.missing.map((check) => readinessLabels[check.key] || check.key).join(', ')}</Typography>}
            </Box>
            <Button variant="outlined" size="small" onClick={() => selectStep(step.id)}>설정 확인</Button>
          </Stack>
        </Paper>)}
        {readiness.ready && !readiness.is_published && <CrmNoticeBanner noticeId="settings-ready" severity="success">운영 준비가 완료되었습니다. 매장 공개 단계로 이동할 수 있습니다.</CrmNoticeBanner>}
        {settings?.role_code !== 'owner' && <Typography variant="caption" color="text.secondary">매장 공개는 점주 계정만 할 수 있습니다.</Typography>}
        <Stack direction="row" justifyContent="flex-end" gap={1}>
          <Button variant="outlined" onClick={() => selectStep('1A')}>취소</Button>
          <Button variant="contained" disabled={!canWrite || !readiness.ready || !unpublishedOwner} onClick={previewStore}>매장 공개 미리보기</Button>
        </Stack>
      </> : <CrmNoticeBanner noticeId="settings-no-readiness" severity="info">공개 준비 상태가 없습니다.</CrmNoticeBanner>}
    </Stack></CardContent></Card>)}
    <MessageDialog open={readyDialog && unpublishedOwner && canWrite && !editing && !feedback} onClose={() => setReadyDialog(false)} tone="success"
      title="매장 공개 준비가 끝났습니다" description="아직 고객 검색에는 표시되지 않습니다. 매장 정보를 미리 보고 ‘매장 공개’를 눌러 주세요.">
      <Button variant="outlined" onClick={() => setReadyDialog(false)}>나중에</Button>
      <Button autoFocus variant="contained" onClick={previewStore}>매장 공개 미리보기</Button>
    </MessageDialog>
    <MessageDialog open={Boolean(leave || feedback)} onClose={() => { feedback?.onDismiss?.(); setLeave(null); setFeedback(null); }}
      tone={leave ? 'notice' : feedback?.retry ? 'error' : 'success'}
      title={leave ? '저장하지 않은 변경사항이 있습니다.' : feedback?.title}
      description={leave ? '이 페이지를 나가면 수정한 내용이 저장되지 않습니다.' : feedback?.message}>
        {(leave || feedback?.retry) && <Button autoFocus variant="outlined" onClick={() => { setLeave(null); setFeedback(null); }}>{leave ? active === '1B' ? '계속 수정' : '취소' : '닫기'}</Button>}
        <Button autoFocus={!leave && !feedback?.retry} variant="contained" onClick={() => {
          const action = leave || feedback?.retry || feedback?.onDismiss;
          setLeave(null); setFeedback(null); action?.();
        }}>{leave ? active === '1B' ? '변경사항 폐기' : '나가기' : feedback?.retry ? '다시 시도' : '확인'}</Button>
    </MessageDialog>
    <MessageDialog open={Boolean(menuToDelete)} onClose={() => setMenuToDelete(null)} tone="delete"
      title={`${menuToDelete?.name ?? ''} 메뉴를 영구 삭제할까요?`} description="과거 주문 기록은 유지됩니다.">
      <Button autoFocus variant="outlined" onClick={() => setMenuToDelete(null)}>취소</Button>
      <Button variant="contained" color="error" onClick={() => {
        const id = menuToDelete?.menu_item_id;
        setMenuToDelete(null);
        if (id) void perform(() => settingsRequest(`${base}/settings/menu/${encodeURIComponent(id)}`, { method: 'DELETE' }), '메뉴를 영구 삭제했습니다.');
      }}>삭제하기</Button>
    </MessageDialog>
  </Stack></ThemeProvider>;
}

function PolicyDetails({ title, rows }: { title: string; rows: [string, string][] }) {
  return <Stack spacing={1.5}><Typography component="h2" variant="h6" fontWeight={800}>{title}</Typography>
    <Stack component="dl" spacing={1.5} sx={{ m: 0 }}>{rows.map(([label, value]) => <Box key={label} sx={{ pb: 1, borderBottom: '1px solid', borderColor: 'divider' }}>
      <Typography component="dt" variant="body2" color="text.secondary">{label}</Typography><Typography component="dd" sx={{ m: 0 }}>{value}</Typography>
    </Box>)}</Stack>
  </Stack>;
}
const minutesText = (value: number | null | undefined) => value == null ? '—' : `${value}분`;

const openingHours = Array.from({ length: 24 }, (_, hour) => String(hour).padStart(2, '0'));
const openingMinutes = ['00', '30'];

function SettingsTimeField({ label, value, disabled, onChange }: { label: string; value: string; disabled?: boolean; onChange: (value: string) => void }) {
  const [open, setOpen] = React.useState(false);
  const [hour, setHour] = React.useState('');
  const [minute, setMinute] = React.useState('');
  const canApply = openingHours.includes(hour) && openingMinutes.includes(minute);
  const dialogLabel = React.useId();
  return <>
    <Button size="small" variant="outlined" fullWidth aria-label={label} aria-haspopup="dialog" disabled={disabled} onClick={() => {
      const [h, m = '00'] = value.split(':');
      setHour(h);
      setMinute(openingMinutes.includes(m) ? m : '');
      setOpen(true);
    }} sx={{ minWidth: 76, whiteSpace: 'nowrap' }}>{value || '시간 선택'}</Button>
    <Dialog open={open} onClose={() => setOpen(false)} fullWidth maxWidth="xs" aria-labelledby={dialogLabel}>
      <DialogTitle id={dialogLabel}>시간 선택</DialogTitle>
      <DialogContent><Stack spacing={2} sx={{ pt: 1 }}><Typography variant="body2" color="text.secondary">{label}</Typography>
        <Stack direction="row" spacing={1.5} alignItems="center">
          <TextField select label="시" size="small" fullWidth value={hour} onChange={event => setHour(event.target.value)}
            SelectProps={{ MenuProps: { PaperProps: { sx: { maxHeight: 300 } } } }}>
            {openingHours.map(h => <MenuItem key={h} value={h}>{h}시</MenuItem>)}
          </TextField>
          <Typography aria-hidden="true">:</Typography>
          <TextField select label="분" size="small" fullWidth value={minute} onChange={event => setMinute(event.target.value)}>
            {openingMinutes.map(m => <MenuItem key={m} value={m}>{m}분</MenuItem>)}
          </TextField>
        </Stack>
        {value && !minute && <Typography variant="body2">기존 시각은 {value}입니다. 변경하려면 분을 선택해 주세요.</Typography>}
      </Stack></DialogContent>
      <DialogActions sx={{ px: 3, pb: 3 }}>
        {value && <Button sx={{ mr: 'auto' }} onClick={() => { onChange(''); setOpen(false); }}>지우기</Button>}
        <Button variant="outlined" onClick={() => setOpen(false)}>취소</Button>
        <Button variant="contained" disabled={!canApply} onClick={() => { onChange(`${hour}:${minute}`); setOpen(false); }}>확인</Button>
      </DialogActions>
    </Dialog>
  </>;
}

function policyComplete(policy: PolicyDraft) {
  const positive = (value: string) => /^\d+$/.test(value) && Number(value) > 0;
  const nonNegative = (value: string) => /^\d+$/.test(value);
  return policy.reservation_enabled !== '' && policy.waitlist_enabled !== ''
    && (policy.reservation_enabled !== 'enabled' || (positive(policy.slot_minutes) && positive(policy.occupancy_minutes) && policyMinuteOptions.reservationSetup.includes(Number(policy.reservation_setup_minutes)) && nonNegative(policy.no_show_grace_minutes)))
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
    <Button variant="outlined" onClick={openPicker} sx={{ width: '100%', minHeight: 76, justifyContent: 'flex-start', textAlign: 'left', px: 2, py: 1.25, borderRadius: 2.5, borderColor: '#d5e2da', bgcolor: '#F5F7FA', color: 'text.primary', '&:hover': { borderColor: '#102841', bgcolor: '#f5faf6' } }}>
      <Box sx={{ width: 42, height: 42, mr: 1.5, borderRadius: 2, bgcolor: '#E5EBF2', color: '#102841', display: 'grid', placeItems: 'center', flexShrink: 0 }}><svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><rect x="3.5" y="5" width="17" height="16" rx="2"/><path d="M7.5 3v4M16.5 3v4M3.5 9.5h17"/></svg></Box>
      <Box sx={{ flex: 1, minWidth: 0 }}><Typography variant="caption" color="text.secondary" sx={{ display: 'block' }}>새 정책 적용 시각 · {timezone}</Typography><Typography fontWeight={800} sx={{ mt: .25, overflow: 'hidden', textOverflow: 'ellipsis' }}>{formattedValue}</Typography></Box>
      <ChevronIcon size={18} sx={{ ml: 1, color: '#60746a' }} />
    </Button>
    <Dialog open={open} onClose={() => setOpen(false)} fullWidth maxWidth="xs" PaperProps={{ sx: { borderRadius: 3, overflow: 'hidden' } }}>
      <DialogTitle sx={{ bgcolor: '#102841', color: '#fff', py: 2 }}><Typography fontWeight={900}>적용 날짜와 시각</Typography><Typography variant="caption" sx={{ color: '#d9ebe1' }}>매장 시간대 · {timezone}</Typography></DialogTitle>
      <DialogContent sx={{ pt: 2.5 }}>
        <Stack direction="row" alignItems="center" justifyContent="space-between" sx={{ mb: 1.5 }}>
          <Button aria-label="이전 달" onClick={() => setViewDate((date) => new Date(date.getFullYear(), date.getMonth() - 1, 1))} sx={{ minWidth: 40 }}><ChevronIcon size={18} sx={{ transform: 'scaleX(-1)' }} /></Button>
          <Typography fontWeight={900}>{viewDate.toLocaleDateString('ko-KR', { year: 'numeric', month: 'long' })}</Typography>
          <Button aria-label="다음 달" onClick={() => setViewDate((date) => new Date(date.getFullYear(), date.getMonth() + 1, 1))} sx={{ minWidth: 40 }}><ChevronIcon size={18} /></Button>
        </Stack>
        <Box sx={{ display: 'grid', gridTemplateColumns: 'repeat(7, minmax(0, 1fr))', mb: .75 }}>{['월', '화', '수', '목', '금', '토', '일'].map((day) => <Typography key={day} variant="caption" align="center" color="text.secondary" fontWeight={800} sx={{ py: .75 }}>{day}</Typography>)}</Box>
        <Box sx={{ display: 'grid', gridTemplateColumns: 'repeat(7, minmax(0, 1fr))', gap: .5 }}>{days.map((date) => {
          const key = localDateKey(date); const inMonth = date.getMonth() === viewDate.getMonth(); const selected = key === draftDate;
          return <Button key={key} disabled={key < today || !inMonth} aria-label={key} aria-pressed={selected} onClick={() => setDraftDate(key)} sx={{ minWidth: 0, aspectRatio: '1 / 1', p: 0, borderRadius: 2, color: selected ? '#fff' : key === today ? '#102841' : 'text.primary', fontWeight: selected || key === today ? 900 : 500, bgcolor: selected ? '#102841' : 'transparent', '&:hover': { bgcolor: selected ? '#1e4c3e' : '#edf5ef' }, '&.Mui-disabled': { color: 'text.disabled' } }}>{date.getDate()}</Button>;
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
          {draftDate && <Paper variant="outlined" sx={{ p: 1.25, borderRadius: 2, bgcolor: '#F5F7FA', borderColor: '#e3ece6' }}><Typography variant="caption" color="text.secondary">선택한 적용 시각</Typography><Typography fontWeight={800}>{draftDate}{draftHour ? ` · ${period} ${draftHour}시` : ''}</Typography></Paper>}
        </Stack>
      </DialogContent>
      <DialogActions sx={{ px: 3, pb: 2.5 }}><Button onClick={() => setOpen(false)}>취소</Button><Button variant="contained" disabled={!canApply} onClick={() => { onChange(`${draftDate}T${selectedTime}`); setOpen(false); }} sx={{ borderRadius: 2, px: 2 }}>적용 시각 선택</Button></DialogActions>
    </Dialog>
  </>;
}
