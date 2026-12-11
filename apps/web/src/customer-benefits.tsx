import React from 'react';
import { Alert, Box, Button, Card, CardContent, Chip, CircularProgress, Stack, Typography } from '@mui/material';
import { CustomerEmptyState } from './customer-empty-state';

type Membership = { membership_id: string; store_id: string; store_name: string; joined_at: string; membership_earn_rate_bps: number; points_balance: number };
type Coupon = { coupon_id: string; store_id: string; store_name: string; name: string; discount_amount: number; minimum_payment_amount: number; valid_from: string; expires_at: string; display_status: 'available' | 'upcoming' | 'used' | 'expired' };
type Campaign = { campaign_id: string; store_id: string; store_name: string; title: string; description: string; starts_at: string; ends_at: string; my_coupon_id: string | null };
type Benefits = { memberships: Membership[]; coupons: Coupon[]; campaigns: Campaign[] };

const money = (value: number) => `${value.toLocaleString('ko-KR')}원`;
const date = (value: string) => new Date(value).toLocaleDateString('ko-KR');
const couponLabels: Record<Coupon['display_status'], string> = {
  available: '사용 가능', upcoming: '사용 예정', used: '사용 완료', expired: '기간 만료',
};

async function get<T>(path: string, signal: AbortSignal): Promise<T> {
  const response = await fetch(`/api/customer/me/${path}`, { credentials: 'include', signal });
  if (!response.ok) throw new Error('혜택 정보를 불러오지 못했습니다.');
  return response.json() as Promise<T>;
}

export function CustomerBenefits({ mode }: { mode: 'membership' | 'coupons' }) {
  const [data, setData] = React.useState<Benefits | null>(null);
  const [error, setError] = React.useState('');
  const [loading, setLoading] = React.useState(true);
  const [refresh, setRefresh] = React.useState(0);

  React.useEffect(() => {
    const controller = new AbortController();
    setLoading(true); setError('');
    void Promise.all([
      get<{ memberships: Membership[] }>('memberships', controller.signal),
      mode === 'coupons' ? get<{ coupons: Coupon[] }>('coupons', controller.signal) : Promise.resolve({ coupons: [] }),
      mode === 'coupons' ? get<{ campaigns: Campaign[] }>('campaigns', controller.signal) : Promise.resolve({ campaigns: [] }),
    ]).then(([members, coupons, campaigns]) => {
      if (!controller.signal.aborted) setData({ ...members, ...coupons, ...campaigns });
    }).catch(() => {
      if (!controller.signal.aborted) setError('혜택을 불러오지 못했습니다. 다시 시도해 주세요.');
    }).finally(() => {
      if (!controller.signal.aborted) setLoading(false);
    });
    return () => controller.abort();
  }, [mode, refresh]);

  if (loading) return <Stack direction="row" alignItems="center" gap={1} role="status"><CircularProgress size={18} /><Typography>혜택을 불러오는 중입니다.</Typography></Stack>;
  if (error) return <Alert severity="error" action={<Button color="inherit" size="small" onClick={() => setRefresh(value => value + 1)}>다시 시도</Button>}>{error}</Alert>;

  const memberships = data?.memberships ?? [];
  if (mode === 'membership') return <Stack spacing={1.5}>
    {!memberships.length && <CustomerEmptyState title="연결된 매장 멤버십이 없어요" description="매장 직원에게 앱 이용 고객임을 알리고 가입 정보를 확인받으면 이곳에 표시됩니다." />}
    {memberships.map(member => <Card key={member.membership_id} variant="outlined"><CardContent>
      <Typography fontWeight={800}>{member.store_name}</Typography>
      <Typography variant="h5" fontWeight={900} sx={{ mt: 1 }}>{member.points_balance.toLocaleString('ko-KR')}P</Typography>
      <Typography variant="body2" color="text.secondary">매장 적립률 {member.membership_earn_rate_bps / 100}% · 가입 {date(member.joined_at)}</Typography>
    </CardContent></Card>)}
  </Stack>;

  const campaigns = data?.campaigns ?? [];
  const coupons = data?.coupons ?? [];
  return <Stack spacing={2}>
    {!memberships.length && <Alert severity="info">매장 멤버십에 연결되면 공개된 매장 이벤트와 본인 쿠폰을 확인할 수 있습니다.</Alert>}
    <Box><Typography component="h2" variant="h6" fontWeight={800} sx={{ mb: 1 }}>매장 이벤트</Typography>
      {campaigns.length ? <Stack spacing={1.25}>{campaigns.map(campaign => <Card key={campaign.campaign_id} variant="outlined"><CardContent>
        <Stack direction="row" justifyContent="space-between" alignItems="center" gap={1}><Typography fontWeight={800}>{campaign.title}</Typography>{campaign.my_coupon_id && <Chip size="small" color="success" label="내 쿠폰 발급됨" />}</Stack>
        <Typography variant="body2" color="text.secondary">{campaign.store_name} · {date(campaign.starts_at)} ~ {date(campaign.ends_at)}</Typography>
        {campaign.description && <Typography variant="body2" sx={{ mt: 1, whiteSpace: 'pre-wrap' }}>{campaign.description}</Typography>}
        {!campaign.my_coupon_id && <Typography variant="caption" color="text.secondary">쿠폰은 매장에서 대상 회원에게 별도로 발급합니다.</Typography>}
      </CardContent></Card>)}</Stack> : <Typography variant="body2" color="text.secondary">현재 앱에 공개된 매장 이벤트가 없습니다.</Typography>}
    </Box>
    <Box><Typography component="h2" variant="h6" fontWeight={800} sx={{ mb: 1 }}>내 쿠폰</Typography>
      {coupons.length ? <Stack spacing={1.25}>{coupons.map(coupon => <Card key={coupon.coupon_id} variant="outlined"><CardContent>
        <Stack direction="row" justifyContent="space-between" alignItems="center" gap={1}><Typography fontWeight={800}>{coupon.name}</Typography><Chip size="small" label={couponLabels[coupon.display_status]} /></Stack>
        <Typography variant="h6" fontWeight={900} sx={{ mt: 0.5 }}>{money(coupon.discount_amount)} 할인</Typography>
        <Typography variant="body2" color="text.secondary">{coupon.store_name} · {money(coupon.minimum_payment_amount)} 이상 결제</Typography>
        <Typography variant="caption" color="text.secondary">사용 기간 {date(coupon.valid_from)} ~ {date(coupon.expires_at)}</Typography>
      </CardContent></Card>)}</Stack> : <Typography variant="body2" color="text.secondary">발급된 쿠폰이 없습니다.</Typography>}
    </Box>
  </Stack>;
}
