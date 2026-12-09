import React from 'react';
import { Alert, Box, Button, Card, Chip, Dialog, DialogActions, DialogContent, DialogTitle, Divider, IconButton, Menu, MenuItem, Stack, TextField, Typography } from '@mui/material';
import { AiApiError, deleteAiSession, listAiMessages, listAiSessions, type AiMessage, type AiSession } from './ai-chat-client';
import { Markdown, MerchantReadView } from './ai-chat-parts';
import { CrmNoticeBanner } from './crm-notice-banner';
import { CrmEmptyState, CrmPageHeading, crmPagePadding, crmSearchAdornment } from './crm-page-ui';
import { CrmGlyph } from './crm-review-ui';
import { settingsColors } from './crm-settings-theme';
import { MessageDialog } from './site-message';

const day = new Intl.DateTimeFormat('ko-KR', { timeZone: 'Asia/Seoul', dateStyle: 'medium' });
const time = new Intl.DateTimeFormat('ko-KR', { timeZone: 'Asia/Seoul', timeStyle: 'short' });
const short = (value: string, limit: number) => {
  const text = value.replace(/\s+/g, ' ').trim();
  return text.length > limit ? text.slice(0, limit - 1) + '…' : text;
};
const inStore = (session: AiSession, storeId: string) => session.mode === 'merchant' && session.store_id === storeId;
const errorText = (cause: unknown) => cause instanceof AiApiError ? cause.message : '대화 기록을 불러오거나 처리하지 못했습니다.';
const panel = { position: 'relative', display: 'flex', flexDirection: 'column', minWidth: 0, height: { xs: 390, lg: 'clamp(480px, 67dvh, 670px)' }, borderRadius: '14px', p: 2 } as const;
const centeredEmpty = { position: 'absolute', inset: 0, display: 'grid', placeItems: 'center', pointerEvents: 'none' } as const;
const icon = { flexShrink: 0, width: 38, height: 38, borderRadius: '50%', display: 'grid', placeItems: 'center', bgcolor: settingsColors.icon, color: settingsColors.navy } as const;

type Preview = { title: string; text: string; empty?: boolean };

