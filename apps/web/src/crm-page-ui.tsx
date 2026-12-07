import type { ReactNode } from 'react';
import { Box, InputAdornment, Stack, Typography } from '@mui/material';
import { settingsColors } from './crm-settings-theme';

export const crmPagePadding = { xs: 2, md: 3 };
export const crmFilterStyle = { p: 1.5, border: 1, borderColor: 'divider', borderRadius: 2, bgcolor: '#fff' };
export const crmTabStyle = {
  minHeight: 44,
  '& .MuiTab-root': { minHeight: 44, px: { xs: 1.5, sm: 3 }, fontSize: 16, fontWeight: 800, borderRadius: 2, bgcolor: 'white', textTransform: 'none' },
  '& .MuiTab-root.Mui-selected': { bgcolor: settingsColors.navy, color: 'white' },
  '& .MuiTabs-indicator': { display: 'none' },
};

export const crmSearchAdornment = {
  startAdornment: <InputAdornment position="start"><svg aria-hidden width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round"><circle cx="10.5" cy="10.5" r="6.5" /><path d="m16 16 4 4" /></svg></InputAdornment>,
};

export function CrmPageHeading({ title, description, children }: { title: string; description: string; children?: ReactNode }) {
  return <Stack direction={{ xs: 'column', lg: 'row' }} justifyContent="space-between" alignItems={{ lg: 'center' }} gap={1.5}>
    <Box>
      <Typography component="h1" variant="h4" fontWeight={900}>{title}</Typography>
      <Typography color="text.secondary">{description}</Typography>
    </Box>
    {children}
  </Stack>;
}

export function CrmEmptyState({ title, detail, icon, children }: { title: string; detail?: string; icon?: ReactNode; children?: ReactNode }) {
  return <Stack alignItems="center" justifyContent="center" spacing={1.25} sx={{ textAlign: 'center', py: 2 }}>
    <Box aria-hidden sx={{ bgcolor: settingsColors.icon, color: settingsColors.navy, borderRadius: '50%', width: 64, height: 64, display: 'grid', placeItems: 'center' }}>
      {icon ?? <svg width="30" height="30" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round"><path d="M5 3h14v18H5zM8 8h8m-8 4h8m-8 4h5" /></svg>}
    </Box>
    <Typography variant="h6" fontWeight={900}>{title}</Typography>
    {detail && <Typography variant="body2" color="text.secondary">{detail}</Typography>}
    {children}
  </Stack>;
}
