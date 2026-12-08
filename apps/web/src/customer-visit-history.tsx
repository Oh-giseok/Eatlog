import React from 'react';
import { Alert, Box, Card, CardContent, CircularProgress, Paper, Stack, Typography } from '@mui/material';
import { customerColors } from './theme';
import { CustomerEmptyState } from './customer-empty-state';

type Visit = {
  id: string;
  store_id: string;
  store_name: string;
  visited_at: string;
  menu_items: { name: string }[];
  personal_payments: { currency: string; amount: string | number }[];
};

export function CustomerVisitHistory() {
  const [visits, setVisits] = React.useState<Visit[]>([]);
  const [loading, setLoading] = React.useState(true);
  const [error, setError] = React.useState('');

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
    return () => controller.abort();
  }, []);

  if (loading) return <Paper variant="outlined" role="status" sx={{ minHeight: 150, display: 'grid', placeItems: 'center', borderRadius: 2.5 }}><Stack direction="row" alignItems="center" spacing={1.25}><CircularProgress size={19} /><Typography variant="body2" color="text.secondary">이용 기록을 불러오고 있어요.</Typography></Stack></Paper>;
  if (error) return <Alert severity="error" sx={{ borderRadius: 2 }}>{error}</Alert>;
  if (visits.length === 0) return <CustomerEmptyState icon="history" title="아직 이용 기록이 없어요" description="방문이 확인되면 여기에 기록됩니다." />;

  return <Box>
    <Stack direction="row" alignItems="center" justifyContent="space-between" sx={{ mb: 1.5 }}>
      <Typography variant="body2" color="text.secondary">방문 내역</Typography>
      <Typography variant="caption" sx={{ px: 1, py: 0.5, borderRadius: 5, bgcolor: customerColors.selected, color: customerColors.navy, fontWeight: 700 }}>총 {visits.length}회</Typography>
    </Stack>
    {visits.map((visit) => <Card key={visit.id} variant="outlined" sx={{ mb: 1.25, borderRadius: 2.5 }}>
      <CardContent sx={{ p: 2, '&:last-child': { pb: 2 } }}>
        <Stack direction="row" alignItems="flex-start" spacing={1.25}>
          <Box sx={{ width: 40, height: 40, flexShrink: 0, display: 'grid', placeItems: 'center', borderRadius: 1.75, bgcolor: customerColors.secondaryBackground, color: customerColors.navy }}><svg width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M3 10h18M5 10V7l2-3h10l2 3v3M5 10v10h14V10M9 20v-6h6v6"/></svg></Box>
          <Box sx={{ minWidth: 0, flex: 1 }}>
            <Typography fontWeight={800} noWrap>{visit.store_name}</Typography>
            <Typography variant="caption" color="text.secondary">{new Date(visit.visited_at).toLocaleString('ko-KR')}</Typography>
          </Box>
        </Stack>
        {(visit.menu_items.length > 0 || visit.personal_payments.length > 0) && <Box sx={{ mt: 1.5, pt: 1.25, borderTop: `1px solid ${customerColors.border}` }}>
          {visit.menu_items.length > 0 && <Typography variant="body2">확인된 메뉴 · {visit.menu_items.map((item) => item.name).join(', ')}</Typography>}
          {visit.personal_payments.map((payment) => <Typography key={payment.currency} variant="body2" color="text.secondary" sx={{ mt: 0.5 }}>
            본인 귀속 결제 · {Number(payment.amount).toLocaleString('ko-KR')} {payment.currency}
          </Typography>)}
        </Box>}
      </CardContent>
    </Card>)}
  </Box>;
}
