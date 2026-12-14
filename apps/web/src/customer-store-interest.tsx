import React from 'react';
import { Alert, Box, Button, Dialog, DialogActions, DialogContent, DialogTitle, IconButton, Stack, Switch, Typography } from '@mui/material';
import { CustomerEmptyState } from './customer-empty-state';
import { customerColors } from './theme';

// C11·CX01 관심 매장·매장별 홍보 수신 동의(계약: docs/architecture/customer-store-interest-promotion-contract-2026-12-14.md).
// 정책: 관심 등록과 홍보 수신 동의는 별도 선택이며 동의 기본값은 꺼짐이다. EatLog에 등록·공개된 매장만 대상이다.
//
// ⚠ 백엔드 미구현(2026-12-14): 관심·동의 저장/조회 API와 테이블이 아직 없다.
// 그래서 화면은 만들되 저장 버튼을 막고 "준비 중"으로 표시한다. 저장된 것처럼 보이게 하지 않는다.
// API가 생기면 INTEREST_API_READY를 true로 바꾸고 아래 interestApi 경로를 실제 라우터와 맞춘다.
export const INTEREST_API_READY = false;

export type StoreInterest = { store_id: string; store_name: string; promotion_consent: boolean; interested_at: string };

// 제안 경로(백엔드 확정 전). 확정되면 여기만 바꾼다.
const interestApi = {
  list: '/api/customer/me/store-interests',
  item: (storeId: string) => `/api/customer/me/store-interests/${encodeURIComponent(storeId)}`,
};

function HeartIcon({ filled }: { filled: boolean }) {
  // Material Design 하트(Favorite / FavoriteBorder). 선이 아니라 면으로 그려 두께가 고르다.
  return <svg width="24" height="24" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
    <path d={filled
      ? 'M12 21.35l-1.45-1.32C5.4 15.36 2 12.28 2 8.5 2 5.42 4.42 3 7.5 3c1.74 0 3.41.81 4.5 2.09C13.09 3.81 14.76 3 16.5 3 19.58 3 22 5.42 22 8.5c0 3.78-3.4 6.86-8.55 11.54L12 21.35z'
      : 'M16.5 3c-1.74 0-3.41.81-4.5 2.09C10.91 3.81 9.24 3 7.5 3 4.42 3 2 5.42 2 8.5c0 3.78 3.4 6.86 8.55 11.54L12 21.35l1.45-1.32C18.6 15.36 22 12.28 22 8.5 22 5.42 19.58 3 16.5 3zm-4.4 15.55l-.1.1-.1-.1C7.14 14.24 4 11.39 4 8.5 4 6.5 5.5 5 7.5 5c1.54 0 3.04.99 3.57 2.36h1.87C13.46 5.99 14.96 5 16.5 5c2 0 3.5 1.5 3.5 3.5 0 2.89-3.14 5.74-7.9 10.05z'} />
  </svg>;
}

/** 매장 상세 이름 옆 관심 버튼. 상세 API로 받은(=EatLog 공개) 매장에서만 렌더링한다. */
export function StoreInterestButton({ storeId, storeName }: { storeId: string; storeName: string }) {
  const [open, setOpen] = React.useState(false);
  // API가 없으니 현재 관심 여부는 알 수 없다. 연결 후에는 매장 상세 또는 내 관심 목록 응답으로 채운다.
  const interested = false;
  return <>
    <IconButton aria-label={interested ? `${storeName} 관심 매장 해제` : `${storeName} 관심 매장 등록`} aria-pressed={interested} onClick={() => setOpen(true)}
      sx={{ flexShrink: 0, width: 40, height: 40, color: interested ? '#F04452' : customerColors.text }}>
      <HeartIcon filled={interested} />
    </IconButton>
    {open && <InterestConsentDialog storeId={storeId} storeName={storeName} onClose={() => setOpen(false)} />}
  </>;
}

/** 관심 등록 시 홍보 수신 동의를 따로 고르는 창. 동의 기본값은 꺼짐. */
export function InterestConsentDialog({ storeId, storeName, onClose }: { storeId: string; storeName: string; onClose: () => void }) {
  const [consent, setConsent] = React.useState(false);
  const [saving, setSaving] = React.useState(false);
  const [error, setError] = React.useState('');
  const save = async () => {
    if (!INTEREST_API_READY) return;
    setSaving(true); setError('');
    try {
      const response = await fetch(interestApi.item(storeId), { method: 'PUT', credentials: 'include', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ promotion_consent: consent }) });
      if (!response.ok) throw new Error();
      onClose();
    } catch { setError('관심 매장을 저장하지 못했어요. 잠시 후 다시 시도해 주세요.'); }
    finally { setSaving(false); }
  };
  return <Dialog open onClose={() => { if (!saving) onClose(); }} fullWidth maxWidth="xs" aria-labelledby="interest-dialog-title">
    <DialogTitle id="interest-dialog-title" sx={{ pb: 0.5 }}>
      <Typography component="span" display="block" fontWeight={800} fontSize={18}>관심 매장 등록</Typography>
      <Typography component="span" display="block" variant="caption" color="text.secondary">{storeName}</Typography>
    </DialogTitle>
    <DialogContent sx={{ display: 'grid', gap: 2, pt: '12px !important' }}>
      <Typography variant="body2" color="text.secondary">관심 매장으로 등록하면 마이페이지에서 모아 볼 수 있어요.</Typography>
      <PromotionConsentRow checked={consent} onChange={setConsent} disabled={saving} />
      {!INTEREST_API_READY && <Alert severity="info" sx={{ borderRadius: 2 }}>관심 매장 저장 기능을 준비하고 있어요. 지금은 등록되지 않아요.</Alert>}
      {error && <Alert severity="error" sx={{ borderRadius: 2 }}>{error}</Alert>}
    </DialogContent>
    <DialogActions sx={{ px: 3, pb: 2, gap: 1 }}>
      <Button onClick={onClose} disabled={saving} sx={{ color: customerColors.secondaryText, fontWeight: 700 }}>닫기</Button>
      <Button variant="contained" onClick={() => void save()} disabled={!INTEREST_API_READY || saving} sx={{ minHeight: 42, borderRadius: 2, fontWeight: 800 }}>{INTEREST_API_READY ? '관심 매장 등록' : '등록 (준비 중)'}</Button>
    </DialogActions>
  </Dialog>;
}

