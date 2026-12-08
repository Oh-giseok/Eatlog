import React from 'react';
import {
  Alert, Box, Button, Card, Chip, Dialog, DialogActions, DialogContent, DialogTitle, MenuItem,
  Stack, Switch, Tab, Table, TableBody, TableCell, TableContainer, TableHead, TableRow, Tabs, TextField, Typography,
} from '@mui/material';
import { bookingRequest as request, localDate, type LiveTable, type StoreDay, type Waiting } from './crm-booking-data';
import { settingsColors } from './crm-settings-theme';
import { CrmEmptyState, CrmPageHeading, crmFilterStyle, crmPagePadding, crmSearchAdornment, crmTabStyle } from './crm-page-ui';

const strokes = {
  people: 'M16 10a4 4 0 1 0-8 0 4 4 0 1 0 8 0ZM4 21v-2a5 5 0 0 1 5-5h6a5 5 0 0 1 5 5v2M5 6a3 3 0 0 0 0 6m14-6a3 3 0 0 1 0 6M2 18a4 4 0 0 1 3-4m17 4a4 4 0 0 0-3-4',
  clock: 'M12 22a10 10 0 1 0 0-20 10 10 0 0 0 0 20Zm0-16v6l4 3',
  done: 'M12 22a10 10 0 1 0 0-20 10 10 0 0 0 0 20ZM7 12l3 3 7-7',
  cancel: 'M12 22a10 10 0 1 0 0-20 10 10 0 0 0 0 20ZM8 8l8 8m0-8-8 8',
  phone: 'M8 3l3 5-2 2a12 12 0 0 0 5 5l2-2 5 3-1 4C11 23 1 13 4 4Z',
  qr: 'M3 3h7v7H3zm11 0h7v7h-7zM3 14h7v7H3zm11 0v7m3-7h4v3m-4 2v2h4',
  bell: 'M6 9a6 6 0 0 1 12 0v5l3 3H3l3-3Zm4 11a2 2 0 0 0 4 0',
  edit: 'm4 16 12-12 4 4L8 20H4Zm9-9 4 4',
};
type Icon = keyof typeof strokes;
type Entry = Waiting & { registered_at: string; called_at: string | null };
const labels: Record<string, string> = { waiting: '대기 중', called: '호출 중', admitted: '입장 완료', cancelled: '취소', no_show: '노쇼', call_expired: '호출 만료' };
const isInQueue = (entry: Entry) => entry.status === 'waiting' || entry.status === 'called';
const nameOf = (entry: Entry) => entry.display_name || entry.contact_snapshot || '익명 고객';
const minutes = (start: string, end: number) => Math.max(0, Math.floor((end - Date.parse(start)) / 60000));

function Glyph({ name, size = 21 }: { name: Icon; size?: number }) {
  return <svg aria-hidden width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.65" strokeLinecap="round" strokeLinejoin="round"><path d={strokes[name]} /></svg>;
}

