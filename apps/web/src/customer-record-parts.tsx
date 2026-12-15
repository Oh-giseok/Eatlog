import React from 'react';
import { Box, Button, ButtonBase, Stack, Typography } from '@mui/material';
import { customerColors } from './theme';

// 예약·웨이팅 내역과 이용 기록이 함께 쓰는 목록 부품.
// 검색 결과 목록(첫 글자 타일 + 매장명 + 보조 줄 + 구분선)과 마이페이지 그룹 제목 스타일을 맞춘다.

export type RecordTone = { label: string; bg: string; fg: string };

export function RecordSection({ title, count, children }: { title: string; count?: number; children: React.ReactNode }) {
  return <Box component="section" sx={{ mt: 2.5, '&:first-of-type': { mt: 0.5 } }}>
    <Stack direction="row" alignItems="center" gap={0.75} sx={{ px: 0.5, mb: 0.5 }}>
      <Typography component="h2" sx={{ fontSize: 13, fontWeight: 700, color: customerColors.secondaryText }}>{title}</Typography>
      {count !== undefined && <Typography component="span" sx={{ fontSize: 13, fontWeight: 800, color: customerColors.navy }}>{count}</Typography>}
    </Stack>
    <Box sx={{ borderTop: `1px solid ${customerColors.border}` }}>{children}</Box>
  </Box>;
}

export function RecordStatus({ tone }: { tone: RecordTone }) {
  // 글자를 배지 가운데(가로·세로)에 두고, 상태마다 글자 수가 달라도 너비가 들쭉날쭉하지 않게 최소 너비를 준다.
  return <Box component="span" sx={{ flexShrink: 0, display: 'inline-flex', alignItems: 'center', justifyContent: 'center', minWidth: 58, height: 22, px: 0.75, borderRadius: 1, fontSize: 12, fontWeight: 700, lineHeight: 1, textAlign: 'center', whiteSpace: 'nowrap', bgcolor: tone.bg, color: tone.fg }}>{tone.label}</Box>;
}

export function RecordRow({ name, meta, status, trailing, trailingSpace = 9, badge, tile, onOpen, children }: { name: string; meta: React.ReactNode; status?: RecordTone; trailing?: React.ReactNode; trailingSpace?: number; badge?: React.ReactNode; tile?: React.ReactNode; onOpen?: () => void; children?: React.ReactNode }) {
  const body = <>
    {tile ?? <Box aria-hidden sx={{ width: 52, height: 52, flexShrink: 0, borderRadius: '10px', display: 'grid', placeItems: 'center', fontSize: 20, fontWeight: 800,
      bgcolor: customerColors.selected, color: customerColors.navy }}>{name.slice(0, 1)}</Box>}
    <Box sx={{ flex: 1, minWidth: 0 }}>
      <Stack direction="row" alignItems="center" gap={0.75} sx={{ minWidth: 0, minHeight: 26, pr: trailing || status ? trailingSpace : 0 }}>
        <Typography noWrap sx={{ minWidth: 0, fontSize: 16, fontWeight: 800, letterSpacing: '-0.02em', color: customerColors.text }}>{name}</Typography>
        {badge}
      </Stack>
      <Typography sx={{ mt: 0.35, fontSize: 13, color: customerColors.secondaryText }}>{meta}</Typography>
    </Box>
  </>;
  const area = { flex: 1, minWidth: 0, display: 'flex', alignItems: 'flex-start', gap: 1.5, textAlign: 'left' } as const;
  // 취소 버튼·상태 태그는 오른쪽 위에 겹쳐 두어, 날짜·인원 줄이 버튼 폭만큼 좁아져 줄바꿈되지 않게 한다.
  return <Box sx={{ position: 'relative', py: 1.75, borderBottom: `1px solid ${customerColors.border}`, '&:last-child': { borderBottom: 0 } }}>
    <Stack direction="row" alignItems="flex-start" gap={1}>
      {onOpen
        ? <ButtonBase onClick={onOpen} aria-label={`${name} 매장 보기`} sx={{ ...area, justifyContent: 'flex-start', borderRadius: 1.5, '&&:hover': { bgcolor: 'transparent' } }}>{body}</ButtonBase>
        : <Box sx={area}>{body}</Box>}
      {(trailing || status) && <Box sx={{ position: 'absolute', top: 14, right: 0, minHeight: 26, display: 'flex', alignItems: 'center' }}>{trailing ?? (status && <RecordStatus tone={status} />)}</Box>}
    </Stack>
    {children && <Box sx={{ pl: '64px' }}>{children}</Box>}
  </Box>;
}

// 행 오른쪽 위의 작은 취소 버튼(예약 취소·웨이팅 취소).
export function RecordCancelButton({ label, busy, disabled, onClick }: { label: string; busy?: boolean; disabled?: boolean; onClick: () => void }) {
  return <ButtonBase disabled={disabled} onClick={onClick} sx={{ flexShrink: 0, px: 1, py: '3px', borderRadius: 1, border: `1px solid ${customerColors.border}`, fontSize: 12, fontWeight: 700, lineHeight: 1.4,
    color: customerColors.secondaryText, '&&:hover': { bgcolor: customerColors.secondaryBackground }, '&.Mui-disabled': { opacity: 0.5 } }}>{busy ? '취소 중…' : label}</ButtonBase>;
}

// 행 안의 작은 보조 버튼(예약 취소, 리뷰 쓰기 등).
export function RecordAction({ children, onClick, disabled, danger }: { children: React.ReactNode; onClick: () => void; disabled?: boolean; danger?: boolean }) {
  return <Button size="small" variant="outlined" disabled={disabled} onClick={onClick}
    sx={{ minHeight: 32, px: 1.5, minWidth: 0, whiteSpace: 'nowrap', borderRadius: 2, fontSize: 13, fontWeight: 700, borderColor: customerColors.border, color: danger ? customerColors.error : customerColors.navy,
      '&&:hover, &&:active': { bgcolor: 'transparent', borderColor: danger ? customerColors.error : customerColors.navy } }}>{children}</Button>;
}

// 예약일까지 남은 날짜(기기 시간대 기준 달력 날짜 차이).
export const dDayLabel = (value: string) => {
  const target = new Date(value); const today = new Date();
  const days = Math.round((new Date(target.getFullYear(), target.getMonth(), target.getDate()).getTime() - new Date(today.getFullYear(), today.getMonth(), today.getDate()).getTime()) / 86400000);
  return days <= 0 ? '오늘' : days === 1 ? '내일' : `D-${days}`;
};
// 예정된 예약의 D-day는 일시 줄 앞에 굵은 글씨로 둔다. 오늘·내일은 주황색.
export function DDayText({ value }: { value: string }) {
  const label = dDayLabel(value);
  const soon = label === '오늘' || label === '내일';
  return <Box component="span" sx={{ fontWeight: 800, color: soon ? '#E8590C' : customerColors.navy }}>{label}</Box>;
}
export const formatShortDateTime = (value: string) => new Date(value).toLocaleString('ko-KR', { month: 'numeric', day: 'numeric', weekday: 'short', hour: 'numeric', minute: '2-digit' });
