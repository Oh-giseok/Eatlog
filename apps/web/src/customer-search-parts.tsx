import React from 'react';
import { Box, ButtonBase, IconButton, Menu, MenuItem, Stack, Typography } from '@mui/material';
import { Swiper, SwiperSlide } from 'swiper/react';
import type { Swiper as SwiperInstance } from 'swiper';
import { FreeMode, Mousewheel } from 'swiper/modules';
import 'swiper/css';
import 'swiper/css/free-mode';
import { customerColors } from './theme';
import { kakaoFoodImage } from './kakao-food-image';
import { ChevronIcon } from './chevron-icon';

// 최근 검색어는 이 기기 브라우저에만 저장한다(서버·계정에 보내지 않음).
const RECENT_KEY = 'eatlog.customer.recentSearches';
const RECENT_MAX = 10;

function readRecent(): string[] {
  try {
    const value = JSON.parse(window.localStorage.getItem(RECENT_KEY) || '[]');
    return Array.isArray(value) ? value.filter((item): item is string => typeof item === 'string').slice(0, RECENT_MAX) : [];
  } catch { return []; }
}

export function useRecentSearches() {
  const [items, setItems] = React.useState<string[]>(readRecent);
  const save = React.useCallback((next: string[]) => {
    try { window.localStorage.setItem(RECENT_KEY, JSON.stringify(next)); } catch { /* 저장 불가 환경은 무시 */ }
    return next;
  }, []);
  const add = React.useCallback((term: string) => {
    const value = term.trim();
    if (!value) return;
    setItems((current) => save([value, ...current.filter((item) => item !== value)].slice(0, RECENT_MAX)));
  }, [save]);
  const remove = React.useCallback((term: string) => setItems((current) => save(current.filter((item) => item !== term))), [save]);
  const clear = React.useCallback(() => setItems(save([])), [save]);
  return { items, add, remove, clear };
}

export function RecentSearches({ items, onSelect, onRemove, onClear }: {
  items: string[]; onSelect: (term: string) => void; onRemove: (term: string) => void; onClear: () => void;
}) {
  const [anchor, setAnchor] = React.useState<HTMLElement | null>(null);
  const [editing, setEditing] = React.useState(false);
  const swiper = React.useRef<SwiperInstance | null>(null);
  // 칩이 슬라이드 안쪽에서 늘거나 줄면 Swiper가 감지하지 못하므로 직접 다시 재게 한다.
  React.useEffect(() => { swiper.current?.update(); }, [items, editing]);
  if (!items.length) return null;
  // 5개 이상이면 두 줄(앞 절반 윗줄, 나머지 아랫줄). 두 줄을 한 슬라이드로 묶어 같이 넘기고, 칩은 각자 글자 길이만큼의 폭을 갖는다.
  const half = Math.ceil(items.length / 2);
  const rows = items.length > 4 ? [items.slice(0, half), items.slice(half)] : [items];
  const chip = (term: string) => <Stack key={term} role="listitem" direction="row" alignItems="center" sx={{ flexShrink: 0, height: 36, pl: 1.75, pr: editing ? 0.5 : 1.75, borderRadius: 99, border: `1px solid ${customerColors.border}`, bgcolor: '#fff' }}>
    <ButtonBase onClick={() => (editing ? onRemove(term) : onSelect(term))} sx={{ fontSize: 14, color: customerColors.text, whiteSpace: 'nowrap', height: '100%' }}>{term}</ButtonBase>
    {editing && <IconButton size="small" aria-label={`${term} 삭제`} onClick={() => onRemove(term)} sx={{ ml: 0.25, width: 24, height: 24, fontSize: 15, color: customerColors.secondaryText, '&&:hover': { bgcolor: 'transparent' } }}>×</IconButton>}
  </Stack>;
  return <Box sx={{ mb: 2.5 }}>
    <Stack direction="row" alignItems="center" justifyContent="space-between" sx={{ mb: 1 }}>
      <Typography fontWeight={800} sx={{ fontSize: 15 }}>최근 검색어</Typography>
      {editing ? <ButtonBase onClick={() => setEditing(false)} sx={{ fontSize: 13, fontWeight: 700, color: customerColors.navy, px: 0.5 }}>완료</ButtonBase>
        : <IconButton size="small" aria-label="최근 검색어 관리" onClick={(event) => setAnchor(event.currentTarget)} sx={{ width: 28, height: 28, color: customerColors.text, fontSize: 18, letterSpacing: '1px', '&&:hover': { bgcolor: 'transparent' } }}>⋯</IconButton>}
      {/* disableScrollLock: 열 때 스크롤을 잠그면 PC에서 스크롤바가 사라져 가운데 고정된 헤더·하단 메뉴가 옆으로 밀린다. */}
      <Menu disableScrollLock anchorEl={anchor} open={Boolean(anchor)} onClose={() => setAnchor(null)} anchorOrigin={{ vertical: 'bottom', horizontal: 'right' }} transformOrigin={{ vertical: 'top', horizontal: 'right' }} slotProps={{ paper: { sx: { borderRadius: 2, minWidth: 140, boxShadow: '0 6px 20px rgba(16,40,65,0.12)' } } }}>
        <MenuItem onClick={() => { setAnchor(null); setEditing(true); }} sx={{ fontSize: 14 }}>개별 삭제</MenuItem>
        <MenuItem onClick={() => { setAnchor(null); setEditing(false); onClear(); }} sx={{ fontSize: 14, color: customerColors.error }}>전체 삭제</MenuItem>
      </Menu>
    </Stack>
    <Box sx={{ mx: -2 }}>
      <Swiper onSwiper={(instance) => { swiper.current = instance; }} modules={[FreeMode, Mousewheel]} slidesPerView="auto" freeMode mousewheel={{ forceToAxis: true }} observer observeParents grabCursor
        style={{ paddingLeft: 16, paddingRight: 16 }} aria-label="최근 검색어 목록" role="list">
        <SwiperSlide style={{ width: 'max-content' }}>
          <Stack gap={1}>{rows.map((row, index) => <Stack key={index} direction="row" gap={1}>{row.map(chip)}</Stack>)}</Stack>
        </SwiperSlide>
      </Swiper>
    </Box>
  </Box>;
}