function PromotionConsentRow({ checked, onChange, disabled }: { checked: boolean; onChange: (value: boolean) => void; disabled?: boolean }) {
  return <Stack direction="row" alignItems="center" gap={1.5} sx={{ p: 1.5, borderRadius: '10px', bgcolor: customerColors.secondaryBackground }}>
    <Box sx={{ flex: 1, minWidth: 0 }}>
      <Typography variant="body2" fontWeight={700}>이 매장의 이벤트 알림 받기</Typography>
      <Typography variant="caption" color="text.secondary" component="p">매장이 이벤트를 공개하면 알림함으로 알려드려요. 선택하지 않으면 받지 않아요. 예약·웨이팅 알림은 이 설정과 관계없이 와요.</Typography>
    </Box>
    <Switch checked={checked} onChange={(event) => onChange(event.target.checked)} disabled={disabled} inputProps={{ 'aria-label': '이 매장의 이벤트 알림 받기' }} />
  </Stack>;
}

/** 마이페이지 `관심사 · 홍보 수신`의 관심 매장 목록. 매장별 홍보 수신 동의를 켜고 끈다. */
export function CustomerInterestStores({ onStoreOpen }: { onStoreOpen?: (storeId: string) => void }) {
  const [items, setItems] = React.useState<StoreInterest[]>([]);
  const [loading, setLoading] = React.useState(INTEREST_API_READY);
  const [error, setError] = React.useState('');
  const [savingId, setSavingId] = React.useState<string | null>(null);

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
    try {
      const response = await fetch(interestApi.item(item.store_id), { method: 'PUT', credentials: 'include', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ promotion_consent: consent }) });
      if (!response.ok) throw new Error();
      setItems((list) => list.map((row) => row.store_id === item.store_id ? { ...row, promotion_consent: consent } : row));
    } catch { setError('수신 설정을 바꾸지 못했어요. 다시 시도해 주세요.'); }
    finally { setSavingId(null); }
  };
  const remove = async (item: StoreInterest) => {
    setSavingId(item.store_id); setError('');
    try {
      const response = await fetch(interestApi.item(item.store_id), { method: 'DELETE', credentials: 'include' });
      if (!response.ok) throw new Error();
      setItems((list) => list.filter((row) => row.store_id !== item.store_id));
    } catch { setError('관심 매장을 해제하지 못했어요. 다시 시도해 주세요.'); }
    finally { setSavingId(null); }
  };

  return <Box component="section" aria-labelledby="interest-stores-title" sx={{ mb: 3.5 }}>
    <Typography id="interest-stores-title" variant="subtitle1" fontWeight={800} sx={{ mb: 0.5 }}>관심 매장</Typography>
    <Typography variant="caption" color="text.secondary" display="block" sx={{ mb: 1.25 }}>매장별로 이벤트 알림을 받을지 정할 수 있어요.</Typography>
    {!INTEREST_API_READY ? <CustomerEmptyState title="관심 매장 기능을 준비하고 있어요" description="매장 상세의 하트를 눌러 관심 매장을 등록하고, 매장별로 이벤트 알림을 받을 수 있게 될 거예요." />
      : loading ? <Typography role="status" variant="body2" color="text.secondary" sx={{ py: 2 }}>관심 매장을 불러오고 있어요.</Typography>
      : !items.length ? <CustomerEmptyState title="관심 매장이 없어요" description="매장 상세에서 하트를 눌러 관심 매장으로 등록해 보세요." />
      : <Box sx={{ borderTop: `1px solid ${customerColors.border}` }}>
        {items.map((item) => <Stack key={item.store_id} direction="row" alignItems="center" gap={1.25} sx={{ py: 1.5, borderBottom: `1px solid ${customerColors.border}` }}>
          <Box sx={{ flex: 1, minWidth: 0 }}>
            <Typography noWrap fontWeight={800} component={onStoreOpen ? 'button' : 'p'} onClick={onStoreOpen ? () => onStoreOpen(item.store_id) : undefined}
              sx={{ p: 0, border: 0, bgcolor: 'transparent', cursor: onStoreOpen ? 'pointer' : 'default', textAlign: 'left', fontFamily: (theme) => theme.typography.fontFamily, fontSize: 15, color: customerColors.text }}>{item.store_name}</Typography>
            <Typography variant="caption" color="text.secondary">{item.promotion_consent ? '이벤트 알림 받는 중' : '이벤트 알림 받지 않음'}</Typography>
          </Box>
          <Switch checked={item.promotion_consent} disabled={savingId === item.store_id} onChange={(event) => void setConsent(item, event.target.checked)} inputProps={{ 'aria-label': `${item.store_name} 이벤트 알림 받기` }} />
          <Button size="small" disabled={savingId === item.store_id} onClick={() => void remove(item)} sx={{ minWidth: 0, color: customerColors.secondaryText, fontWeight: 700 }}>해제</Button>
        </Stack>)}
      </Box>}
    {error && <Alert severity="error" sx={{ mt: 1.5, borderRadius: 2 }}>{error}</Alert>}
  </Box>;
}
