import React from 'react';
import { Alert, Box, Button, ButtonBase, Collapse, Dialog, DialogActions, DialogContent, DialogTitle, Stack, Typography } from '@mui/material';
import type { CurrentUser, SocialProvider, StoreAccess } from './auth-client';
import { accountWithdrawal, linkSocialLogin } from './auth-client';
import { customerColors } from './theme';
import { ChevronIcon } from './chevron-icon';

// 고객 마이페이지(account). 활동 숫자는 본인 조회 API만 쓰고, 실패하면 숫자 대신 '-'를 보여 준다.
type Summary = { booking: number | null; visits: number | null; reviews: number | null };

async function getJson<T>(path: string, signal: AbortSignal): Promise<T> {
  const response = await fetch(`/api${path}`, { credentials: 'include', signal });
  if (!response.ok) throw new Error(String(response.status));
  return response.json() as Promise<T>;
}

function useAccountSummary(enabled: boolean) {
  const [summary, setSummary] = React.useState<Summary>({ booking: null, visits: null, reviews: null });
  React.useEffect(() => {
    if (!enabled) return;
    const controller = new AbortController();
    const settle = <T,>(promise: Promise<T>, pick: (value: T) => number) => promise.then(pick).catch(() => null);
    void Promise.all([
      settle(getJson<{ status: string }[]>('/customer/me/reservations', controller.signal), (rows) => rows.filter((row) => ['confirmed', 'called', 'grace_expired'].includes(row.status)).length),
      settle(getJson<{ status: string }[]>('/customer/me/waitlist', controller.signal), (rows) => rows.filter((row) => ['waiting', 'called', 'call_expired'].includes(row.status)).length),
      settle(getJson<unknown[]>('/customer/me/visits', controller.signal), (rows) => rows.length),
      settle(getJson<{ status?: string }[]>('/customer/me/reviews', controller.signal), (rows) => rows.filter((row) => row.status !== 'deleted').length),
    ]).then(([reservations, waitlist, visits, reviews]) => {
      if (controller.signal.aborted) return;
      setSummary({ booking: reservations === null && waitlist === null ? null : (reservations ?? 0) + (waitlist ?? 0), visits, reviews });
    });
    return () => controller.abort();
  }, [enabled]);
  return summary;
}

const Chevron = () => <ChevronIcon size={16} sx={{ color: customerColors.disabledText }} />;
const SoonTag = () => <Box component="span" sx={{ ml: 0.75, px: 0.75, py: '1px', borderRadius: 1, fontSize: 11, fontWeight: 700, bgcolor: customerColors.secondaryBackground, color: customerColors.secondaryText }}>준비 중</Box>;

type RowIcon = 'membership' | 'coupon' | 'heart' | 'link' | 'store' | 'support';
const rowIconPaths: Record<RowIcon, React.ReactNode> = {
  // 멤버십: 왕관
  membership: <><path d="M4 8.5 7.5 12 12 5.5 16.5 12 20 8.5 18.5 18h-13Z" /><path d="M5.5 18h13" /></>,
  // 쿠폰: % 티켓
  coupon: <><path d="M3.5 8a2 2 0 0 1 2-2h13a2 2 0 0 1 2 2v1.5a2.5 2.5 0 0 0 0 5V16a2 2 0 0 1-2 2h-13a2 2 0 0 1-2-2v-1.5a2.5 2.5 0 0 0 0-5Z" /><path d="m9.5 14.5 5-5" /><circle cx="9.75" cy="9.75" r=".6" fill="currentColor" /><circle cx="14.25" cy="14.25" r=".6" fill="currentColor" /></>,
  // 관심매장·홍보 수신: 확성기
  heart: <><path d="M4 10v4a1 1 0 0 0 1 1h2l6 4V5L7 9H5a1 1 0 0 0-1 1Z" /><path d="M16.5 9a4 4 0 0 1 0 6M19 6.5a7.5 7.5 0 0 1 0 11" /></>,
  // 로그인 수단 연결: 열쇠
  link: <><circle cx="8" cy="12" r="3.5" /><path d="M11.5 12H20M17 12v3M20 12v2.5" /></>,
  // 매장: 차양 있는 가게
  store: <><path d="M4 9h16l-1.5-4.5h-13Z" /><path d="M4 9a2.67 2.67 0 0 0 5.33 0 2.67 2.67 0 0 0 5.34 0A2.67 2.67 0 0 0 20 9" /><path d="M5.5 12v7.5h13V12M10 19.5V15h4v4.5" /></>,
  // 불편 접수·처리 결과: 말풍선
  support: <><path d="M4.5 5.5h15v10h-9l-4 3.5v-3.5h-2Z" /><path d="M12 8.5v3M12 13.5h.01" /></>,
};
const rowIconColor: Record<RowIcon, string> = {
  membership: '#FF9F1C',
  coupon: '#FF5A6E',
  heart: '#7C5CFF',
  link: '#1DB989',
  store: '#2F7BFF',
  support: '#F08C00',
};

