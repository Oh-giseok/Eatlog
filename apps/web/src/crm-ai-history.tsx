import { ReportArtifacts } from './crm-report-artifacts';
import { ReportFileMenu } from './ai-report-menu';
import React from 'react';
import { Alert, Box, Button, Card, Chip, Dialog, DialogActions, DialogContent, DialogTitle, Divider, IconButton, Menu, MenuItem, Stack, TextField, Typography } from '@mui/material';
import { AiApiError, deleteAiSession, listAiMessages, type AiSession } from './ai-chat-client';
import { bookingRequest } from './crm-booking-data';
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
type Folder = { id: string; name: string; created_at: string; updated_at: string };
type ConversationRecord = { id: string; title: string | null; category_id: string | null; created_at: string; has_messages: boolean; conversation_available: boolean };

export function CrmAiHistory({ accountId, storeId, onLoad, onDelete, onOpen, embedded = false, canManageFolders = false }: {
  accountId: string; storeId: string; onLoad: (id: string) => void; onDelete: (id: string) => void; onOpen?: () => void; embedded?: boolean; canManageFolders?: boolean;
}) {
  const titleKey = `eatlog:crm-ai-titles:${accountId}:${storeId}`;
  const [titles, setTitles] = React.useState<Record<string, string>>(() => {
    try { return JSON.parse(localStorage.getItem(titleKey) ?? '{}') ?? {}; }
    catch { return {}; }
  });
  const [sessions, setSessions] = React.useState<ConversationRecord[]>([]);
  const [previews, setPreviews] = React.useState<Record<string, Preview>>({});
  const target = new URLSearchParams(window.location.search);
  const targetRecord = target.get("record_id");
  const [arrival, setArrival] = React.useState(() => {
    const report_id = target.get("report_id");
    const format = target.get("format");
    return report_id && format ? {report_id, format} : undefined;
  });
  const dismissArrival = React.useCallback(() => setArrival(undefined), []);
  const [selectedId, setSelectedId] = React.useState(() => target.get('record_id') ?? '');
  const [query, setQuery] = React.useState('');
  const [refresh, setRefresh] = React.useState(0);
  const [listLoading, setListLoading] = React.useState(true);
  const [listError, setListError] = React.useState('');
  const [previewError, setPreviewError] = React.useState(false);
  const [menu, setMenu] = React.useState<{ id: string; anchor: HTMLElement }>();
  const [dialog, setDialog] = React.useState<{ id: string; kind: 'rename' | 'delete' }>();
  const [draft, setDraft] = React.useState('');
  const [busy, setBusy] = React.useState(false);
  const [actionError, setActionError] = React.useState('');
  const [folder, setFolder] = React.useState('all');
  const [folders, setFolders] = React.useState<Folder[]>([]);
  const [assignments, setAssignments] = React.useState<Record<string, string>>({});
  const [newFolderName, setNewFolderName] = React.useState('');
  const [folderDraft, setFolderDraft] = React.useState('');
  const [editFolderId, setEditFolderId] = React.useState<string | null>(null);
  const [deleteFolderId, setDeleteFolderId] = React.useState<string | null>(null);
  const [folderBusy, setFolderBusy] = React.useState(false);

  const title = (session: ConversationRecord) => session.title || (session.conversation_available ? titles[session.id] || previews[session.id]?.title : '') || (assignments[session.id] ? folders.find(item => item.id === assignments[session.id])?.name : '') || day.format(new Date(session.created_at)) + ' 대화';
  const term = query.trim().toLocaleLowerCase('ko-KR');
  const checkingPreviews = sessions.some(session => session.conversation_available && !previews[session.id]);
  const conversations = sessions.filter(session => session.has_messages);
  const visible = conversations.filter(session =>
    title(session).toLocaleLowerCase('ko-KR').includes(term) &&
    (folder === 'all' || (folder === 'unfiled' ? !assignments[session.id] : assignments[session.id] === folder)));
  const selected = visible.find(session => session.id === selectedId) ?? visible[0];
  const today = day.format(new Date());
  const yesterday = day.format(new Date(Date.now() - 86_400_000));

  React.useEffect(() => {
    const controller = new AbortController();
    setListLoading(true); setListError(''); setPreviewError(false);
    const base = `/stores/${encodeURIComponent(storeId)}/crm/ai-conversations`;
    void Promise.all([
      bookingRequest<ConversationRecord[]>(`${base}/records` + (targetRecord ? "?selected_record="+encodeURIComponent(targetRecord) : ""), { signal: controller.signal }),
      bookingRequest<Folder[]>(`${base}/folders`, { signal: controller.signal }),
    ]).then(([rows, availableFolders]) => {
      if (controller.signal.aborted) return;
      const scoped = rows
        .sort((a, b) => Date.parse(b.created_at) - Date.parse(a.created_at));
      setAssignments(Object.fromEntries(rows.filter(item => item.category_id).map(item => [item.id, item.category_id!] )));
      setFolders(availableFolders);
      setPreviews({});
      setSessions(scoped);
    }).catch(cause => { if (!controller.signal.aborted) setListError(errorText(cause)); })
      .finally(() => { if (!controller.signal.aborted) setListLoading(false); });
    return () => controller.abort();
  }, [storeId, refresh, targetRecord]);

  React.useEffect(() => {
    const controller = new AbortController();
    let next = 0;
    const fetchPreviews = async () => {
      while (next < sessions.length && !controller.signal.aborted) {
        const session = sessions[next++];
        if (!session.conversation_available) continue;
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
    const refreshHistory = () => setRefresh(value => value + 1);
    window.addEventListener('eatlog:ai-history-updated', refreshHistory);
    return () => window.removeEventListener('eatlog:ai-history-updated', refreshHistory);
  }, []);

  const openDialog = (id: string, kind: 'rename' | 'delete') => {
    const session = sessions.find(row => row.id === id);
    if (!session) return;
    setMenu(undefined);
    setDraft(kind === 'rename' ? title(session) : '');
    setActionError('');
    setDialog({ id, kind });
  };

  const saveTitle = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!dialog || !draft.trim() || busy) return;
    setBusy(true); setActionError('');
    try {
      await bookingRequest(`/stores/${encodeURIComponent(storeId)}/crm/ai-conversations/records/${encodeURIComponent(dialog.id)}/title`,
        { method: 'PATCH', body: JSON.stringify({ title: draft.trim() }) });
      setSessions(rows => rows.map(row => row.id === dialog.id ? { ...row, title: draft.trim() } : row));
    const next = { ...titles, [dialog.id]: draft.trim() };
      try { localStorage.setItem(titleKey, JSON.stringify(next)); } catch { /* Server title is authoritative. */ }
      setTitles(next);
      setDialog(undefined);
    } catch (cause) { setActionError(errorText(cause)); }
    finally { setBusy(false); }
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
      setSessions(rows => rows.map(row => row.id === id ? { ...row, conversation_available: false } : row));
      onDelete(id);
      setDialog(undefined);
    } catch (cause) { setActionError(errorText(cause)); }
    finally { setBusy(false); }
  };

  const moveToFolder = async (sessionId: string, categoryId: string) => {
    if (busy) return;
    setBusy(true); setActionError('');
    const base = `/stores/${encodeURIComponent(storeId)}/crm/ai-conversations/${encodeURIComponent(sessionId)}/category`;
    try {
      await bookingRequest(base, categoryId ? { method: 'PUT', body: JSON.stringify({ category_id: categoryId }) } : { method: 'DELETE' });
      setAssignments(previous => {
        const next = { ...previous };
        if (categoryId) next[sessionId] = categoryId;
        else delete next[sessionId];
        return next;
      });
    } catch { setActionError('대화 카테고리를 저장하지 못했습니다. 다시 시도해 주세요.'); }
    finally { setBusy(false); }
  };

  const folderBase = `/stores/${encodeURIComponent(storeId)}/crm/ai-conversations/folders`;
  const createFolder = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!canManageFolders || !newFolderName.trim() || folderBusy) return;
    setFolderBusy(true); setActionError('');
    try {
      const saved = await bookingRequest<Folder>(folderBase, { method: 'POST', body: JSON.stringify({ name: newFolderName.trim() }) });
      setFolders(previous => [...previous, saved].sort((a, b) => a.name.localeCompare(b.name, 'ko-KR')));
      setNewFolderName(''); setFolder(saved.id);
    } catch { setActionError('카테고리를 저장하지 못했습니다. 같은 이름이 있는지 확인해 주세요.'); }
    finally { setFolderBusy(false); }
  };
  const renameFolder = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!canManageFolders || !editFolderId || !folderDraft.trim() || folderBusy) return;
    setFolderBusy(true); setActionError('');
    try {
      const saved = await bookingRequest<Folder>(`${folderBase}/${encodeURIComponent(editFolderId)}`, { method: 'PATCH', body: JSON.stringify({ name: folderDraft.trim() }) });
      setFolders(previous => previous.map(item => item.id === saved.id ? saved : item).sort((a, b) => a.name.localeCompare(b.name, 'ko-KR')));
      setEditFolderId(null);
    } catch { setActionError('카테고리 이름을 저장하지 못했습니다. 같은 이름이 있는지 확인해 주세요.'); }
    finally { setFolderBusy(false); }
  };
  const removeFolder = async () => {
    if (!canManageFolders || !deleteFolderId || folderBusy) return;
    const id = deleteFolderId;
    setFolderBusy(true); setActionError('');
    try {
      await bookingRequest(`${folderBase}/${encodeURIComponent(id)}`, { method: 'DELETE' });
      setFolders(previous => previous.filter(item => item.id !== id));
      setAssignments(previous => Object.fromEntries(Object.entries(previous).filter(([, categoryId]) => categoryId !== id)));
      if (folder === id) setFolder('unfiled');
      setDeleteFolderId(null);
    } catch { setActionError('카테고리를 삭제하지 못했습니다.'); }
    finally { setFolderBusy(false); }
  };

  return <Stack spacing={1.5} sx={{ p: crmPagePadding }}>
    {embedded ? <Stack direction={{ xs: 'column', sm: 'row' }} justifyContent="space-between" alignItems={{ xs: 'flex-start', sm: 'center' }} gap={1}>
      <Box><Typography component="h2" variant="h6" fontWeight={900}>AI 분석 인사이트</Typography><Typography variant="body2" color="text.secondary">점주가 만든 카테고리에 AI 대화를 분류하고 내용을 다시 확인할 수 있습니다.</Typography></Box>
      <Stack direction="row" gap={1}><Button variant="outlined" disabled={listLoading || busy} onClick={() => setRefresh(value => value + 1)}>새로고침</Button><Button variant="contained" onClick={onOpen}>AI 대화 열기</Button></Stack>
    </Stack> : <CrmPageHeading title="AI 어시스턴트" description="매장 운영에 필요한 이전 대화를 확인하고 이어서 진행할 수 있어요.">
      <Button variant="outlined" startIcon={<CrmGlyph name="refresh" />} disabled={listLoading || busy} onClick={() => setRefresh(value => value + 1)}>새로고침</Button>
    </CrmPageHeading>}
    <CrmNoticeBanner noticeId="ai-history-scope" severity="info">대화 내용은 생성 후 30일간 보관됩니다. 만료 후에도 제목과 카테고리 기록은 남지만 대화 내용은 열람할 수 없습니다.</CrmNoticeBanner>
    {listError && <Alert severity="error">{listError}</Alert>}
    {actionError && <Alert severity="error">{actionError}</Alert>}
    {canManageFolders && <Stack component="form" onSubmit={event => void createFolder(event)} direction={{ xs: 'column', sm: 'row' }} gap={1}>
      <TextField size="small" label="새 카테고리 이름" value={newFolderName} onChange={event => setNewFolderName(event.target.value)} inputProps={{ maxLength: 60 }} sx={{ minWidth: 220 }} />
      <Button type="submit" variant="contained" disabled={folderBusy || !newFolderName.trim()}>카테고리 저장</Button>
    </Stack>}
    <Stack direction="row" gap={1} flexWrap="wrap" alignItems="center" aria-label="AI 대화 카테고리">
      {[{ id: 'all', name: '전체' }, { id: 'unfiled', name: '미분류' }, ...folders].map(item => <Stack key={item.id} direction="row" alignItems="center" sx={{ border: 1, borderColor: folder === item.id ? 'primary.main' : 'divider', borderRadius: 1.5 }}>
        <Button size="small" variant={folder === item.id ? 'contained' : 'text'} aria-pressed={folder === item.id} onClick={() => { setFolder(item.id); setSelectedId(''); }}>
          {item.name} ({item.id === 'all' ? conversations.length : conversations.filter(session => item.id === 'unfiled' ? !assignments[session.id] : assignments[session.id] === item.id).length})
        </Button>
        {canManageFolders && item.id !== 'all' && item.id !== 'unfiled' && <><IconButton size="small" aria-label={`${item.name} 이름 변경`} onClick={() => { setFolderDraft(item.name); setEditFolderId(item.id); }}>✎</IconButton><IconButton size="small" aria-label={`${item.name} 카테고리 삭제`} onClick={() => setDeleteFolderId(item.id)}>×</IconButton></>}
      </Stack>)}
    </Stack>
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
                        {session.conversation_available ?
                          <Typography component="span" display="block" noWrap variant="body2" color="text.secondary">{previews[session.id]?.text || '—'}</Typography> :
                          <Box component="span" sx={{ display: 'inline-flex', alignItems: 'center', px: .8, py: .15, mt: .2, borderRadius: 1, bgcolor: '#FFF2D8', color: '#805500', fontSize: 12, fontWeight: 800 }}>
                            <Box component="span" aria-hidden sx={{ mr: .5 }}>🔒</Box>대화 내용 열람 불가
                          </Box>}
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
      <Card component="article" variant="outlined" aria-label="분석 산출물" sx={panel}>
        {selected && !listError ? <>
          <Stack direction="row" gap={1} flexWrap="wrap" justifyContent="space-between" alignItems="center" sx={{ mb: 1.5 }}>
            <Box>
              <Typography component="h2" variant="h6" fontWeight={900}>분석 산출물</Typography>
              <Typography variant="body2" color="text.secondary" sx={{ overflowWrap: 'anywhere' }}>{title(selected)}</Typography>
            </Box>
            <Stack direction="row" gap={1}>
              <TextField select size="small" label="카테고리" value={assignments[selected.id] ?? ''} disabled={busy}
                onChange={event => void moveToFolder(selected.id, event.target.value)} sx={{ minWidth: 142 }}>
                <MenuItem value="">미분류</MenuItem>{folders.map(item => <MenuItem key={item.id} value={item.id}>{item.name}</MenuItem>)}
              </TextField>
              {selected.conversation_available && <Button variant="outlined" disabled={busy} onClick={() => onLoad(selected.id)}>불러오기</Button>}
              {selected.conversation_available && <Button variant="outlined" color="error" disabled={busy} onClick={() => openDialog(selected.id, 'delete')}>대화 삭제</Button>}
            </Stack>
          </Stack>
          <Divider />
          <Stack spacing={2} sx={{ pt: 2, flex: 1, minHeight: 0 }}>
            {!selected.conversation_available && <Alert severity="warning" sx={{ bgcolor: '#FFF8E8', color: '#805500' }}>대화 내용 열람 불가 · 보관 기간이 지났거나 대화가 삭제되었습니다.</Alert>}
            <ReportArtifacts key={accountId + storeId + selected.id} storeId={storeId} recordId={selected.id}
              highlight={targetRecord === selected.id ? arrival : undefined} onDismissHighlight={dismissArrival} />
          </Stack>
        </> : <Box sx={centeredEmpty}><CrmEmptyState
          title={!listLoading && !listError && !checkingPreviews && !conversations.length ? '저장된 대화 기록이 없습니다.' : '산출물을 확인할 대화를 선택해 주세요.'}
          icon={<CrmGlyph name="message" size={30} />} /></Box>}
      </Card>
    </Box>

    <Dialog open={Boolean(editFolderId)} onClose={() => !folderBusy && setEditFolderId(null)} fullWidth maxWidth="xs">
      <Box component="form" onSubmit={event => void renameFolder(event)}>
        <DialogTitle>카테고리 이름 변경</DialogTitle>
        <DialogContent><TextField autoFocus fullWidth margin="dense" label="카테고리 이름" value={folderDraft} onChange={event => setFolderDraft(event.target.value)} inputProps={{ maxLength: 60 }} /></DialogContent>
        <DialogActions><Button disabled={folderBusy} onClick={() => setEditFolderId(null)}>취소</Button><Button type="submit" variant="contained" disabled={folderBusy || !folderDraft.trim()}>저장</Button></DialogActions>
      </Box>
    </Dialog>
    <Dialog open={Boolean(deleteFolderId)} onClose={() => !folderBusy && setDeleteFolderId(null)} fullWidth maxWidth="xs">
      <DialogTitle>카테고리 삭제</DialogTitle>
      <DialogContent>카테고리를 삭제하면 포함된 대화는 미분류로 이동합니다. 대화 내용은 삭제되지 않습니다.</DialogContent>
      <DialogActions><Button disabled={folderBusy} onClick={() => setDeleteFolderId(null)}>취소</Button><Button color="error" disabled={folderBusy} onClick={() => void removeFolder()}>카테고리 삭제</Button></DialogActions>
    </Dialog>
    <Menu id="history-actions-menu" anchorEl={menu?.anchor} open={Boolean(menu)} onClose={() => setMenu(undefined)}
      MenuListProps={{ 'aria-labelledby': menu && `history-actions-${menu.id}` }}>
      <MenuItem onClick={() => menu && openDialog(menu.id, 'rename')}>대화 제목 변경</MenuItem>
      {menu && sessions.find(item => item.id === menu.id)?.conversation_available && <ReportFileMenu key={menu.id} sessionId={menu.id} storeId={storeId} />}
      {menu && sessions.find(item => item.id === menu.id)?.conversation_available && <MenuItem onClick={() => { onLoad(menu.id); setMenu(undefined); }}>불러오기</MenuItem>}
      {menu && sessions.find(item => item.id === menu.id)?.conversation_available && <MenuItem onClick={() => openDialog(menu.id, 'delete')} sx={{ color: 'error.main' }}>삭제</MenuItem>}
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
      title="대화 내용을 삭제하시겠습니까?" description={<>삭제한 대화 내용은 복구할 수 없습니다. 제목과 카테고리가 있는 기록 카드는 남습니다.
        {actionError && <Alert severity="error" sx={{ mt: 1 }}>{actionError}</Alert>}
      </>}>
      <Button autoFocus variant="outlined" disabled={busy} onClick={() => setDialog(undefined)}>취소</Button>
      <Button variant="contained" color="error" disabled={busy} onClick={() => void remove()}>삭제하기</Button>
    </MessageDialog>
  </Stack>;
}