export type SearchPlace = { id: string; name: string; address: string; source: 'eatlog' | 'kakao'; category: string | null; place_url: string | null; thumbnail_url?: string | null };

// 음식 종류 표시: EatLog는 분류명 그대로(예: 한식), 카카오는 '음식점 > 한식 > 육류,고기 > 갈비'에서 '음식점'을 빼고 큰 분류·마지막 분류만(한식 · 갈비).
// 검색·지역 목록에 음식 분류가 없으면 이 줄을 생략한다.
const foodTypeOf = (category: string | null) => {
  const parts = (category ?? '').split('>').map((part) => part.trim()).filter(Boolean).filter((part) => part !== '음식점');
  return parts.length > 1 ? `${parts[0]} · ${parts[parts.length - 1]}` : parts.join('');
};

export function SearchPlaceCard({ place, onOpen }: { place: SearchPlace; onOpen: () => void }) {
  const eatlog = place.source === 'eatlog';
  const src = eatlog
    ? (place.thumbnail_url ? `/api${place.thumbnail_url}` : null)
    : kakaoFoodImage(place.id, place.name, place.category);
  const [failed, setFailed] = React.useState<string | null>(null);
  const showPhoto = src !== null && src !== failed;
  const content = <Stack direction="row" alignItems="center" gap={1.5} sx={{ width: '100%', textAlign: 'left' }}>
    <Box sx={{ width: 64, height: 64, flexShrink: 0, borderRadius: '10px', display: 'grid', placeItems: 'center', overflow: 'hidden', bgcolor: eatlog ? customerColors.selected : customerColors.secondaryBackground, color: eatlog ? customerColors.navy : customerColors.secondaryText, fontSize: 22, fontWeight: 800 }}>
      {showPhoto ? <Box component="img" decoding="async" loading="lazy" src={src} alt="" onError={() => setFailed(src)}
        sx={{ display: 'block', width: '100%', height: '100%', objectFit: 'cover' }} /> : place.name.slice(0, 1)}
    </Box>
    <Box sx={{ flex: 1, minWidth: 0 }}>
      <Stack direction="row" alignItems="center" gap={0.75}>
        <Typography fontWeight={800} noWrap sx={{ fontSize: 16, letterSpacing: '-0.02em', minWidth: 0 }}>{place.name}</Typography>
        <Box component="span" sx={{ flexShrink: 0, px: 0.75, py: '1px', borderRadius: 1, fontSize: 11, fontWeight: 700, bgcolor: eatlog ? customerColors.successBackground : customerColors.secondaryBackground, color: eatlog ? customerColors.success : customerColors.secondaryText }}>{eatlog ? 'EatLog' : '카카오맵 ↗'}</Box>
      </Stack>
      {foodTypeOf(place.category) && <Typography noWrap sx={{ mt: 0.35, fontSize: 13, color: customerColors.secondaryText }}>{foodTypeOf(place.category)}</Typography>}
      <Typography noWrap sx={{ mt: 0.25, fontSize: 12, color: customerColors.disabledText }}>{place.address}</Typography>
    </Box>
    <ChevronIcon size={16} sx={{ color: customerColors.disabledText }} />
  </Stack>;
  const sx = { display: 'flex', width: '100%', py: 1.5, borderBottom: `1px solid ${customerColors.border}` };
  if (eatlog) return <ButtonBase onClick={onOpen} aria-label={`${place.name} 상세 보기`} sx={sx}>{content}</ButtonBase>;
  return <ButtonBase component="a" href={place.place_url || undefined} target="_blank" rel="noopener noreferrer" disabled={!place.place_url} aria-label={`${place.name} 카카오맵에서 보기`} sx={sx}>{content}</ButtonBase>;
}
