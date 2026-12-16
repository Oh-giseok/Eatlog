import React from 'react';
import { Alert, Box, Paper, Stack, Typography } from '@mui/material';

type PublicReview = {
  id: string; rating: number; body: string; created_at: string;
  media: { asset_id: string; kind: string }[];
  store_reply: { id: string; body: string; updated_at: string } | null;
};

export function CustomerReviewList({ storeId }: { storeId: string }) {
  const [reviews, setReviews] = React.useState<PublicReview[]>([]);
  const [loading, setLoading] = React.useState(true);
  const [error, setError] = React.useState(false);

  React.useEffect(() => {
    const controller = new AbortController();
    setLoading(true); setError(false); setReviews([]);
    void fetch(`/api/customer/stores/${encodeURIComponent(storeId)}/reviews`, { signal: controller.signal })
      .then((response) => {
        if (!response.ok) throw new Error('REVIEW_READ_FAILED');
        return response.json() as Promise<PublicReview[]>;
      })
      .then((rows) => { if (!controller.signal.aborted) setReviews(rows); })
      .catch(() => { if (!controller.signal.aborted) setError(true); })
      .finally(() => { if (!controller.signal.aborted) setLoading(false); });
    return () => controller.abort();
  }, [storeId]);

  return <Box sx={{ mt: 3 }}>
    <Typography variant="subtitle1" fontWeight={800} sx={{ mb: 1 }}>방문 리뷰</Typography>
    {loading ? <Typography variant="body2" color="text.secondary">리뷰를 불러오는 중…</Typography>
      : error ? <Alert severity="warning">리뷰를 불러오지 못했습니다.</Alert>
        : reviews.length === 0 ? <Typography variant="body2" color="text.secondary">아직 등록된 리뷰가 없습니다.</Typography>
          : reviews.map((review) => <Paper key={review.id} variant="outlined" sx={{ p: 1.5, mb: 1.25, borderRadius: 2 }}>
            <Stack direction="row" justifyContent="space-between" gap={1}><Typography fontWeight={800} color="primary.main">{'★'.repeat(review.rating)}{'☆'.repeat(5 - review.rating)}</Typography><Typography variant="caption" color="text.secondary">{new Date(review.created_at).toLocaleDateString('ko-KR')}</Typography></Stack>
            <Typography variant="body2" sx={{ whiteSpace: 'pre-wrap', mt: .75 }}>{review.body}</Typography>
            {review.media.filter((item) => item.kind === 'visit_photo').length > 0 && <Stack direction="row" gap={1} sx={{ mt: 1, overflowX: 'auto' }}>
              {review.media.filter((item) => item.kind === 'visit_photo').map((item) => <Box key={item.asset_id} component="img" decoding="async" loading="lazy" src={`/api/review-images/${encodeURIComponent(item.asset_id)}/thumb`} alt="방문 사진" sx={{ width: 70, height: 70, objectFit: 'cover', borderRadius: 1 }} />)}
            </Stack>}
            {review.store_reply && <Box sx={{ mt: 1.25, p: 1.25, bgcolor: '#f4f7f8', borderRadius: 1.5 }}><Typography variant="caption" fontWeight={800}>매장 답변</Typography><Typography variant="body2" sx={{ whiteSpace: 'pre-wrap' }}>{review.store_reply.body}</Typography></Box>}
          </Paper>)}
  </Box>;
}
