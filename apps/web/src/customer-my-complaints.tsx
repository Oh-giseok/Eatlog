import React from 'react';
import { Alert, Box, Button, ButtonBase, CircularProgress, Stack, Typography } from '@mui/material';
import { CustomerEmptyState } from './customer-empty-state';
import { RecordSection, RecordStatus, type RecordTone } from './customer-record-parts';
import { customerColors } from './theme';
import { ChevronIcon } from './chevron-icon';

// C12 마이페이지 `불편 접수 · 처리 결과`: 모든 매장에 남긴 내 접수와 매장의 공개 답변을 모아 본다.
// 새 접수는 매장을 골라야 하므로 매장 상세의 `불편접수` 탭에서 한다(서버가 본인·매장 범위를 재검사).
// API: GET /customer/me/complaints(본인 목록) · GET /customer/me/complaints/{id}(본문·공개 답변)

type ComplaintSummary = { id: string; store_id: string; subject: string; status: string; resolved_at: string | null; created_at: string };
type ComplaintDetail = ComplaintSummary & { body: string; public_replies: { id: string; body: string; published_at: string }[] };

const statusTone = (status: string): RecordTone => status === 'resolved'
  ? { label: '처리 완료', bg: customerColors.successBackground, fg: customerColors.success }
  : { label: '답변 대기', bg: customerColors.warningBackground, fg: customerColors.warning };
const formatDate = (value: string) => new Date(value).toLocaleDateString('ko-KR', { year: 'numeric', month: 'numeric', day: 'numeric' });

async function getJson<T>(path: string, signal?: AbortSignal): Promise<T> {
  const response = await fetch(`/api${path}`, { credentials: 'include', signal });
  if (response.status === 401) throw new Error('AUTH_REQUIRED');
  if (!response.ok) throw new Error('REQUEST_FAILED');
  return response.json() as Promise<T>;
}

