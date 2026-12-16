import React from 'react';
import { Alert, Box, Button, Card, CardContent, Chip, Dialog, DialogActions, DialogContent, DialogTitle, Divider, MenuItem, Paper, Stack, TextField, Typography } from '@mui/material';
import { bookingRequest } from './crm-booking-data';
import { CrmEmptyState, CrmPageHeading, crmPagePadding, crmSearchAdornment } from './crm-page-ui';
import { CrmGlyph } from './crm-review-ui';
import { CustomerIdentityBadges, type CrmCustomerProfile } from './crm-customer-identity';
import { settingsColors } from './crm-settings-theme';
import { ChevronIcon } from './chevron-icon';

type Review = {
  id: string; rating: number; body: string; status: string; created_at: string; is_unread: boolean;
  customer_profile?: CrmCustomerProfile;
  store_reply: { id: string; body: string; updated_at: string } | null;
};

type SelectOption = { value: string; label: string };
const number = new Intl.NumberFormat('ko-KR');
const date = new Intl.DateTimeFormat('ko-KR', { timeZone: 'Asia/Seoul', dateStyle: 'medium' });
const timestamp = new Intl.DateTimeFormat('ko-KR', { timeZone: 'Asia/Seoul', dateStyle: 'medium', timeStyle: 'short' });
const reviewIcons = {
  star: 'm12 2 3 6.1 6.7 1-4.8 4.7 1.1 6.7-6-3.2-6 3.2 1.1-6.7-4.8-4.7 6.7-1z',
  message: 'M21 11a9 8 0 0 1-9 8 10 10 0 0 1-3.5-.6L3 21l1.6-4.6A7.5 7.5 0 0 1 3 11a9 8 0 0 1 18 0ZM8 11h.1m3.9 0h.1m3.9 0h.1',
  reply: 'm9 4-6 6 6 6v-5h3c5 0 8 2.5 9 6v-2c0-5-3.7-8-9-8H9z',
  detail: 'M12 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h12a2 2 0 0 1 2 2v7M7 7h8m-8 4h6m-6 4h3m8 4 3 3m-5-2a3.5 3.5 0 1 0 0-7 3.5 3.5 0 0 0 0 7Z',
};
function ReviewIcon({ name, size = 25 }: { name: keyof typeof reviewIcons; size?: number }) {
  return <svg aria-hidden="true" width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round"><path d={reviewIcons[name]} /></svg>;
}
const avatar = <Box component="span" aria-hidden sx={{ width: 42, height: 42, display: 'grid', placeItems: 'center', flexShrink: 0, borderRadius: '50%', bgcolor: '#E9EFF7', color: '#526985' }}><CrmGlyph name="people" size={19} /></Box>;
const reviewPanel = { borderRadius: '13px', minWidth: 0, minHeight: 0, display: 'flex', flexDirection: 'column' } as const;

function EmptyReviewPanel({ title, detail, list = false }: { title: string; detail?: string; list?: boolean }) {
  return <Box sx={{ flex: 1, display: 'grid', alignItems: 'center', px: 2,
    '& .MuiTypography-body2': { maxWidth: '25ch', wordBreak: 'keep-all', textWrap: 'balance' } }}>
    <CrmEmptyState title={title} detail={detail} icon={<ReviewIcon name={list ? 'message' : 'detail'} size={30} />} />
  </Box>;
}

function weekStart(now = new Date()) {
  const offset = 9 * 60 * 60 * 1000;
  const seoul = new Date(now.getTime() + offset);
  const weekday = (seoul.getUTCDay() + 6) % 7;
  return Date.UTC(seoul.getUTCFullYear(), seoul.getUTCMonth(), seoul.getUTCDate() - weekday) - offset;
}

function Status({ review }: { review: Review }) {
  const deleted = review.status === 'deleted';
  const replied = Boolean(review.store_reply);
  return <Chip component="span" size="small" label={deleted ? '삭제됨' : replied ? '답변 완료' : '미답변'} sx={{
    fontWeight: 800, bgcolor: deleted ? '#E9EDF3' : replied ? '#DCF5E9' : '#FCE7EC',
    color: deleted ? '#485D76' : replied ? '#116342' : '#A8213D',
  }} />;
}

