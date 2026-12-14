import { CrmNoticeBanner } from './crm-notice-banner';
import React from 'react';
import { Alert, Box, Button, Card, CardContent, Chip, Dialog, DialogActions, DialogContent, DialogTitle, MenuItem, Stack, Tab, Tabs, Table as DataTable, TableBody, TableCell, TableContainer, TableHead, TableRow, TextField, Typography } from '@mui/material';
import type { StoreAccess } from './auth-client';
import { bookingRequest as request, localDate, reservationName, reservationStatus, type Reservation, type StoreDay } from './crm-booking-data';
import { CrmReservationLayout } from './crm-reservation-layout';
import { CrmGlyph } from './crm-review-ui';
import { settingsColors } from './crm-settings-theme';
import { CrmEmptyState, CrmPageHeading, crmFilterStyle, crmPagePadding, crmSearchAdornment, crmTabStyle } from './crm-page-ui';

type Table = { table_id: string; label: string; min_capacity: number; max_capacity: number };

export function CrmBookingPages({ store, onOpenPos, initialLayout = false, onEditLayout }: {
  store: StoreAccess; onOpenPos: (visitId: string) => void;
  initialLayout?: boolean; onEditLayout?: () => void;
}) {
  const base = `/stores/${encodeURIComponent(store.store_id)}`;
  const [reservations, setReservations] = React.useState<Reservation[]>([]);
  const [tables, setTables] = React.useState<Table[]>([]);
  const [message, setMessage] = React.useState('');
  const [busy, setBusy] = React.useState(false);
  const [name, setName] = React.useState('');
  const [phone, setPhone] = React.useState('');
  const [start, setStart] = React.useState('');
  const [party, setParty] = React.useState(2);
  const [tableId, setTableId] = React.useState('');
  const [selectedTables, setSelectedTables] = React.useState<Record<string, string>>({});
  const [layout, setLayout] = React.useState(initialLayout);
  const [layoutRefresh, setLayoutRefresh] = React.useState(0);
  const [listState, setListState] = React.useState<'loading' | 'ready' | 'error'>('loading');
  const [tableError, setTableError] = React.useState(false);
  const [timezone, setTimezone] = React.useState<string>();
  const [query, setQuery] = React.useState('');
  const [rangeStart, setRangeStart] = React.useState('');
  const [rangeEnd, setRangeEnd] = React.useState('');
  const [status, setStatus] = React.useState('');
  const [noShowId, setNoShowId] = React.useState<string | null>(null);
  const [noShowReason, setNoShowReason] = React.useState('');
  const [cancelId, setCancelId] = React.useState<string | null>(null);
  const [cancelReason, setCancelReason] = React.useState('');
  const phoneForm = React.useRef<HTMLDivElement>(null);
  const reservationKey = React.useRef(crypto.randomUUID());

  const reload = React.useCallback(async () => {
      const [r, t] = await Promise.allSettled([
        request<Reservation[]>(`${base}/reservations`), request<Table[]>(`${base}/reservations/tables`),
      ]);
      if (r.status === 'fulfilled') setReservations(r.value);
      setListState(r.status === 'fulfilled' ? 'ready' : 'error');
      setTables(t.status === 'fulfilled' ? t.value : []);
      setTableError(t.status === 'rejected');
  }, [base]);

  React.useEffect(() => {
    const controller = new AbortController();
    void request<StoreDay>(`${base}/pos/hours`, { signal: controller.signal }).then((day) => {
      if (!controller.signal.aborted) setTimezone(day.timezone);
    }).catch(() => {});
    return () => controller.abort();
  }, [base]);

  React.useEffect(() => {
    void reload();
    const timer = window.setInterval(() => { if (!document.hidden) void reload(); }, 10000);
    const onFocus = () => void reload();
    window.addEventListener('focus', onFocus);
    return () => { window.clearInterval(timer); window.removeEventListener('focus', onFocus); };
  }, [reload]);

  const perform = async (action: () => Promise<unknown>, success: string) => {
    setBusy(true); setMessage('');
    try { await action(); await reload(); setLayoutRefresh((value) => value + 1); setMessage(success); return true; }
    catch (error) { setMessage(error instanceof Error ? error.message : '요청을 처리하지 못했습니다.'); return false; }
    finally { setBusy(false); }
  };
  const selectTable = (key: string, count: number) => (
    <TextField select size="small" label="테이블" value={selectedTables[key] || ''}
      onChange={event => setSelectedTables(old => ({ ...old, [key]: event.target.value }))} sx={{ minWidth: 135 }}>
      {tables.filter(t => count >= t.min_capacity && count <= t.max_capacity).map(t =>
        <MenuItem key={t.table_id} value={t.table_id}>{t.label} · {t.max_capacity}인</MenuItem>)}
    </TextField>
  );
  const visibleReservations = reservations.filter((row) => {
    const day = localDate(row.scheduled_start, timezone);
    const term = query.trim().toLocaleLowerCase();
    return (!rangeStart || day >= rangeStart) && (!rangeEnd || day <= rangeEnd)
      && (!status || row.status === status)
      && (!term || reservationName(row).toLocaleLowerCase().includes(term)
        || (/^[\d+()\s-]+$/.test(term) && /\d/.test(term)
          && (row.contact_phone_snapshot ?? '').replace(/\D/g, '').includes(term.replace(/\D/g, ''))));
  });
  return <Stack spacing={2} sx={{ p: crmPagePadding, minWidth: 0 }}>
    <CrmPageHeading title="예약·좌석" description="매장 예약을 운영하고 발행된 좌석 배치도를 확인하세요.">
      <Button variant="outlined" startIcon={<CrmGlyph name="refresh" />} disabled={busy}
        onClick={() => { void reload(); setLayoutRefresh((value) => value + 1); }}>새로고침</Button>
    </CrmPageHeading>
    <CrmNoticeBanner noticeId="booking-app-intake" severity="info">앱 예약·웨이팅은 자동으로 이 목록에 표시됩니다. 실제 입장 처리 후 방문·주문(POS)에 나타납니다.</CrmNoticeBanner>
    {message && <Alert severity="warning">{message}</Alert>}

      {!layout && <Card ref={phoneForm}><CardContent><Typography variant="h6" fontWeight={800} gutterBottom>전화 예약 접수</Typography>
        {tableError && <Alert severity="error" sx={{ mb: 1 }}>예약 가능한 테이블 목록을 불러오지 못했습니다.</Alert>}
        <Box sx={{ display: 'grid', gridTemplateColumns: { xs: '1fr', sm: 'repeat(2, minmax(0, 1fr))', xl: 'minmax(0, 1fr) minmax(0, 1fr) minmax(0, 1.2fr) minmax(76px, .45fr) minmax(115px, .85fr) auto' }, gap: 1 }}>
          <TextField label="예약자 이름" value={name} onChange={e => setName(e.target.value)} size="small" required />
          <TextField label="연락처" value={phone} onChange={e => setPhone(e.target.value)} size="small" required />
          <TextField label="예약 일시" type="datetime-local" value={start} onChange={e => setStart(e.target.value)} size="small" InputLabelProps={{ shrink: true }} required />
          <TextField label="인원" type="number" value={party} onChange={e => setParty(Number(e.target.value))} size="small" inputProps={{ min: 1 }} sx={{ width: 90 }} />
          <TextField select label="테이블" value={tableId} onChange={e => setTableId(e.target.value)} size="small" sx={{ minWidth: 130 }}>
            {tables.filter(t => party >= t.min_capacity && party <= t.max_capacity).map(t =>
              <MenuItem key={t.table_id} value={t.table_id}>{t.label}</MenuItem>)}
          </TextField>
          <Button variant="contained" disabled={busy || !name.trim() || !phone.trim() || !start || !tableId || party < 1}
            onClick={() => void perform(async () => {
              await request(`${base}/reservations`, { method: 'POST', body: JSON.stringify({
                request_key: reservationKey.current, contact_name: name.trim(), contact_phone: phone.trim(),
                scheduled_start: new Date(start).toISOString(), party_size: party, table_id: tableId,
              }) });
              reservationKey.current = crypto.randomUUID(); setName(''); setPhone(''); setStart(''); setTableId('');
            }, '전화 예약을 접수했습니다.')} sx={{ whiteSpace: 'nowrap' }}>예약 등록</Button>
        </Box>
      </CardContent></Card>}
      <Card><CardContent>
      <Tabs value={layout} onChange={(_, value: boolean) => setLayout(value)} aria-label="예약·좌석 화면" variant="scrollable" sx={crmTabStyle}>
        <Tab value={false} label="예약 목록" id="reservation-list-tab" aria-controls="reservation-list-panel" /><Tab value={true} label="좌석 배치도 관리" id="reservation-layout-tab" aria-controls="reservation-layout-panel" />
      </Tabs>
      {!layout && <Box role="tabpanel" id="reservation-list-panel" aria-labelledby="reservation-list-tab" sx={{ pt: 2 }}>
        <Stack direction="row" gap={1} flexWrap="wrap" sx={{ ...crmFilterStyle, mb: 2 }}>
          <TextField label="예약 시작일" size="small" type="date" value={rangeStart} onChange={(e) => setRangeStart(e.target.value)} InputLabelProps={{ shrink: true }} />
          <TextField label="예약 종료일" size="small" type="date" value={rangeEnd} onChange={(e) => setRangeEnd(e.target.value)} InputLabelProps={{ shrink: true }} />
          <TextField select label="예약 상태" size="small" value={status} onChange={(e) => setStatus(e.target.value)} sx={{ minWidth: 125 }}><MenuItem value="">전체</MenuItem>{[...new Set(reservations.map((row) => row.status))].map((value) => <MenuItem key={value} value={value}>{reservationStatus(value)}</MenuItem>)}</TextField>
          <TextField label="예약자명 또는 연락처 검색" size="small" value={query} onChange={(e) => setQuery(e.target.value)} InputProps={crmSearchAdornment} sx={{ flex: '1 1 210px' }} />
        </Stack>
      {listState === 'loading' ? <Alert severity="info">예약을 불러오는 중입니다.</Alert> : listState === 'error' ? <Alert severity="error">예약 목록을 불러오지 못했습니다. 다시 조회해 주세요.</Alert> :
      <TableContainer role="region" tabIndex={0} aria-label="예약 목록 표"><DataTable size="small" sx={{ minWidth: 720 }}>
        <TableHead sx={{ bgcolor: settingsColors.selected }}><TableRow>{['예약번호', '예약일시', '예약자명', '연락처', '인원', '테이블', '예약 상태', '관리'].map((label) => <TableCell key={label} sx={{ whiteSpace: 'nowrap', fontWeight: 800 }}>{label}</TableCell>)}</TableRow></TableHead>
        <TableBody>{visibleReservations.map(r => <TableRow key={r.reservation_id}>
        <TableCell title={r.reservation_id}>{r.reservation_id.slice(0, 8)}</TableCell>
        <TableCell sx={{ whiteSpace: 'nowrap' }}>{new Date(r.scheduled_start).toLocaleString('ko-KR', { timeZone: timezone })}</TableCell>
        <TableCell component="th" scope="row">{reservationName(r)}<Typography variant="caption" display="block" color="text.secondary">{r.booked_by_account_id ? '앱 예약' : '전화 예약'}</Typography></TableCell>
        <TableCell>{r.contact_phone_snapshot || '—'}</TableCell><TableCell>{r.party_size}명</TableCell><TableCell>{r.table_label || '미배정'}</TableCell>
        <TableCell><Chip label={r.status === 'confirmed' && r.early_occupied_at && Date.now() < Date.parse(r.setup_starts_at) ? '조기 도착 · 확보 시간 대기' : r.status === 'confirmed' && Date.now() >= Date.parse(r.setup_starts_at) && Date.now() < Date.parse(r.scheduled_start) ? '예약 좌석 확보 중' : reservationStatus(r.status)} size="small" />
          {r.status === 'confirmed' && r.reservation_setup_minutes > 0 && <Typography variant="caption" display="block" color="text.secondary">확보 시작 {new Date(r.setup_starts_at).toLocaleTimeString('ko-KR', { hour: '2-digit', minute: '2-digit' })}</Typography>}
        </TableCell><TableCell sx={{ whiteSpace: 'nowrap' }}>
        {r.visit_id ? <Button onClick={() => onOpenPos(r.visit_id!)}>POS 방문 열기</Button> : (r.status === 'confirmed' || r.status === 'called' || r.status === 'grace_expired') &&
          <Stack direction="row" spacing={1} alignItems="center">
            {r.status === 'grace_expired' && selectTable(r.reservation_id, r.party_size)}
            <Button variant="contained" disabled={busy || (r.status === 'grace_expired' && !selectedTables[r.reservation_id]) || ((r.status === 'confirmed' || r.status === 'called') && !!r.grace_deadline && Date.now() >= Date.parse(r.grace_deadline))}
              onClick={() => void perform(() => request(`${base}/reservations/${encodeURIComponent(r.reservation_id)}/admit`, {
                method: 'POST', body: JSON.stringify(r.status === 'grace_expired' ? { table_id: selectedTables[r.reservation_id] } : {}),
              }), '입장 처리했습니다. POS에서 방문을 확인할 수 있습니다.')}>입장 처리</Button>
            {(r.status === 'confirmed' || r.status === 'called') && <Button variant="outlined" disabled={busy || !r.grace_deadline || Date.now() < Date.parse(r.grace_deadline)}
              title={r.grace_deadline ? `유예 종료: ${new Date(r.grace_deadline).toLocaleString('ko-KR', { timeZone: timezone })}` : '도착 유예시간이 설정되지 않았습니다.'}
              onClick={() => void perform(() => request(`${base}/reservations/${encodeURIComponent(r.reservation_id)}/grace-expire`, { method: 'POST' }), '예약 유예가 만료되어 좌석 배정을 해제했습니다.')}>유예 만료 처리</Button>}
            {r.status === 'grace_expired' && <Button variant="outlined" color="error" disabled={busy} onClick={() => { setNoShowId(r.reservation_id); setNoShowReason(''); setMessage(''); }}>노쇼 확정</Button>}
            <Button variant="outlined" color="error" disabled={busy} onClick={() => { setCancelId(r.reservation_id); setCancelReason(''); setMessage(''); }}>예약 취소</Button>
          </Stack>}
        </TableCell></TableRow>)}
        {!visibleReservations.length && <TableRow><TableCell colSpan={8} align="center" sx={{ py: 4 }}>
          <CrmEmptyState title="예약 내역이 없습니다." detail={reservations.length ? '검색 조건과 일치하는 예약이 없습니다.' : '등록된 예약이 없습니다.'}>
            <Button variant="contained" onClick={() => phoneForm.current?.querySelector('input')?.focus()}>예약 등록하기</Button>
          </CrmEmptyState>
        </TableCell></TableRow>}
        </TableBody>
      </DataTable></TableContainer>}
      </Box>}
      </CardContent></Card>
      {layout && onEditLayout && <Box role="tabpanel" id="reservation-layout-panel" aria-labelledby="reservation-layout-tab"><CrmReservationLayout base={base} refresh={layoutRefresh} onEdit={onEditLayout} onOpenPos={onOpenPos} /></Box>}
      <Dialog open={cancelId !== null} onClose={() => { if (!busy) setCancelId(null); }} fullWidth maxWidth="xs">
        <DialogTitle>예약 취소</DialogTitle><DialogContent><Stack spacing={1.5} sx={{ pt: 1 }}>
          <Typography variant="body2">예약을 취소하면 배정된 좌석이 해제됩니다. 취소 사유와 이력은 보존됩니다.</Typography>
          {message && <Alert severity="error">{message}</Alert>}
          <TextField autoFocus multiline minRows={2} label="취소 사유" value={cancelReason} onChange={(event) => setCancelReason(event.target.value)} inputProps={{ maxLength: 500 }} fullWidth required />
        </Stack></DialogContent><DialogActions>
          <Button disabled={busy} onClick={() => setCancelId(null)}>닫기</Button>
          <Button color="error" variant="contained" disabled={busy || !cancelReason.trim()} onClick={() => {
            if (!cancelId) return;
            void perform(() => request(`${base}/reservations/${encodeURIComponent(cancelId)}/cancel`, {
              method: 'POST', body: JSON.stringify({ reason: cancelReason.trim() }),
            }), '예약을 취소하고 좌석 배정을 해제했습니다.').then((ok) => { if (ok) setCancelId(null); });
          }}>예약 취소</Button>
        </DialogActions>
      </Dialog>
      <Dialog open={noShowId !== null} onClose={() => { if (!busy) setNoShowId(null); }} fullWidth maxWidth="xs">
        <DialogTitle>노쇼 확정</DialogTitle><DialogContent><Stack spacing={1.5} sx={{ pt: 1 }}>
          <Typography variant="body2">유예 만료된 예약을 노쇼로 확정합니다. 사유와 처리 시각이 이력에 남습니다.</Typography>
          {message && <Alert severity="error">{message}</Alert>}
          <TextField autoFocus multiline minRows={2} label="처리 사유" value={noShowReason} onChange={(event) => setNoShowReason(event.target.value)} inputProps={{ maxLength: 500 }} fullWidth required />
        </Stack></DialogContent><DialogActions>
          <Button disabled={busy} onClick={() => setNoShowId(null)}>닫기</Button>
          <Button color="error" variant="contained" disabled={busy || !noShowReason.trim()} onClick={() => {
            if (!noShowId) return;
            void perform(() => request(`${base}/reservations/${encodeURIComponent(noShowId)}/no-show`, {
              method: 'POST', body: JSON.stringify({ reason: noShowReason.trim() }),
            }), '노쇼로 확정했습니다.').then((ok) => { if (ok) setNoShowId(null); });
          }}>노쇼 확정</Button>
        </DialogActions>
      </Dialog>
  </Stack>;
}
