import React from 'react';
import {
  Alert, Box, Button, Card, CardContent, Chip, Divider, IconButton,
  MenuItem, Paper, Stack, TextField, Typography,
} from '@mui/material';
import type { StoreAccess } from './auth-client';

type SettingsStep = '1A' | '1B' | '1C' | '1D';
type DayMode = 'unset' | 'open' | 'closed';
type DayHours = { mode: DayMode; open: string; close: string; breakStart: string; breakEnd: string; overnight: boolean };
type ExceptionHours = { id: number; date: string; mode: 'unset' | 'closed' | 'special'; open: string; close: string; breakStart: string; breakEnd: string; overnight: boolean };
type DraftTable = { id: number; name: string; minimum: string; maximum: string; status: string; position: string };
type DraftMenu = { id: number; name: string; price: string; currency: string; saleStatus: string };

const steps: { id: SettingsStep; title: string; summary: string }[] = [
  { id: '1A', title: '기본 정보', summary: '매장명 · 주소 · 시간대' },
  { id: '1B', title: '테이블·배치도', summary: '좌석 목록 · 배치도 발행' },
  { id: '1C', title: '메뉴·가격', summary: '메뉴 정보 · 판매 상태' },
  { id: '1D', title: '영업시간·예외', summary: '주간 운영 · 휴무·특별 영업' },
];
const weekdays = ['월요일', '화요일', '수요일', '목요일', '금요일', '토요일', '일요일'];
const blankDay = (): DayHours => ({ mode: 'unset', open: '', close: '', breakStart: '', breakEnd: '', overnight: false });
const fieldSx = { minWidth: { xs: '100%', sm: 160 }, flex: 1 };

function timeIssues(value: Pick<DayHours, 'mode' | 'open' | 'close' | 'breakStart' | 'breakEnd' | 'overnight'>) {
  const issues: string[] = [];
  if (value.mode === 'open' && (!value.open || !value.close)) issues.push('영업 시작과 종료 시각을 모두 입력해 주세요.');
  if (!!value.breakStart !== !!value.breakEnd) issues.push('브레이크 시작·종료 시각을 함께 입력해 주세요.');
  if (value.open && value.close && value.open >= value.close && !value.overnight) issues.push('종료 시각이 시작 시각보다 이르면 자정 넘김을 선택해 주세요.');
  return issues;
}

function UnconnectedSave() {
  return <Button variant="contained" disabled>저장 API 연결 대기</Button>;
}

function TimeField({ label, value, disabled, onChange }: { label: string; value: string; disabled: boolean; onChange: (value: string) => void }) {
  return <TextField size="small" type="time" label={label} value={value} disabled={disabled} onChange={(event) => onChange(event.target.value)} InputLabelProps={{ shrink: true }} sx={fieldSx} />;
}

