import { useState, type ReactNode } from 'react';
import { Alert, IconButton, Stack, type AlertProps } from '@mui/material';

export function CrmNoticeBanner({ noticeId, closeText = '안내 배너 닫기', action, children, ...props }: Omit<AlertProps, 'onClose'> & {
  noticeId: string; action?: ReactNode;
}) {
  const key = `eatlog:crm:notice:${noticeId}`;
  const [dismissed, setDismissed] = useState(() => {
    try { return localStorage.getItem(key) === '1'; }
    catch { return false; }
  });

  if (dismissed) return action ? <Stack direction="row" justifyContent="flex-end">{action}</Stack> : null;

  const dismiss = () => {
    setDismissed(true);
    try { localStorage.setItem(key, '1'); } catch { /* Closing still works on this screen. */ }
  };

  return <Alert {...props} action={action ? <Stack direction="row" gap={.5} alignItems="center">
    {action}
    <IconButton size="small" color="inherit" aria-label={closeText} onClick={dismiss}>×</IconButton>
  </Stack> : undefined} onClose={action ? undefined : dismiss} closeText={closeText}>{children}</Alert>;
}
