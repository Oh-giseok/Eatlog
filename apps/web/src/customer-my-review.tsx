import React from 'react';
import { Alert, Box, Button, CircularProgress, Dialog, DialogActions, DialogContent, DialogTitle, Stack, Typography, useMediaQuery } from '@mui/material';
import { customerColors } from './theme';
import { reviewImageUrl, type WrittenReview } from './customer-review-write';

// CX02 본인 리뷰 보기·삭제. 수정은 작성 창의 수정 모드(PUT)를 연다.
// 삭제는 소프트 삭제(DELETE /customer/me/reviews/{id}?request_key=)이며, 같은 방문에 다시 쓸 수 없다.

const formatDate = (value?: string) => value ? new Date(value).toLocaleDateString('ko-KR', { year: 'numeric', month: 'numeric', day: 'numeric' }) : '';

export function CustomerMyReviewDialog({ review, visit, onClose, onEdit, onDeleted }: {
  review: WrittenReview;
  visit: { store_name: string; visited_at: string };
  onClose: () => void;
  onEdit: () => void;
  onDeleted: (review: WrittenReview) => void;
}) {
  const fullScreen = useMediaQuery('(max-width:600px)');
  const [confirming, setConfirming] = React.useState(false);
  const [deleting, setDeleting] = React.useState(false);
  const [error, setError] = React.useState('');
  // 재시도해도 삭제가 한 번만 기록되도록 창이 열려 있는 동안 같은 키를 쓴다.
  const requestKey = React.useRef(crypto.randomUUID());
  const photos = (review.media ?? []).filter((item) => item.kind === 'visit_photo').sort((a, b) => a.position - b.position);
  const receipt = (review.media ?? []).find((item) => item.kind === 'receipt');
  const edited = review.updated_at && review.created_at && review.updated_at !== review.created_at;

  const remove = async () => {
    setDeleting(true); setError('');
    try {
      const response = await fetch(`/api/customer/me/reviews/${encodeURIComponent(review.id)}?request_key=${requestKey.current}`, { method: 'DELETE', credentials: 'include' });
      if (!response.ok) {
        const body = await response.json().catch(() => null) as { detail?: { code?: string } } | null;
        throw new Error(body?.detail?.code === 'REVIEW_DELETED' ? '이미 삭제한 리뷰예요.' : '리뷰를 삭제하지 못했어요. 잠시 후 다시 시도해 주세요.');
      }
      onDeleted(await response.json() as WrittenReview);
    } catch (cause: unknown) {
      setError(cause instanceof Error ? cause.message : '리뷰를 삭제하지 못했어요.');
      setDeleting(false);
      setConfirming(false);
    }
  };

  return <>
    <Dialog open fullScreen={fullScreen} fullWidth maxWidth="xs" scroll="paper" aria-labelledby="my-review-title" onClose={() => { if (!deleting) onClose(); }}>
      <DialogTitle id="my-review-title" sx={{ pb: .5 }}>
        <Typography component="span" display="block" fontWeight={800} fontSize={18}>내 리뷰</Typography>
        <Typography component="span" display="block" variant="caption" color="text.secondary">{visit.store_name} · {formatDate(visit.visited_at)} 방문</Typography>
      </DialogTitle>
      <DialogContent dividers sx={{ display: 'grid', gap: 2.5, borderColor: customerColors.border }}>
        <Box>
          <Stack direction="row" alignItems="center" gap={.75}>
            <Typography aria-label={`별점 ${review.rating}점`} sx={{ color: '#F5B400', fontSize: 20, letterSpacing: 1, lineHeight: 1 }}>{'★'.repeat(review.rating)}<Box component="span" sx={{ color: customerColors.border }}>{'★'.repeat(5 - review.rating)}</Box></Typography>
            <Typography variant="caption" color="text.secondary">{formatDate(review.created_at)}{edited ? ' · 수정됨' : ''}</Typography>
          </Stack>
          <Typography sx={{ mt: 1.25, fontSize: 15, lineHeight: 1.6, whiteSpace: 'pre-wrap', wordBreak: 'break-word' }}>{review.body}</Typography>
        </Box>
        {photos.length > 0 && <Box sx={{ display: 'grid', gridTemplateColumns: 'repeat(3, minmax(0, 1fr))', gap: .75 }}>
          {photos.map((item) => <Box key={item.asset_id} component="a" href={reviewImageUrl(item.asset_id, 'full')} target="_blank" rel="noopener noreferrer" sx={{ display: 'block' }}>
            <Box component="img" src={reviewImageUrl(item.asset_id)} alt="현장 사진" sx={{ width: '100%', aspectRatio: '1', objectFit: 'cover', borderRadius: '10px', display: 'block', bgcolor: customerColors.secondaryBackground }} />
          </Box>)}
        </Box>}
        {receipt && <Stack direction="row" alignItems="center" gap={1.25} sx={{ p: 1.25, borderRadius: '10px', bgcolor: customerColors.secondaryBackground }}>
          <Box component="img" src={reviewImageUrl(receipt.asset_id)} alt="첨부한 영수증" sx={{ width: 44, height: 44, objectFit: 'cover', borderRadius: '8px' }} />
          <Box sx={{ minWidth: 0 }}>
            <Typography variant="body2" fontWeight={700}>영수증</Typography>
            <Typography variant="caption" color="text.secondary">나만 볼 수 있어요. 다른 사람에게 공개되지 않아요.</Typography>
          </Box>
        </Stack>}
        {review.store_reply && <Box sx={{ p: 1.5, borderRadius: '10px', border: `1px solid ${customerColors.border}` }}>
          <Typography variant="body2" fontWeight={800}>사장님 답글</Typography>
          <Typography variant="body2" sx={{ mt: .5, whiteSpace: 'pre-wrap', wordBreak: 'break-word' }}>{review.store_reply.body}</Typography>
          <Typography variant="caption" color="text.secondary">{formatDate(review.store_reply.created_at)}</Typography>
        </Box>}
        {error && <Alert severity="error" sx={{ borderRadius: 2 }}>{error}</Alert>}
      </DialogContent>
      <DialogActions sx={{ px: 3, py: 1.5, gap: 1 }}>
        <Button onClick={() => setConfirming(true)} disabled={deleting} sx={{ color: customerColors.error, fontWeight: 700, mr: 'auto' }}>삭제</Button>
        <Button variant="outlined" onClick={onClose} disabled={deleting} sx={{ minHeight: 42, borderRadius: 2, color: customerColors.navy, borderColor: customerColors.border }}>닫기</Button>
        <Button variant="contained" onClick={onEdit} disabled={deleting} sx={{ minHeight: 42, borderRadius: 2, bgcolor: customerColors.navy, '&:hover': { bgcolor: customerColors.navyPressed } }}>수정</Button>
      </DialogActions>
    </Dialog>
    <Dialog open={confirming} onClose={() => { if (!deleting) setConfirming(false); }} fullWidth maxWidth="xs">
      <DialogTitle>리뷰를 삭제할까요?</DialogTitle>
      <DialogContent>
        <Typography variant="body2" color="text.secondary">삭제한 리뷰는 되돌릴 수 없고, 이 방문에는 다시 리뷰를 쓸 수 없어요.</Typography>
      </DialogContent>
      <DialogActions sx={{ px: 3, pb: 2 }}>
        <Button onClick={() => setConfirming(false)} disabled={deleting}>돌아가기</Button>
        <Button color="error" variant="contained" onClick={() => void remove()} disabled={deleting}>{deleting ? <CircularProgress size={18} color="inherit" /> : '삭제하기'}</Button>
      </DialogActions>
    </Dialog>
  </>;
}
