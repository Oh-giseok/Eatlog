import type { ReactNode } from 'react';
import { Box, Card, CardContent, Divider, Stack, Typography } from '@mui/material';
import { CrmEmptyState } from './crm-page-ui';
import { settingsColors } from './crm-settings-theme';

const paths = {
  sparkle: 'm12 3 2.5 6.5L21 12l-6.5 2.5L12 21l-2.5-6.5L3 12l6.5-2.5Z',
  database: 'M4 6a8 3 0 1 0 16 0 8 3 0 1 0-16 0Zm0 0v12c0 4 16 4 16 0V6M4 12c0 4 16 4 16 0',
  target: 'M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18Zm0 5a4 4 0 1 0 0 8 4 4 0 0 0 0-8Z',
  bulb: 'M9 17c0-3-4-4-4-9a7 7 0 0 1 14 0c0 5-4 6-4 9Zm0 3h6m-5 2h4',
  people: 'M16 8a4 4 0 1 0-8 0 4 4 0 0 0 8 0ZM5 21v-2a5 5 0 0 1 5-5h4a5 5 0 0 1 5 5v2M4 7a3 3 0 0 0 0 6m16-6a3 3 0 0 1 0 6M1 20v-2a4 4 0 0 1 3-4m19 6v-2a4 4 0 0 0-3-4',
  refresh: 'M20 4v5h-5M4 20v-5h5M4 9a8 8 0 0 1 14-3l2 3M20 15a8 8 0 0 1-14 3l-2-3',
  calendar: 'M3 5h18v16H3zM7 2v6m10-6v6M3 10h18',
  download: 'M12 2v13m-5-5 5 5 5-5M3 16v5h18v-5',
  ticket: 'M3 5h18v5a2 2 0 0 0 0 4v5H3v-5a2 2 0 0 0 0-4zm6 2v2m0 2v2m0 2v2',
  event: 'm3 21 5-14 9 9-14 5ZM12 4V2m6 5 3-3m-2 8 3-1M6 13l5 5',
  message: 'M3 4h18v13H9l-5 4v-4H3zM7 10h1m3 0h1m3 0h1',
  note: 'M5 3h14v6M5 3v18h7m-4-13h7m-7 4h5m1 6 5-5 2 2-5 5h-2z',
  chart: 'M3 14h4v7H3zm7-5h4v12h-4zm7-6h4v18h-4z',
  support: 'M4 13v-2a8 8 0 0 1 16 0v2M2 13h4v5H2zm16 0h4v5h-4zm2 5v2h-6',
  check: 'M3 5h18v16H3zM7 2v5m10-5v5M8 13l3 3 5-5',
  bot: 'M5 9h14a2 2 0 0 1 2 2v7a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-7a2 2 0 0 1 2-2Zm7 0V5m0-3a1.5 1.5 0 1 0 0 3 1.5 1.5 0 1 0 0-3ZM7 14h2m6 0h2M2 13H0m24 0h-2',
  send: 'm3 4 18 8-18 8 4-8zm4 8h14',
  filter: 'M3 4h18l-7 8v7l-4 2v-9z',
};
export type CrmGlyphName = keyof typeof paths;

export function CrmGlyph({ name, size = 22 }: { name: CrmGlyphName; size?: number }) {
  return <svg aria-hidden width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round"><path d={paths[name]} /></svg>;
}

export function CrmMetricCards({ items }: { items: { label: string; value: string | number; detail: string; icon: CrmGlyphName }[] }) {
  return <Box sx={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(min(100%, 210px), 1fr))', gap: 1.5 }}>
    {items.map(({ label, value, detail, icon }) => <Card component="article" key={label} sx={{ minHeight: 112, p: 2 }}>
      <Stack direction="row" gap={2} alignItems="flex-start">
        <Box sx={{ bgcolor: settingsColors.icon, borderRadius: 2, p: 1.25, display: 'grid', flexShrink: 0 }}><CrmGlyph name={icon} size={29} /></Box>
        <Box><Typography component="h2" fontWeight={800}>{label}</Typography><Typography fontSize={27} fontWeight={900}>{value}</Typography><Typography variant="body2" color="text.secondary">{detail}</Typography></Box>
      </Stack>
    </Card>)}
  </Box>;
}

export function CrmReviewCard({ title, description, children, stretch }: { title: string; description?: string; children: ReactNode; stretch?: boolean }) {
  return <Card component="article" sx={{ minWidth: 0, ...(stretch && { display: 'flex' }) }}>
    <CardContent sx={{ minWidth: 0, width: '100%', display: 'flex', flexDirection: 'column', gap: 1.5, p: 2, '&:last-child': { pb: 2 } }}>
      <Box><Typography component="h2" variant="h6" fontWeight={900}>{title}</Typography>{description && <Typography variant="body2" color="text.secondary">{description}</Typography>}</Box>
      <Divider />
      {children}
    </CardContent>
  </Card>;
}

export function CrmReviewEmpty({ title, detail, icon, children, height = 155 }: { title: string; detail?: string; icon: CrmGlyphName; children?: ReactNode; height?: number }) {
  const large = height >= 290;
  return <Box sx={{ minHeight: height, flex: 1, display: 'grid', alignItems: 'center', px: 1,
    '& [aria-hidden="true"]:has(> svg)': { width: large ? 96 : 64, height: large ? 96 : 64 } }}>
    <CrmEmptyState title={title} detail={detail} icon={<CrmGlyph name={icon} size={large ? 52 : 34} />}>{children}</CrmEmptyState>
  </Box>;
}

export const crmReviewColumns = { display: 'grid', gridTemplateColumns: { xs: 'minmax(0,1fr)', lg: 'minmax(0, 3fr) minmax(0, 2fr)' }, gap: 2 };
