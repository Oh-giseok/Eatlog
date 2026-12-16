import React from 'react';
import { Badge, Box, Button, IconButton, Paper, Stack } from '@mui/material';
import { CustomerBrand } from './customer-brand';
import { customerColors } from './theme';
import { useUnreadNotificationCount } from './customer-notifications';

type IconName = 'home' | 'search' | 'calendar' | 'history' | 'my' | 'bell' | 'spark';
type NavItem = { label: string; icon: IconName; page: string; activeFor: string[] };

const items: NavItem[] = [
  { label: '홈', icon: 'home', page: 'home', activeFor: ['home'] },
  { label: '검색', icon: 'search', page: 'search', activeFor: ['search', 'detail'] },
  { label: '예약', icon: 'calendar', page: 'booking-list', activeFor: ['reservation', 'reservation-form', 'reservation-done', 'waiting', 'waiting-done', 'booking-list'] },
  { label: '이용 기록', icon: 'history', page: 'history', activeFor: ['history'] },
  { label: '마이', icon: 'my', page: 'account', activeFor: ['account', 'coupons', 'membership', 'preferences', 'support', 'ai', 'store-select', 'store-register'] },
];

function Glyph({ name }: { name: IconName }) {
  const paths: Record<IconName, React.ReactNode> = {
    home: <path d="m3 10 9-7 9 7v10a1 1 0 0 1-1 1h-5v-7H9v7H4a1 1 0 0 1-1-1V10Z" />,
    search: <><circle cx="10.8" cy="10.8" r="6.8" /><path d="m16 16 4.2 4.2" /></>,
    calendar: <><rect x="3.5" y="5" width="17" height="16" rx="2" /><path d="M7.5 3v4M16.5 3v4M3.5 9.5h17" /></>,
    history: <><path d="M3 12a9 9 0 1 0 2.7-6.4L3 8" /><path d="M3 3v5h5M12 7v5l3 2" /></>,
    my: <><path d="M4 20.5C4 18 5.5 14 12 14C18.5 14 20 18 20 20.5" /><path d="M16 7C16 9.20914 14.2091 11 12 11C9.79086 11 8 9.20914 8 7C8 4.79086 9.79086 3 12 3C14.2091 3 16 4.79086 16 7Z" /></>,
    bell: <><path d="M18 9a6 6 0 0 0-12 0c0 7-3 7-3 9h18c0-2-3-2-3-9Z" /><path d="M10 21h4" /></>,
    spark: <path d="M12 3.5 13.8 9l5.7 1.8-5.7 1.8L12 18.5l-1.8-5.9L4.5 10.8 10.2 9Z" />,
  };
  return <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={name === 'my' ? 1.5 : 1.8} strokeLinecap={name === 'my' ? 'square' : 'round'} strokeLinejoin="round" aria-hidden="true">{paths[name]}</svg>;
}

// 하단 내비가 있는 고객 화면 공통 'EatLog AI' 버튼. 상세 화면은 하단 예약 바 위로 올린다.
function CustomerAiFab({ page, onNavigate }: { page: string; onNavigate: (page: string) => void }) {
  const bottom = page === 'detail' || page === 'reservation' ?'calc(148px + env(safe-area-inset-bottom))' : 'calc(76px + env(safe-area-inset-bottom))';
  return <IconButton aria-label="EatLog AI에게 물어보기" title="EatLog AI에게 물어보기" onClick={() => onNavigate('ai')} sx={{ position: 'fixed', zIndex: 1199, right: 'max(16px, calc((100vw - 480px) / 2 + 16px))', bottom, width: 56, height: 56, bgcolor: customerColors.navy, color: '#fff', border: '1px solid rgba(255,255,255,.9)', boxShadow: '0 4px 14px rgba(16,40,65,.2)', '&&:hover, &&:active': { bgcolor: customerColors.navyPressed } }}>
    <Glyph name="spark" />
  </IconButton>;
}

// 긴 화면에서 일정 이상 내리면 AI 버튼 바로 위에 나타나는 '맨 위로' 버튼.
const SCROLL_TOP_THRESHOLD = 600;
function CustomerScrollTopFab({ page }: { page: string }) {
  const [visible, setVisible] = React.useState(false);
  React.useEffect(() => {
    let frame = 0;
    const update = () => { frame = 0; setVisible(window.scrollY > SCROLL_TOP_THRESHOLD); };
    const onScroll = () => { if (!frame) frame = window.requestAnimationFrame(update); };
    update();
    window.addEventListener('scroll', onScroll, { passive: true });
    return () => { window.removeEventListener('scroll', onScroll); if (frame) window.cancelAnimationFrame(frame); };
  }, [page]);
  const toTop = () => {
    const reduce = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;
    window.scrollTo({ top: 0, behavior: reduce ? 'auto' : 'smooth' });
  };
  // AI 버튼(56px) 위 10px. 가운데 줄을 맞추려고 오른쪽을 6px 더 띄운다.
  const bottom = page === 'detail' || page === 'reservation' ? 'calc(214px + env(safe-area-inset-bottom))' : 'calc(142px + env(safe-area-inset-bottom))';
  return <IconButton aria-label="맨 위로" title="맨 위로" onClick={toTop} tabIndex={visible ? 0 : -1} aria-hidden={!visible}
    sx={{ position: 'fixed', zIndex: 1199, right: 'max(22px, calc((100vw - 480px) / 2 + 22px))', bottom, width: 44, height: 44, bgcolor: '#fff', color: customerColors.navy, border: `1px solid ${customerColors.border}`, boxShadow: '0 4px 12px rgba(16,40,65,.12)',
      opacity: visible ? 1 : 0, transform: visible ? 'translateY(0)' : 'translateY(8px)', pointerEvents: visible ? 'auto' : 'none', transition: 'opacity .2s ease, transform .2s ease',
      '&&:hover': { bgcolor: customerColors.secondaryBackground }, '@media (prefers-reduced-motion: reduce)': { transition: 'none' } }}>
    <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M12 19V5M5.5 11.5 12 5l6.5 6.5" /></svg>
  </IconButton>;
}

