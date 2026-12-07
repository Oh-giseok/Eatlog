import React from 'react';
import { Alert, Box, Card, CardContent, CircularProgress, Stack, Typography } from '@mui/material';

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

  if (loading) return <Stack direction="row" alignItems="center" spacing={1}><CircularProgress size={18} /><Typography>이용 기록을 불러오는 중입니다.</Typography></Stack>;
  if (error) return <Alert severity="error">{error}</Alert>;
  if (visits.length === 0) return <Alert severity="info">아직 이용 기록이 없습니다.</Alert>;

  return <Box>
    <Typography variant="body2" color="text.secondary" sx={{ mb: 2 }}>전체 {visits.length}회</Typography>
    {visits.map((visit) => <Card key={visit.id} variant="outlined" sx={{ mb: 1 }}>
      <CardContent>
        <Typography fontWeight={800}>{visit.store_name}</Typography>
        <Typography variant="body2" color="text.secondary">{new Date(visit.visited_at).toLocaleString('ko-KR')}</Typography>
        {visit.menu_items.length > 0 && <Typography variant="body2" sx={{ mt: 1 }}>확인된 메뉴: {visit.menu_items.map((item) => item.name).join(', ')}</Typography>}
        {visit.personal_payments.map((payment) => <Typography key={payment.currency} variant="body2">
          본인 귀속 결제: {Number(payment.amount).toLocaleString('ko-KR')} {payment.currency}
        </Typography>)}
      </CardContent>
    </Card>)}
  </Box>;
}
