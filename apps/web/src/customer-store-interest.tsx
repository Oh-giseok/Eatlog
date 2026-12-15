import React from 'react';
import { Alert, Box, Button, ButtonBase, IconButton, Snackbar, Stack, Switch, Typography, styled } from '@mui/material';
import { CustomerEmptyState } from './customer-empty-state';
import { customerColors } from './theme';

// C11·CX01 관심 매장·매장별 홍보 수신 동의(계약: docs/architecture/customer-store-interest-promotion-contract-2026-12-14.md).
// 정책: 관심 등록과 홍보 수신 동의는 별도 선택이며 동의 기본값은 꺼짐이다. EatLog에 등록·공개된 매장만 대상이다.
// API(2026-12-14 백엔드 구현, 마이그레이션 0044):
//   GET    /customer/me/store-interests            → StoreInterest[]
//   PUT    /customer/me/store-interests/{store_id} { promotion_consent } → 관심 등록(없으면) + 동의 설정, 다시 보내면 동의만 변경
//   DELETE /customer/me/store-interests/{store_id} → 관심 해제(동의도 함께 삭제), 204
export const INTEREST_API_READY = true;

export type StoreInterest = { store_id: string; store_name: string; promotion_consent: boolean; interested_at: string };

const interestApi = {
  list: '/api/customer/me/store-interests',
  item: (storeId: string) => `/api/customer/me/store-interests/${encodeURIComponent(storeId)}`,
};

class InterestError extends Error {}
async function interestRequest<T>(url: string, init?: RequestInit): Promise<T | null> {
  const response = await fetch(url, { credentials: 'include', ...init, headers: init?.body ? { 'Content-Type': 'application/json' } : undefined });
  if (response.status === 401) throw new InterestError('로그인 후 관심 매장을 등록할 수 있어요.');
  if (response.status === 404) throw new InterestError('지금은 관심 매장으로 등록할 수 없는 매장이에요.');
  if (!response.ok) throw new InterestError('관심 매장을 저장하지 못했어요. 잠시 후 다시 시도해 주세요.');
  return response.status === 204 ? null : await response.json() as T;
}
const putInterest = (storeId: string, promotionConsent: boolean) =>
  interestRequest<StoreInterest>(interestApi.item(storeId), { method: 'PUT', body: JSON.stringify({ promotion_consent: promotionConsent }) }) as Promise<StoreInterest>;
const deleteInterest = (storeId: string) => interestRequest<null>(interestApi.item(storeId), { method: 'DELETE' });
const errorText = (cause: unknown) => cause instanceof InterestError ? cause.message : '관심 매장을 저장하지 못했어요. 잠시 후 다시 시도해 주세요.';

function HeartIcon({ filled }: { filled: boolean }) {
  // Material Design 하트(Favorite / FavoriteBorder). 선이 아니라 면으로 그려 두께가 고르다.
  return <svg width="24" height="24" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
    <path d={filled
      ? 'M12 21.35l-1.45-1.32C5.4 15.36 2 12.28 2 8.5 2 5.42 4.42 3 7.5 3c1.74 0 3.41.81 4.5 2.09C13.09 3.81 14.76 3 16.5 3 19.58 3 22 5.42 22 8.5c0 3.78-3.4 6.86-8.55 11.54L12 21.35z'
      : 'M16.5 3c-1.74 0-3.41.81-4.5 2.09C10.91 3.81 9.24 3 7.5 3 4.42 3 2 5.42 2 8.5c0 3.78 3.4 6.86 8.55 11.54L12 21.35l1.45-1.32C18.6 15.36 22 12.28 22 8.5 22 5.42 19.58 3 16.5 3zm-4.4 15.55l-.1.1-.1-.1C7.14 14.24 4 11.39 4 8.5 4 6.5 5.5 5 7.5 5c1.54 0 3.04.99 3.57 2.36h1.87C13.46 5.99 14.96 5 16.5 5c2 0 3.5 1.5 3.5 3.5 0 2.89-3.14 5.74-7.9 10.05z'} />
  </svg>;
}

// 하트 색(③ 앱 표준형): 꺼짐은 회색 테두리, 켜짐은 선명한 빨강.
const HEART_ON = '#FF3B4E';
const HEART_OFF = '#94A3B8';

type Toast = { message: string; action?: { label: string; run: () => void }; duration?: number };

/** 매장 상세의 관심 상태. 하트는 관심 등록만 한다. 이벤트 알림(홍보 수신 동의)은 별도 선택·기본 꺼짐이며
 *  마이페이지 `관심매장 · 홍보 수신`의 매장별 스위치에서만 켠다(open-questions 2026-12-14 확정 결정).
 *  매장 상세 응답에는 관심 여부가 없어서 내 관심 목록으로 현재 상태를 채운다(비로그인·실패면 미등록).
 *  onOpenSettings: 저장 안내의 `알림 설정` 버튼 → 마이페이지 관심 매장 화면. */