export function CrmStoreSettings({ store, previewOnly = false }: { store: StoreAccess | null; previewOnly?: boolean }) {
  const [active, setActive] = React.useState<SettingsStep>('1A');
  const [storeName, setStoreName] = React.useState(store?.name ?? '');
  const [address, setAddress] = React.useState('');
  const [timezone, setTimezone] = React.useState('');
  const [tables, setTables] = React.useState<DraftTable[]>([]);
  const [menus, setMenus] = React.useState<DraftMenu[]>([]);
  const [week, setWeek] = React.useState<Record<string, DayHours>>(() => Object.fromEntries(weekdays.map((day) => [day, blankDay()])));
  const [exceptions, setExceptions] = React.useState<ExceptionHours[]>([]);
  const [nextId, setNextId] = React.useState(1);

  const addTable = () => { setTables((current) => [...current, { id: nextId, name: '', minimum: '', maximum: '', status: '', position: '' }]); setNextId((id) => id + 1); };
  const addMenu = () => { setMenus((current) => [...current, { id: nextId, name: '', price: '', currency: 'KRW', saleStatus: '' }]); setNextId((id) => id + 1); };
  const addException = () => { setExceptions((current) => [...current, { id: nextId, date: '', mode: 'unset', open: '', close: '', breakStart: '', breakEnd: '', overnight: false }]); setNextId((id) => id + 1); };
  const updateWeek = (day: string, change: Partial<DayHours>) => setWeek((current) => ({ ...current, [day]: { ...current[day], ...change } }));

  return (
    <Stack spacing={2}>
      <Alert severity="warning">
        <Stack direction={{ xs: 'column', md: 'row' }} justifyContent="space-between" alignItems={{ md: 'center' }} gap={1}>
          <Box>
            <Typography fontWeight={900}>{previewOnly ? '개발 미리보기 · 매장 데이터 없음' : '매장 설정 API 미연결'}</Typography>
            <Typography variant="body2">저장된 주소·테이블·메뉴·영업시간을 불러오지 않습니다. 입력과 임시 행 추가는 화면 안에서만 유지되며 서버에 저장되지 않습니다.</Typography>
          </Box>
        </Stack>
      </Alert>

      <Card>
        <CardContent>
          <Stack direction={{ xs: 'column', md: 'row' }} justifyContent="space-between" gap={1}>
            <Box><Typography variant="h6" fontWeight={900}>매장 설정 진행</Typography><Typography variant="body2" color="text.secondary">{store ? `${store.name} · ${store.role_code}` : '매장 정보 미연결'}</Typography></Box>
            <Stack direction="row" spacing={1}><Chip color="warning" label="설정 조회 API 대기" /><Chip variant="outlined" label="저장 안 됨" /></Stack>
          </Stack>
          <Stack direction={{ xs: 'column', sm: 'row' }} spacing={1} sx={{ mt: 2 }}>
            {steps.map((step) => <Button key={step.id} onClick={() => setActive(step.id)} variant={active === step.id ? 'contained' : 'outlined'} sx={{ flex: 1, justifyContent: 'flex-start', minHeight: 62, textAlign: 'left' }}>
              <Box><Typography fontWeight={800}>{step.id}　{step.title}</Typography><Typography variant="caption" sx={{ display: 'block', opacity: 0.8 }}>{step.summary} · API 미연결</Typography></Box>
            </Button>)}
          </Stack>
        </CardContent>
      </Card>

      {active === '1A' && <Card><CardContent>
        <Stack spacing={2}>
          <Box><Typography variant="h6" fontWeight={900}>1A 기본 정보·진행 상태</Typography><Typography variant="body2" color="text.secondary">{store ? '현재 계정에 연결된 매장 이름만 표시합니다.' : '미리보기에는 매장 데이터가 연결되어 있지 않습니다.'} 주소와 시간대는 저장된 값을 아직 불러오지 못했습니다.</Typography></Box>
          <Divider />
          <TextField label="매장 이름" value={storeName} onChange={(event) => setStoreName(event.target.value)} size="small" fullWidth helperText={store ? '현재 매장 이름 · 수정은 화면 임시 입력이며 서버 저장 전' : '미리보기에는 매장 정보가 없습니다. 화면 임시 입력만 가능합니다.'} />
          <TextField label="주소" value={address} onChange={(event) => setAddress(event.target.value)} size="small" fullWidth placeholder="주소 입력" helperText="저장된 주소 정보는 API 연결 후 표시됩니다." />
          <TextField select label="시간대" value={timezone} onChange={(event) => setTimezone(event.target.value)} size="small" fullWidth>
            <MenuItem value="" disabled>시간대 선택</MenuItem><MenuItem value="Asia/Seoul">Asia/Seoul (UTC+09:00)</MenuItem><MenuItem value="Asia/Tokyo">Asia/Tokyo (UTC+09:00)</MenuItem><MenuItem value="America/Los_Angeles">America/Los_Angeles</MenuItem>
          </TextField>
          <Alert severity="info">진행 상태는 서버의 설정 저장 결과를 조회한 뒤 표시합니다. 신규 매장은 비공개 상태를 유지하며, 이 화면에서는 공개할 수 없습니다.</Alert>
          <Box><UnconnectedSave /></Box>
        </Stack>
      </CardContent></Card>}

      {active === '1B' && <Stack spacing={2}>
        <Card><CardContent>
          <Stack direction={{ xs: 'column', sm: 'row' }} justifyContent="space-between" gap={1}>
            <Box><Typography variant="h6" fontWeight={900}>1B 테이블 목록</Typography><Typography variant="body2" color="text.secondary">저장된 테이블은 아직 조회되지 않았습니다.</Typography></Box>
            <Button variant="outlined" onClick={addTable}>＋ 임시 테이블 행 추가</Button>
          </Stack>
          {tables.length === 0 ? <Paper variant="outlined" sx={{ p: 3, mt: 2, textAlign: 'center', color: 'text.secondary' }}>테이블 목록 API 연결 대기 · 아직 등록된 좌석 데이터로 간주할 항목이 없습니다.</Paper> : <Stack spacing={1.5} sx={{ mt: 2 }}>{tables.map((table) => <Paper variant="outlined" key={table.id} sx={{ p: 1.5 }}><Stack direction={{ xs: 'column', sm: 'row' }} spacing={1}><TextField label="테이블 이름" size="small" value={table.name} onChange={(event) => setTables((rows) => rows.map((row) => row.id === table.id ? { ...row, name: event.target.value } : row))} sx={fieldSx} /><TextField label="최소 인원" type="number" size="small" value={table.minimum} onChange={(event) => setTables((rows) => rows.map((row) => row.id === table.id ? { ...row, minimum: event.target.value } : row))} sx={fieldSx} /><TextField label="최대 인원" type="number" size="small" value={table.maximum} onChange={(event) => setTables((rows) => rows.map((row) => row.id === table.id ? { ...row, maximum: event.target.value } : row))} sx={fieldSx} /><TextField select label="사용 상태" size="small" value={table.status} onChange={(event) => setTables((rows) => rows.map((row) => row.id === table.id ? { ...row, status: event.target.value } : row))} sx={fieldSx}><MenuItem value="" disabled>선택</MenuItem><MenuItem value="active">사용</MenuItem><MenuItem value="inactive">미사용</MenuItem></TextField><TextField select label="임시 배치 위치" size="small" value={table.position} onChange={(event) => setTables((rows) => rows.map((row) => row.id === table.id ? { ...row, position: event.target.value } : row))} sx={fieldSx}><MenuItem value="">미배치</MenuItem>{Array.from({ length: 12 }, (_, index) => <MenuItem key={index} value={`${Math.floor(index / 4) + 1}-${(index % 4) + 1}`}>{Math.floor(index / 4) + 1}행 {index % 4 + 1}열</MenuItem>)}</TextField><IconButton aria-label="임시 테이블 행 삭제" onClick={() => setTables((rows) => rows.filter((row) => row.id !== table.id))}>×</IconButton></Stack><Typography variant="caption" color="text.secondary">브라우저 임시 입력 · 저장되지 않음</Typography></Paper>)}</Stack>}
          <Box sx={{ mt: 2 }}><UnconnectedSave /></Box>
        </CardContent></Card>
        <Card><CardContent>
          <Stack direction={{ xs: 'column', sm: 'row' }} justifyContent="space-between" gap={1}><Box><Typography variant="h6" fontWeight={900}>배치도 초안</Typography><Typography variant="body2" color="text.secondary">발행된 배치도만 고객 예약에 사용됩니다.</Typography></Box><Button variant="outlined" disabled>배치도 발행 API 대기</Button></Stack>
          {tables.length === 0 ? <Box sx={{ mt: 2, minHeight: 220, border: '1px dashed', borderColor: 'divider', borderRadius: 1, display: 'grid', placeItems: 'center', bgcolor: '#fafcfb', textAlign: 'center', p: 2 }}><Typography color="text.secondary">저장된 테이블·배치도 데이터가 없습니다.<br />임시 테이블 행을 추가하면 이곳에서 위치를 미리 볼 수 있습니다.</Typography></Box> : <Box sx={{ mt: 2, display: 'grid', gridTemplateColumns: 'repeat(4, minmax(0, 1fr))', gap: 1, border: '1px dashed', borderColor: 'divider', borderRadius: 1, p: 1.5, bgcolor: '#fafcfb' }}>{Array.from({ length: 12 }, (_, index) => { const position = `${Math.floor(index / 4) + 1}-${index % 4 + 1}`; const placed = tables.filter((table) => table.position === position); return <Paper key={position} variant="outlined" sx={{ minHeight: 76, p: 1, display: 'grid', placeItems: 'center', textAlign: 'center', bgcolor: placed.length ? '#e8f4f1' : '#fff', borderColor: placed.length > 1 ? 'error.main' : 'divider' }}>{placed.length ? <Typography variant="caption" fontWeight={800}>{placed.length > 1 ? '중복 배치' : placed[0].name || '이름 없는 임시 테이블'}</Typography> : <Typography variant="caption" color="text.disabled">미배치</Typography>}</Paper>; })}</Box>}
        </CardContent></Card>
      </Stack>}

      {active === '1C' && <Card><CardContent>
        <Stack spacing={2}>
          <Stack direction={{ xs: 'column', sm: 'row' }} justifyContent="space-between" gap={1}><Box><Typography variant="h6" fontWeight={900}>1C 메뉴·가격</Typography><Typography variant="body2" color="text.secondary">저장된 메뉴는 아직 조회되지 않았습니다. 입력한 가격은 주문 금액에 사용되지 않습니다.</Typography></Box><Button variant="outlined" onClick={addMenu}>＋ 임시 메뉴 행 추가</Button></Stack>
          {menus.length === 0 ? <Paper variant="outlined" sx={{ p: 3, textAlign: 'center', color: 'text.secondary' }}>메뉴 목록 API 연결 대기 · 메뉴를 실제 운영 데이터로 표시하지 않습니다.</Paper> : <Stack spacing={1.5}>{menus.map((menu) => <Paper variant="outlined" key={menu.id} sx={{ p: 1.5 }}><Stack direction={{ xs: 'column', sm: 'row' }} spacing={1}><TextField label="메뉴명" size="small" value={menu.name} onChange={(event) => setMenus((rows) => rows.map((row) => row.id === menu.id ? { ...row, name: event.target.value } : row))} sx={fieldSx} /><TextField label="가격" type="number" size="small" value={menu.price} onChange={(event) => setMenus((rows) => rows.map((row) => row.id === menu.id ? { ...row, price: event.target.value } : row))} sx={fieldSx} /><TextField select label="통화" size="small" value={menu.currency} onChange={(event) => setMenus((rows) => rows.map((row) => row.id === menu.id ? { ...row, currency: event.target.value } : row))} sx={{ minWidth: 110 }}><MenuItem value="KRW">KRW</MenuItem><MenuItem value="USD">USD</MenuItem></TextField><TextField select label="판매 상태" size="small" value={menu.saleStatus} onChange={(event) => setMenus((rows) => rows.map((row) => row.id === menu.id ? { ...row, saleStatus: event.target.value } : row))} sx={fieldSx}><MenuItem value="" disabled>선택</MenuItem><MenuItem value="active">판매</MenuItem><MenuItem value="inactive">판매 중지</MenuItem></TextField><IconButton aria-label="임시 메뉴 행 삭제" onClick={() => setMenus((rows) => rows.filter((row) => row.id !== menu.id))}>×</IconButton></Stack><Typography variant="caption" color="text.secondary">브라우저 임시 입력 · 저장되지 않음</Typography></Paper>)}</Stack>}
          <Alert severity="info">POS 메뉴 선택은 같은 매장의 활성 메뉴 API와 연결한 뒤 사용할 수 있습니다. 메뉴 UUID를 임의로 입력하거나 임시 메뉴로 주문을 만들지 않습니다.</Alert>
          <Box><UnconnectedSave /></Box>
        </Stack>
      </CardContent></Card>}

      {active === '1D' && <Stack spacing={2}>
        <Card><CardContent>
          <Stack spacing={1.5}>
            <Box><Typography variant="h6" fontWeight={900}>1D 영업시간·휴무 예외</Typography><Typography variant="body2" color="text.secondary">주간 영업시간과 브레이크 타임을 입력하는 화면 초안입니다. 저장된 시간은 아직 불러오지 않았습니다.</Typography></Box>
            <Alert severity="info">모든 요일은 미설정으로 시작합니다. 영업/휴무를 선택하고 시간을 입력할 수 있지만 현재는 브라우저 임시 입력이며 고객 예약 가능 시간에 반영되지 않습니다.</Alert>
            <Divider />
            {weekdays.map((day) => {
              const value = week[day];
              const isOpen = value.mode === 'open';
              return <Paper variant="outlined" key={day} sx={{ p: 1.5 }}>
                <Stack spacing={1.25}>
                  <Stack direction={{ xs: 'column', sm: 'row' }} alignItems={{ sm: 'center' }} spacing={1}>
                    <Typography fontWeight={800} sx={{ minWidth: 75 }}>{day}</Typography>
                    <TextField select size="small" label="운영 상태" value={value.mode} onChange={(event) => updateWeek(day, { mode: event.target.value as DayMode })} sx={{ minWidth: 150 }}><MenuItem value="unset">미설정</MenuItem><MenuItem value="open">영업</MenuItem><MenuItem value="closed">휴무</MenuItem></TextField>
                    {value.mode === 'closed' && <Chip label="휴무(임시)" />}
                  </Stack>
                  {isOpen && <Stack direction={{ xs: 'column', md: 'row' }} spacing={1} alignItems={{ md: 'center' }}>
                    <TimeField label="영업 시작" value={value.open} disabled={!isOpen} onChange={(open) => updateWeek(day, { open })} />
                    <TimeField label="영업 종료" value={value.close} disabled={!isOpen} onChange={(close) => updateWeek(day, { close })} />
                    <TimeField label="브레이크 시작 (선택)" value={value.breakStart} disabled={!isOpen} onChange={(breakStart) => updateWeek(day, { breakStart })} />
                    <TimeField label="브레이크 종료 (선택)" value={value.breakEnd} disabled={!isOpen} onChange={(breakEnd) => updateWeek(day, { breakEnd })} />
                    <Button variant={value.overnight ? 'contained' : 'outlined'} onClick={() => updateWeek(day, { overnight: !value.overnight })}>{value.overnight ? '다음 날 종료' : '자정 넘김'}</Button>
                  </Stack>}
                  {isOpen && timeIssues(value).map((issue) => <Typography key={issue} variant="caption" color="error">{issue}</Typography>)}
                </Stack>
              </Paper>;
            })}
            <Typography variant="caption" color="text.secondary">영업 종료 시각이 시작 시각보다 이르면 자정 넘김 여부를 명시해야 합니다. 브레이크 시작/종료는 함께 입력해야 합니다.</Typography>
            <Box><UnconnectedSave /></Box>
          </Stack>
        </CardContent></Card>
        <Card><CardContent>
          <Stack spacing={1.5}>
            <Stack direction={{ xs: 'column', sm: 'row' }} justifyContent="space-between" gap={1}><Box><Typography variant="h6" fontWeight={900}>날짜별 휴무·특별 영업</Typography><Typography variant="body2" color="text.secondary">정기 영업시간과 다른 날짜의 예외를 입력합니다.</Typography></Box><Button variant="outlined" onClick={addException}>＋ 임시 예외 추가</Button></Stack>
            {exceptions.length === 0 && <Paper variant="outlined" sx={{ p: 2.5, textAlign: 'center', color: 'text.secondary' }}>저장된 휴무·특별 영업 데이터가 없습니다. 예외 목록 API 연결 대기 중입니다.</Paper>}
            {exceptions.map((item) => <Paper key={item.id} variant="outlined" sx={{ p: 1.5 }}><Stack spacing={1.25}><Stack direction={{ xs: 'column', sm: 'row' }} spacing={1} alignItems={{ sm: 'center' }}><TextField type="date" label="날짜" size="small" value={item.date} onChange={(event) => setExceptions((rows) => rows.map((row) => row.id === item.id ? { ...row, date: event.target.value } : row))} InputLabelProps={{ shrink: true }} sx={fieldSx} /><TextField select label="예외" size="small" value={item.mode} onChange={(event) => setExceptions((rows) => rows.map((row) => row.id === item.id ? { ...row, mode: event.target.value as ExceptionHours['mode'] } : row))} sx={fieldSx}><MenuItem value="unset">선택</MenuItem><MenuItem value="closed">휴무</MenuItem><MenuItem value="special">특별 영업</MenuItem></TextField><IconButton aria-label="임시 예외 행 삭제" onClick={() => setExceptions((rows) => rows.filter((row) => row.id !== item.id))}>×</IconButton></Stack>
                {item.mode === 'special' && <Stack direction={{ xs: 'column', md: 'row' }} spacing={1}><TimeField label="영업 시작" value={item.open} disabled={false} onChange={(open) => setExceptions((rows) => rows.map((row) => row.id === item.id ? { ...row, open } : row))} /><TimeField label="영업 종료" value={item.close} disabled={false} onChange={(close) => setExceptions((rows) => rows.map((row) => row.id === item.id ? { ...row, close } : row))} /><TimeField label="브레이크 시작 (선택)" value={item.breakStart} disabled={false} onChange={(breakStart) => setExceptions((rows) => rows.map((row) => row.id === item.id ? { ...row, breakStart } : row))} /><TimeField label="브레이크 종료 (선택)" value={item.breakEnd} disabled={false} onChange={(eventValue) => setExceptions((rows) => rows.map((row) => row.id === item.id ? { ...row, breakEnd: eventValue } : row))} /><Button variant={item.overnight ? 'contained' : 'outlined'} onClick={() => setExceptions((rows) => rows.map((row) => row.id === item.id ? { ...row, overnight: !row.overnight } : row))}>{item.overnight ? '다음 날 종료' : '자정 넘김'}</Button></Stack>}
                {item.date && exceptions.some((row) => row.id !== item.id && row.date === item.date) && <Typography variant="caption" color="error">같은 날짜의 예외가 중복되었습니다.</Typography>}
                {item.mode === 'special' && timeIssues({ ...item, mode: 'open' }).map((issue) => <Typography key={issue} variant="caption" color="error">{issue}</Typography>)}
                <Typography variant="caption" color="text.secondary">브라우저 임시 입력 · 저장되지 않음</Typography></Stack></Paper>)}
            <Box><UnconnectedSave /></Box>
          </Stack>
        </CardContent></Card>
      </Stack>}
    </Stack>
  );
}
