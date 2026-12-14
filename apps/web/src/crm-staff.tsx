import React from 'react';
import { Alert, Box, Button, Card, CardContent, Checkbox, Chip, FormControlLabel, MenuItem, Stack, TextField, Typography } from '@mui/material';
import { bookingRequest } from './crm-booking-data';

type Role = 'hall' | 'kitchen' | 'manager' | 'finance';
type Access = { role_code: Role; permissions: string[] };
type Staff = { id: string; account_id: string; display_name: string; role_code: string; permissions: Record<string, boolean>; status: string; ended_at: string | null };
type Invitation = { id: string; role_code: Role; permissions: Record<string, boolean>; status: string; expires_at: string };
type StaffList = { staff: Staff[]; invitations: Invitation[] };

const roles: { code: Role; label: string }[] = [
  { code: 'hall', label: '홀' }, { code: 'kitchen', label: '주방' },
  { code: 'manager', label: '매니저' }, { code: 'finance', label: '재무' },
];
const permissions = [
  ['stores.settings.read', '매장 설정 조회'], ['stores.settings.manage', '매장 설정 변경'],
  ['reservations.manage', '예약·웨이팅 관리'], ['seating.manage', '좌석·입퇴장 관리'],
  ['pos.manage', 'POS 주문·결제·환불'], ['visits.read', '방문 기록 조회'],
  ['crm.customers.read', 'CRM 고객 조회'], ['crm.notes.read', 'CRM 메모 조회'],
  ['crm.notes.write', 'CRM 메모 작성·수정'], ['crm.memberships.write', '멤버십 관리'],
  ['crm.campaigns.write', '이벤트·쿠폰 관리'], ['complaints.read', '불편 접수 조회'],
  ['complaints.manage', '불편 접수 처리'], ['reviews.read', '리뷰 조회'],
  ['reviews.manage', '리뷰 답변 관리'], ['reports.read', '분석 리포트 조회'],
] as const;
const label = (code: string) => roles.find(role => role.code === code)?.label ?? (code === 'owner' ? '점주' : code);

function AccessFields({ value, onChange }: { value: Access; onChange: (value: Access) => void }) {
  return <Stack gap={1}>
    <TextField select size="small" label="직원 역할" value={value.role_code} onChange={event => onChange({ ...value, role_code: event.target.value as Role })}>
      {roles.map(role => <MenuItem key={role.code} value={role.code}>{role.label}</MenuItem>)}
    </TextField>
    <Typography variant="body2" fontWeight={700}>허용할 업무</Typography>
    <Box sx={{ display: 'grid', gridTemplateColumns: { xs: '1fr', sm: '1fr 1fr' } }}>
      {permissions.map(([key, title]) => <FormControlLabel key={key} control={<Checkbox size="small" checked={value.permissions.includes(key)} onChange={(_, checked) => onChange({ ...value, permissions: checked ? [...value.permissions, key] : value.permissions.filter(item => item !== key) })} />} label={title} />)}
    </Box>
  </Stack>;
}

function StaffCard({ storeId, item, onSaved }: { storeId: string; item: Staff; onSaved: () => void }) {
  const [access, setAccess] = React.useState<Access>({ role_code: item.role_code as Role, permissions: Object.keys(item.permissions).filter(key => item.permissions[key]) });
  const [busy, setBusy] = React.useState(false);
  const [error, setError] = React.useState('');
  const mutate = async (remove: boolean) => {
    if (remove && !window.confirm(`${item.display_name} 직원의 매장 접근을 해제할까요?`)) return;
    setBusy(true); setError('');
    try {
      await bookingRequest(`/stores/${storeId}/staff/${item.id}`, remove ? { method: 'DELETE' } : { method: 'PATCH', body: JSON.stringify(access) });
      onSaved();
    } catch (cause) { setError(cause instanceof Error ? cause.message : '권한을 변경하지 못했습니다.'); }
    finally { setBusy(false); }
  };
  return <Card variant="outlined"><CardContent><Stack gap={1.5}>
    <Stack direction="row" gap={1} alignItems="center"><Typography fontWeight={800}>{item.display_name}</Typography><Chip size="small" label={label(item.role_code)} />{item.status !== 'active' && <Chip size="small" label="접근 종료" />}</Stack>
    {item.role_code !== 'owner' && item.status === 'active' && !item.ended_at && <>
      <AccessFields value={access} onChange={setAccess} />
      {error && <Alert severity="error">{error}</Alert>}
      <Stack direction="row" gap={1}><Button variant="contained" disabled={busy} onClick={() => void mutate(false)}>권한 저장</Button><Button color="error" disabled={busy} onClick={() => void mutate(true)}>접근 해제</Button></Stack>
    </>}
  </Stack></CardContent></Card>;
}

