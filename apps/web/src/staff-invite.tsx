import React from 'react';
import { Alert, Button, Dialog, DialogActions, DialogContent, DialogTitle, Stack, Typography } from '@mui/material';
import { bookingRequest } from './crm-booking-data';

type Preview = { store_id: string; store_name: string; role_code: string; permissions: Record<string, boolean>; expires_at: string; already_active: boolean };
const roleName: Record<string, string> = { hall: '홀', kitchen: '주방', manager: '매니저', finance: '재무' };

export function StaffInvite({ token, onClose, onAccepted }: { token: string; onClose: () => void; onAccepted: (storeId: string) => Promise<void> }) {
  const [preview, setPreview] = React.useState<Preview>();
  const [error, setError] = React.useState('');
  const [busy, setBusy] = React.useState(false);
  React.useEffect(() => {
    let active = true;
    void bookingRequest<Preview>('/staff/invitations/preview', { method: 'POST', body: JSON.stringify({ token }) })
      .then(value => { if (active) setPreview(value); })
      .catch(cause => { if (active) setError(cause instanceof Error ? cause.message : '초대를 확인할 수 없습니다.'); });
    return () => { active = false; };
  }, [token]);
  const accept = async () => {
    setBusy(true); setError('');
    try {
      const result = await bookingRequest<{ store_id: string }>('/staff/invitations/accept', { method: 'POST', body: JSON.stringify({ token }) });
      onClose();
      await onAccepted(result.store_id);
    } catch (cause) { setError(cause instanceof Error ? cause.message : '초대를 수락하지 못했습니다.'); }
    finally { setBusy(false); }
  };
  return <Dialog open onClose={onClose} maxWidth="xs" fullWidth><DialogTitle>매장 직원 초대</DialogTitle><DialogContent><Stack gap={1.5} sx={{ pt: 1 }}>
    {preview ? <><Typography fontWeight={800}>{preview.store_name}</Typography><Typography>역할: {roleName[preview.role_code] || preview.role_code}</Typography><Typography variant="body2">만료: {new Date(preview.expires_at).toLocaleString('ko-KR')}</Typography><Typography variant="body2">허용 업무: {Object.keys(preview.permissions).filter(key => preview.permissions[key]).join(', ') || '별도 업무 권한 없음'}</Typography>{preview.already_active && <Alert severity="warning">이미 이 매장 직원입니다.</Alert>}</> : !error && <Typography>초대 내용을 확인하고 있습니다…</Typography>}
    {error && <Alert severity="error">{error}</Alert>}
  </Stack></DialogContent><DialogActions><Button onClick={onClose}>닫기</Button><Button variant="contained" disabled={!preview || preview.already_active || busy} onClick={() => void accept()}>초대 수락</Button></DialogActions></Dialog>;
}