function MenuRow({ icon, label, onClick, soon, trailing, danger }: { icon?: RowIcon; label: string; onClick: () => void; soon?: boolean; trailing?: React.ReactNode; danger?: boolean }) {
  return <ButtonBase onClick={onClick} sx={{ width: '100%', minHeight: 56, px: 2, justifyContent: 'space-between', textAlign: 'left' }}>
    <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5, minWidth: 0 }}>
      {icon && <Box aria-hidden sx={{ width: 24, flexShrink: 0, display: 'grid', placeItems: 'center', color: rowIconColor[icon] }}>
        <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={1.9} strokeLinecap="round" strokeLinejoin="round">{rowIconPaths[icon]}</svg>
      </Box>}
      <Typography sx={{ fontSize: 15, fontWeight: 600, color: danger ? customerColors.error : customerColors.text, display: 'flex', alignItems: 'center' }}>{label}{soon && <SoonTag />}</Typography>
    </Box>
    {trailing ?? <Chevron />}
  </ButtonBase>;
}

function MenuGroup({ title, children }: { title: string; children: React.ReactNode }) {
  return <Box sx={{ mt: 2.5 }}>
    <Typography sx={{ px: 0.5, mb: 0.75, fontSize: 13, fontWeight: 700, color: customerColors.secondaryText }}>{title}</Typography>
    <Box sx={{ borderRadius: 3, bgcolor: '#fff', border: `1px solid ${customerColors.border}`, overflow: 'hidden', '& > * + *': { boxShadow: `inset 0 1px 0 ${customerColors.border}` } }}>{children}</Box>
  </Box>;
}

const providers: { key: SocialProvider; label: string; mark: React.ReactNode }[] = [
  { key: 'kakao', label: '카카오', mark: <Box sx={{ width: 28, height: 28, borderRadius: '50%', bgcolor: '#FEE500', display: 'grid', placeItems: 'center' }}><Box component="img" src="/images/kakao-talk.svg" alt="" sx={{ width: 15 }} /></Box> },
  { key: 'naver', label: '네이버', mark: <Box sx={{ width: 28, height: 28, borderRadius: '50%', bgcolor: '#03C75A', color: '#fff', display: 'grid', placeItems: 'center', fontSize: 13, fontWeight: 900 }}>N</Box> },
  { key: 'google', label: '구글', mark: <Box sx={{ width: 28, height: 28, borderRadius: '50%', bgcolor: '#fff', border: `1px solid ${customerColors.border}`, display: 'grid', placeItems: 'center' }}><Box component="img" src="/images/google-g.svg" alt="" sx={{ width: 14 }} /></Box> },
];

