import React from 'react';
import { Alert, Box, CircularProgress, Paper, Stack, Typography } from '@mui/material';
import { customerColors } from './theme';
import { CustomerEmptyState } from './customer-empty-state';
import { RecordAction, RecordRow, RecordSection } from './customer-record-parts';
import { CustomerReviewWriteDialog, type WrittenReview } from './customer-review-write';

type Visit = {
  id: string;
  store_id: string;
  store_name: string;
  visited_at: string;
  menu_items: { name: string }[];
  personal_payments: { currency: string; amount: string | number }[];
};

export function CustomerVisitHistory({ onStoreOpen }: { onStoreOpen?: (storeId: string) => void }) {
  const [visits, setVisits] = React.useState<Visit[]>([]);
  const [loading, setLoading] = React.useState(true);
  const [error, setError] = React.useState('');
  // 이용기록 API에는 리뷰 작성 여부가 없어서 내 리뷰 목록의 visit_id로 맞춘다. 삭제한 리뷰도 재작성이 막혀 있다.
  const [reviewsByVisit, setReviewsByVisit] = React.useState<Record<string, WrittenReview>>({});
  const [writingVisit, setWritingVisit] = React.useState<Visit | null>(null);
  const [notice, setNotice] = React.useState('');

  React.useEffect(() => {
    const controller = new AbortController();
    fetch('/api/customer/me/visits', { credentials: 'include', signal: controller.signal })
      .then(async (response) => {
        if (!response.ok) throw new Error('이용 기록을 불러오지 못했습니다.');
        return response.json() as Promise<Visit[]>;
      })
      .then((data) => setVisits(data))
      .catch((reason: unknown) => {
        if (!controller.signal.aborted) setError(reason instanceof Error ? reason.message : '이용 기록을 불러오지 못했습니다.');
      })
      .finally(() => { if (!controller.signal.aborted) setLoading(false); });
    // 리뷰 목록을 못 불러와도 이용기록은 보여 준다. 이미 쓴 방문이면 등록 시 서버가 거부한다.
    fetch('/api/customer/me/reviews', { credentials: 'include', signal: controller.signal })
      .then((response) => response.ok ? response.json() as Promise<WrittenReview[]> : [])
      .then((reviews) => setReviewsByVisit(Object.fromEntries(reviews.map((review) => [review.visit_id, review]))))
      .catch(() => undefined);
    return () => controller.abort();
  }, []);

  if (loading) return <Paper variant="outlined" role="status" sx={{ minHeight: 150, display: 'grid', placeItems: 'center', borderRadius: 2.5 }}><Stack direction="row" alignItems="center" spacing={1.25}><CircularProgress size={19} /><Typography variant="body2" color="text.secondary">이용 기록을 불러오고 있어요.</Typography></Stack></Paper>;
  if (error) return <Alert severity="error" sx={{ borderRadius: 2 }}>{error}</Alert>;
  if (visits.length === 0) return <CustomerEmptyState icon="history" title="아직 이용 기록이 없어요" description="방문이 확인되면 여기에 기록됩니다." />;

  return <Box>
    {notice && <Alert severity="success" onClose={() => setNotice('')} sx={{ mb: 1.5, borderRadius: 2 }}>{notice}</Alert>}
    {writingVisit && <CustomerReviewWriteDialog key={writingVisit.id} visit={writingVisit} onClose={() => setWritingVisit(null)}
      onCreated={(review) => { setReviewsByVisit((current) => ({ ...current, [review.visit_id]: review })); setWritingVisit(null); setNotice('리뷰를 등록했어요. 매장 상세의 리뷰 목록에 공개돼요.'); }} />}
    <RecordSection title="방문 내역" count={visits.length}>
      {visits.map((visit) => {
        const paid = visit.personal_payments.map((payment) => payment.currency === 'KRW' ? `${Number(payment.amount).toLocaleString('ko-KR')}원` : `${Number(payment.amount).toLocaleString('ko-KR')} ${payment.currency}`).join(' · ');
        return <RecordRow key={visit.id} name={visit.store_name} onOpen={onStoreOpen && (() => onStoreOpen(visit.store_id))} meta={new Date(visit.visited_at).toLocaleString('ko-KR', { year: 'numeric', month: 'numeric', day: 'numeric', weekday: 'short', hour: 'numeric', minute: '2-digit' })}>
          {visit.menu_items.length > 0 && <Typography noWrap sx={{ mt: 0.25, fontSize: 13, color: customerColors.text }}>{visit.menu_items.map((item) => item.name).join(', ')}</Typography>}
          <Stack direction="row" alignItems="center" justifyContent="space-between" gap={1} sx={{ mt: 1, minHeight: 32 }}>
            <Typography sx={{ fontSize: 15, fontWeight: 800, color: customerColors.text }}>{paid}</Typography>
            <VisitReviewAction review={reviewsByVisit[visit.id]} onWrite={() => setWritingVisit(visit)} />
          </Stack>
        </RecordRow>;
      })}
    </RecordSection>
  </Box>;
}

function VisitReviewAction({ review, onWrite }: { review?: WrittenReview; onWrite: () => void }) {
  if (review?.status === 'published') return <Stack direction="row" alignItems="center" gap={0.5} sx={{ flexShrink: 0 }}>
    <Typography aria-hidden sx={{ color: '#F5B400', fontSize: 14, lineHeight: 1 }}>★</Typography>
    <Typography sx={{ fontSize: 13, fontWeight: 800 }}>{review.rating}</Typography>
    <Typography sx={{ fontSize: 13, color: customerColors.secondaryText }}>리뷰 작성 완료</Typography>
  </Stack>;
  if (review?.status === 'deleted') return <Typography sx={{ flexShrink: 0, fontSize: 12, color: customerColors.disabledText }}>삭제한 리뷰는 다시 쓸 수 없어요</Typography>;
  return <RecordAction onClick={onWrite}>리뷰 쓰기</RecordAction>;
}
