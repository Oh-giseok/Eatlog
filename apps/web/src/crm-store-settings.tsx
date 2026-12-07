import React from 'react';
import { Alert, Box, Button, Card, CardContent, Chip, Divider, MenuItem, Paper, Stack, TextField, Typography } from '@mui/material';
import type { StoreAccess } from './auth-client';
import { FreeFloorPlanDraft, type DraftTable } from './free-floor-plan-draft';
import { settingsRequest, uploadMenuImage } from './store-settings-client';
import type { FloorPlan, HoursException, StoreHours, StoreMenu, StoreSettings, StoreTable, WeeklyPeriod } from './store-settings-client';

type Step = '1A' | '1B' | '1C' | '1D';
type Day = { mode: 'unset' | 'open' | 'closed'; open: string; close: string; breakStart: string; breakEnd: string; overnight: boolean };
type MenuRow = StoreMenu & { localId: string };
type ExceptionRow = { localId: string; saved: boolean; date: string; is_closed: boolean; starts_at: string; ends_at: string; note: string };

const stepInfo: { id: Step; title: string; summary: string }[] = [
  { id: '1A', title: '기본 정보', summary: '매장명 · 주소 · 시간대' },
  { id: '1B', title: '테이블·배치도', summary: '자유 배치 · 발행' },
  { id: '1C', title: '메뉴·가격', summary: '이미지 · 판매 상태' },
  { id: '1D', title: '영업시간·예외', summary: '주간 영업 · 날짜 예외' },
];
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
  const [active, setActive] = React.useState<Step>(() => previewOnly && new URLSearchParams(window.location.search).get('step') === '1B' ? '1B' : '1A');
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
  const nextTableId = React.useRef(1);
  const base = store ? `/stores/${encodeURIComponent(store.store_id)}` : '';

  const reload = React.useCallback(async () => {
    if (!store || previewOnly) return;
    const [info, resources, plans, menu, hours] = await Promise.all([
      settingsRequest<StoreSettings>(`${base}/settings`),
      settingsRequest<StoreTable[]>(`${base}/settings/tables`),
      settingsRequest<FloorPlan[]>(`${base}/settings/floor-plans`),
      settingsRequest<StoreMenu[]>(`${base}/settings/menu`),
      settingsRequest<StoreHours>(`${base}/settings/hours`),
    ]);
    const currentPlan = plans.find((item) => item.status === 'draft')
      ?? plans.find((item) => item.status === 'published' && item.effective_to === null)
      ?? plans[0] ?? null;
    const placements = new Map(currentPlan?.placements.map((item) => [item.table_id, item]));
    setSettings(info); setName(info.name); setAddress(info.address); setTimezone(info.timezone);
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

  return <Stack spacing={2}>
    {previewOnly && <Alert severity="warning">개발 미리보기입니다. 로그인한 매장이 없어 저장은 비활성화됩니다.</Alert>}
    {loading && <Alert severity="info">매장 설정을 불러오는 중입니다…</Alert>}
    {error && <Alert severity="error" onClose={() => setError('')}>{error}</Alert>}
    {notice && <Alert severity="success" onClose={() => setNotice('')}>{notice}</Alert>}
    <Card><CardContent>
      <Stack direction={{ xs: 'column', sm: 'row' }} justifyContent="space-between" gap={1}>
        <Box><Typography variant="h6" fontWeight={900}>매장 설정 진행</Typography><Typography variant="body2" color="text.secondary">{settings ? `${settings.name} · ${settings.is_published ? '고객 공개' : '고객 비공개'}` : store?.name ?? '매장 정보 없음'}</Typography></Box>
        <Button variant="outlined" disabled={!store || busy || previewOnly} onClick={() => void reload().catch((cause) => setError(String(cause)))}>서버에서 다시 조회</Button>
      </Stack>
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
  </Stack>;
}