function AccountActions({ onLogout, hasStoreAccess }: { onLogout: () => Promise<void>; hasStoreAccess: boolean }) {
  const [due, setDue] = React.useState<string | null>();
  const [open, setOpen] = React.useState(false);
  const [busy, setBusy] = React.useState(false);
  const [error, setError] = React.useState('');
  const [cancelled, setCancelled] = React.useState(false);
  React.useEffect(() => {
    let active = true;
    void accountWithdrawal('GET').then(data => {
      if (active) setDue(data.withdrawal_due_at);
    }).catch(() => {
      if (active) setError('탈퇴 신청 상태를 확인하지 못했어요. 다시 시도해 주세요.');
    });
    return () => { active = false; };
  }, []);

  async function submit() {
    if (busy) return;
    setBusy(true);
    setError('');
    setCancelled(false);
    try {
      const result = await accountWithdrawal(due === undefined ? 'GET' : due ? 'DELETE' : 'PUT');
      setDue(result.withdrawal_due_at);
      setCancelled(Boolean(due) && !result.withdrawal_due_at);
      setOpen(false);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : '다시 시도해 주세요.');
    } finally {
      setBusy(false);
    }
  }
  const style = { px: 2, minHeight: 44, borderRadius: 2, fontSize: 13, color: customerColors.secondaryText };
  return <Stack alignItems="center" sx={{ mt: 3 }}>
    {due && <Alert severity="info" role="status" sx={{ width: '100%' }}>
      탈퇴 예정일은 <strong>{new Date(due).toLocaleString('ko-KR', {
        dateStyle: 'long', timeStyle: 'medium', timeZone: 'Asia/Seoul',
      })}</strong> (한국 시간)입니다. 그 전까지 신청을 취소할 수 있어요.
    </Alert>}
    {cancelled && <Alert severity="success">탈퇴 신청을 취소했어요.</Alert>}
    {!open && error && <Alert severity="error">{error}</Alert>}
    <Stack direction="row" alignItems="center">
      <ButtonBase disabled={busy} onClick={() => void onLogout()} sx={style}>로그아웃</ButtonBase>
      <Box aria-hidden sx={{ height: 12, borderLeft: 1, borderColor: 'divider' }} />
      <ButtonBase disabled={busy || (due === undefined && !error)}
        onClick={() => due === undefined ? void submit() : setOpen(true)}
        sx={{ ...style, color: due ? 'primary.main' : 'error.main' }}>
        {due ? '탈퇴 신청 취소' : due === undefined && error ? '탈퇴 상태 다시 확인' : '탈퇴하기'}
      </ButtonBase>
    </Stack>
    <Dialog open={open} onClose={() => { if (!busy) setOpen(false); }} fullWidth maxWidth="xs"
      sx={{ '& .MuiDialog-paper': { m: 2, width: 'calc(100% - 32px)', borderRadius: '22px', boxShadow: '0 16px 60px #10284126' },
        '& .MuiBackdrop-root': { bgcolor: 'rgba(10,28,49,.48)' } }}
      aria-labelledby="withdraw-title" aria-describedby="withdraw-detail">
      <DialogTitle id="withdraw-title" sx={{ pt: 3, pb: 2, color: '#102841', fontSize: 21, fontWeight: 800, letterSpacing: '-.04em' }}>
        {due ? '탈퇴 신청을 취소할까요?' : 'EatLog를 탈퇴하시겠어요?'}
      </DialogTitle>
      <DialogContent sx={{ pb: 1 }}>
        <Stack id="withdraw-detail" gap={2} sx={{ color: '#465a70', fontSize: 14, lineHeight: 1.65, wordBreak: 'keep-all' }}>
          {due ? '탈퇴 예정일이 해제되고 계정을 계속 사용할 수 있어요.' : <>
            <Stack direction="row" alignItems="flex-start" gap={1.25} sx={{ bgcolor: '#eef5fc', p: 1.75, borderRadius: '14px' }}>
              <svg aria-hidden width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="#245683" strokeWidth="1.8" strokeLinecap="round" style={{ flexShrink: 0 }}>
                <rect x="3" y="5" width="18" height="16" rx="3"/><path d="M7 3v4m10-4v4M3 10h18m-13 5h3"/>
              </svg>
              <Box><Box sx={{ color: '#163e68', fontWeight: 800, fontSize: 15, mb: 0.5 }}>탈퇴 유예기간은 1개월이에요</Box>
                이 기간에는 로그인 후 마이페이지에서 탈퇴 신청을 취소할 수 있어요.</Box>
            </Stack>
            <Box>{hasStoreAccess
              ? <>유예기간이 끝나면 <Box component="strong" sx={{ color: '#102841' }}>고객 서비스 이용과 매장 관리 권한</Box>이 함께 종료돼요.</>
              : '유예기간이 끝나면 이 계정으로 EatLog를 이용할 수 없어요.'}</Box>
          </>}
        </Stack>
        {error && <Alert severity="error">{error}</Alert>}
      </DialogContent>
      <DialogActions disableSpacing sx={{ p: 3, pt: 1.75, gap: 1, '& button': { flex: 1, minHeight: 48, fontWeight: 700, borderRadius: '13px' } }}>
        <Button autoFocus disabled={busy} sx={{ bgcolor: '#f0f3f7', color: '#102841' }} onClick={() => setOpen(false)}>돌아가기</Button>
        <Button disabled={busy} disableElevation variant="contained" color={due ? 'primary' : 'error'} onClick={() => void submit()}>
          {due ? '신청 취소하기' : '탈퇴 신청하기'}
        </Button>
      </DialogActions>
    </Dialog>
  </Stack>;
}