export function CrmAiHistory({ accountId, storeId, onLoad, onDelete }: {
  accountId: string; storeId: string; onLoad: (id: string) => void; onDelete: (id: string) => void;
}) {
  const titleKey = `eatlog:crm-ai-titles:${accountId}:${storeId}`;
  const [titles, setTitles] = React.useState<Record<string, string>>(() => {
    try { return JSON.parse(localStorage.getItem(titleKey) ?? '{}') ?? {}; }
    catch { return {}; }
  });
  const [sessions, setSessions] = React.useState<AiSession[]>([]);
  const [previews, setPreviews] = React.useState<Record<string, Preview>>({});
  const [selectedId, setSelectedId] = React.useState('');
  const [query, setQuery] = React.useState('');
  const [refresh, setRefresh] = React.useState(0);
  const [listLoading, setListLoading] = React.useState(true);
  const [listError, setListError] = React.useState('');
  const [previewError, setPreviewError] = React.useState(false);
  const [detail, setDetail] = React.useState<{ id: string; messages?: AiMessage[]; error?: string }>();
  const [menu, setMenu] = React.useState<{ id: string; anchor: HTMLElement }>();
  const [dialog, setDialog] = React.useState<{ id: string; kind: 'rename' | 'delete' }>();
  const [draft, setDraft] = React.useState('');
  const [busy, setBusy] = React.useState(false);
  const [actionError, setActionError] = React.useState('');

  const title = (session: AiSession) => titles[session.id] || previews[session.id]?.title || day.format(new Date(session.created_at)) + ' 대화';
  const term = query.trim().toLocaleLowerCase('ko-KR');
  const checkingPreviews = sessions.some(session => !previews[session.id]);
  const conversations = sessions.filter(session => previews[session.id] && !previews[session.id].empty);
  const visible = conversations.filter(session => title(session).toLocaleLowerCase('ko-KR').includes(term));
  const selected = visible.find(session => session.id === selectedId) ?? visible[0];
  const currentDetail = detail?.id === selected?.id ? detail : undefined;
  const today = day.format(new Date());
  const yesterday = day.format(new Date(Date.now() - 86_400_000));

  React.useEffect(() => {
    const controller = new AbortController();
    setListLoading(true); setListError(''); setPreviewError(false);
    void listAiSessions(controller.signal).then(rows => {
      if (controller.signal.aborted) return;
      const scoped = rows.filter(session => inStore(session, storeId))
        .sort((a, b) => Date.parse(b.created_at) - Date.parse(a.created_at));
      setPreviews({});
      setSessions(scoped);
    }).catch(cause => { if (!controller.signal.aborted) setListError(errorText(cause)); })
      .finally(() => { if (!controller.signal.aborted) setListLoading(false); });
    return () => controller.abort();
  }, [storeId, refresh]);

  React.useEffect(() => {
    const controller = new AbortController();
    let next = 0;
    const fetchPreviews = async () => {
      while (next < sessions.length && !controller.signal.aborted) {
        const session = sessions[next++];
        try {
          const history = await listAiMessages(session.id, controller.signal);
          if (controller.signal.aborted) return;
          if (history.session.id !== session.id || !inStore(history.session, storeId)) throw new AiApiError(403, 'AI_SESSION_SCOPE');
          const question = history.messages.find(message => message.role === 'user')?.content ?? '';
          const response = history.messages.find(message => message.role === 'assistant')?.content ?? '';
          setPreviews(previous => ({ ...previous, [session.id]: { title: short(question, 32), text: short(response || question, 80), empty: history.messages.length === 0 } }));
        } catch {
          if (!controller.signal.aborted) {
            setPreviewError(true);
            setPreviews(previous => ({ ...previous, [session.id]: { title: '', text: '' } }));
          }
        }
      }
    };
    for (let worker = 0; worker < Math.min(4, sessions.length); worker++) void fetchPreviews();
    return () => controller.abort();
  }, [sessions, storeId]);

  React.useEffect(() => {
    if (!selected) return;
    const controller = new AbortController();
    const id = selected.id;
    setDetail({ id });
    void listAiMessages(id, controller.signal).then(history => {
      if (controller.signal.aborted) return;
      if (history.session.id !== id || !inStore(history.session, storeId)) throw new AiApiError(403, 'AI_SESSION_SCOPE');
      setDetail({ id, messages: history.messages });
    }).catch(cause => { if (!controller.signal.aborted) setDetail({ id, error: errorText(cause) }); });
    return () => controller.abort();
  }, [selected?.id, storeId, refresh]);

  const openDialog = (id: string, kind: 'rename' | 'delete') => {
    const session = sessions.find(row => row.id === id);
    if (!session) return;
    setMenu(undefined);
    setDraft(kind === 'rename' ? title(session) : '');
    setActionError('');
    setDialog({ id, kind });
  };

  const saveTitle = (event: React.FormEvent) => {
    event.preventDefault();
    if (!dialog || !draft.trim()) return;
    const next = { ...titles, [dialog.id]: draft.trim() };
    try {
      localStorage.setItem(titleKey, JSON.stringify(next));
      setTitles(next);
      setDialog(undefined);
    } catch { setActionError('이 브라우저에 제목을 저장할 수 없습니다.'); }
  };

  const remove = async () => {
    if (!dialog || busy) return;
    const id = dialog.id;
    setBusy(true); setActionError('');
    try {
      await deleteAiSession(id);
      const next = { ...titles };
      delete next[id];
      try { localStorage.setItem(titleKey, JSON.stringify(next)); } catch { /* Server deletion already succeeded. */ }
      setTitles(next);
      setSessions(rows => rows.filter(row => row.id !== id));
      setSelectedId(current => current === id ? '' : current);
      onDelete(id);
      setDialog(undefined);
    } catch (cause) { setActionError(errorText(cause)); }
    finally { setBusy(false); }
  };

  return <Stack spacing={1.5} sx={{ p: crmPagePadding }}>
    <CrmPageHeading title="AI 어시스턴트" description="매장 운영에 필요한 이전 대화를 확인하고 이어서 진행할 수 있어요.">
      <Button variant="outlined" startIcon={<CrmGlyph name="refresh" />} disabled={listLoading || busy} onClick={() => setRefresh(value => value + 1)}>새로고침</Button>
    </CrmPageHeading>
    <CrmNoticeBanner noticeId="ai-history-scope" severity="info">대화는 생성 후 30일간 보관됩니다. 최근 최대 100건 중 이 매장의 대화를 표시하며, 바꾼 제목은 이 브라우저에만 저장됩니다.</CrmNoticeBanner>
    {listError && <Alert severity="error">{listError}</Alert>}
    <Box sx={{ display: 'grid', gridTemplateColumns: { xs: 'minmax(0,1fr)', lg: 'minmax(0,1fr) minmax(0,1.8fr)' }, gap: 1.5 }}>
      <Card component="article" variant="outlined" aria-label="대화 기록" sx={panel}>
        <Stack direction="row" alignItems="center" justifyContent="space-between" gap={1} sx={{ mb: 1.5 }}>
          <Typography component="h2" variant="h6" fontWeight={900}>대화 기록</Typography>
          <Chip size="small" label={listLoading || listError || checkingPreviews ? '—' : `총 ${conversations.length}건`} sx={{ bgcolor: settingsColors.icon, fontWeight: 800 }} />
        </Stack>
        <TextField fullWidth size="small" type="search" placeholder="대화 제목 검색" value={query} onChange={event => setQuery(event.target.value)}
          inputProps={{ 'aria-label': '대화 제목 검색' }} InputProps={crmSearchAdornment} />
        {previewError && <Typography variant="caption" color="text.secondary" sx={{ mt: 1 }}>일부 미리보기를 불러오지 못했습니다.</Typography>}
        <Box sx={{ mt: 1, flex: 1, overflowY: 'auto', scrollbarGutter: 'stable' }}>
          {listLoading || (checkingPreviews && !visible.length) ? <Typography role="status">대화 목록을 불러오는 중입니다.</Typography> : listError ? null : !visible.length ?
            <Box sx={centeredEmpty}><CrmEmptyState title={query.trim() ? '검색 결과가 없습니다.' : '저장된 대화가 없습니다.'} icon={<CrmGlyph name="message" size={30} />} /></Box> :
            <Stack component="ul" sx={{ m: 0, p: 0, listStyle: 'none' }}>
              {visible.map((session, index) => {
                const created = new Date(session.created_at);
                const formattedDay = day.format(created);
                const dateChanged = index === 0 || formattedDay !== day.format(new Date(visible[index - 1].created_at));
                const active = selected?.id === session.id;
                return <Box component="li" key={session.id}>
                  {dateChanged && <Typography variant="body2" fontWeight={900} sx={{ py: 1 }}>{formattedDay === today ? '오늘' : formattedDay === yesterday ? '어제' : formattedDay}</Typography>}
                  <Stack direction="row" alignItems="center" sx={{ bgcolor: active ? settingsColors.icon : undefined, borderRadius: 2, borderBottom: 1, borderColor: 'divider', pr: .5 }}>
                    <Button fullWidth aria-pressed={active} onClick={() => setSelectedId(session.id)} sx={{ minWidth: 0, p: 1, gap: 1, justifyContent: 'flex-start', textAlign: 'left', color: 'text.primary' }}>
                      <Box component="span" sx={icon}><CrmGlyph name="message" size={18} /></Box>
                      <Box component="span" sx={{ flex: 1, minWidth: 0 }}>
                        <Typography component="span" display="block" noWrap fontWeight={900}>{title(session)}</Typography>
                        <Typography component="span" display="block" noWrap variant="body2" color="text.secondary">{previews[session.id]?.text || '—'}</Typography>
                      </Box>
                      <Typography component="span" variant="caption" color="text.secondary" sx={{ whiteSpace: 'nowrap' }}>{time.format(created)}</Typography>
                    </Button>
                    <IconButton id={`history-actions-${session.id}`} aria-label={title(session) + ' 작업 메뉴'} aria-haspopup="menu"
                      aria-expanded={menu?.id === session.id} aria-controls={menu?.id === session.id ? 'history-actions-menu' : undefined}
                      onClick={event => setMenu({ id: session.id, anchor: event.currentTarget })}>⋮</IconButton>
                  </Stack>
                </Box>;
              })}
            </Stack>}
        </Box>
      </Card>
      <Card component="article" variant="outlined" aria-label="대화 내용" sx={panel}>
        {selected && !listError ? <>
          <Stack direction="row" gap={1} flexWrap="wrap" justifyContent="space-between" alignItems="center" sx={{ mb: 1.5 }}>
            <Typography component="h2" variant="h6" fontWeight={900} sx={{ overflowWrap: 'anywhere' }}>{title(selected)}</Typography>
            <Stack direction="row" gap={1}>
              <Button variant="outlined" disabled={busy} onClick={() => onLoad(selected.id)}>불러오기</Button>
              <Button variant="outlined" color="error" disabled={busy} onClick={() => openDialog(selected.id, 'delete')}>삭제</Button>
            </Stack>
          </Stack>
          <Divider />
          <Stack spacing={2} sx={{ pt: 2, overflowY: 'auto', flex: 1, scrollbarGutter: 'stable' }}>
            {currentDetail?.error ? <Alert severity="error">{currentDetail.error}</Alert> : !currentDetail?.messages ?
              <Typography role="status">대화 내용을 불러오는 중입니다.</Typography> : !currentDetail.messages.length ?
              <Box sx={{ flex: 1, display: 'grid', placeItems: 'center' }}><CrmEmptyState title="이 대화에 저장된 메시지가 없습니다." /></Box> :
              currentDetail.messages.map(message => <Stack key={message.id} direction="row" gap={1} justifyContent={message.role === 'user' ? 'flex-end' : 'flex-start'}>
                {message.role === 'assistant' && <Box aria-hidden sx={icon}><CrmGlyph name="bot" size={21} /></Box>}
                <Box sx={{ maxWidth: '86%', minWidth: 0 }}>
                  <Box sx={{ p: 1.5, borderRadius: '14px', bgcolor: message.role === 'user' ? settingsColors.icon : settingsColors.background,
                    overflowWrap: 'anywhere', '& p': { m: 0 }, '& ul, & ol': { pl: 2.5, my: .75 }, '& table': { width: '100%' } }}>
                    <Markdown content={message.content} />
                    {message.role === 'assistant' && message.read_views?.map((view, index) => <MerchantReadView key={index} view={view} />)}
                  </Box>
                  {message.created_at && <Typography variant="caption" color="text.secondary">{time.format(new Date(message.created_at))}</Typography>}
                </Box>
              </Stack>)}
          </Stack>
        </> : <Box sx={centeredEmpty}><CrmEmptyState
          title={!listLoading && !listError && !checkingPreviews && !conversations.length ? '이 대화에 저장된 메시지가 없습니다.' : '선택된 대화가 없습니다.'}
          icon={<CrmGlyph name="message" size={30} />} /></Box>}
      </Card>
    </Box>

    <Menu id="history-actions-menu" anchorEl={menu?.anchor} open={Boolean(menu)} onClose={() => setMenu(undefined)}
      MenuListProps={{ 'aria-labelledby': menu && `history-actions-${menu.id}` }}>
      <MenuItem onClick={() => menu && openDialog(menu.id, 'rename')}>제목 변경</MenuItem>
      <MenuItem onClick={() => { if (menu) onLoad(menu.id); setMenu(undefined); }}>불러오기</MenuItem>
      <MenuItem onClick={() => menu && openDialog(menu.id, 'delete')} sx={{ color: 'error.main' }}>삭제</MenuItem>
    </Menu>
    <Dialog open={dialog?.kind === 'rename'} onClose={() => setDialog(undefined)} fullWidth maxWidth="xs" aria-labelledby="history-dialog-title">
      <Box component="form" onSubmit={saveTitle}>
        <DialogTitle id="history-dialog-title">대화 제목 변경</DialogTitle>
        <DialogContent>
          <TextField autoFocus fullWidth margin="dense" label="대화 제목" inputProps={{ maxLength: 80 }} value={draft} onChange={event => setDraft(event.target.value)} />
          {actionError && <Alert severity="error" sx={{ mt: 1 }}>{actionError}</Alert>}
        </DialogContent>
        <DialogActions>
          <Button disabled={busy} onClick={() => setDialog(undefined)}>취소</Button>
          <Button type="submit" variant="contained" disabled={!draft.trim()}>저장</Button>
        </DialogActions>
      </Box>
    </Dialog>
    <MessageDialog open={dialog?.kind === 'delete'} onClose={() => !busy && setDialog(undefined)} tone="delete"
      title="대화 기록을 삭제하시겠습니까?" description={<>삭제한 대화 기록은 복구할 수 없습니다.
        {actionError && <Alert severity="error" sx={{ mt: 1 }}>{actionError}</Alert>}
      </>}>
      <Button autoFocus variant="outlined" disabled={busy} onClick={() => setDialog(undefined)}>취소</Button>
      <Button variant="contained" color="error" disabled={busy} onClick={() => void remove()}>삭제하기</Button>
    </MessageDialog>
  </Stack>;
}