export function useStoreInterest(storeId: string | undefined, onOpenSettings?: () => void) {
  const [current, setCurrent] = React.useState<StoreInterest | null>(null);
  const [busy, setBusy] = React.useState(false);
  const [toast, setToast] = React.useState<Toast | null>(null);
  React.useEffect(() => {
    setCurrent(null);
    if (!storeId) return;
    const controller = new AbortController();
    fetch(interestApi.list, { credentials: 'include', signal: controller.signal })
      .then((response) => response.ok ? response.json() as Promise<StoreInterest[]> : [])
      .then((rows) => { if (!controller.signal.aborted) setCurrent(rows.find((row) => row.store_id === storeId) ?? null); })
      .catch(() => undefined);
    return () => controller.abort();
  }, [storeId]);

  const run = async (action: () => Promise<void>) => {
    if (busy || !storeId) return;
    setBusy(true);
    try { await action(); }
    catch (cause) { setToast({ message: errorText(cause) }); }
    finally { setBusy(false); }
  };
  // 하트: 관심 등록만 한다(PUT promotion_consent=false). 되돌리기에서는 해제 전 동의 상태 그대로 다시 등록한다.
  const register = (consent = false) => run(async () => {
    setCurrent(await putInterest(storeId!, consent));
    setToast({ message: '관심 매장에 추가했어요.', action: onOpenSettings ? { label: '알림 설정', run: onOpenSettings } : undefined, duration: 2500 });
  });
  const unregister = () => run(async () => {
    const previous = current;
    await deleteInterest(storeId!);
    setCurrent(null);
    setToast({ message: previous?.promotion_consent ? '관심 매장에서 삭제했어요. 이벤트 알림도 꺼졌어요.' : '관심 매장에서 삭제했어요.', action: previous ? { label: '되돌리기', run: () => void register(previous.promotion_consent) } : undefined, duration: 3000 });
  });
  return { current, busy, toast, clearToast: () => setToast(null), register, unregister };
}
export type StoreInterestState = ReturnType<typeof useStoreInterest>;

/** 매장 이름 옆 하트. 누르면 바로 저장/해제하고 하단 안내로 알린다. */
export function StoreInterestHeart({ state, storeName }: { state: StoreInterestState; storeName: string }) {
  const interested = Boolean(state.current);
  return <IconButton aria-label={interested ? `${storeName} 관심 매장 해제` : `${storeName} 관심 매장 저장`} aria-pressed={interested} disabled={state.busy}
    onClick={() => void (interested ? state.unregister() : state.register())}
    sx={{ flexShrink: 0, width: 40, height: 40, color: interested ? HEART_ON : HEART_OFF, transition: 'transform .15s', '&:active': { transform: 'scale(.88)' }, '&.Mui-disabled': { color: interested ? HEART_ON : HEART_OFF } }}>
    <HeartIcon filled={interested} />
  </IconButton>;
}
/** 하트·알림 결과 안내(하단 예약 바 위에 뜬다). */
export function StoreInterestToast({ state }: { state: StoreInterestState }) {
  const { toast } = state;
  return <Snackbar key={toast?.message} open={Boolean(toast)} autoHideDuration={toast?.duration ?? (toast?.action ? 5000 : 2200)} onClose={(_event, reason) => { if (reason !== 'clickaway') state.clearToast(); }}
    anchorOrigin={{ vertical: 'bottom', horizontal: 'center' }} sx={{ bottom: { xs: 150 } }} message={toast?.message}
    action={toast?.action && <Button size="small" onClick={() => { const action = toast.action!; state.clearToast(); action.run(); }} sx={{ color: '#9EC5FF', fontWeight: 800, whiteSpace: 'nowrap' }}>{toast.action.label}</Button>} />;
}
// 고객 화면용 스위치(네이비 트랙). MUI 기본 파란 스위치 대신 고객 디자인 톤에 맞춘다.
const NavySwitch = styled(Switch)(() => ({
  width: 46, height: 28, padding: 0,
  '& .MuiSwitch-switchBase': { padding: 3, '&.Mui-checked': { transform: 'translateX(18px)', color: '#fff', '& + .MuiSwitch-track': { backgroundColor: customerColors.navy, opacity: 1 } } },
  '& .MuiSwitch-thumb': { width: 22, height: 22, boxShadow: '0 1px 3px rgba(16,40,65,.25)' },
  '& .MuiSwitch-track': { borderRadius: 14, backgroundColor: '#D5DCE5', opacity: 1 },
  '& .Mui-disabled + .MuiSwitch-track': { opacity: 0.5 },
}));