export function CustomerMyComplaints({ onStoreOpen, onSearch }: { onStoreOpen?: (storeId: string) => void; onSearch?: () => void }) {
  const [items, setItems] = React.useState<ComplaintSummary[] | null>(null);
  const [storeNames, setStoreNames] = React.useState<Record<string, string>>({});
  const [error, setError] = React.useState('');
  const [reload, setReload] = React.useState(0);
  const [openId, setOpenId] = React.useState<string | null>(null);
  const [details, setDetails] = React.useState<Record<string, ComplaintDetail | 'error'>>({});

  React.useEffect(() => {
    const controller = new AbortController();
    setItems(null); setError('');
    getJson<ComplaintSummary[]>('/customer/me/complaints', controller.signal)
      .then(async (rows) => {
        if (controller.signal.aborted) return;
        setItems(rows);
        // 접수 목록에는 매장 이름이 없어서 매장 상세로 채운다. 비공개로 바뀐 매장은 이름 대신 안내 문구.
        const ids = [...new Set(rows.map((row) => row.store_id))];
        const entries = await Promise.all(ids.map(async (id) => {
          try { return [id, (await getJson<{ name: string }>(`/customer/stores/${encodeURIComponent(id)}`, controller.signal)).name] as const; }
          catch { return [id, '매장 정보 확인 불가'] as const; }
        }));
        if (!controller.signal.aborted) setStoreNames(Object.fromEntries(entries));
      })
      .catch((cause: unknown) => {
        if (controller.signal.aborted) return;
        setItems([]);
        setError(cause instanceof Error && cause.message === 'AUTH_REQUIRED' ? 'auth' : '접수 내역을 불러오지 못했어요. 잠시 후 다시 시도해 주세요.');
      });
    return () => controller.abort();
  }, [reload]);

  const toggle = (id: string) => {
    setOpenId((current) => current === id ? null : id);
    if (details[id] && details[id] !== 'error') return;
    getJson<ComplaintDetail>(`/customer/me/complaints/${encodeURIComponent(id)}`)
      .then((value) => setDetails((current) => ({ ...current, [id]: value })))
      .catch(() => setDetails((current) => ({ ...current, [id]: 'error' })));
  };

  const guide = <Box sx={{ mb: 2.5, px: 1.5, py: 1.25, borderRadius: '10px', bgcolor: customerColors.secondaryBackground }}>
    <Typography variant="body2" fontWeight={700}>새로 접수하려면</Typography>
    <Typography variant="caption" color="text.secondary" component="p">매장 상세의 <b>불편접수</b> 탭에서 남길 수 있어요. 남긴 내용은 그 매장 담당자에게만 전달돼요.</Typography>
    {onSearch && <Button size="small" onClick={onSearch} sx={{ mt: 0.5, ml: -1, color: customerColors.navy, fontWeight: 700 }} endIcon={<ChevronIcon size={13} />}>매장 찾기</Button>}
  </Box>;

  if (items === null) return <Stack direction="row" spacing={1} alignItems="center" role="status" sx={{ py: 3 }}><CircularProgress size={18} /><Typography variant="body2" color="text.secondary">접수 내역을 불러오고 있어요.</Typography></Stack>;
  if (error === 'auth') return <Alert severity="info" sx={{ borderRadius: 2 }}>로그인 후 접수 내역과 매장 답변을 확인할 수 있어요.</Alert>;
  if (error) return <Alert severity="error" sx={{ borderRadius: 2 }} action={<Button color="inherit" size="small" onClick={() => setReload((value) => value + 1)}>다시 시도</Button>}>{error}</Alert>;

  const waiting = items.filter((item) => item.status !== 'resolved');
  const resolved = items.filter((item) => item.status === 'resolved');
  const renderRow = (item: ComplaintSummary) => {
    const open = openId === item.id;
    const detail = details[item.id];
    return <Box key={item.id} sx={{ borderBottom: `1px solid ${customerColors.border}`, '&:last-child': { borderBottom: 0 } }}>
      <ButtonBase onClick={() => toggle(item.id)} aria-expanded={open} sx={{ width: '100%', py: 1.75, gap: 1.5, justifyContent: 'space-between', alignItems: 'flex-start', textAlign: 'left' }}>
        <Box sx={{ minWidth: 0, flex: 1 }}>
          <Typography noWrap sx={{ fontSize: 15, fontWeight: 800, color: customerColors.text }}>{item.subject}</Typography>
          <Typography noWrap sx={{ mt: 0.35, fontSize: 13, color: customerColors.secondaryText }}>{storeNames[item.store_id] ?? '매장 확인 중…'} · {formatDate(item.created_at)} 접수</Typography>
        </Box>
        <RecordStatus tone={statusTone(item.status)} />
      </ButtonBase>
      {open && <Box sx={{ pb: 2 }}>
        {!detail ? <Typography variant="body2" color="text.secondary">불러오는 중…</Typography>
          : detail === 'error' ? <Typography variant="body2" color="error">내용을 불러오지 못했어요. 다시 눌러 주세요.</Typography>
          : <>
            <Typography sx={{ fontSize: 14, lineHeight: 1.6, whiteSpace: 'pre-wrap', wordBreak: 'break-word' }}>{detail.body}</Typography>
            {detail.public_replies.length ? detail.public_replies.map((reply) => <Box key={reply.id} sx={{ mt: 1.5, p: 1.5, borderRadius: '10px', bgcolor: customerColors.secondaryBackground }}>
              <Typography variant="body2" fontWeight={800}>매장 답변</Typography>
              <Typography variant="body2" sx={{ mt: 0.5, whiteSpace: 'pre-wrap', wordBreak: 'break-word' }}>{reply.body}</Typography>
              <Typography variant="caption" color="text.secondary">{formatDate(reply.published_at)}</Typography>
            </Box>) : <Typography variant="caption" color="text.secondary" display="block" sx={{ mt: 1.25 }}>아직 매장 답변이 없어요. 답변이 등록되면 여기에서 확인할 수 있어요.</Typography>}
            {onStoreOpen && <Button size="small" onClick={() => onStoreOpen(item.store_id)} sx={{ mt: 1, ml: -1, color: customerColors.navy, fontWeight: 700 }} endIcon={<ChevronIcon size={13} />}>매장 보기</Button>}
          </>}
      </Box>}
    </Box>;
  };

  return <Box>
    {guide}
    {!items.length && <CustomerEmptyState title="접수한 불편 사항이 없어요" description="매장 이용 중 불편했던 점이 있다면 매장 상세에서 알려 주세요." />}
    {waiting.length > 0 && <RecordSection title="답변 대기" count={waiting.length}>{waiting.map(renderRow)}</RecordSection>}
    {resolved.length > 0 && <RecordSection title="처리 완료" count={resolved.length}>{resolved.map(renderRow)}</RecordSection>}
  </Box>;
}