export function CrmStaff({ storeId }: { storeId: string }) {
  const [list, setList] = React.useState<StaffList>();
  const [access, setAccess] = React.useState<Access>({ role_code: 'hall', permissions: [] });
  const [link, setLink] = React.useState('');
  const [error, setError] = React.useState('');
  const [busy, setBusy] = React.useState(false);
  const load = React.useCallback(() => {
    void bookingRequest<StaffList>(`/stores/${storeId}/staff`).then(setList).catch(cause => setError(cause instanceof Error ? cause.message : '직원 목록을 불러오지 못했습니다.'));
  }, [storeId]);
  React.useEffect(load, [load]);
  const invite = async () => {
    setBusy(true); setError('');
    try {
      const result = await bookingRequest<{ token: string }>(`/stores/${storeId}/staff/invitations`, { method: 'POST', body: JSON.stringify(access) });
      setLink(`${window.location.origin}/#staff-invite=${encodeURIComponent(result.token)}`);
      load();
    } catch (cause) { setError(cause instanceof Error ? cause.message : '초대 링크를 만들지 못했습니다.'); }
    finally { setBusy(false); }
  };
  const revoke = async (id: string) => {
    setBusy(true); setError('');
    try { await bookingRequest(`/stores/${storeId}/staff/invitations/${id}`, { method: 'DELETE' }); load(); }
    catch (cause) { setError(cause instanceof Error ? cause.message : '초대를 취소하지 못했습니다.'); }
    finally { setBusy(false); }
  };
  return <Box sx={{ p: 3, maxWidth: 850 }}><Stack gap={2}>
    <Typography variant="h5" fontWeight={900}>직원 관리</Typography>
    <Typography variant="body2" color="text.secondary">역할 이름과 실제 접근 권한을 지정한 뒤 초대 링크를 복사해 직원에게 전달하세요. 링크는 48시간 동안 한 계정만 수락할 수 있습니다.</Typography>
    <Card variant="outlined"><CardContent><Stack gap={2}>
      <Typography fontWeight={800}>새 직원 초대</Typography><AccessFields value={access} onChange={setAccess} />
      <Button variant="contained" disabled={busy} onClick={() => void invite()}>초대 링크 만들기</Button>
      {link && <><TextField label="이번에 만든 초대 링크" value={link} slotProps={{ input: { readOnly: true } }} /><Button onClick={() => void navigator.clipboard.writeText(link).catch(() => setError('주소를 직접 복사해 주세요.'))}>링크 복사</Button></>}
    </Stack></CardContent></Card>
    {error && <Alert severity="error">{error}</Alert>}
    <Typography variant="h6">직원 목록</Typography>
    {list?.staff.map(item => <StaffCard key={item.id} storeId={storeId} item={item} onSaved={load} />)}
    <Typography variant="h6">초대 현황</Typography>
    {list?.invitations.map(item => <Card key={item.id} variant="outlined"><CardContent><Stack direction="row" alignItems="center" gap={1} flexWrap="wrap"><Chip size="small" label={label(item.role_code)} /><Typography variant="body2">{item.status === 'pending' && new Date(item.expires_at) <= new Date() ? '만료' : item.status === 'pending' ? '수락 대기' : item.status === 'accepted' ? '수락 완료' : '취소됨'}</Typography>{item.status === 'pending' && <Button size="small" color="error" disabled={busy} onClick={() => void revoke(item.id)}>초대 취소</Button>}</Stack></CardContent></Card>)}
  </Stack></Box>;
}
