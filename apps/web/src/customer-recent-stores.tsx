import React from 'react';
import { Box, ButtonBase, IconButton, Menu, MenuItem, Stack, Typography } from '@mui/material';
import { Swiper, SwiperSlide } from 'swiper/react';
import { FreeMode, Mousewheel } from 'swiper/modules';
import 'swiper/css';
import 'swiper/css/free-mode';
import { customerColors } from './theme';

// C02·C04 최근 본 매장. 최근 검색어처럼 이 기기 브라우저에만 저장한다(서버·계정에 보내지 않음).
// 상세 API로 연 실제 등록 매장만 기록하고 데모 매장은 남기지 않는다. 이름·주소·사진은 본 시점의 값이다.
const RECENT_STORES_KEY = 'eatlog.customer.recentStores';
const RECENT_STORES_MAX = 10;
const CHANGE_EVENT = 'eatlog:recent-stores';

export type RecentStore = { id: string; name: string; address: string; image_url: string | null; viewed_at: number };

function readRecentStores(): RecentStore[] {
  try {
    const value = JSON.parse(window.localStorage.getItem(RECENT_STORES_KEY) || '[]');
    if (!Array.isArray(value)) return [];
    return value.filter((item): item is RecentStore => item && typeof item.id === 'string' && typeof item.name === 'string')
      .map((item) => ({ ...item, address: typeof item.address === 'string' ? item.address : '', image_url: typeof item.image_url === 'string' ? item.image_url : null }))
      .slice(0, RECENT_STORES_MAX);
  } catch { return []; }
}

function writeRecentStores(items: RecentStore[]) {
  try { window.localStorage.setItem(RECENT_STORES_KEY, JSON.stringify(items)); } catch { /* 저장 불가 환경은 무시 */ }
  window.dispatchEvent(new Event(CHANGE_EVENT));
}

/** 매장 상세를 열었을 때 호출한다. 같은 매장은 맨 앞으로 옮긴다. */
export function rememberRecentStore(store: Omit<RecentStore, 'viewed_at'>) {
  writeRecentStores([{ ...store, viewed_at: Date.now() }, ...readRecentStores().filter((item) => item.id !== store.id)].slice(0, RECENT_STORES_MAX));
}

export function useRecentStores() {
  const [items, setItems] = React.useState<RecentStore[]>(readRecentStores);
  React.useEffect(() => {
    const sync = () => setItems(readRecentStores());
    window.addEventListener(CHANGE_EVENT, sync);
    window.addEventListener('storage', sync);
    return () => { window.removeEventListener(CHANGE_EVENT, sync); window.removeEventListener('storage', sync); };
  }, []);
  const remove = React.useCallback((id: string) => writeRecentStores(readRecentStores().filter((item) => item.id !== id)), []);
  const clear = React.useCallback(() => writeRecentStores([]), []);
  return { items, remove, clear };
}

function RecentStoreCard({ store, editing, onOpen, onRemove }: { store: RecentStore; editing: boolean; onOpen: () => void; onRemove: () => void }) {
  const [failed, setFailed] = React.useState(false);
  const src = store.image_url && !failed ? `/api${store.image_url}` : null;
  // 편집 중에는 카드를 눌러도 상세로 가지 않고 지운다. 버튼 안에 버튼을 넣지 않으려고 삭제 버튼은 카드 위에 겹쳐 둔다.
  return <Box sx={{ position: 'relative', width: 104 }}>
    <ButtonBase onClick={editing ? onRemove : onOpen} aria-label={editing ? `${store.name} 최근 본 매장에서 삭제` : `${store.name} 상세 보기`} sx={{ display: 'block', width: 104, textAlign: 'left', borderRadius: '12px' }}>
      <Box sx={{ width: 104, height: 104, borderRadius: '12px', overflow: 'hidden', display: 'grid', placeItems: 'center', bgcolor: customerColors.selected, color: customerColors.navy, fontSize: 26, fontWeight: 800, opacity: editing ? 0.72 : 1, transition: 'opacity .15s' }}>
        {src ? <Box component="img" src={src} alt="" loading="lazy" decoding="async" onError={() => setFailed(true)} sx={{ display: 'block', width: '100%', height: '100%', objectFit: 'cover' }} /> : store.name.slice(0, 1)}
      </Box>
      <Typography noWrap sx={{ mt: 0.75, fontSize: 14, fontWeight: 700, letterSpacing: '-0.02em', color: customerColors.text }}>{store.name}</Typography>
      {store.address && <Typography noWrap sx={{ mt: 0.15, fontSize: 12, color: customerColors.disabledText }}>{store.address}</Typography>}
    </ButtonBase>
    {editing && <IconButton aria-hidden tabIndex={-1} onClick={onRemove}
      sx={{ position: 'absolute', top: 6, right: 6, width: 24, height: 24, p: 0, bgcolor: 'rgba(16,40,65,.72)', color: '#fff', '&&:hover': { bgcolor: customerColors.navy } }}>
      <svg width="12" height="12" viewBox="0 0 12 12" aria-hidden="true"><path d="M3 3l6 6M9 3l-6 6" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" /></svg>
    </IconButton>}
  </Box>;
}

