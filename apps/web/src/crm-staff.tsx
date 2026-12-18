import React from 'react';
import { Alert, Box, Button, Card, CardContent, Checkbox, Chip, Collapse, FormControlLabel, MenuItem, Stack, TextField, Typography } from '@mui/material';
import { bookingRequest } from './crm-booking-data';
import { crmPagePadding } from './crm-page-ui';
import { settingsColors } from './crm-settings-theme';

type Role = 'hall' | 'kitchen' | 'manager' | 'finance';
type Access = { role_code: Role; permissions: string[] };
type Staff = { id: string; account_id: string; display_name: string; role_code: string; permissions: Record<string, boolean>; status: string; ended_at: string | null };
type Invitation = { id: string; role_code: Role; permissions: Record<string, boolean>; status: string; expires_at: string };
type StaffList = { staff: Staff[]; invitations: Invitation[] };

const roles: { code: Role; label: string }[] = [
  { code: 'hall', label: '홀' }, { code: 'kitchen', label: '주방' },
  { code: 'manager', label: '매니저' }, { code: 'finance', label: '재무' },
];
const permissionGroups = [
  { title: '매장 운영', items: [
    ['stores.settings.read', '매장 설정 조회'], ['stores.settings.manage', '매장 설정 변경'],
    ['reservations.manage', '예약·웨이팅 관리'], ['seating.manage', '좌석·입퇴장 관리'],
    ['pos.manage', 'POS 주문·결제·환불'], ['visits.read', '방문 기록 조회'],
  ] },
  { title: '고객·혜택', items: [
    ['crm.customers.read', 'CRM 고객 조회'], ['crm.notes.read', 'CRM 메모 조회'],
    ['crm.notes.write', 'CRM 메모 작성·수정'], ['crm.memberships.write', '멤버십 관리'],
    ['crm.campaigns.write', '이벤트·쿠폰 관리'],
  ] },
  { title: '응대·분석', items: [
    ['complaints.read', '불편 접수 조회'], ['complaints.manage', '불편 접수 처리'],
    ['reviews.read', '리뷰 조회'], ['reviews.manage', '리뷰 답변 관리'],
    ['reports.read', '분석 리포트 조회'],
  ] },
] as const;
const label = (code: string) => roles.find(role => role.code === code)?.label ?? (code === 'owner' ? '점주' : code);
const activePermissions = (item: Staff) => Object.keys(item.permissions).filter(key => item.permissions[key]);
const dateTime = (value: string) => new Date(value).toLocaleString('ko-KR', { year: 'numeric', month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit' });

// This local filter never posts a staff name back to chat or to an AI provider.
export function StaffRosterCard({ rows }: { rows: Record<string, unknown>[] }) {
  const [query, setQuery] = React.useState('');
  const [limit, setLimit] = React.useState(5);
  const matches = rows.filter(row => String(row.display_name).toLowerCase().includes(query.trim().toLowerCase()));
  return <section className="eatlog-ai-read-card">
    <strong>현재 직원 명단 · {rows.length}명</strong>
    <TextField size="small" fullWidth label="직원 이름 검색" autoComplete="off" value={query}
      onChange={event => { setQuery(event.target.value); setLimit(5); }} />
    {matches.slice(0, limit).map((row, i) => {
      const permissions = Array.isArray(row.permissions) ? row.permissions : [];
      const allowed = permissionGroups.flatMap(group => group.items.filter(([code]) => permissions.includes(code)).map(([, title]) => title));
      return <Box component="details" key={i} sx={{ bgcolor: 'action.hover', borderRadius: 2, p: 1.5 }}>
        <Box component="summary" sx={{ cursor: 'pointer', overflowWrap: 'anywhere' }}>
          <b>{String(row.display_name)}</b> · {label(String(row.role_code))}
        </Box>
        <Typography variant="body2" sx={{ mt: 1 }}>재직 중 · {row.role_code === 'owner' ? '점주 권한' :
          allowed.length ? allowed.join(' · ') : '부여된 업무 권한 없음'}</Typography>
      </Box>;
    })}
    {!matches.length && <small>일치하는 직원이 없습니다.</small>}
    {matches.length > limit && <Button onClick={() => setLimit(n => n + 5)}>더 보기 ({limit}/{matches.length})</Button>}
  </section>;
}

function AccessFields({ value, onChange }: { value: Access; onChange: (value: Access) => void }) {
  return <Stack gap={2}>
    <TextField select size="small" label="직원 역할" value={value.role_code} onChange={event => onChange({ ...value, role_code: event.target.value as Role })} sx={{ maxWidth: 240 }}>
      {roles.map(role => <MenuItem key={role.code} value={role.code}>{role.label}</MenuItem>)}
    </TextField>
    <Typography variant="body2" color="text.secondary">역할 이름과 업무 권한은 별개입니다. 이 직원에게 허용할 업무를 선택하세요.</Typography>
    {permissionGroups.map(group => <Box key={group.title} sx={{ border: 1, borderColor: 'divider', borderRadius: 2, p: 1.5 }}>
      <Typography component="h4" fontSize={14} fontWeight={800} sx={{ mb: 0.5 }}>{group.title}</Typography>
      <Box sx={{ display: 'grid', gridTemplateColumns: { xs: '1fr', md: 'repeat(2, minmax(0, 1fr))' }, columnGap: 2 }}>
        {group.items.map(([key, title]) => <FormControlLabel key={key} sx={{ m: 0, minHeight: 40, '& .MuiFormControlLabel-label': { fontSize: 14 } }} control={<Checkbox size="small" checked={value.permissions.includes(key)} onChange={(_, checked) => onChange({ ...value, permissions: checked ? [...value.permissions, key] : value.permissions.filter(item => item !== key) })} />} label={title} />)}
      </Box>
    </Box>)}
  </Stack>;
}

function StaffCard({ storeId, item, onSaved }: { storeId: string; item: Staff; onSaved: () => void }) {
  const [access, setAccess] = React.useState<Access>({ role_code: item.role_code as Role, permissions: activePermissions(item) });
  const [editing, setEditing] = React.useState(false);
  const [busy, setBusy] = React.useState(false);
  const [error, setError] = React.useState('');
  const editable = item.role_code !== 'owner' && item.status === 'active' && !item.ended_at;
  const toggleEditing = () => {
    if (!editing) setAccess({ role_code: item.role_code as Role, permissions: activePermissions(item) });
    setError(''); setEditing(!editing);
  };
  const mutate = async (remove: boolean) => {
    if (remove && !window.confirm(`${item.display_name} 직원의 매장 접근을 해제할까요?`)) return;
    setBusy(true); setError('');
    try {
      await bookingRequest(`/stores/${storeId}/staff/${item.id}`, remove ? { method: 'DELETE' } : { method: 'PATCH', body: JSON.stringify(access) });
      setEditing(false); onSaved();
    } catch (cause) { setError(cause instanceof Error ? cause.message : '권한을 변경하지 못했습니다.'); }
    finally { setBusy(false); }
  };
  return <Card variant="outlined"><CardContent sx={{ p: { xs: 2, md: 2.5 }, '&:last-child': { pb: { xs: 2, md: 2.5 } } }}><Stack gap={1.5}>
    <Stack direction={{ xs: 'column', sm: 'row' }} justifyContent="space-between" alignItems={{ sm: 'center' }} gap={1}>
      <Box><Stack direction="row" gap={1} alignItems="center" flexWrap="wrap"><Typography fontWeight={800} fontSize={17}>{item.display_name || '이름 미등록'}</Typography><Chip size="small" label={label(item.role_code)} sx={{ fontWeight: 700 }} />{!editable && item.role_code !== 'owner' && <Chip size="small" label="접근 종료" />}</Stack>
        <Typography variant="body2" color="text.secondary" sx={{ mt: 0.5 }}>{item.role_code === 'owner' ? '매장 점주' : editable ? `허용 업무 ${activePermissions(item).length}개` : '매장 접근이 종료된 직원'}</Typography></Box>
      {editable && <Button variant="outlined" size="small" aria-expanded={editing} onClick={toggleEditing} sx={{ alignSelf: { xs: 'flex-start', sm: 'center' } }}>{editing ? '편집 닫기' : '역할·권한 편집'}</Button>}
    </Stack>
    {editable && <Collapse in={editing} unmountOnExit><Stack gap={2} sx={{ pt: 1.5, borderTop: 1, borderColor: 'divider' }}>
      <AccessFields value={access} onChange={setAccess} />
      {error && <Alert severity="error">{error}</Alert>}
      <Stack direction="row" gap={1} flexWrap="wrap"><Button variant="contained" disabled={busy} onClick={() => void mutate(false)}>권한 저장</Button><Button variant="outlined" color="error" disabled={busy} onClick={() => void mutate(true)}>접근 해제</Button></Stack>
    </Stack></Collapse>}
  </Stack></CardContent></Card>;
}

export function CrmStaff({ storeId, refresh = 0 }: { storeId: string; refresh?: number }) {
  const [list, setList] = React.useState<StaffList>();
  const [access, setAccess] = React.useState<Access>({ role_code: 'hall', permissions: [] });
  const [inviteOpen, setInviteOpen] = React.useState(false);
  const [link, setLink] = React.useState('');
  const [error, setError] = React.useState('');
  const [busy, setBusy] = React.useState(false);
  const load = React.useCallback(() => {
    void bookingRequest<StaffList>(`/stores/${storeId}/staff`).then(setList).catch(cause => setError(cause instanceof Error ? cause.message : '직원 목록을 불러오지 못했습니다.'));
  }, [storeId]);
  React.useEffect(() => { load(); }, [load, refresh]);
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
  const activeCount = list?.staff.filter(item => item.status === 'active' && !item.ended_at).length ?? 0;
  const pendingCount = list?.invitations.filter(item => item.status === 'pending' && new Date(item.expires_at) > new Date()).length ?? 0;
  return <Box sx={{ p: crmPagePadding, maxWidth: 1040, mx: 'auto' }}><Stack gap={3}>
    <Stack direction="row" justifyContent="flex-end">
      <Button variant="contained" aria-expanded={inviteOpen} onClick={() => setInviteOpen(open => !open)}>{inviteOpen ? '초대 작성 닫기' : '새 직원 초대'}</Button>
    </Stack>
    <Collapse in={inviteOpen} unmountOnExit><Card variant="outlined" sx={{ borderColor: settingsColors.navy }}><CardContent sx={{ p: { xs: 2, md: 3 } }}><Stack gap={2.5}>
      <Box><Typography component="h2" variant="h6" fontWeight={900}>새 직원 초대</Typography><Typography variant="body2" color="text.secondary">역할과 허용 업무를 고른 뒤 링크를 만들어 전달하세요. 링크는 48시간 동안 한 계정만 수락할 수 있습니다.</Typography></Box>
      <AccessFields value={access} onChange={setAccess} />
      <Button variant="contained" disabled={busy} onClick={() => void invite()} sx={{ alignSelf: 'flex-start' }}>초대 링크 만들기</Button>
    </Stack></CardContent></Card></Collapse>
    {link && <Alert severity="success" sx={{ alignItems: 'center' }}><Stack gap={1} sx={{ minWidth: 0 }}><Typography fontWeight={800}>초대 링크가 생성되었습니다</Typography><Typography variant="body2">직원에게 전달할 링크를 복사하세요. 이 화면을 벗어나면 원문 링크를 다시 볼 수 없습니다.</Typography><Stack direction={{ xs: 'column', sm: 'row' }} gap={1}><TextField size="small" value={link} aria-label="이번에 만든 초대 링크" slotProps={{ input: { readOnly: true } }} sx={{ flex: 1, minWidth: 0 }} /><Button variant="outlined" onClick={() => void navigator.clipboard.writeText(link).catch(() => setError('주소를 직접 복사해 주세요.'))}>링크 복사</Button></Stack></Stack></Alert>}
    {error && <Alert severity="error">{error}</Alert>}
    <Box component="section" aria-label="직원 목록"><Stack direction="row" justifyContent="space-between" alignItems="baseline" sx={{ mb: 1.5 }}><Typography component="h2" variant="h6" fontWeight={900}>직원 목록</Typography><Typography variant="body2" color="text.secondary">활성 {activeCount}명</Typography></Stack>
      <Stack gap={1.5}>{list?.staff.map(item => <StaffCard key={item.id} storeId={storeId} item={item} onSaved={load} />)}{list && !list.staff.length && <Card variant="outlined"><CardContent><Typography color="text.secondary">등록된 직원이 없습니다.</Typography></CardContent></Card>}</Stack>
    </Box>
    <Box component="section" aria-label="초대 현황"><Stack direction="row" justifyContent="space-between" alignItems="baseline" sx={{ mb: 1.5 }}><Typography component="h2" variant="h6" fontWeight={900}>초대 현황</Typography><Typography variant="body2" color="text.secondary">수락 대기 {pendingCount}건</Typography></Stack>
      <Stack gap={1.5}>{list?.invitations.map(item => {
        const pending = item.status === 'pending' && new Date(item.expires_at) > new Date();
        const state = item.status === 'pending' ? pending ? '수락 대기' : '만료' : item.status === 'accepted' ? '수락 완료' : '취소됨';
        return <Card key={item.id} variant="outlined"><CardContent sx={{ p: 2, '&:last-child': { pb: 2 } }}><Stack direction={{ xs: 'column', sm: 'row' }} justifyContent="space-between" alignItems={{ sm: 'center' }} gap={1}>
          <Box><Stack direction="row" alignItems="center" gap={1}><Typography fontWeight={800}>{label(item.role_code)} 직원 초대</Typography><Chip size="small" label={state} color={pending ? 'info' : 'default'} /></Stack><Typography variant="body2" color="text.secondary" sx={{ mt: 0.5 }}>만료 {dateTime(item.expires_at)} · 허용 업무 {Object.values(item.permissions).filter(Boolean).length}개</Typography></Box>
          {pending && <Button size="small" variant="outlined" color="error" disabled={busy} onClick={() => void revoke(item.id)} sx={{ alignSelf: { xs: 'flex-start', sm: 'center' } }}>초대 취소</Button>}
        </Stack></CardContent></Card>;
      })}{list && !list.invitations.length && <Card variant="outlined"><CardContent><Typography color="text.secondary">초대 기록이 없습니다.</Typography></CardContent></Card>}</Stack>
    </Box>
  </Stack></Box>;
}
