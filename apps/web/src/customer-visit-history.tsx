import React from 'react';
import { Alert, Box, ButtonBase, CircularProgress, Paper, Stack, Typography } from '@mui/material';
import { CustomerMyReviewDialog } from './customer-my-review';
import { customerColors } from './theme';
import { CustomerEmptyState } from './customer-empty-state';
import { RecordAction, RecordRow, RecordSection } from './customer-record-parts';
import { CustomerReviewWriteDialog, type WrittenReview } from './customer-review-write';

type Visit = {
  id: string;
  store_id: string;
  store_name: string;
  thumbnail_url?: string | null;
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
  // 작성 완료된 방문을 누르면 내 리뷰 보기 → 수정(작성 창 수정 모드) 또는 삭제로 이어진다.
  const [viewingVisit, setViewingVisit] = React.useState<Visit | null>(null);
  const [editingVisit, setEditingVisit] = React.useState<Visit | null>(null);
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
    {viewingVisit && reviewsByVisit[viewingVisit.id] && <CustomerMyReviewDialog key={`view-${viewingVisit.id}`} review={reviewsByVisit[viewingVisit.id]} visit={viewingVisit}
      onClose={() => setViewingVisit(null)}
      onEdit={() => { setEditingVisit(viewingVisit); setViewingVisit(null); }}
      onDeleted={(review) => { setReviewsByVisit((current) => ({ ...current, [review.visit_id]: review })); setViewingVisit(null); setNotice('리뷰를 삭제했어요.'); }} />}
    {editingVisit && reviewsByVisit[editingVisit.id] && <CustomerReviewWriteDialog key={`edit-${editingVisit.id}`} visit={editingVisit} existing={reviewsByVisit[editingVisit.id]}
      onClose={() => { setViewingVisit(editingVisit); setEditingVisit(null); }}
      onCreated={(review) => { setReviewsByVisit((current) => ({ ...current, [review.visit_id]: review })); setViewingVisit(editingVisit); setEditingVisit(null); setNotice('리뷰를 수정했어요.'); }} />}
    <RecordSection title="방문 내역" count={visits.length}>
      {visits.map((visit) => {
        const paid = visit.personal_payments.map((payment) => payment.currency === 'KRW' ? `${Number(payment.amount).toLocaleString('ko-KR')}원` : `${Number(payment.amount).toLocaleString('ko-KR')} ${payment.currency}`).join(' · ');
        const review = reviewsByVisit[visit.id];
        // 리뷰 상태는 매장 이름 줄 오른쪽 끝에 둔다(예약 내역의 취소 버튼과 같은 자리).
        return <RecordRow key={visit.id} name={visit.store_name} onOpen={onStoreOpen && (() => onStoreOpen(visit.store_id))}
          tile={visit.thumbnail_url && <StoreThumbnail key={visit.thumbnail_url} name={visit.store_name} url={visit.thumbnail_url} />}
          trailing={<VisitReviewAction review={review} onWrite={() => setWritingVisit(visit)} onView={() => setViewingVisit(visit)} />} trailingSpace={review?.status === 'published' ? 12 : 11} meta={new Date(visit.visited_at).toLocaleString('ko-KR', { year: 'numeric', month: 'numeric', day: 'numeric', weekday: 'short', hour: 'numeric', minute: '2-digit' })}>
          {visit.menu_items.length > 0 && <Typography noWrap sx={{ mt: 0.25, fontSize: 13, color: customerColors.text }}>{visit.menu_items.map((item) => item.name).join(', ')}</Typography>}
          {paid && <Typography sx={{ mt: 1, fontSize: 15, fontWeight: 800, color: customerColors.text }}>{paid}</Typography>}
        </RecordRow>;
      })}
    </RecordSection>
  </Box>;
}

function StoreThumbnail({ name, url }: { name: string; url: string }) {
  const [failed, setFailed] = React.useState(false);
  return <Box aria-hidden sx={{ width: 52, height: 52, flexShrink: 0, borderRadius: '10px', overflow: 'hidden',
    display: 'grid', placeItems: 'center', bgcolor: customerColors.selected, color: customerColors.navy, fontSize: 20, fontWeight: 800 }}>
    {failed ? name.slice(0, 1) : <Box component="img" src={`/api${url}`} alt="" loading="lazy" decoding="async"
      onError={() => setFailed(true)} sx={{ width: '100%', height: '100%', objectFit: 'cover' }} />}
  </Box>;
}

function VisitReviewAction({ review, onWrite, onView }: { review?: WrittenReview; onWrite: () => void; onView: () => void }) {
  if (review?.status === 'published') return <ButtonBase onClick={onView} aria-label={`내 리뷰 보기, 별점 ${review.rating}점`} sx={{ flexShrink: 0, gap: 0.5, px: 0.5, py: 0.25, mr: -0.5, borderRadius: 1, fontFamily: 'inherit' }}>
    <Typography aria-hidden sx={{ color: '#F5B400', fontSize: 14, lineHeight: 1 }}>★</Typography>
    <Typography sx={{ fontSize: 13, fontWeight: 800 }}>{review.rating}</Typography>
    <Stack direction="row" alignItems="center" gap={0.25} sx={{ color: customerColors.secondaryText }}>
      <Typography sx={{ fontSize: 13, fontWeight: 500, lineHeight: 1, color: 'inherit' }}>내 리뷰</Typography>
      {/* 글자 높이 가운데에 맞추려고 문자(›) 대신 SVG를 쓴다. */}
      <Box component="svg" aria-hidden viewBox="0 0 16 16" sx={{ width: 12, height: 12, display: 'block', flexShrink: 0 }}>
        <path d="M6 3.5 10.5 8 6 12.5" fill="none" stroke="currentColor" strokeWidth={1.6} strokeLinecap="round" strokeLinejoin="round" />
      </Box>
    </Stack>
  </ButtonBase>;
  // 오른쪽 위 자리에 맞게 줄였다. 삭제한 리뷰는 다시 쓸 수 없다는 뜻을 보조 설명으로 남긴다.
  if (review?.status === 'deleted') return <Typography title="삭제한 리뷰는 다시 쓸 수 없어요" aria-label="삭제한 리뷰는 다시 쓸 수 없어요" sx={{ flexShrink: 0, fontSize: 12, color: customerColors.disabledText }}>리뷰 삭제됨</Typography>;
  return <RecordAction onClick={onWrite}>리뷰 쓰기</RecordAction>;
}