const shortDate = (value: string) => new Date(value).toLocaleDateString('ko-KR', { month: 'numeric', day: 'numeric' });

/** 마이페이지 `관심매장 · 홍보 수신`의 관심 매장 목록. 매장별 스위치로 이벤트 알림(홍보 수신 동의)을 켜고 끈다(기본 꺼짐).
 *  하트를 누르면 바로 해제하고, 하단 안내의 `되돌리기`로 같은 동의 상태로 다시 등록할 수 있다. */
export function CustomerInterestStores({ onStoreOpen, onExplore }: { onStoreOpen?: (storeId: string) => void; onExplore?: () => void }) {
  const [items, setItems] = React.useState<StoreInterest[]>([]);
  const [loading, setLoading] = React.useState(INTEREST_API_READY);
  const [error, setError] = React.useState('');
  const [savingId, setSavingId] = React.useState<string | null>(null);
  const [removed, setRemoved] = React.useState<StoreInterest | null>(null);

  React.useEffect(() => {
    if (!INTEREST_API_READY) return;
    const controller = new AbortController();
    fetch(interestApi.list, { credentials: 'include', signal: controller.signal })
      .then((response) => { if (!response.ok) throw new Error(); return response.json() as Promise<StoreInterest[]>; })
      .then(setItems)
      .catch(() => { if (!controller.signal.aborted) setError('관심 매장을 불러오지 못했어요.'); })
      .finally(() => { if (!controller.signal.aborted) setLoading(false); });
    return () => controller.abort();
  }, []);

  const setConsent = async (item: StoreInterest, consent: boolean) => {
    setSavingId(item.store_id); setError('');
    // 스위치는 바로 바꾸고, 실패하면 되돌린다.
    setItems((list) => list.map((row) => row.store_id === item.store_id ? { ...row, promotion_consent: consent } : row));
    try { await putInterest(item.store_id, consent); }
    catch (cause) {
      setItems((list) => list.map((row) => row.store_id === item.store_id ? { ...row, promotion_consent: !consent } : row));
      setError(errorText(cause));
    } finally { setSavingId(null); }
  };
  const remove = async (item: StoreInterest) => {
    setSavingId(item.store_id); setError('');
    try {
      await deleteInterest(item.store_id);
      setItems((list) => list.filter((row) => row.store_id !== item.store_id));
      setRemoved(item);
    } catch (cause) { setError(errorText(cause)); }
    finally { setSavingId(null); }
  };
  const undo = async () => {
    const item = removed; if (!item) return;
    setRemoved(null); setError('');
    try {
      const restored = await putInterest(item.store_id, item.promotion_consent);
      setItems((list) => [restored, ...list.filter((row) => row.store_id !== item.store_id)]);
    } catch (cause) { setError(errorText(cause)); }
  };


  return <Box component="section" aria-labelledby="interest-stores-title" sx={{ mb: 3.5 }}>
    <Stack direction="row" alignItems="baseline" gap={0.75} sx={{ mb: 1.25 }}>
      <Typography id="interest-stores-title" sx={{ fontSize: 17, fontWeight: 800, letterSpacing: '-0.02em' }}>관심 매장</Typography>
      {items.length > 0 && <Typography sx={{ fontSize: 15, fontWeight: 800, color: customerColors.navy }}>{items.length}</Typography>}
    </Stack>

    {/* 요약: 알림 받는 매장 수 + 안내(이벤트 알림은 선택, 운영 알림은 별개) */}
    {INTEREST_API_READY && !loading && items.length > 0 && <Box sx={{ mb: 1.5, px: 1.75, py: 1.5, borderRadius: '10px', bgcolor: customerColors.secondaryBackground }}>
      <Typography sx={{ fontSize: 14, fontWeight: 700, color: customerColors.text }}>
        이벤트 알림 <Box component="span" sx={{ color: customerColors.navy }}>{items.filter((item) => item.promotion_consent).length}곳</Box>
        <Box component="span" sx={{ color: customerColors.secondaryText, fontWeight: 500 }}> / 관심 매장 {items.length}곳</Box>
      </Typography>
      <Typography sx={{ mt: 0.4, fontSize: 12, color: customerColors.secondaryText, lineHeight: 1.5 }}>스위치를 켠 매장에 새 이벤트가 열리면 알림을 보내드려요.<br />예약·웨이팅 알림은 이 설정과 관계없이 받아요.</Typography>
    </Box>}

    {!INTEREST_API_READY ? <CustomerEmptyState title="관심 매장 기능을 준비하고 있어요" description="매장 상세의 하트를 눌러 관심 매장을 등록하고, 매장별로 이벤트 알림을 받을 수 있게 될 거예요." />
      : loading ? <Box role="status" aria-label="관심 매장을 불러오고 있어요">
        {[0, 1, 2].map((key) => <Stack key={key} direction="row" alignItems="center" gap={1.5} sx={{ py: 1.5 }}>
          <Box sx={{ width: 44, height: 44, borderRadius: '10px', bgcolor: customerColors.secondaryBackground }} />
          <Box sx={{ flex: 1 }}><Box sx={{ width: '45%', height: 14, borderRadius: 1, bgcolor: customerColors.secondaryBackground }} /><Box sx={{ mt: 0.75, width: '30%', height: 11, borderRadius: 1, bgcolor: customerColors.secondaryBackground }} /></Box>
        </Stack>)}
      </Box>
      : !items.length ? <Stack alignItems="center" sx={{ py: 4, textAlign: 'center' }}>
        <Box aria-hidden sx={{ width: 52, height: 52, borderRadius: '50%', display: 'grid', placeItems: 'center', bgcolor: '#FFF0F1', color: HEART_ON, mb: 1.5 }}><HeartIcon filled /></Box>
        <Typography sx={{ fontSize: 15, fontWeight: 800 }}>아직 관심 매장이 없어요</Typography>
        <Typography sx={{ mt: 0.5, fontSize: 13, color: customerColors.secondaryText }}>매장 상세에서 하트를 누르면 여기에 모여요.<br />매장별로 이벤트 알림도 켤 수 있어요.</Typography>
        {onExplore && <Button onClick={onExplore} variant="outlined" sx={{ mt: 2, minHeight: 40, px: 2.5, borderRadius: 99, fontWeight: 700, color: customerColors.navy, borderColor: customerColors.border }}>매장 둘러보기</Button>}
      </Stack>
      : <Box sx={{ borderTop: `1px solid ${customerColors.border}` }}>
        {items.map((item) => {
          const busy = savingId === item.store_id;
          return <Stack key={item.store_id} direction="row" alignItems="center" gap={1.5} sx={{ py: 1.5, borderBottom: `1px solid ${customerColors.border}` }}>
            <ButtonBase onClick={onStoreOpen ? () => onStoreOpen(item.store_id) : undefined} disabled={!onStoreOpen} aria-label={`${item.store_name} 매장 보기`}
              sx={{ flex: 1, minWidth: 0, gap: 1.5, justifyContent: 'flex-start', textAlign: 'left', borderRadius: 1.5 }}>
              <Box aria-hidden sx={{ width: 44, height: 44, flexShrink: 0, borderRadius: '10px', display: 'grid', placeItems: 'center', fontSize: 18, fontWeight: 800, bgcolor: customerColors.selected, color: customerColors.navy }}>{item.store_name.slice(0, 1)}</Box>
              <Box sx={{ minWidth: 0 }}>
                <Typography noWrap sx={{ fontSize: 15, fontWeight: 800, letterSpacing: '-0.02em', color: customerColors.text }}>{item.store_name}</Typography>
                <Typography noWrap sx={{ mt: 0.25, fontSize: 12.5, color: item.promotion_consent ? customerColors.navy : customerColors.secondaryText }}>
                  {item.promotion_consent ? '이벤트 알림 받는 중' : '이벤트 알림 꺼짐'}
                  <Box component="span" sx={{ color: customerColors.disabledText }}> · {shortDate(item.interested_at)} 등록</Box>
                </Typography>
              </Box>
            </ButtonBase>
            <NavySwitch checked={item.promotion_consent} disabled={busy} onChange={(event) => void setConsent(item, event.target.checked)} inputProps={{ 'aria-label': `${item.store_name} 이벤트 알림 받기` }} />
            <IconButton aria-label={`${item.store_name} 관심 해제`} disabled={busy} onClick={() => void remove(item)} sx={{ width: 36, height: 36, mr: -0.75, color: HEART_ON }}><HeartIcon filled /></IconButton>
          </Stack>;
        })}
      </Box>}
    {error && <Alert severity="error" sx={{ mt: 1.5, borderRadius: 2 }}>{error}</Alert>}
    <Snackbar open={Boolean(removed)} autoHideDuration={3000} onClose={() => setRemoved(null)} anchorOrigin={{ vertical: 'bottom', horizontal: 'center' }} sx={{ bottom: { xs: 88 } }}
      message={removed ? `${removed.store_name}을(를) 관심 매장에서 뺐어요.` : ''}
      action={<Button size="small" onClick={() => void undo()} sx={{ color: '#9EC5FF', fontWeight: 800 }}>되돌리기</Button>} />
  </Box>;
}