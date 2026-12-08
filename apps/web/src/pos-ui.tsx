import type { ReactNode } from 'react';
import { Box, Stack, Typography } from '@mui/material';

const paths = {
  people: 'M16 8a4 4 0 1 0-8 0 4 4 0 0 0 8 0ZM5 21v-2a5 5 0 0 1 5-5h4a5 5 0 0 1 5 5v2M4 7a3 3 0 0 0 0 6m16-6a3 3 0 0 1 0 6M1 20v-2a4 4 0 0 1 3-4m19 6v-2a4 4 0 0 0-3-4',
  refresh: 'M20 4v5h-5M4 20v-5h5M4 9a8 8 0 0 1 14-3l2 3M20 15a8 8 0 0 1-14 3l-2-3',
  calendar: 'M3 5h18v16H3zM7 2v6m10-6v6M3 10h18',
  register: 'M5 10V5a2 2 0 0 1 2-2h10a2 2 0 0 1 2 2v5m-11-3h8M5 18v3h14v-3M2 12a2 2 0 0 1 2-2h16a2 2 0 0 1 2 2v4a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2zm4 2h12',
  close: 'm5 5 14 14M19 5 5 19',
  table: 'M6 9h12v2H6zM8 11v9m8-9v9M2 8l1 7h4m-4 0-1 5m4-5 1 5M22 8l-1 7h-4m4 0 1 5m-4-5-1 5',
  tray: 'M2 18h20v2H2zm2 0a8 8 0 1 1 16 0M10.5 9a1.5 1.5 0 1 1 3 0M7 15a6 6 0 0 1 3-3',
  card: 'M2 8h20v12H2zm0 4h20m-16 4h4m-4-8V4h14v4',
  clip: 'M8 5H5v16h14V5h-3M9 4a3 3 0 0 1 6 0v2H9zm0 7h6m-6 4h6',
  cart: 'M2 3h3l2 12h12l3-9H6m3 14h.01m9 0h.01',
  menu: 'M4 3v5a3 3 0 0 0 6 0V3M7 3v18m10-18c-3 2-3 7-3 10h5m0-10v18',
  expand: 'M9 3H3v6m12-6h6v6M3 15v6h6m12-6v6h-6',
};

export function PosGlyph({ name, size = 24 }: { name: keyof typeof paths; size?: number }) {
  return <svg aria-hidden="true" width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.65" strokeLinecap="round" strokeLinejoin="round"><path d={paths[name]} /></svg>;
}

export function PosEmpty({ icon, title, detail, action, minHeight, large }: {
  icon: keyof typeof paths; title: string; detail?: string; action?: ReactNode; minHeight: number | string; large?: boolean;
}) {
  return <Stack alignItems="center" justifyContent="center" gap={1} sx={{ minHeight, py: 1.5, px: 2, textAlign: 'center' }}>
    <Box sx={{ bgcolor: '#E9EFFC', color: '#5973A5', width: large ? 150 : 96, height: large ? 100 : 68, borderRadius: '56% 48% 47% 45%', display: 'grid', placeItems: 'center' }}><PosGlyph name={icon} size={large ? 85 : 46} /></Box>
    <Typography fontSize={large ? 23 : 19} fontWeight={900}>{title}</Typography>
    {detail && <Typography color="text.secondary" sx={{ maxWidth: 340 }}>{detail}</Typography>}
    {action && <Box sx={{ mt: 1 }}>{action}</Box>}
  </Stack>;
}
