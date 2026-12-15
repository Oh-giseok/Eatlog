import React from 'react';
import { Alert, Box, Button, ButtonBase, CircularProgress, IconButton, Stack, Typography } from '@mui/material';
import { MessageDialog } from './site-message';
import { CustomerEmptyState } from './customer-empty-state';
import { customerColors } from './theme';

// GET /api/customer/me/notifications 응답 한 건.
export type CustomerNotification = { id: string; store_id: string; store_name: string; source_type: string; source_id: string; event_type: string; created_at: string; read_at: string | null };
export type NotificationTarget = 'booking-list' | 'history' | 'support' | 'coupons';

type Tone = 'call' | 'reservation' | 'warning' | 'muted' | 'reply' | 'event';
type Kind = { title: string; tone: Tone; target: NotificationTarget };

// 현재 백엔드가 만드는 알림은 예약·웨이팅 이벤트뿐이다(0023 마이그레이션 트리거).
// 리뷰 답글·불편 접수 답변은 백엔드가 아직 알림을 만들지 않으므로, source_type 기준으로 미리 문구만 준비해 둔다.
const kinds: Record<string, Kind> = {
  reservation_created: { title: '예약이 확정되었어요', tone: 'reservation', target: 'booking-list' },
  reservation_changed: { title: '예약 내용이 변경되었어요', tone: 'reservation', target: 'booking-list' },
  reservation_start_called: { title: '예약 시간이 되었어요', tone: 'call', target: 'booking-list' },
  reservation_cancelled: { title: '예약이 취소되었어요', tone: 'muted', target: 'booking-list' },
  reservation_cancelled_by_store: { title: '매장에서 예약을 취소했어요', tone: 'warning', target: 'booking-list' },
  reservation_grace_expired: { title: '예약 시간이 지났어요', tone: 'warning', target: 'booking-list' },
  reservation_no_show: { title: '예약이 미방문으로 처리되었어요', tone: 'warning', target: 'booking-list' },
  waitlist_called: { title: '입장 순서가 되었어요', tone: 'call', target: 'booking-list' },
  waitlist_recalled: { title: '매장에서 다시 호출했어요', tone: 'call', target: 'booking-list' },
  waitlist_call_expired: { title: '호출 시간이 지났어요', tone: 'warning', target: 'booking-list' },
  waitlist_cancelled: { title: '웨이팅이 취소되었어요', tone: 'muted', target: 'booking-list' },
};
const bySource: Record<string, Kind> = {
  review: { title: '사장님이 리뷰에 답글을 남겼어요', tone: 'reply', target: 'history' },
  complaint: { title: '불편 접수에 답변이 등록되었어요', tone: 'reply', target: 'support' },
  // C11 관심 매장 이벤트 공개 알림(백엔드 미구현). 계약상 source_id가 이벤트 ID다. source_type 값은 백엔드 확정 시 맞춘다.
  campaign: { title: '관심 매장에 새 이벤트가 열렸어요', tone: 'event', target: 'coupons' },
};

export function notificationKind(item: Pick<CustomerNotification, 'event_type' | 'source_type'>): Kind {
  return kinds[item.event_type] ?? bySource[item.source_type] ?? { title: '매장 알림이 도착했어요', tone: 'muted', target: 'booking-list' };
}

const tones: Record<Tone, { bg: string; fg: string; icon: string }> = {
  call: { bg: '#FFF1E8', fg: '#E8590C', icon: 'M18 9a6 6 0 0 0-12 0c0 7-3 7-3 9h18c0-2-3-2-3-9Z M10 21h4' },
  reservation: { bg: customerColors.selected, fg: customerColors.navy, icon: 'M4 6h16v14H4z M4 10h16 M8 3v5 M16 3v5' },
  warning: { bg: '#FDECEE', fg: '#C8323F', icon: 'M12 3 2 20h20L12 3Z M12 10v4 M12 17h.01' },
  muted: { bg: customerColors.secondaryBackground, fg: customerColors.secondaryText, icon: 'M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18Z M9 9l6 6 M15 9l-6 6' },
  reply: { bg: '#E8F6EF', fg: '#178A5A', icon: 'M4 5h16v11H8l-4 4V5Z M8 9h8 M8 12h5' },
  event: { bg: customerColors.benefitBackground, fg: customerColors.benefit, icon: 'M3 10h18v4H3z M5 14h14v7H5z M12 10v11 M12 10c-2-4-6-4-6-1.5S10 10 12 10Zm0 0c2-4 6-4 6-1.5S14 10 12 10Z' },
};

