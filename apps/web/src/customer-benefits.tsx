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

// 알림함의 이벤트 알림을 누르면 그 이벤트로 이동해 강조한다(C11). 페이지 이동 전에 이벤트 ID를 넘겨 둔다.
const focusKey = 'eatlog:focus-campaign';
export const openCampaign = (campaignId: string) => { try { sessionStorage.setItem(focusKey, campaignId); } catch { /* 저장소를 못 쓰면 강조만 생략 */ } };
const takeFocusCampaign = () => { try { const id = sessionStorage.getItem(focusKey); sessionStorage.removeItem(focusKey); return id; } catch { return null; } };

export function CustomerBenefits({ mode, onStoreOpen }: { mode: 'membership' | 'coupons'; onStoreOpen?: (storeId: string) => void }) {
  const [focusId] = React.useState(() => mode === 'coupons' ? takeFocusCampaign() : null);
  const focusRef = React.useRef<HTMLDivElement | null>(null);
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

  React.useEffect(() => { if (data && focusRef.current) focusRef.current.scrollIntoView({ block: 'center', behavior: 'smooth' }); }, [data]);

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
  // 알림에서 온 이벤트가 목록에 없으면 종료·비공개·취소된 것이다. 서버가 열람 가능한 이벤트만 주므로 내용은 보여주지 않는다.
  const focusMissing = Boolean(focusId) && !campaigns.some(campaign => campaign.campaign_id === focusId);
  return <Stack spacing={2}>
    {focusMissing && <Alert severity="warning">알림의 이벤트는 종료됐거나 매장이 비공개로 바꿔 지금은 볼 수 없어요.</Alert>}
    {!memberships.length && <Alert severity="info">매장 멤버십에 연결되면 공개된 매장 이벤트와 본인 쿠폰을 확인할 수 있습니다.</Alert>}
    <Box><Typography component="h2" variant="h6" fontWeight={800} sx={{ mb: 1 }}>매장 이벤트</Typography>
      {campaigns.length ? <Stack spacing={1.25}>{campaigns.map(campaign => {
        const focused = campaign.campaign_id === focusId;
        return <Card key={campaign.campaign_id} ref={focused ? focusRef : undefined} variant="outlined" sx={focused ? { borderColor: 'primary.main', borderWidth: 2 } : undefined}><CardContent>
          <Stack direction="row" justifyContent="space-between" alignItems="center" gap={1}>
            <Typography fontWeight={800}>{campaign.title}</Typography>
            {/* 이벤트를 볼 수 있다는 것과 쿠폰을 실제로 받았다는 것은 다르다. 발급된 쿠폰이 있을 때만 `쿠폰 받음`. */}
            <Chip size="small" color={campaign.my_coupon_id ? 'success' : 'default'} variant={campaign.my_coupon_id ? 'filled' : 'outlined'} label={campaign.my_coupon_id ? '쿠폰 받음' : '쿠폰 없음'} sx={{ flexShrink: 0 }} />
          </Stack>
          <Typography variant="body2" color="text.secondary">
            {onStoreOpen ? <Box component="button" type="button" onClick={() => onStoreOpen(campaign.store_id)} sx={{ p: 0, border: 0, bgcolor: 'transparent', color: 'inherit', font: 'inherit', textDecoration: 'underline', textUnderlineOffset: 3, cursor: 'pointer' }}>{campaign.store_name}</Box> : campaign.store_name} · {date(campaign.starts_at)} ~ {date(campaign.ends_at)}
          </Typography>
          {campaign.description && <Typography variant="body2" sx={{ mt: 1, whiteSpace: 'pre-wrap' }}>{campaign.description}</Typography>}
          {!campaign.my_coupon_id && <Typography variant="caption" color="text.secondary" display="block" sx={{ mt: 1 }}>이벤트 안내만 받은 상태예요. 쿠폰은 매장에서 대상 회원에게 따로 발급해요.</Typography>}
        </CardContent></Card>;
      })}</Stack> : <Typography variant="body2" color="text.secondary">현재 앱에 공개된 매장 이벤트가 없습니다.</Typography>}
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
