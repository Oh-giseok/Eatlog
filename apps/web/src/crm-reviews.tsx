import React from 'react';
import { Alert, Box, Button, Card, CardContent, Dialog, DialogActions, DialogContent, DialogTitle, Stack, TextField, Typography } from '@mui/material';
import { bookingRequest } from './crm-booking-data';

type Review = {
  id: string; rating: number; body: string; status: string; created_at: string;
  store_reply: { id: string; body: string; updated_at: string } | null;
};

export function CrmReviews({ storeId, refresh }: { storeId: string; refresh: number }) {
  const [reviews, setReviews] = React.useState<Review[]>([]);
  const [selectedId, setSelectedId] = React.useState('');
  const [draft, setDraft] = React.useState('');
  const [loading, setLoading] = React.useState(true);
  const [busy, setBusy] = React.useState(false);
  const [error, setError] = React.useState('');
  const [notice, setNotice] = React.useState('');
  const [confirmDelete, setConfirmDelete] = React.useState(false);
  const keys = React.useRef(new Map<string, string>());
  const base = `/stores/${encodeURIComponent(storeId)}/reviews`;
  const selected = reviews.find((item) => item.id === selectedId);

  const load = React.useCallback(async () => {
    const rows = await bookingRequest<Review[]>(base);
    setReviews(rows);
    setSelectedId((current) => rows.some((row) => row.id === current) ? current : rows[0]?.id ?? '');
  }, [base]);

  React.useEffect(() => {
    let active = true;
    setLoading(true); setError('');
    void bookingRequest<Review[]>(base).then((rows) => {
      if (!active) return;
      setReviews(rows);
      setSelectedId((current) => rows.some((row) => row.id === current) ? current : rows[0]?.id ?? '');
    }).catch(() => { if (active) setError('리뷰 목록을 불러오지 못했습니다. 매장 조회 권한을 확인해 주세요.'); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [base, refresh]);

  React.useEffect(() => { setDraft(selected?.store_reply?.body ?? ''); }, [selectedId, selected?.store_reply?.body]);

  const save = async () => {
    if (!selected || selected.status !== 'published' || !draft.trim()) return;
    const body = draft.trim();
    const action = selected.store_reply ? 'edit' : 'create';
    const fingerprint = `${action}:${selected.id}:${body}`;
    const request_key = keys.current.get(fingerprint) ?? crypto.randomUUID();
    keys.current.set(fingerprint, request_key);
    setBusy(true); setError(''); setNotice('');
    try {
      await bookingRequest(`${base}/${encodeURIComponent(selected.id)}/reply`, {
        method: selected.store_reply ? 'PUT' : 'POST', body: JSON.stringify({ request_key, body }),
      });
      keys.current.delete(fingerprint);
      await load();
      setNotice('공개 답변을 저장했습니다. 고객 리뷰에도 표시됩니다.');
    } catch (cause) { setError(cause instanceof Error ? cause.message : '답변을 저장하지 못했습니다.'); }
    finally { setBusy(false); }
  };

  const remove = async () => {
    if (!selected?.store_reply) return;
    const fingerprint = `delete:${selected.id}`;
    const request_key = keys.current.get(fingerprint) ?? crypto.randomUUID();
    keys.current.set(fingerprint, request_key);
    setBusy(true); setError(''); setNotice('');
    try {
      await bookingRequest(`${base}/${encodeURIComponent(selected.id)}/reply`, {
        method: 'DELETE', body: JSON.stringify({ request_key }),
      });
      keys.current.delete(fingerprint);
      await load();
      setNotice('공개 답변을 삭제했습니다. 리뷰와 변경 이력은 보존됩니다.');
    } catch (cause) { setError(cause instanceof Error ? cause.message : '답변을 삭제하지 못했습니다.'); }
    finally { setBusy(false); setConfirmDelete(false); }
  };

  return <Stack spacing={2}>
    <Typography variant="body2" color="text.secondary">고객의 방문 리뷰를 확인하고 매장 답변을 공개합니다. 리뷰당 공개 답변은 한 개입니다.</Typography>
    {error && <Alert severity="error">{error}</Alert>}
    {notice && <Alert severity="success">{notice}</Alert>}
    {loading ? <Typography>리뷰를 불러오는 중입니다.</Typography> : reviews.length === 0 ? <Alert severity="info">등록된 방문 리뷰가 없습니다.</Alert> :
      <Box sx={{ display: 'grid', gridTemplateColumns: { xs: '1fr', lg: 'minmax(240px, 1fr) minmax(0, 1.5fr)' }, gap: 2 }}>
        <Stack spacing={1}>{reviews.map((review) => <Card key={review.id} variant="outlined" onClick={() => setSelectedId(review.id)} sx={{ cursor: 'pointer', borderColor: selectedId === review.id ? 'primary.main' : 'divider' }}><CardContent>
          <Stack direction="row" justifyContent="space-between"><Typography fontWeight={800}>{'★'.repeat(review.rating)}{'☆'.repeat(5 - review.rating)}</Typography><Typography variant="caption">{new Date(review.created_at).toLocaleDateString('ko-KR')}</Typography></Stack>
          <Typography variant="body2" noWrap>{review.body}</Typography><Typography variant="caption" color="text.secondary">{review.status === 'deleted' ? '고객이 삭제한 리뷰' : review.store_reply ? '매장 답변 완료' : '답변 대기'}</Typography>
        </CardContent></Card>)}</Stack>
        {selected && <Card variant="outlined"><CardContent><Stack spacing={1.5}>
          <Typography variant="h6" fontWeight={800}>리뷰와 매장 답변</Typography>
          <Typography sx={{ whiteSpace: 'pre-wrap' }}>{selected.body}</Typography>
          {selected.status === 'deleted' ? <Alert severity="info">고객이 삭제한 리뷰에는 답변할 수 없습니다.</Alert> : <>
            <TextField multiline minRows={4} label="고객에게 공개할 답변" value={draft} onChange={(event) => setDraft(event.target.value)} inputProps={{ maxLength: 4000 }} disabled={busy} />
            <Stack direction="row" spacing={1}><Button variant="contained" disabled={busy || !draft.trim() || draft.trim() === selected.store_reply?.body} onClick={() => void save()}>{selected.store_reply ? '답변 수정' : '답변 공개'}</Button>{selected.store_reply && <Button color="error" disabled={busy} onClick={() => setConfirmDelete(true)}>답변 삭제</Button>}</Stack>
          </>}
        </Stack></CardContent></Card>}
      </Box>}
    <Dialog open={confirmDelete} onClose={() => !busy && setConfirmDelete(false)}>
      <DialogTitle>매장 답변을 삭제할까요?</DialogTitle><DialogContent>고객 화면에서 답변이 사라지고 변경 이력은 남습니다.</DialogContent>
      <DialogActions><Button disabled={busy} onClick={() => setConfirmDelete(false)}>돌아가기</Button><Button color="error" variant="contained" disabled={busy} onClick={() => void remove()}>삭제</Button></DialogActions>
    </Dialog>
  </Stack>;
}