export function CrmWaiting({ storeId, onOpenPos, onExport }: { storeId: string; onOpenPos: (id: string) => void; onExport: () => void }) {
  const base = `/stores/${encodeURIComponent(storeId)}`;
  const [rows, setRows] = React.useState<Entry[]>([]);
  const [day, setDay] = React.useState<StoreDay | null>(null);
  const [last, setLast] = React.useState<number | null>(null);
  const [failed, setFailed] = React.useState(false);
  const [live, setLive] = React.useState(false);
  const [automatic, setAutomatic] = React.useState(true);
  const [selectedId, setSelectedId] = React.useState('');
  const [tableId, setTableId] = React.useState('');
  const [tables, setTables] = React.useState<LiveTable[]>([]);
  const [tableError, setTableError] = React.useState(false);
  const [tableLoading, setTableLoading] = React.useState(false);
  const [dialog, setDialog] = React.useState(false);
  const [editOpen, setEditOpen] = React.useState(false);
  const [editParty, setEditParty] = React.useState(2);
  const [editName, setEditName] = React.useState('');
  const [cancelOpen, setCancelOpen] = React.useState(false);
  const [cancelReason, setCancelReason] = React.useState('');
  const [name, setName] = React.useState('');
  const [party, setParty] = React.useState(2);
  const [busy, setBusy] = React.useState(false);
  const [notice, setNotice] = React.useState<{ text: string; error?: boolean }>();
  const [start, setStart] = React.useState('');
  const [end, setEnd] = React.useState('');
  const [status, setStatus] = React.useState('');
  const [size, setSize] = React.useState('');
  const [search, setSearch] = React.useState('');
  const [newest, setNewest] = React.useState(true);
  const key = React.useRef(crypto.randomUUID());
  const pending = React.useRef<AbortController | null>(null);

  const reload = React.useCallback(async (replace = false) => {
    if (pending.current && !replace) return;
    pending.current?.abort();
    const controller = new AbortController();
    pending.current = controller;
    try {
      const signal = AbortSignal.any([controller.signal, AbortSignal.timeout(8000)]);
      const entries = await request<Entry[]>(`${base}/waitlist`, { cache: 'no-store', signal });
      if (controller.signal.aborted) return;
      setRows(entries); setLast(Date.now()); setFailed(false);
      await request<StoreDay>(`${base}/pos/hours`, { signal }).then((result) => {
        if (!signal.aborted) setDay(result);
      }).catch(() => {});
    } catch {
      if (!controller.signal.aborted) setFailed(true);
    } finally {
      if (pending.current === controller) pending.current = null;
    }
  }, [base]);

  React.useEffect(() => {
    void reload(true);
    return () => pending.current?.abort();
  }, [reload]);

  React.useEffect(() => {
    if (!automatic) return;
    const refresh = () => { if (!document.hidden) void reload(); };
    const timer = window.setInterval(refresh, 10000);
    window.addEventListener('focus', refresh);
    return () => { clearInterval(timer); window.removeEventListener('focus', refresh); };
  }, [automatic, reload]);

  const active = rows.filter(isInQueue);
  const today = day && rows.filter((row) => row.service_date === day.local_date);
  const recentCalls = rows.filter((row) => row.called_at && last && Date.parse(row.called_at) >= last - 3600000);
  const avg = recentCalls.length ? Math.round(recentCalls.reduce((sum, row) => sum + minutes(row.registered_at, Date.parse(row.called_at!)), 0) / recentCalls.length) : null;
  const count = (value: number | undefined) => value === undefined || failed || !last || (rows.length === 200 && !value) ? '—' : `${value}팀${rows.length === 200 ? ' 이상' : ''}`;
  const metrics: { icon: Icon; title: string; value: string; note: string }[] = [
    { icon: 'people', title: '현재 대기', value: count(active.length), note: '대기·호출 중인 팀' },
    { icon: 'clock', title: '평균 대기 시간', value: failed || avg === null ? '—' : `${avg}분`, note: rows.length === 200 ? '조회된 최근 1시간 호출 기준' : '최근 1시간 호출 기준' },
    { icon: 'done', title: '오늘 입장', value: count(today?.filter((row) => row.status === 'admitted').length), note: '매장 영업일 기준' },
    { icon: 'cancel', title: '오늘 취소(노쇼)', value: count(today?.filter((row) => row.status === 'cancelled' || row.status === 'no_show').length), note: '매장 영업일 기준' },
  ];
  const time = (value: string) => new Date(value).toLocaleTimeString('ko-KR', { timeZone: day?.timezone, hour: '2-digit', minute: '2-digit', hour12: false });
  const age = (entry: Entry) => entry.called_at ? minutes(entry.registered_at, Date.parse(entry.called_at)) : entry.status === 'waiting' && last ? minutes(entry.registered_at, last) : null;
  const ageText = (entry: Entry) => age(entry) === null ? '—' : `약 ${age(entry)}분`;
  const term = search.trim().toLocaleLowerCase();
  const visible = live ? [...active].sort((a, b) => a.service_date.localeCompare(b.service_date) || a.queue_number - b.queue_number)
    : rows.filter((row) => {
      const date = localDate(row.registered_at, day?.timezone);
      return (!start || date >= start) && (!end || date <= end) && (!status || row.status === status)
        && (!size || row.party_size === Number(size)) && nameOf(row).toLocaleLowerCase().includes(term);
    }).sort((a, b) => newest ? b.registered_at.localeCompare(a.registered_at) : a.registered_at.localeCompare(b.registered_at));
  const selected = visible.find((row) => row.entry_id === selectedId);
  const callable = selected?.status === 'waiting' || (selected?.status === 'call_expired' && !!selected.requested_by_account_id);
  const disabled = !selected || busy || failed;

  React.useEffect(() => {
    if (!callable) return;
    const controller = new AbortController();
    setTableLoading(true);
    setTableError(false);
    void request<LiveTable[]>(`${base}/reservations/tables`, { signal: controller.signal }).then(setTables).catch(() => {
      if (!controller.signal.aborted) setTableError(true);
    }).finally(() => { if (!controller.signal.aborted) setTableLoading(false); });
    return () => controller.abort();
  }, [base, callable, selectedId, last]);

  async function perform(action: () => Promise<unknown>, text: string) {
    setBusy(true); setNotice(undefined);
    try { await action(); await reload(true); setNotice({ text }); return true; }
    catch (error) { setNotice({ text: error instanceof Error ? error.message : '요청을 처리하지 못했습니다.', error: true }); return false; }
    finally { setBusy(false); }
  }
  const act = (action: string, text: string, body = {}) => {
    if (selected && !disabled) void perform(() => request(`${base}/waitlist/${encodeURIComponent(selected.entry_id)}/${action}`, { method: 'POST', body: JSON.stringify(body) }), text);
  };
  const select = (id: string) => { setSelectedId(id); setTableId(''); };
  const healthy = automatic && !failed && last !== null;
  const eligibleTables = tables.filter((table) => selected && selected.party_size >= table.min_capacity && selected.party_size <= table.max_capacity);

  return <Stack spacing={2.25} sx={{ p: crmPagePadding, minWidth: 0, color: settingsColors.navy }}>
    <CrmPageHeading title="웨이팅 관리" description="매장의 웨이팅 등록, 호출, 입장, 취소 현황을 확인하세요.">
      <Stack direction="row" gap={1} flexWrap="wrap">
        <Button variant="outlined" onClick={() => void reload(true)}>새로고침</Button><Button variant="outlined" onClick={onExport}>내보내기</Button>
        <Button variant="outlined" startIcon={<Glyph name="phone" />} onClick={() => setDialog(true)}>현장 웨이팅 등록</Button>
        <Button variant="contained" startIcon={<Glyph name="qr" />} onClick={() => setNotice({ text: '현재 매장별 QR 웨이팅 기능은 연결되어 있지 않습니다. 고객은 앱 매장 상세에서 웨이팅을 신청할 수 있습니다.' })}>QR 웨이팅 안내</Button>
      </Stack>
    </CrmPageHeading>
    {notice && <Alert severity={notice.error ? 'error' : 'info'} onClose={() => setNotice(undefined)}>{notice.text}</Alert>}
    <Box sx={{ display: 'grid', gap: 1.5, gridTemplateColumns: 'repeat(auto-fit, minmax(min(100%, 190px), 1fr))' }}>
      {metrics.map(({ icon, title, value, note }) => <Card key={title} sx={{ p: 2, minHeight: 118, borderRadius: 3 }}>
        <Stack direction="row" spacing={1.75} alignItems="flex-start"><Box sx={{ p: 1.25, bgcolor: '#E5EEFC', borderRadius: 2, display: 'grid' }}><Glyph name={icon} size={29} /></Box>
          <Box><Typography fontWeight={800}>{title}</Typography><Typography fontSize={27} fontWeight={900}>{value}</Typography><Chip size="small" label={failed ? '조회 실패' : !last ? '불러오는 중' : note} sx={{ bgcolor: '#EDF1F7' }} /></Box></Stack>
      </Card>)}
    </Box>
    <Box sx={{ borderBottom: 1, borderColor: 'divider', pb: 1 }}>
      <Tabs value={Number(live)} onChange={(_, value) => { setLive(Boolean(value)); select(''); if (value) void reload(); }} aria-label="웨이팅 보기" TabIndicatorProps={{ sx: { display: 'none' } }}
        sx={crmTabStyle}>
        <Tab id="waitlist-tab" aria-controls="waitlist-panel" label="웨이팅 목록" /><Tab id="live-waitlist-tab" aria-controls="waitlist-panel" label="웨이팅 현황(실시간)" />
      </Tabs>
    </Box>
    <Stack id="waitlist-panel" role="tabpanel" aria-labelledby={live ? 'live-waitlist-tab' : 'waitlist-tab'} spacing={2}>
      {live ? <Stack direction="row" gap={1.5} alignItems="center" flexWrap="wrap" sx={{ bgcolor: healthy ? '#EAF6EE' : '#EDF1F7', borderRadius: 2, px: 2, py: .75 }}>
        <Typography fontWeight={800} color={healthy ? 'success.dark' : 'text.secondary'}>{failed ? '연결 확인 필요' : healthy ? '● 실시간 연결 중' : automatic ? '연결 확인 중' : '자동 갱신 꺼짐'}</Typography>
        <Typography variant="body2" sx={{ flex: 1 }}>마지막 갱신 {last ? new Date(last).toLocaleString('ko-KR', { timeZone: day?.timezone }) : '—'}</Typography>
        <Button variant="outlined" onClick={() => void reload(true)}>지금 갱신</Button>
        <Stack direction="row" alignItems="center"><Typography component="label" htmlFor="wait-auto">자동 갱신</Typography><Switch id="wait-auto" color="success" checked={automatic} onChange={(_, checked) => { setAutomatic(checked); if (checked) void reload(true); }} /></Stack>
      </Stack> : <Card sx={crmFilterStyle}>
        <Stack direction="row" gap={1.25} alignItems="center" flexWrap="wrap">
          <Typography fontWeight={800}>등록일</Typography>
          <TextField size="small" type="date" label="시작일" InputLabelProps={{ shrink: true }} value={start} onChange={(e) => setStart(e.target.value)} />
          <Typography>~</Typography><TextField size="small" type="date" label="종료일" InputLabelProps={{ shrink: true }} value={end} onChange={(e) => setEnd(e.target.value)} />
          <TextField select size="small" label="상태" value={status} onChange={(e) => setStatus(e.target.value)} sx={{ minWidth: 120 }}>
            <MenuItem value="">전체</MenuItem>{Object.entries(labels).map(([value, label]) => <MenuItem key={value} value={value}>{label}</MenuItem>)}</TextField>
          <TextField select size="small" label="인원" value={size} onChange={(e) => setSize(e.target.value)} sx={{ minWidth: 100 }}>
            <MenuItem value="">전체</MenuItem>{[...new Set(rows.map((row) => row.party_size))].sort((a, b) => a - b).map((n) => <MenuItem key={n} value={String(n)}>{n}명</MenuItem>)}</TextField>
          <TextField size="small" label="고객명 또는 호칭 검색" value={search} onChange={(e) => setSearch(e.target.value)} InputProps={crmSearchAdornment} sx={{ flex: '1 1 195px' }} />
        </Stack>
      </Card>}
      {failed && <Alert severity="error">{last ? '새로고침에 실패했습니다. 마지막 조회 내역을 표시합니다.' : '웨이팅 목록을 불러오지 못했습니다.'}</Alert>}
      <Box sx={{ display: 'grid', gridTemplateColumns: { xs: 'minmax(0, 1fr)', lg: 'minmax(0, 2.2fr) minmax(290px, 1fr)' }, gap: 2 }}>
        <Card sx={{ borderRadius: 3, minHeight: 350 }}>
          <TableContainer tabIndex={0} role="region" aria-label="웨이팅 표" sx={{ maxHeight: 580 }}>
            <Table stickyHeader size="small" sx={{ minWidth: 620, '& .MuiTableCell-root': { whiteSpace: 'nowrap', fontSize: 15 }, '& .MuiTableCell-head': { py: 1.4 } }}>
              <TableHead><TableRow sx={{ '& th': { bgcolor: settingsColors.tableHeader, fontWeight: 800 } }}>
                <TableCell>{live ? '대기순번' : '대기번호'}</TableCell>
                <TableCell sortDirection={live ? false : newest ? 'desc' : 'asc'}>{live ? '등록시간' : <Button size="small" color="inherit" onClick={() => setNewest(!newest)}>등록시간 {newest ? '↓' : '↑'}</Button>}</TableCell>
                {['고객명', '연락처', '인원', ...(live ? ['대기 시간', '상태'] : ['상태', '대기시간'])].map((label) => <TableCell key={label}>{label}</TableCell>)}
              </TableRow></TableHead>
              <TableBody>{visible.map((entry) => {
                const wait = <TableCell key="time"><Chip size="small" label={ageText(entry)} sx={{ bgcolor: '#EAF6EE', color: '#17652B' }} /></TableCell>;
                const state = <TableCell key="state"><Chip size="small" label={labels[entry.status] ?? entry.status} sx={{ bgcolor: entry.status === 'called' ? '#FFF1CD' : '#E5EEFC' }} /></TableCell>;
                return <TableRow key={entry.entry_id} hover selected={selectedId === entry.entry_id} onClick={() => select(entry.entry_id)} sx={{ cursor: 'pointer', '& td': { py: 1 } }}>
                  <TableCell component="th" scope="row"><Button size="small" variant="text" aria-pressed={selectedId === entry.entry_id}
                    aria-label={`${entry.queue_number}번 ${nameOf(entry)} 선택`} sx={{ minWidth: 34, bgcolor: entry.status === 'called' ? '#FFF1CD' : '#E5EEFC' }} onClick={(event) => { event.stopPropagation(); select(entry.entry_id); }}>{entry.queue_number}</Button></TableCell>
                  <TableCell>{time(entry.registered_at)}</TableCell><TableCell>{nameOf(entry)}</TableCell><TableCell aria-label="연락처 미제공">—</TableCell><TableCell>{entry.party_size}명</TableCell>
                  {live ? [wait, state] : [state, wait]}
                </TableRow>;
              })}{!visible.length && <TableRow><TableCell colSpan={7} align="center" sx={{ py: 5 }}>
                <CrmEmptyState icon={<Glyph name="people" size={40} />}
                  title={failed ? '웨이팅 조회에 실패했습니다.' : !last ? '웨이팅을 불러오는 중입니다.' : live ? '현재 대기 중인 팀이 없습니다.' : '웨이팅 내역이 없습니다.'}
                  detail={last && !failed ? (!live && rows.length ? '검색 조건에 맞는 웨이팅이 없습니다.' : '표시할 웨이팅이 없습니다.') : undefined}>
                  {last && !failed && <Button variant="contained" onClick={() => setDialog(true)}>＋ 웨이팅 등록하기</Button>}
                </CrmEmptyState>
              </TableCell></TableRow>}</TableBody>
            </Table>
          </TableContainer>
        </Card>
        <Card sx={{ p: 2, borderRadius: 3 }}><Stack spacing={1.25} sx={{ '& > .MuiButton-root': { minHeight: 42, fontSize: 16 } }}>
          <Typography variant="h6" fontWeight={900}>웨이팅 처리</Typography>
          <Alert severity="info">목록에서 웨이팅을 선택하면 처리할 수 있습니다.</Alert>
          {selected && <Box sx={{ p: 1.25, border: '1px solid #F3CB78', bgcolor: '#FFF8EA', borderRadius: 2, overflowWrap: 'anywhere' }}>
            <Typography fontWeight={800}>{selected.queue_number}번　{nameOf(selected)}　|　{selected.party_size}명</Typography>
            <Typography variant="body2">등록시간 {time(selected.registered_at)}　|　대기 {ageText(selected)}</Typography>
          </Box>}
          {callable && <TextField select size="small" label="호출 테이블" value={eligibleTables.some((table) => table.table_id === tableId) ? tableId : ''} disabled={disabled || tableLoading || tableError} onChange={(e) => setTableId(e.target.value)}>
            {eligibleTables.map((table) => <MenuItem key={table.table_id} value={table.table_id}>{table.label} · {table.max_capacity}인</MenuItem>)}
          </TextField>}
          {callable && !tableLoading && (tableError || !eligibleTables.length) && <Typography variant="body2" color="text.secondary">{tableError ? '호출 테이블을 불러오지 못했습니다.' : '인원에 맞는 테이블이 없습니다.'}</Typography>}
          <Button variant="contained" startIcon={<Glyph name="bell" />} disabled={disabled || !callable || tableLoading || tableError || !eligibleTables.some((table) => table.table_id === tableId)} onClick={() => act('call', '고객을 호출했습니다.', { table_id: tableId })}>호출하기</Button>
          <Button variant="contained" startIcon={<Glyph name="done" />} disabled={disabled || selected?.status !== 'called'} onClick={() => act('admit', '입장 처리했습니다. POS에서 방문을 확인할 수 있습니다.')}>입장 처리</Button>
          <Button variant="outlined" disabled={disabled || selected?.status !== 'waiting'} startIcon={<Glyph name="edit" />}
            onClick={() => { if (selected) { setEditParty(selected.party_size); setEditName(selected.contact_snapshot ?? ''); setEditOpen(true); setNotice(undefined); } }}>정보 변경</Button>
          <Button variant="outlined" color="error" disabled={disabled || !['waiting', 'called', 'call_expired'].includes(selected?.status ?? '')} startIcon={<Glyph name="cancel" />}
            onClick={() => { setCancelReason(''); setCancelOpen(true); setNotice(undefined); }}>웨이팅 취소</Button>
          {selected?.status === 'called' && <Button disabled={disabled} onClick={() => act('call-expire', '호출을 만료했습니다.')}>호출 만료</Button>}
          {selected?.visit_id && <Button disabled={disabled} onClick={() => onOpenPos(selected.visit_id!)}>POS 방문 열기</Button>}
        </Stack></Card>
      </Box>
    </Stack>
    <Dialog open={dialog} onClose={() => { if (!busy) setDialog(false); }} fullWidth maxWidth="xs">
      <Box component="form" onSubmit={(event) => {
        event.preventDefault();
        if (busy || !Number.isInteger(party) || party < 1) return;
        void perform(async () => {
          await request(`${base}/waitlist`, { method: 'POST', body: JSON.stringify({ request_key: key.current, party_size: party, contact_name: name.trim() || null }) });
          key.current = crypto.randomUUID(); setName(''); setDialog(false);
        }, '현장 웨이팅을 접수했습니다.');
      }}>
        <DialogTitle fontWeight={800}>현장 웨이팅 접수</DialogTitle>
        <DialogContent><Stack spacing={2} sx={{ pt: 1 }}>
          {notice?.error && <Alert severity="error">{notice.text}</Alert>}
          <TextField autoFocus label="이름 또는 호칭 (선택)" value={name} onChange={(e) => setName(e.target.value)} />
          <TextField label="인원" type="number" value={party || ''} onChange={(e) => setParty(Number(e.target.value))} inputProps={{ min: 1 }} required />
        </Stack></DialogContent>
        <DialogActions><Button disabled={busy} onClick={() => setDialog(false)}>닫기</Button><Button type="submit" variant="contained" disabled={busy || party < 1}>웨이팅 등록</Button></DialogActions>
      </Box>
    </Dialog>
    <Dialog open={editOpen} onClose={() => { if (!busy) setEditOpen(false); }} fullWidth maxWidth="xs">
      <Box component="form" onSubmit={(event) => {
        event.preventDefault();
        if (!selected || busy || selected.status !== 'waiting' || !Number.isInteger(editParty) || editParty < 1) return;
        const body = selected.requested_by_account_id
          ? { party_size: editParty }
          : { party_size: editParty, contact_name: editName.trim() || null };
        void perform(() => request(`${base}/waitlist/${encodeURIComponent(selected.entry_id)}`, { method: 'PATCH', body: JSON.stringify(body) }), '웨이팅 정보를 변경했습니다.')
          .then((ok) => { if (ok) setEditOpen(false); });
      }}>
        <DialogTitle>웨이팅 정보 변경</DialogTitle><DialogContent><Stack spacing={2} sx={{ pt: 1 }}>
          <Typography variant="body2">호출 전 인원과 현장 호칭만 변경할 수 있습니다. 대기 순서는 유지됩니다.</Typography>
          {notice?.error && <Alert severity="error">{notice.text}</Alert>}
          <TextField label="인원" type="number" value={editParty || ''} onChange={(event) => setEditParty(Number(event.target.value))} inputProps={{ min: 1 }} required />
          {!selected?.requested_by_account_id && <TextField label="현장 호칭 (선택)" value={editName} onChange={(event) => setEditName(event.target.value)} inputProps={{ maxLength: 120 }} />}
        </Stack></DialogContent><DialogActions><Button disabled={busy} onClick={() => setEditOpen(false)}>닫기</Button>
          <Button type="submit" variant="contained" disabled={busy || !Number.isInteger(editParty) || editParty < 1}>변경 저장</Button></DialogActions>
      </Box>
    </Dialog>
    <Dialog open={cancelOpen} onClose={() => { if (!busy) setCancelOpen(false); }} fullWidth maxWidth="xs">
      <DialogTitle>웨이팅 취소</DialogTitle><DialogContent><Stack spacing={2} sx={{ pt: 1 }}>
        <Typography variant="body2">호출 중이라면 보류된 테이블이 즉시 해제됩니다. 취소 사유는 매장 이력에 남습니다.</Typography>
        {notice?.error && <Alert severity="error">{notice.text}</Alert>}
        <TextField autoFocus multiline minRows={2} label="취소 사유" value={cancelReason} onChange={(event) => setCancelReason(event.target.value)} inputProps={{ maxLength: 500 }} required />
      </Stack></DialogContent><DialogActions><Button disabled={busy} onClick={() => setCancelOpen(false)}>닫기</Button>
        <Button color="error" variant="contained" disabled={busy || !cancelReason.trim()} onClick={() => {
          if (!selected) return;
          void perform(() => request(`${base}/waitlist/${encodeURIComponent(selected.entry_id)}/cancel`, { method: 'POST', body: JSON.stringify({ reason: cancelReason.trim() }) }), '웨이팅을 취소했습니다.')
            .then((ok) => { if (ok) setCancelOpen(false); });
        }}>웨이팅 취소</Button></DialogActions>
    </Dialog>
  </Stack>;
}