export function CustomerAccountPage({ user, stores, go, onEnterStore, onLogout }: {
  user: CurrentUser | null; stores: StoreAccess[]; go: (page: string) => void; onEnterStore: () => Promise<void>; onLogout: () => Promise<void>;
}) {
  const summary = useAccountSummary(Boolean(user));
  const [linkOpen, setLinkOpen] = React.useState(false);
  const name = user?.account.display_name || 'EatLog 회원';
  const count = (value: number | null) => (value === null ? '-' : value.toLocaleString('ko-KR'));
  const stats = [
    { label: '예약·웨이팅', value: summary.booking, page: 'booking-list' },
    { label: '방문', value: summary.visits, page: 'history' },
    { label: '내 리뷰', value: summary.reviews, page: 'history' },
  ];

  return <Box sx={{ pb: 7 }}>
    {/* 프로필 + 활동 요약 */}
    <Box sx={{ mx: -2, px: 2, pt: 2.5, pb: 2.5, bgcolor: '#fff', borderBottomLeftRadius: 20, borderBottomRightRadius: 20 }}>
      <Stack direction="row" alignItems="center" gap={1.5}>
        <Box sx={{ width: 56, height: 56, flexShrink: 0, borderRadius: '50%', display: 'grid', placeItems: 'center', fontSize: 22, fontWeight: 800, color: '#fff', background: 'linear-gradient(135deg, #2A4A6E 0%, #102841 100%)' }}>{name.slice(0, 1)}</Box>
        <Box sx={{ minWidth: 0 }}>
          <Typography noWrap sx={{ fontSize: 20, fontWeight: 800, letterSpacing: '-0.03em' }}>{name}님</Typography>
          <Typography sx={{ fontSize: 13, color: customerColors.secondaryText, mt: 0.25 }}>오늘도 맛있는 하루 보내세요</Typography>
        </Box>
      </Stack>
      <Box sx={{ mt: 2.25, display: 'grid', gridTemplateColumns: 'repeat(3, 1fr)', borderRadius: 3, bgcolor: customerColors.secondaryBackground }}>
        {stats.map((item, index) => <ButtonBase key={item.label} onClick={() => go(item.page)} aria-label={`${item.label} ${count(item.value)}`} sx={{ py: 1.6, flexDirection: 'column', gap: 0.4, borderLeft: index ? `1px solid ${customerColors.border}` : 'none', borderRadius: 0 }}>
          <Typography sx={{ fontSize: 20, fontWeight: 800, color: customerColors.navy, lineHeight: 1.1 }}>{count(item.value)}</Typography>
          <Typography sx={{ fontSize: 12, color: customerColors.secondaryText }}>{item.label}</Typography>
        </ButtonBase>)}
      </Box>
    </Box>

    <MenuGroup title="혜택">
      <MenuRow icon="membership" label="매장 멤버십" onClick={() => go('membership')} />
      <MenuRow icon="coupon" label="이벤트 · 쿠폰" onClick={() => go('coupons')} />
    </MenuGroup>

    <MenuGroup title="고객 지원">
      <MenuRow icon="support" label="불편 접수 · 처리 결과" onClick={() => go('support')} />
    </MenuGroup>

    <MenuGroup title="설정">
      <MenuRow icon="heart" label="관심매장 · 홍보 수신" onClick={() => go('preferences')} />
      <Box>
        <MenuRow icon="link" label="로그인 수단 연결" onClick={() => setLinkOpen((open) => !open)} trailing={<ChevronIcon size={16} sx={{ color: customerColors.disabledText, transform: linkOpen ? 'rotate(90deg)' : 'none', transition: 'transform .15s' }} />} />
        <Collapse in={linkOpen}>
          <Stack direction="row" gap={1} sx={{ px: 2, pb: 1.75 }}>
            {providers.map((provider) => <ButtonBase key={provider.key} onClick={() => linkSocialLogin(provider.key)} aria-label={`${provider.label} 계정 연결`} sx={{ flex: 1, flexDirection: 'column', gap: 0.6, py: 1.25, borderRadius: 2.5, bgcolor: customerColors.secondaryBackground }}>
              {provider.mark}
              <Typography sx={{ fontSize: 12, fontWeight: 600 }}>{provider.label} 연결</Typography>
            </ButtonBase>)}
          </Stack>
          <Typography sx={{ px: 2, pb: 1.5, mt: -0.5, fontSize: 12, color: customerColors.secondaryText }}>지금 로그인한 계정에 다른 로그인 방법을 추가해요.</Typography>
        </Collapse>
      </Box>
    </MenuGroup>

    <MenuGroup title="매장">
      <MenuRow icon="store" label={stores.length ? '내 매장 관리 (CRM)' : '매장 등록 · CRM 시작'} onClick={() => void onEnterStore()} trailing={stores.length ? <Typography component="span" sx={{ fontSize: 13, color: customerColors.secondaryText, display: 'flex', alignItems: 'center', gap: 0.75 }}>{stores.length}곳 <Chevron /></Typography> : undefined} />
    </MenuGroup>

    {user && <AccountActions key={user.account.id} onLogout={onLogout} hasStoreAccess={stores.length > 0} />}
  </Box>;
}
