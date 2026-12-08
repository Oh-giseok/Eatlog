import { useId, type ReactNode } from 'react';
import { Dialog, DialogActions, DialogContent, DialogTitle } from '@mui/material';
import './site-message.css';

type MessageTone = 'notice' | 'success' | 'error' | 'delete';
const shapes: Record<MessageTone, string> = {
  notice: 'M12 5v8m0 4h.01', success: 'm5 12 5 5 9-10', error: 'm6 6 12 12M18 6 6 18',
  delete: 'M4 6h16M9 6V3h6v3M6 6l1 15h10l1-15M10 10v7m4-7v7',
};

export function MessageDialog({ open, tone, title, description, onClose, children }: {
  open: boolean; tone: MessageTone; title: ReactNode; description: ReactNode;
  onClose: () => void; children: ReactNode;
}) {
  const id = useId();
  return <Dialog open={open} onClose={onClose} fullWidth maxWidth="xs" aria-labelledby={id} aria-describedby={`${id}-details`}
    PaperProps={{ className: 'site-message-dialog', 'data-tone': tone } as React.ComponentProps<typeof Dialog>['PaperProps']}>
    <span className="site-message-symbol" aria-hidden="true">
      <svg width="25" height="25" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><path d={shapes[tone]} /></svg>
    </span>
    <DialogTitle id={id} component="h1">{title}</DialogTitle>
    <DialogContent id={`${id}-details`}>{description}</DialogContent>
    <DialogActions>{children}</DialogActions>
  </Dialog>;
}
