import React from 'react';
import { Alert, Box, Button, ButtonBase, Stack, Typography } from '@mui/material';
import { customerColors as colors } from './theme';

const options = [
  ['데이트', 'M12 21 3 12C-2 5 7 1 12 7 17 1 26 5 21 12Z'],
  ['혼밥', 'M2 12h20c-1 6-5 8-10 8S3 18 2 12Zm6 10h8M7 9c2-3-2-3 0-6m5 6c2-3-2-3 0-6m5 6c2-3-2-3 0-6'],
  ['회식', 'M5 3l6 2-2 6c-1 3-7 1-6-2zM6 12l-2 7m-3-1 6 2M19 3l-6 2 2 6c1 3 7 1 6-2zM18 12l2 7m-3 1 6-2M4 7l6 2m4 0 6-2'],
  ['가족 외식', 'M1 20v-3a5 5 0 0 1 7-5M23 20v-3a5 5 0 0 0-7-5M6 9a3 3 0 1 0 0-6 3 3 0 0 0 0 6M18 9a3 3 0 1 0 0-6 3 3 0 0 0 0 6M12 15a2.5 2.5 0 1 0 0-5 2.5 2.5 0 0 0 0 5M8 21a4 4 0 0 1 8 0'],
  ['간단한 식사', 'M3 14 15 3l6 11H3Zm0 0v6h18v-6M3 17h18M9 9l2 2m1-5 2 2'],
  ['친구 모임', 'M2 20v-2a5 5 0 0 1 10 0v2m0 0v-2a5 5 0 0 1 10 0v2M7 10a3.5 3.5 0 1 0 0-7 3.5 3.5 0 0 0 0 7M17 10a3.5 3.5 0 1 0 0-7 3.5 3.5 0 0 0 0 7'],
] as const;

const endpoint = '/api/customer/me/visit-purposes';
export async function customerPurposes(values?: string[], signal?: AbortSignal): Promise<string[]> {
  const response = await fetch(endpoint, {
    credentials: 'include', cache: 'no-store', signal,
    ...(values && { method: 'PUT', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ visit_purposes: values }) }),
  });
  if (!response.ok) throw new Error('방문 목적 요청 실패');
  return (await response.json()).visit_purposes;
}

function Heading({ title }: { title: string }) {
  return <Stack direction="row" gap={1} alignItems="center">
    <Typography fontWeight={800} fontSize={17}>{title}</Typography>
    <Box component="span" sx={{ bgcolor: colors.secondaryBackground, color: '#475569', px: 1, py: .3, borderRadius: 1, fontSize: 12, fontWeight: 700 }}>선택 사항</Box>
  </Stack>;
}

export function PurposeChoices({ value, onChange, store = false, disabled = false }: {
  value: string[]; onChange: (values: string[]) => void; store?: boolean; disabled?: boolean;
}) {
  return <Box>
    <Heading title="방문 목적" />
    <Typography variant="body2" color="text.secondary" sx={{ mt: .6, mb: 1.5 }}>
      {store ? '매장에 어울리는 목적을 모두 선택해 주세요.' : '여러 개를 고를 수 있어요.'}
    </Typography>
    <Box role="group" aria-label="방문 목적" sx={{ display: 'grid', gap: 1, gridTemplateColumns: store ? { xs: '1fr 1fr', sm: 'repeat(3, 1fr)' } : '1fr 1fr' }}>
      {options.map(([label, path]) => {
        const selected = value.includes(label);
        return <ButtonBase key={label} disabled={disabled} aria-pressed={selected}
          onClick={() => onChange(selected ? value.filter(v => v !== label) : [...value, label])}
          sx={{ minHeight: store ? 44 : 'clamp(76px, 11dvh, 104px)', flexDirection: store ? 'row' : 'column',
            gap: .6, fontWeight: 750, borderRadius: '12px', fontSize: store ? 14 : 16,
            border: '1px solid', borderColor: selected ? colors.navy : '#CBD5E1',
            color: selected && store ? '#fff' : colors.navy, bgcolor: selected ? (store ? colors.navy : '#E6F1FF') : '#fff',
            '&.Mui-focusVisible': { outline: '3px solid #7499c7' } }}>
          {!store && <svg width="30" height="30" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden><path d={path} /></svg>}
          {selected && <Box aria-hidden sx={store ? {} : { position: 'absolute', top: 7, right: 7, borderRadius: '50%', bgcolor: colors.navy, color: 'white', width: 19, lineHeight: '19px', fontSize: 13 }}>✓</Box>}
          {label}
        </ButtonBase>;
      })}
    </Box>
  </Box>;
}