export function relativeTime(iso: string, now = Date.now()) {
  const diff = Math.max(0, now - new Date(iso).getTime());
  const minutes = Math.floor(diff / 60000);
  if (minutes < 1) return '방금';
  if (minutes < 60) return `${minutes}분 전`;
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return `${hours}시간 전`;
  const days = Math.floor(hours / 24);
  if (days < 7) return `${days}일 전`;
  return new Date(iso).toLocaleDateString('ko-KR', { month: 'long', day: 'numeric' });
}

// 헤더 종 배지와 알림함이 같은 읽지 않은 개수를 보도록, 읽음 처리 후 이 이벤트로 알린다.
const changedEvent = 'eatlog:notifications-changed';
const inboxUrl = '/api/customer/me/notifications';

export function TrashIcon() {
  return <svg aria-hidden="true" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round"><path d="M4 6h16M9 6V3h6v3M6 6l1 15h10l1-15M10 10v7m4-7v7" /></svg>;
}

export function useUnreadNotificationCount(enabled = true) {
  const [count, setCount] = React.useState(0);
  React.useEffect(() => {
    if (!enabled) { setCount(0); return; }
    let active = true;
    const load = () => {
      fetch('/api/customer/me/notifications?limit=1', { credentials: 'include' })
        .then((response) => response.ok ? response.json() : null)
        .then((body: { unread_count?: number } | null) => { if (active) setCount(body?.unread_count ?? 0); })
        .catch(() => { if (active) setCount(0); });
    };
    load();
    // 웨이팅 호출을 놓치지 않도록 화면이 보이는 동안 30초마다, 그리고 탭으로 돌아올 때 다시 확인한다.
    const timer = window.setInterval(() => { if (document.visibilityState === 'visible') load(); }, 30000);
    const onVisible = () => { if (document.visibilityState === 'visible') load(); };
    document.addEventListener('visibilitychange', onVisible);
    window.addEventListener(changedEvent, load);
    return () => { active = false; window.clearInterval(timer); document.removeEventListener('visibilitychange', onVisible); window.removeEventListener(changedEvent, load); };
  }, [enabled]);
  return count;
}

async function markRead(id: string) {
  const response = await fetch(`/api/customer/me/notifications/${encodeURIComponent(id)}/read`, { method: 'PATCH', credentials: 'include' });
  if (!response.ok) throw new Error('read failed');
  return (await response.json() as { read_at: string }).read_at;
}

