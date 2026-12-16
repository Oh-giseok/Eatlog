import Box, { type BoxProps } from '@mui/material/Box';

// 들어가기·더보기 화살표. 글자(›)는 글꼴마다 굵기와 높이가 달라 옆 글자와 어긋나므로 이 아이콘을 쓴다.
// 색은 부모 글자색(currentColor)을 따른다.
export function ChevronIcon({ size = 14, sx, ...props }: { size?: number } & Omit<BoxProps<'svg'>, 'component'>) {
  return <Box component="svg" aria-hidden viewBox="0 0 16 16" {...props}
    sx={{ width: size, height: size, display: 'inline-block', verticalAlign: 'middle', flexShrink: 0, ...sx }}>
    <path d="M6 3.5 10.5 8 6 12.5" fill="none" stroke="currentColor" strokeWidth={1.6} strokeLinecap="round" strokeLinejoin="round" />
  </Box>;
}