// 끌어서 넘긴 뒤 손을 떼면 카드가 눌린 것으로 처리되는 것을 막는다(6px 넘게 움직이면 클릭 무시).
function useDragClickGuard() {
  const start = React.useRef<{ x: number; y: number } | null>(null);
  return React.useMemo(() => ({
    onPointerDownCapture: (event: React.PointerEvent) => { start.current = { x: event.clientX, y: event.clientY }; },
    onClickCapture: (event: React.MouseEvent) => {
      const from = start.current;
      if (event.detail === 0 || !from) return;
      if (Math.hypot(event.clientX - from.x, event.clientY - from.y) > 6) { event.stopPropagation(); event.preventDefault(); }
    },
  }), []);
}

export function RecentStores({ onStoreOpen }: { onStoreOpen: (id: string) => void }) {
  const { items, remove, clear } = useRecentStores();
  const dragGuard = useDragClickGuard();
  const [anchor, setAnchor] = React.useState<HTMLElement | null>(null);
  const [editing, setEditing] = React.useState(false);
  // 하나씩 지우다 모두 지우면 편집 상태도 끝낸다.
  React.useEffect(() => { if (!items.length) setEditing(false); }, [items.length]);
  if (!items.length) return null;
  return <Box component="section" aria-label="최근 본 매장" sx={{ mb: 2.5 }}>
    <Stack direction="row" alignItems="center" justifyContent="space-between" sx={{ mb: 1 }}>
      <Typography fontWeight={800} sx={{ fontSize: 15 }}>최근 본 매장</Typography>
      {/* 최근 검색어와 같은 방식: ⋯ 메뉴에서 개별 삭제(편집)·전체 삭제 */}
      {editing ? <ButtonBase onClick={() => setEditing(false)} sx={{ fontSize: 13, fontWeight: 700, color: customerColors.navy, px: 0.5 }}>완료</ButtonBase>
        : <IconButton size="small" aria-label="최근 본 매장 관리" onClick={(event) => setAnchor(event.currentTarget)} sx={{ width: 28, height: 28, color: customerColors.text, fontSize: 18, letterSpacing: '1px', '&&:hover': { bgcolor: 'transparent' } }}>⋯</IconButton>}
      <Menu disableScrollLock anchorEl={anchor} open={Boolean(anchor)} onClose={() => setAnchor(null)} anchorOrigin={{ vertical: 'bottom', horizontal: 'right' }} transformOrigin={{ vertical: 'top', horizontal: 'right' }} slotProps={{ paper: { sx: { borderRadius: 2, minWidth: 140, boxShadow: '0 6px 20px rgba(16,40,65,0.12)' } } }}>
        <MenuItem onClick={() => { setAnchor(null); setEditing(true); }} sx={{ fontSize: 14 }}>개별 삭제</MenuItem>
        <MenuItem onClick={() => { setAnchor(null); setEditing(false); clear(); }} sx={{ fontSize: 14, color: customerColors.error }}>전체 삭제</MenuItem>
      </Menu>
    </Stack>
    <Box {...dragGuard} sx={{ mx: -2 }}>
      <Swiper modules={[FreeMode, Mousewheel]} slidesPerView="auto" spaceBetween={10} freeMode mousewheel={{ forceToAxis: true }} grabCursor
        style={{ paddingLeft: 16, paddingRight: 16 }} aria-label="최근 본 매장 목록">
        {items.map((store) => <SwiperSlide key={store.id} style={{ width: 'auto' }}>
          <RecentStoreCard store={store} editing={editing} onOpen={() => onStoreOpen(store.id)} onRemove={() => remove(store.id)} />
        </SwiperSlide>)}
      </Swiper>
    </Box>
  </Box>;
}