export function CustomerPurposeSettings({ onFinish }: { onFinish?: () => Promise<void> }) {
  const [saved, setSaved] = React.useState<string[]>([]);
  const [draft, setDraft] = React.useState<string[]>([]);
  const [editing, setEditing] = React.useState(false);
  const [busy, setBusy] = React.useState(false);
  const [error, setError] = React.useState('');
  const [loading, setLoading] = React.useState(!onFinish);
  const [retry, setRetry] = React.useState(0);
  React.useEffect(() => {
    if (onFinish) return;
    const controller = new AbortController();
    setLoading(true); setError('');
    customerPurposes(undefined, controller.signal).then(values => {
      if (!controller.signal.aborted) { setSaved(values); setLoading(false); }
    }).catch(() => { if (!controller.signal.aborted) setError('선호 방문 목적을 불러오지 못했어요.'); });
    return () => controller.abort();
  }, [onFinish, retry]);

  const finish = async (skip = false) => {
    setBusy(true); setError('');
    try {
      if (!skip && (!onFinish || draft.length)) {
        const values = await customerPurposes(draft);
        setSaved(values); setEditing(false);
      }
      if (onFinish) await onFinish();
    } catch {
      setError('처리하지 못했어요. 잠시 후 다시 시도해 주세요.');
    } finally { setBusy(false); }
  };
  const choices = <PurposeChoices value={draft} onChange={setDraft} disabled={busy} />;
  if (onFinish) return <Stack className="customer-screen" sx={{ width: '100%', maxWidth: 480, mx: 'auto', minHeight: '100dvh', bgcolor: '#fff', color: colors.navy, px: 3, py: 2.5, gap: 2.5 }}>
    <Stack direction="row" alignItems="center" justifyContent="space-between">
      <Box component="img" src="/images/eatlog-logo.png" alt="EatLog" sx={{ width: 108 }} />
      <Button disabled={busy} onClick={() => void finish(true)}>건너뛰기</Button>
    </Stack>
    <Box sx={{ mt: 1 }}>
      <Typography fontWeight={750}>✓ 가입 완료</Typography>
      <Typography component="h1" sx={{ mt: 1.5, fontSize: 29, fontWeight: 850, lineHeight: 1.3 }}>어떤 식사 자리를<br />자주 찾으세요?</Typography>
    </Box>
    {choices}
    {error && <Alert severity="error">{error}</Alert>}
    <Box sx={{ mt: 'auto' }}>
      <Typography variant="body2" color="text.secondary" sx={{ mb: 1.5 }}>마이에서 언제든 바꿀 수 있어요.</Typography>
      <Button fullWidth variant="contained" disabled={busy} onClick={() => void finish()} sx={{ minHeight: 52, borderRadius: 2.5, bgcolor: colors.navy, fontWeight: 800 }}>저장하고 시작하기</Button>
    </Box>
  </Stack>;

  return <Stack component="section" gap={1.5} sx={{ border: '1px solid', borderColor: colors.border, p: 2, mb: 2.5, borderRadius: 3 }}>
    {editing ? <>
      {choices}
      <Stack direction="row" justifyContent="flex-end" gap={1}>
        <Button disabled={busy} onClick={() => { setEditing(false); setError(''); }}>취소</Button>
        <Button variant="contained" disabled={busy} onClick={() => void finish()}>저장</Button>
      </Stack>
    </> : <>
      <Heading title="선호 방문 목적" />
      {loading ? !error && <Typography variant="body2">불러오는 중…</Typography> :
        <Stack direction="row" alignItems="center" gap={1}>
          <Stack direction="row" flexWrap="wrap" gap={.75} sx={{ flex: 1 }}>
            {saved.length ? saved.map(label => <Box key={label} sx={{ bgcolor: '#E6F1FF', borderRadius: 1.5, px: 1.25, py: .65, fontWeight: 700, fontSize: 14 }}>{label}</Box>)
              : <Typography color="text.secondary" variant="body2">선택한 방문 목적이 없어요.</Typography>}
          </Stack>
          <Button onClick={() => { setDraft(saved); setEditing(true); }}>{saved.length ? '수정' : '설정'}</Button>
        </Stack>}
    </>}
    {error && <Alert severity="error" action={loading && <Button onClick={() => setRetry(v => v + 1)}>다시 시도</Button>}>{error}</Alert>}
  </Stack>;
}
