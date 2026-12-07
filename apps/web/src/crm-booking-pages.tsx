import React from 'react';
import { Alert, Button, Card, CardContent, Chip, MenuItem, Stack, TextField, Typography } from '@mui/material';
import type { StoreAccess } from './auth-client';

type Reservation = {
  reservation_id: string; status: string; party_size: number; scheduled_start: string;
  booked_by_account_id: string | null; account_name: string | null;
  contact_name_snapshot: string | null; contact_phone_snapshot: string | null;
  table_id: string | null; table_label: string | null; visit_id: string | null;
};
type Waiting = {
  entry_id: string; status: string; party_size: number; queue_number: number;
  requested_by_account_id: string | null; display_name: string | null;
  contact_snapshot: string | null; table_id: string | null;
  table_label: string | null; visit_id: string | null;
};
type Table = { table_id: string; label: string; min_capacity: number; max_capacity: number };

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`/api${path}`, {
    ...init, credentials: 'include', headers: { 'Content-Type': 'application/json', ...init?.headers },
  });
  const body = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(body?.error?.code || body?.detail?.code || body?.detail || `HTTP ${response.status}`);
  return body as T;
}

const time = (value: string) => new Date(value).toLocaleString('ko-KR');

export function CrmBookingPages({ kind, store, onOpenPos }: {
  kind: '예약·좌석' | '웨이팅'; store: StoreAccess; onOpenPos: (visitId: string) => void;
}) {
  const base = `/stores/${encodeURIComponent(store.store_id)}`;
  const [reservations, setReservations] = React.useState<Reservation[]>([]);
  const [waiting, setWaiting] = React.useState<Waiting[]>([]);
  const [tables, setTables] = React.useState<Table[]>([]);
  const [message, setMessage] = React.useState('');
  const [busy, setBusy] = React.useState(false);
  const [name, setName] = React.useState('');
  const [phone, setPhone] = React.useState('');
  const [start, setStart] = React.useState('');
  const [party, setParty] = React.useState(2);
  const [tableId, setTableId] = React.useState('');
  const [walkInName, setWalkInName] = React.useState('');
  const [walkInParty, setWalkInParty] = React.useState(2);
  const [selectedTables, setSelectedTables] = React.useState<Record<string, string>>({});
  const reservationKey = React.useRef(crypto.randomUUID());
  const waitlistKey = React.useRef(crypto.randomUUID());

  const reload = React.useCallback(async () => {
    try {
      const [r, w, t] = await Promise.all([
        request<Reservation[]>(`${base}/reservations`),
        request<Waiting[]>(`${base}/waitlist`),
        request<Table[]>(`${base}/reservations/tables`),
      ]);
      setReservations(r); setWaiting(w); setTables(t);
      setMessage('');
    } catch (error) { setMessage(error instanceof Error ? error.message : '목록을 불러오지 못했습니다.'); }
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
    try { await action(); await reload(); setMessage(success); }
    catch (error) { setMessage(error instanceof Error ? error.message : '요청을 처리하지 못했습니다.'); }
    finally { setBusy(false); }
  };
  const selectTable = (key: string, count: number) => (
    <TextField select size="small" label="테이블" value={selectedTables[key] || ''}
      onChange={event => setSelectedTables(old => ({ ...old, [key]: event.target.value }))} sx={{ minWidth: 135 }}>
      {tables.filter(t => count >= t.min_capacity && count <= t.max_capacity).map(t =>
        <MenuItem key={t.table_id} value={t.table_id}>{t.label} · {t.max_capacity}인</MenuItem>)}
    </TextField>
  );

  return <Stack spacing={2}>
    <Alert severity="info">앱 예약·웨이팅은 자동으로 이 목록에 표시됩니다. 실제 입장 처리 후 방문·주문(POS)에 나타납니다.</Alert>
    {message && <Alert severity="warning" onClose={() => setMessage('')}>{message}</Alert>}
    <Button variant="outlined" onClick={() => void reload()}>목록 새로고침</Button>
    {kind === '예약·좌석' ? <>
      <Card><CardContent><Typography variant="h6" fontWeight={800} gutterBottom>전화 예약 접수</Typography>
        <Stack direction={{ xs: 'column', md: 'row' }} spacing={1}>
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
        </Stack>
      </CardContent></Card>
      {reservations.length === 0 && <Alert severity="info">표시할 예약이 없습니다.</Alert>}
      {reservations.map(r => <Card key={r.reservation_id}><CardContent>
        <Stack direction="row" justifyContent="space-between" alignItems="center"><Typography fontWeight={800}>{r.account_name || r.contact_name_snapshot || '예약 고객'} · {r.party_size}명</Typography><Chip label={r.status} size="small" /></Stack>
        <Typography variant="body2">{time(r.scheduled_start)} · {r.table_label || '좌석 미배정'} · {r.booked_by_account_id ? '앱 예약' : '전화 예약'}</Typography>
        {r.contact_phone_snapshot && <Typography variant="body2">연락처 {r.contact_phone_snapshot}</Typography>}
        {r.visit_id ? <Button onClick={() => onOpenPos(r.visit_id!)}>POS 방문 열기</Button> : (r.status === 'confirmed' || r.status === 'grace_expired') &&
          <Stack direction="row" spacing={1} sx={{ mt: 1 }}>
            {r.status === 'grace_expired' && selectTable(r.reservation_id, r.party_size)}
            <Button variant="contained" disabled={busy || (r.status === 'grace_expired' && !selectedTables[r.reservation_id])}
              onClick={() => void perform(() => request(`${base}/reservations/${encodeURIComponent(r.reservation_id)}/admit`, {
                method: 'POST', body: JSON.stringify(r.status === 'grace_expired' ? { table_id: selectedTables[r.reservation_id] } : {}),
              }), '입장 처리했습니다. POS에서 방문을 확인할 수 있습니다.')}>입장 처리</Button>
          </Stack>}
      </CardContent></Card>)}
    </> : <>
      <Card><CardContent><Typography variant="h6" fontWeight={800} gutterBottom>현장 웨이팅 접수</Typography>
        <Stack direction={{ xs: 'column', sm: 'row' }} spacing={1}>
          <TextField size="small" label="이름 또는 호칭 (선택)" value={walkInName} onChange={e => setWalkInName(e.target.value)} />
          <TextField size="small" label="인원" type="number" value={walkInParty} onChange={e => setWalkInParty(Number(e.target.value))} inputProps={{ min: 1 }} sx={{ width: 100 }} />
          <Button variant="contained" disabled={busy || walkInParty < 1} onClick={() => void perform(async () => {
            await request(`${base}/waitlist`, { method: 'POST', body: JSON.stringify({ request_key: waitlistKey.current, party_size: walkInParty, contact_name: walkInName.trim() || null }) });
            waitlistKey.current = crypto.randomUUID(); setWalkInName('');
          }, '현장 웨이팅을 접수했습니다.')}>웨이팅 등록</Button>
        </Stack>
      </CardContent></Card>
      {waiting.length === 0 && <Alert severity="info">표시할 웨이팅이 없습니다.</Alert>}
      {waiting.map(w => <Card key={w.entry_id}><CardContent>
        <Stack direction="row" justifyContent="space-between" alignItems="center"><Typography fontWeight={800}>#{w.queue_number} · {w.display_name || w.contact_snapshot || '익명 고객'} · {w.party_size}명</Typography><Chip label={w.status} size="small" /></Stack>
        <Typography variant="body2">{w.requested_by_account_id ? '앱 이용 고객' : '현장 익명 고객'}{w.table_label ? ` · ${w.table_label}` : ''}</Typography>
        {w.visit_id ? <Button onClick={() => onOpenPos(w.visit_id!)}>POS 방문 열기</Button> : w.status === 'called' ?
          <Stack direction="row" spacing={1} sx={{ mt: 1 }}><Button variant="contained" disabled={busy} onClick={() => void perform(() => request(`${base}/waitlist/${encodeURIComponent(w.entry_id)}/admit`, { method: 'POST', body: '{}' }), '입장 처리했습니다. POS에서 방문을 확인할 수 있습니다.')}>입장 처리</Button><Button disabled={busy} onClick={() => void perform(() => request(`${base}/waitlist/${encodeURIComponent(w.entry_id)}/call-expire`, { method: 'POST', body: '{}' }), '호출을 만료했습니다.')}>호출 만료</Button></Stack> :
          (w.status === 'waiting' || (w.status === 'call_expired' && w.requested_by_account_id)) && <Stack direction="row" spacing={1} sx={{ mt: 1 }}>
            {selectTable(w.entry_id, w.party_size)}<Button variant="contained" disabled={busy || !selectedTables[w.entry_id]}
              onClick={() => void perform(() => request(`${base}/waitlist/${encodeURIComponent(w.entry_id)}/call`, {
                method: 'POST', body: JSON.stringify({ table_id: selectedTables[w.entry_id] }),
              }), '고객을 호출했습니다.')}>호출</Button>
          </Stack>}
      </CardContent></Card>)}
    </>}
  </Stack>;
}