export function CustomerBottomNav({ page, onNavigate }: { page: string; onNavigate: (page: string) => void }) {
  return <><CustomerScrollTopFab page={page} /><CustomerAiFab page={page} onNavigate={onNavigate} /><Paper square elevation={0} component="nav" aria-label="고객 메뉴" sx={{ position: 'fixed', bottom: 0, left: '50%', transform: 'translateX(-50%)', width: '100%', maxWidth: 480, borderTop: `1px solid ${customerColors.border}`, bgcolor: 'background.paper', zIndex: 1200 }}>
    <Stack direction="row" justifyContent="space-around" sx={{ py: 0.75 }}>
      {items.map((item, index) => {
        const selected = item.activeFor.includes(page);
        return <Button key={item.label} onClick={() => onNavigate(item.page)} aria-current={selected ? 'page' : undefined} sx={{ minWidth: 0, px: 0.75, color: selected ? 'primary.main' : index === 4 ? 'text.primary' : 'text.secondary', display: 'flex', flexDirection: 'column', gap: 0.25, fontSize: 10, fontWeight: selected ? 800 : 500 }}>
          <Box sx={{ width: 24, height: 24, display: 'grid', placeItems: 'center' }}><Glyph name={item.icon} /></Box>{item.label}
        </Button>;
      })}
    </Stack>
  </Paper></>;
}

// 홈을 뺀 화면에서 쓰는 뒤로 가기. 앱 안에서 이동해 온 기록이 있으면 이전 화면으로, 없으면(링크로 바로 들어온 경우) 홈으로 간다.
function goBack(onNavigate: (page: string) => void) {
  const depth = window.history.state?.depth;
  if (typeof depth === 'number' && depth > 0) window.history.back();
  else onNavigate('home');
}

export function CustomerMainHeader({ onNavigate, searchSlot, showBack = false }: { onNavigate: (page: string) => void; searchSlot?: React.ReactNode; showBack?: boolean }) {
  const unread = useUnreadNotificationCount();
  return <Paper component="header" square elevation={0} sx={{ position: 'fixed', zIndex: 1200, top: 0, left: '50%', transform: 'translateX(-50%)', width: '100%', maxWidth: 480, borderBottom: `1px solid ${customerColors.border}`, bgcolor: 'background.paper' }}>
    <Stack direction="row" alignItems="center" sx={{ px: 2, height: 60 }}>
      {showBack && <IconButton aria-label="뒤로 가기" disableRipple onClick={() => goBack(onNavigate)} sx={{ ml: -1, mr: 0.5, width: 36, height: 36, color: customerColors.navy, '&:hover': { bgcolor: 'transparent' }, '&.Mui-focusVisible': { outline: `2px solid ${customerColors.navy}`, outlineOffset: -2 } }}>
        <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M15 5l-7 7 7 7" /></svg>
      </IconButton>}
      <CustomerBrand onClick={() => onNavigate('home')} />
      {searchSlot && <Box sx={{ flex: 1, minWidth: 0, ml: 1.25, mr: 0.5 }}>{searchSlot}</Box>}
      <Stack direction="row" alignItems="center" spacing={0.25} sx={{ ml: 'auto' }}>
        <IconButton aria-label="이용 기록" onClick={() => onNavigate('history')} sx={{ color: 'text.secondary' }}><Glyph name="history" /></IconButton>
        <IconButton aria-label={unread ? `알림함, 읽지 않은 알림 ${unread}개` : '알림함'} onClick={() => onNavigate('notifications')} sx={{ color: 'text.secondary' }}>
          <Badge badgeContent={unread} max={99} invisible={!unread} sx={{ '& .MuiBadge-badge': { minWidth: 16, height: 16, px: 0.5, fontSize: 10, fontWeight: 800, bgcolor: '#E5484D', color: '#fff', top: 2, right: 2 } }}><Glyph name="bell" /></Badge>
        </IconButton>
      </Stack>
    </Stack>
  </Paper>;
}
