import { Box, Paper, Typography } from '@mui/material';
import { customerColors } from './theme';

type CustomerEmptyStateProps = {
  title: string;
  description: string;
  icon?: 'history' | 'calendar';
};

export function CustomerEmptyState({ title, description, icon = 'history' }: CustomerEmptyStateProps) {
  return <Paper variant="outlined" role="status" sx={{ minHeight: 190, px: 2.5, py: 3, display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', borderRadius: 2.5, textAlign: 'center' }}>
    <Box sx={{ width: 48, height: 48, mb: 1.25, display: 'grid', placeItems: 'center', borderRadius: 2, bgcolor: customerColors.secondaryBackground, color: customerColors.navy }}>
      {icon === 'history'
        ? <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M3 12a9 9 0 1 0 2.7-6.4L3 8"/><path d="M3 3v5h5M12 7v5l3 2"/></svg>
        : <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><rect x="3.5" y="5" width="17" height="16" rx="2"/><path d="M7.5 3v4M16.5 3v4M3.5 9.5h17"/></svg>}
    </Box>
    <Typography fontWeight={800}>{title}</Typography>
    <Typography variant="body2" color="text.secondary" sx={{ mt: 0.5 }}>{description}</Typography>
  </Paper>;
}