function Stars({ rating }: { rating: number }) {
  return <Stack component="span" direction="row" gap={.5} alignItems="center" aria-label={'별점 ' + rating + '점'}>
    <Box component="span" aria-hidden sx={{ color: '#A66400', fontSize: 17, letterSpacing: '-.07em', lineHeight: 1 }}>{'★'.repeat(rating)}{'☆'.repeat(5 - rating)}</Box>
    <Typography component="span" variant="caption" fontWeight={900}>{rating.toFixed(1)}</Typography>
  </Stack>;
}

function ReviewFilter({ label, value, onChange, options }: { label: string; value: string; onChange: (value: string) => void; options: SelectOption[] }) {
  return <TextField select size="small" value={value} onChange={event => onChange(event.target.value)} SelectProps={{ inputProps: { 'aria-label': label } }} sx={{ minWidth: 125, bgcolor: '#fff' }}>
    {options.map(option => <MenuItem key={option.value} value={option.value}>{option.label}</MenuItem>)}
  </TextField>;
}

export function CrmReviews({ storeId }: { storeId: string }) {
  const [reviews, setReviews] = React.useState<Review[]>([]);
  const [selectedId, setSelectedId] = React.useState('');
  const [rating, setRating] = React.useState('all');
  const [replyState, setReplyState] = React.useState('all');
  const [sort, setSort] = React.useState('new');
  const [query, setQuery] = React.useState('');
  const [refresh, setRefresh] = React.useState(0);
  const [listFailed, setListFailed] = React.useState(false);
  const [editingReply, setEditingReply] = React.useState(false);
  const [draft, setDraft] = React.useState('');
  const [loading, setLoading] = React.useState(true);
  const [busy, setBusy] = React.useState(false);
  const [error, setError] = React.useState('');
  const [notice, setNotice] = React.useState('');
  const [confirmDelete, setConfirmDelete] = React.useState(false);
  const keys = React.useRef(new Map<string, string>());
  const base = `/stores/${encodeURIComponent(storeId)}/reviews`;
  const term = query.trim().toLocaleLowerCase('ko-KR');
  const visible = reviews.filter(review => (rating === 'all' || review.rating === Number(rating))
    && (replyState === 'all' || (review.status === 'published' && Boolean(review.store_reply) === (replyState === 'replied')))
    && (!term || review.body.toLocaleLowerCase('ko-KR').includes(term)))
    .sort((a, b) => {
      const byDate = new Date(b.created_at).getTime() - new Date(a.created_at).getTime();
      if (sort === 'old') return -byDate;
      if (sort === 'high') return b.rating - a.rating || byDate;
      if (sort === 'low') return a.rating - b.rating || byDate;
      return byDate;
    });
  const selected = visible.find(review => review.id === selectedId);

  const load = React.useCallback(async () => {
    const rows = await bookingRequest<Review[]>(base);
    setReviews(rows);
    setSelectedId((current) => rows.some((row) => row.id === current) ? current : '');
  }, [base]);

  React.useEffect(() => {
    let active = true;
    setLoading(true); setListFailed(false); setError('');
    void bookingRequest<Review[]>(base).then((rows) => {
      if (!active) return;
      setReviews(rows);
      setSelectedId((current) => rows.some((row) => row.id === current) ? current : '');
    }).catch(() => { if (active) { setListFailed(true); setError('리뷰 목록을 불러오지 못했습니다. 매장 조회 권한을 확인해 주세요.'); } })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [base, refresh]);

  React.useEffect(() => { setDraft(selected?.store_reply?.body ?? ''); setEditingReply(false); }, [selected?.id, selected?.store_reply?.body]);

  const selectReview = async (review: Review) => {
    setSelectedId(review.id);
    setEditingReply(false);
    if (!review.is_unread) return;
    try {
      await bookingRequest(`/stores/${encodeURIComponent(storeId)}/feedback/reviews/${encodeURIComponent(review.id)}/read`, { method: 'PATCH' });
      setReviews((current) => current.map((row) => row.id === review.id ? { ...row, is_unread: false } : row));
      window.dispatchEvent(new Event('eatlog:crm-feedback-read'));
    } catch {
      setError('리뷰 확인 상태를 저장하지 못했습니다. 다시 눌러주세요.');
    }
  };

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
      setEditingReply(false);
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

  const published = reviews.filter(review => review.status === 'published');
  const average = published.length ? (published.reduce((sum, review) => sum + review.rating, 0) / published.length).toFixed(1) : null;
  const monday = weekStart();
  const count = (value: number) => number.format(value) + '건';
  const metrics = [
    { label: '평균 별점', value: average ?? '0.0', detail: '/ 5.0', glyph: <ReviewIcon name="star" /> },
    { label: '전체 리뷰', value: count(reviews.length), glyph: <ReviewIcon name="message" /> },
    { label: '미답변 리뷰', value: count(published.filter(review => !review.store_reply).length), glyph: <ReviewIcon name="reply" />, emphasis: '#A8213D' },
    { label: '이번 주 신규 리뷰', value: count(reviews.filter(review => new Date(review.created_at).getTime() >= monday).length), glyph: <CrmGlyph name="calendar" size={25} /> },
  ];

  return <Stack spacing={1.25} sx={{ p: crmPagePadding }}>
    <CrmPageHeading title="리뷰" description="방문 고객의 리뷰를 확인하고 매장 답변을 관리하세요.">
      <Stack direction="row" gap={1}>
        <Button variant="outlined" startIcon={<CrmGlyph name="refresh" />} disabled={loading || busy} onClick={() => setRefresh(value => value + 1)}>새로고침</Button>
      </Stack>
    </CrmPageHeading>

    <Box sx={{ display: 'grid', gridTemplateColumns: { xs: 'repeat(2,minmax(0,1fr))', lg: 'repeat(4,minmax(0,1fr))' }, gap: { xs: 1, md: 1.5 } }}>
      {metrics.map(({ label, value, detail, glyph, emphasis }) => <Card component="article" variant="outlined" key={label} sx={{ borderRadius: '13px' }}><CardContent>
        <Stack direction={{ xs: 'column', sm: 'row' }} alignItems={{ xs: 'flex-start', sm: 'center' }} spacing={1.5}>
          <Box aria-hidden sx={{ width: 48, height: 48, display: 'grid', placeItems: 'center', borderRadius: 2, flexShrink: 0, color: emphasis ?? settingsColors.navy, bgcolor: settingsColors.selected }}>{glyph}</Box>
          <Box sx={{ minWidth: 0 }}>
            <Typography component="h2" fontWeight={800}>{label}</Typography>
            <Stack direction="row" flexWrap="wrap" gap={.5} alignItems="baseline">
              <Typography variant="h5" fontWeight={900} color={emphasis ?? 'text.primary'}
                aria-label={label === '평균 별점' && average === null && !loading && !listFailed ? '평가 데이터 없음' : undefined}>{loading || listFailed ? '—' : value}</Typography>
              {!loading && !listFailed && detail && <Typography variant="caption" color="text.secondary" fontWeight={700}>{detail}</Typography>}
            </Stack>
          </Box>
        </Stack>
      </CardContent></Card>)}
    </Box>

    <Card component="section" aria-label="리뷰 필터" variant="outlined" sx={{ p: .75, borderRadius: '12px' }}>
      <Stack direction="row" gap={1} flexWrap="wrap" alignItems="center">
        <ReviewFilter label="별점" value={rating} onChange={setRating} options={[{ value: 'all', label: '별점 전체' }, ...[5, 4, 3, 2, 1].map(value => ({ value: String(value), label: value + '점' }))]} />
        <ReviewFilter label="답변 여부" value={replyState} onChange={setReplyState} options={[{ value: 'all', label: '답변 여부 전체' }, { value: 'replied', label: '답변 완료' }, { value: 'unanswered', label: '미답변' }]} />
        <Box sx={{ flex: 1, display: { xs: 'none', lg: 'block' } }} />
        <ReviewFilter label="정렬" value={sort} onChange={setSort} options={[{ value: 'new', label: '최신순' }, { value: 'old', label: '오래된순' }, { value: 'high', label: '별점 높은순' }, { value: 'low', label: '별점 낮은순' }]} />
        <TextField size="small" type="search" placeholder="리뷰 내용 검색" value={query} onChange={event => setQuery(event.target.value)} inputProps={{ 'aria-label': '리뷰 내용 검색' }} InputProps={crmSearchAdornment}
          sx={{ flex: { xs: '1 1 180px', lg: '0 1 240px' }, bgcolor: '#fff' }} />
      </Stack>
    </Card>
    {reviews.length === 100 && <Typography variant="caption" color="text.secondary">최근 조회한 최대 100건 기준입니다.</Typography>}
    {error && <Alert severity="error">{error}</Alert>}
    {notice && <Alert severity="success">{notice}</Alert>}

    <Box sx={{
      display: 'grid', gridTemplateColumns: { xs: 'minmax(0,1fr)', lg: 'minmax(0, 1fr) minmax(0, 1.13fr)' },
      gridAutoRows: { xs: '340px', md: 'clamp(380px, 54dvh, 500px)' }, gap: 1.5,
    }}>
        <Card component="article" aria-label="리뷰 목록" variant="outlined" sx={{ ...reviewPanel, p: 1.5 }}>
          <Typography component="h2" fontWeight={900} sx={{ mb: 1 }}>{loading || listFailed ? '리뷰 목록' : (visible.length === reviews.length ? '전체 ' : '검색 결과 ') + count(visible.length)}</Typography>
          <Divider sx={{ mb: 1 }} />
          {loading ? <Typography role="status">리뷰를 불러오는 중입니다.</Typography> : listFailed ? null : visible.length === 0 ?
            <EmptyReviewPanel list title={reviews.length ? '검색 조건에 맞는 리뷰가 없습니다.' : '등록된 방문 리뷰가 없습니다.'}
              detail={reviews.length ? '검색어나 필터를 변경해 보세요.' : '고객이 남긴 리뷰가 있으면 여기에 목록으로 표시됩니다.'} /> :
          <Stack component="ul" spacing={.75} sx={{ m: 0, p: 0, listStyle: 'none', minHeight: 0, overflowY: 'auto' }}>
            {visible.map(review => <Box component="li" key={review.id}>
              <Button fullWidth variant="outlined" aria-pressed={selected?.id === review.id} disabled={busy} onClick={() => { void selectReview(review); }}
                sx={{ justifyContent: 'flex-start', textAlign: 'left', gap: 1, borderRadius: '11px', borderColor: selected?.id === review.id ? '#89ACF3' : 'divider', bgcolor: review.is_unread ? '#FFF6D8' : selected?.id === review.id ? '#ECF3FF' : '#fff', color: 'text.primary', p: 1 }}>
                {avatar}
                <Box component="span" sx={{ flex: 1, minWidth: 0 }}>
                   <Typography component="span" display="block" fontWeight={900}>{review.customer_profile?.display_name || '방문 고객'}</Typography>
                   <CustomerIdentityBadges profile={review.customer_profile} />
                  <Stack component="span" direction="row" flexWrap="wrap" alignItems="center" gap={1}>
                    <Stars rating={review.rating} /><Typography component="span" variant="caption" color="text.secondary">{date.format(new Date(review.created_at))} 작성</Typography>
                  </Stack>
                  <Typography component="span" display="block" variant="body2" noWrap>{review.body}</Typography>
                </Box>
                <Status review={review} /><ChevronIcon size={18} />
              </Button>
            </Box>)}
          </Stack>}
        </Card>
        <Card component="article" aria-label="리뷰 상세" variant="outlined" sx={{ ...reviewPanel, p: 1.5 }}>
          {selected && !loading && !listFailed ? <Stack spacing={1.15} sx={{ minHeight: 0, overflowY: 'auto' }}>
            <Stack direction="row" gap={1} alignItems="center">
              {avatar}
               <Box sx={{ flex: 1 }}><Typography component="h2" fontWeight={900}>{selected.customer_profile?.display_name || '방문 고객'}</Typography><CustomerIdentityBadges profile={selected.customer_profile} /><Typography variant="caption" color="text.secondary" display="block">{date.format(new Date(selected.created_at))} 작성</Typography></Box>
              <Status review={selected} />
            </Stack>
            <Divider />
            <Stars rating={selected.rating} />
            <Typography sx={{ whiteSpace: 'pre-wrap', overflowWrap: 'anywhere' }}>{selected.body}</Typography>
            <Paper component="section" variant="outlined" sx={{ p: 1, borderRadius: '11px', bgcolor: '#F6F9FD' }}>
              <Stack spacing={1}>
                <Stack direction="row" alignItems="center" gap={.75}><CrmGlyph name="message" size={18} /><Typography component="h3" fontWeight={900}>매장 답변</Typography></Stack>
                {selected.status === 'deleted' && <Alert severity="info">고객이 삭제한 리뷰에는 답변할 수 없습니다.</Alert>}
                {selected.store_reply && !editingReply && <Box sx={{ bgcolor: '#E8F0FE', borderRadius: '9px', p: 1.2 }}>
                  <Typography variant="caption" color="text.secondary" display="block" textAlign="right">{timestamp.format(new Date(selected.store_reply.updated_at))}</Typography>
                  <Typography variant="body2" sx={{ whiteSpace: 'pre-wrap', overflowWrap: 'anywhere' }}>{selected.store_reply.body}</Typography>
                </Box>}
                {selected.status === 'published' && (!selected.store_reply || editingReply) && <>
                  <TextField multiline minRows={3} label="고객에게 공개할 답변" value={draft} onChange={event => setDraft(event.target.value)} inputProps={{ maxLength: 4000 }} disabled={busy} sx={{ bgcolor: '#fff' }} />
                  <Typography variant="caption" color="text.secondary">리뷰당 공개 답변은 한 개입니다.</Typography>
                </>}
                {selected.status === 'published' && <Stack direction="row" justifyContent="flex-end" gap={.75}>
                  {selected.store_reply && !editingReply ? <>
                    <Button variant="outlined" size="small" startIcon={<CrmGlyph name="note" size={16} />} disabled={busy} onClick={() => setEditingReply(true)}>수정</Button>
                    <Button variant="outlined" size="small" color="error" disabled={busy} onClick={() => setConfirmDelete(true)}>삭제</Button>
                  </> : <>
                    {editingReply && <Button variant="outlined" size="small" disabled={busy} onClick={() => { setEditingReply(false); setDraft(selected.store_reply?.body ?? ''); }}>취소</Button>}
                    <Button variant="contained" size="small" disabled={busy || !draft.trim() || draft.trim() === selected.store_reply?.body} onClick={() => void save()}>{selected.store_reply ? '답변 수정' : '답변 공개'}</Button>
                  </>}
                </Stack>}
              </Stack>
            </Paper>
          </Stack> : <EmptyReviewPanel title="선택된 리뷰가 없습니다." />}
        </Card>
      </Box>
    <Dialog open={confirmDelete} onClose={() => !busy && setConfirmDelete(false)}>
      <DialogTitle>매장 답변을 삭제할까요?</DialogTitle><DialogContent>고객 화면에서 답변이 사라지고 변경 이력은 남습니다.</DialogContent>
      <DialogActions><Button disabled={busy} onClick={() => setConfirmDelete(false)}>돌아가기</Button><Button color="error" variant="contained" disabled={busy} onClick={() => void remove()}>삭제</Button></DialogActions>
    </Dialog>
  </Stack>;
}
