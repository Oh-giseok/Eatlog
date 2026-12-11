import React from 'react';
import { Alert, Box, ButtonBase, Stack, Typography } from '@mui/material';
import { customerColors } from './theme';
import { CustomerReviewWriteDialog, type WrittenReview } from './customer-review-write';

// C08 홈 '리뷰를 기다리는 방문': 로그인 고객 본인의 확인된 방문 중 아직 리뷰가 없는 최근 방문을 보여 준다.
// 작성 기한 정책은 정해지지 않았으므로 기간으로 거르지 않는다. 등록·중복 거부는 서버가 다시 확인한다.
type Visit = { id: string; store_id: string; store_name: string; visited_at: string; menu_items: { name: string }[] };

async function getJson<T>(path: string, signal: AbortSignal): Promise<T> {
  const response = await fetch(`/api${path}`, { credentials: 'include', signal });
  if (!response.ok) throw new Error(String(response.status));
  return response.json() as Promise<T>;
}

const MAX_ITEMS = 2;
const visitDate = (value: string) => new Date(value).toLocaleDateString('ko-KR', { month: 'numeric', day: 'numeric', weekday: 'short' });

export function HomeReviewPrompt({ enabled, onStoreOpen, onSeeAll }: { enabled: boolean; onStoreOpen: (storeId: string) => void; onSeeAll: () => void }) {
  const [pending, setPending] = React.useState<Visit[]>([]);
  const [writing, setWriting] = React.useState<{ visit: Visit; rating: number } | null>(null);
  const [notice, setNotice] = React.useState('');

  React.useEffect(() => {
    if (!enabled) { setPending([]); return; }
    const controller = new AbortController();
    // 리뷰 목록을 못 읽으면 이미 쓴 방문을 거를 수 없으므로 섹션을 숨긴다.
    void Promise.all([
      getJson<Visit[]>('/customer/me/visits', controller.signal),
      getJson<WrittenReview[]>('/customer/me/reviews', controller.signal),
    ]).then(([visits, reviews]) => {
      if (controller.signal.aborted) return;
      const reviewed = new Set(reviews.map((review) => review.visit_id));
      setPending(visits.filter((visit) => !reviewed.has(visit.id))
        .sort((a, b) => new Date(b.visited_at).getTime() - new Date(a.visited_at).getTime()));
    }).catch(() => { if (!controller.signal.aborted) setPending([]); });
    return () => controller.abort();
  }, [enabled]);

  if (!pending.length && !notice) return null;
  return <Box component="section" aria-labelledby="home-review-title" sx={{ mt: 6, pr: 2 }}>
    {/* 제목 줄은 다가오는 일정과 같은 모양을 쓴다. 홈에 다 보이지 않을 때만 이용 기록으로 가는 링크를 둔다. */}
    <Stack direction="row" alignItems="center" justifyContent="space-between">
      <Typography id="home-review-title" variant="subtitle1" fontWeight={800}>리뷰를 기다리는 방문</Typography>
      {pending.length > MAX_ITEMS && <ButtonBase onClick={onSeeAll} aria-label={`리뷰를 기다리는 방문 ${pending.length}곳 전체 보기`} sx={{ display: 'inline-flex', alignItems: 'center', gap: '2px', p: 0, borderRadius: 1, fontSize: 12, fontWeight: 600, color: 'text.secondary', '&&:hover': { bgcolor: 'transparent', color: customerColors.text } }}>
        전체 {pending.length}곳 보기<Box component="span" aria-hidden sx={{ fontSize: 15, lineHeight: 1 }}>›</Box>
      </ButtonBase>}
    </Stack>
    <Typography variant="caption" color="text.secondary" display="block" sx={{ mb: 1 }}>다녀온 곳은 어떠셨어요? 리뷰가 다른 분들의 선택에 도움이 돼요.</Typography>
    {notice && <Alert severity="success" onClose={() => setNotice('')} sx={{ mb: 1, borderRadius: 2 }}>{notice}</Alert>}
    <Stack spacing={1}>
      {pending.slice(0, MAX_ITEMS).map((visit) => {
        const menus = visit.menu_items.map((item) => item.name);
        const menuText = menus.length ? ` · ${menus[0]}${menus.length > 1 ? ` 외 ${menus.length - 1}개` : ''}` : '';
        return <Box key={visit.id} sx={{ px: 1.75, pt: 1.5, pb: 1.25, borderRadius: '16px', border: `1px solid ${customerColors.border}`, bgcolor: '#fff' }}>
          <ButtonBase onClick={() => onStoreOpen(visit.store_id)} aria-label={`${visit.store_name} 매장 보기`}
            sx={{ width: '100%', justifyContent: 'flex-start', textAlign: 'left', gap: 1.25, borderRadius: 1.5, '&&:hover': { bgcolor: 'transparent' } }}>
            <Box aria-hidden sx={{ width: 40, height: 40, flexShrink: 0, borderRadius: '10px', display: 'grid', placeItems: 'center', fontSize: 17, fontWeight: 800, bgcolor: customerColors.selected, color: customerColors.navy }}>{visit.store_name.slice(0, 1)}</Box>
            <Box sx={{ flex: 1, minWidth: 0 }}>
              <Typography noWrap sx={{ fontSize: 15, fontWeight: 800, letterSpacing: '-0.02em', color: customerColors.text }}>{visit.store_name} 어떠셨어요?</Typography>
              <Typography noWrap sx={{ mt: 0.2, fontSize: 12.5, color: customerColors.secondaryText }}>{visitDate(visit.visited_at)} 방문{menuText}</Typography>
            </Box>
          </ButtonBase>
          <Stack direction="row" alignItems="center" justifyContent="space-between" sx={{ mt: 1.25, pt: 1, borderTop: `1px dashed ${customerColors.border}` }}>
            <Stack direction="row" role="group" aria-label={`${visit.store_name} 별점 선택`} sx={{ '&:hover .home-review-star': { color: '#F5B400' }, '& .home-review-star:hover ~ .home-review-star': { color: customerColors.border } }}>
              {[1, 2, 3, 4, 5].map((score) => <ButtonBase key={score} className="home-review-star" onClick={() => setWriting({ visit, rating: score })} aria-label={`별점 ${score}점으로 리뷰 쓰기`}
                sx={{ width: 34, height: 34, borderRadius: '50%', fontSize: 26, lineHeight: 1, color: customerColors.border, transition: 'color .12s', '&&:hover': { bgcolor: 'transparent' } }}>★</ButtonBase>)}
            </Stack>
            <Typography sx={{ fontSize: 12, fontWeight: 600, color: customerColors.disabledText }}>별을 눌러 리뷰 쓰기</Typography>
          </Stack>
        </Box>;
      })}
    </Stack>
    {writing && <CustomerReviewWriteDialog key={writing.visit.id} visit={writing.visit} initialRating={writing.rating} onClose={() => setWriting(null)}
      onCreated={(review) => { setPending((current) => current.filter((visit) => visit.id !== review.visit_id)); setWriting(null); setNotice('리뷰를 등록했어요. 매장 상세의 리뷰 목록에 공개돼요.'); }} />}
  </Box>;
}
