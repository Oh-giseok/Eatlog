import type { ReactNode } from 'react';
import { Box, Stack, Typography } from '@mui/material';

const paths = {
  register: 'M5 10V5a2 2 0 0 1 2-2h10a2 2 0 0 1 2 2v5m-11-3h8M5 18v3h14v-3M2 12a2 2 0 0 1 2-2h16a2 2 0 0 1 2 2v4a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2zm4 2h12',
  close: 'm5 5 14 14M19 5 5 19',
  phone: 'M8 2h8a2 2 0 0 1 2 2v16a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2zm3 17h2',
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

export function PosEmpty({ icon, title, detail, action, minHeight, large, roundIcon }: {
  icon: keyof typeof paths; title: string; detail?: string; action?: ReactNode; minHeight: number | string; large?: boolean; roundIcon?: boolean;
}) {
  return <Stack alignItems="center" justifyContent="center" gap={1} sx={{ minHeight, py: 1.5, px: 2, textAlign: 'center' }}>
    <Box sx={{ bgcolor: '#E9EFFC', color: '#5973A5', width: roundIcon ? 76 : large ? 150 : 96,
      height: roundIcon ? 76 : large ? 100 : 68, borderRadius: roundIcon ? '50%' : '56% 48% 47% 45%',
      display: 'grid', placeItems: 'center' }}><PosGlyph name={icon} size={large ? 85 : 46} /></Box>
    <Typography fontSize={large ? 23 : 19} fontWeight={900}>{title}</Typography>
    {detail && <Typography color="text.secondary" sx={{ maxWidth: 340 }}>{detail}</Typography>}
    {action && <Box sx={{ mt: 1 }}>{action}</Box>}
  </Stack>;
}