export function CustomerNotifications({ onOpen }: { onOpen: (target: NotificationTarget, item: CustomerNotification) => void }) {
  const [items, setItems] = React.useState<CustomerNotification[]>([]);
  const [loading, setLoading] = React.useState(true);
  const [error, setError] = React.useState('');
  const [reload, setReload] = React.useState(0);
  const [markingAll, setMarkingAll] = React.useState(false);
  const [unreadCount, setUnreadCount] = React.useState(0);
  const [deleting, setDeleting] = React.useState(false);
  const [confirmDelete, setConfirmDelete] = React.useState(false);

  React.useEffect(() => {
    const controller = new AbortController();
    setLoading(true); setError('');
    fetch('/api/customer/me/notifications', { credentials: 'include', signal: controller.signal })
      .then((response) => { if (!response.ok) throw new Error('load failed'); return response.json() as Promise<{ notifications: CustomerNotification[]; unread_count: number }>; })
      .then((body) => { setItems(body.notifications); setUnreadCount(body.unread_count); })
      .catch(() => { if (!controller.signal.aborted) setError('알림을 불러오지 못했어요. 잠시 후 다시 시도해 주세요.'); })
      .finally(() => { if (!controller.signal.aborted) setLoading(false); });
    return () => controller.abort();
  }, [reload]);

  const applyRead = (id: string, readAt: string) => setItems((list) => list.map((item) => item.id === id ? { ...item, read_at: readAt } : item));

  // 알림을 누르면 읽음으로 바꾸고 관련 화면으로 이동한다. 읽음 처리가 실패해도 이동은 막지 않는다.
  const open = (item: CustomerNotification) => {
    if (!item.read_at) void markRead(item.id).then((readAt) => { applyRead(item.id, readAt); window.dispatchEvent(new Event(changedEvent)); }).catch(() => undefined);
    onOpen(notificationKind(item).target, item);
  };

  const readAll = async () => {
    setMarkingAll(true); setError('');
    try {
      const response = await fetch(`${inboxUrl}/read`, { method: 'PATCH', credentials: 'include' });
      if (!response.ok) throw new Error('read failed');
      setReload((value) => value + 1);
    } catch { setError('일부 알림을 읽음으로 바꾸지 못했어요.'); }
    finally { setMarkingAll(false); window.dispatchEvent(new Event(changedEvent)); }
  };

  const dismiss = async (id?: string) => {
    setDeleting(true);
    setError('');
    try {
      const response = await fetch(id ? `${inboxUrl}/${encodeURIComponent(id)}` : inboxUrl, { method: 'DELETE', credentials: 'include' });
      if (!response.ok) throw new Error('delete failed');
      setConfirmDelete(false);
      setReload((value) => value + 1);
      window.dispatchEvent(new Event(changedEvent));
    } catch {
      setError('알림을 삭제하지 못했어요. 다시 시도해 주세요.');
    } finally {
      setDeleting(false);
    }
  };

  if (loading) return <Stack direction="row" spacing={1} alignItems="center" role="status" sx={{ py: 3 }}><CircularProgress size={18} /><Typography variant="body2" color="text.secondary">알림을 불러오고 있어요.</Typography></Stack>;
  if (error && !items.length) return <Alert severity="error" action={<Button color="inherit" size="small" onClick={() => setReload((value) => value + 1)}>다시 시도</Button>}>{error}</Alert>;
  if (!items.length) return <CustomerEmptyState title="받은 알림이 없어요" description="웨이팅 호출, 예약 변경 같은 매장 소식이 여기에 표시돼요." />;

  const now = Date.now();
  return <Box>
    <Stack direction="row" alignItems="center" justifyContent="space-between" sx={{ pb: 1, borderBottom: `1px solid ${customerColors.border}` }}>
      <Typography sx={{ fontSize: 13, fontWeight: 700, color: customerColors.secondaryText }}>
        읽지 않은 알림 <Box component="span" sx={{ color: customerColors.navy }}>{unreadCount}</Box>
      </Typography>
      <Stack direction="row" gap={1} alignItems="center">
        <ButtonBase disabled={markingAll || deleting || !unreadCount} onClick={() => void readAll()} sx={{ fontSize: 12, px: 0.5 }}>{markingAll ? '처리 중…' : '모두 읽음'}</ButtonBase>
        <ButtonBase disabled={deleting || markingAll} onClick={() => setConfirmDelete(true)} sx={{ fontSize: 12, gap: 0.5, px: 0.5, borderLeft: `1px solid ${customerColors.border}`, color: customerColors.secondaryText }}>
          <TrashIcon /> 전체 삭제
        </ButtonBase>
      </Stack>
    </Stack>
    {error && <Alert severity="error" sx={{ mt: 1.5 }}>{error}</Alert>}
    {items.map((item) => {
      const kind = notificationKind(item);
      const tone = tones[kind.tone];
      const isUnread = !item.read_at;
      return <Stack key={item.id} direction="row" alignItems="center" sx={{ borderBottom: `1px solid ${customerColors.border}` }}>
      <ButtonBase onClick={() => open(item)} aria-label={`${kind.title}, ${item.store_name}${isUnread ? ', 읽지 않음' : ''}`}
        sx={{ flex: 1, minWidth: 0, display: 'flex', alignItems: 'center', gap: 1.5, py: 1.75, textAlign: 'left' }}>
        <Box aria-hidden sx={{ width: 40, height: 40, flexShrink: 0, borderRadius: '50%', display: 'grid', placeItems: 'center', bgcolor: tone.bg, color: tone.fg }}>
          <svg width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round"><path d={tone.icon} /></svg>
        </Box>
        <Box sx={{ flex: 1, minWidth: 0 }}>
          <Typography sx={{ fontSize: 15, fontWeight: isUnread ? 800 : 600, letterSpacing: '-0.02em', color: isUnread ? customerColors.text : customerColors.secondaryText }}>{kind.title}</Typography>
          <Typography noWrap sx={{ mt: 0.25, fontSize: 12.5, color: customerColors.secondaryText }}>{item.store_name} · {relativeTime(item.created_at, now)}</Typography>
        </Box>
        {isUnread && <Box aria-hidden sx={{ width: 7, height: 7, mt: 1, flexShrink: 0, borderRadius: '50%', bgcolor: '#E5484D' }} />}
      </ButtonBase>
      <IconButton disabled={deleting || markingAll} aria-label={`${kind.title} 알림 삭제`} onClick={() => void dismiss(item.id)} sx={{ ml: 0.5, color: customerColors.secondaryText }}><TrashIcon /></IconButton>
      </Stack>;
    })}
    <MessageDialog open={confirmDelete} onClose={() => { if (!deleting) setConfirmDelete(false); }} tone="delete"
      title="알림을 모두 삭제하시겠습니까?" description={<>
        <Typography>삭제한 알림은 복구할 수 없습니다.</Typography>
        {error && <Alert severity="error">{error}</Alert>}
      </>}>
      <Button variant="outlined" disabled={deleting} onClick={() => setConfirmDelete(false)}>취소</Button>
      <Button color="error" variant="contained" disabled={deleting} onClick={() => void dismiss()}>삭제하기</Button>
    </MessageDialog>
  </Box>;
}
