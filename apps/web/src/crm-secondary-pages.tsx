import { CrmNoticeBanner } from './crm-notice-banner';
import React from 'react';
import { Alert, Box, Button, Chip, Dialog, DialogActions, DialogContent, DialogTitle, FormControl, InputLabel, MenuItem, Pagination, Select, Stack, Table, TableBody, TableCell, TableContainer, TableHead, TableRow, TextField, Typography } from '@mui/material';
import { bookingRequest } from './crm-booking-data';
import { crmSearchAdornment } from './crm-page-ui';
import { CrmGlyph, CrmMetricCards, CrmReviewCard, CrmReviewEmpty, crmReviewColumns } from './crm-review-ui';
import { CustomerIdentityBadges, type CrmCustomerProfile } from './crm-customer-identity';

export function CrmCampaigns({ storeId }: { storeId: string }) {
  const [data, setData] = React.useState<StoreCoupons | null>(null);
  const [campaignData, setCampaignData] = React.useState<StoreCampaigns | null>(null);
  const [loading, setLoading] = React.useState(true);
  const [error, setError] = React.useState(false);
  const [createOpen, setCreateOpen] = React.useState(false);
  const [createBusy, setCreateBusy] = React.useState(false);
  const [createError, setCreateError] = React.useState('');
  const [deleteTarget, setDeleteTarget] = React.useState<{ kind: 'campaign' | 'coupon'; id: string; label: string; active?: boolean } | null>(null);
  const [deleteBusy, setDeleteBusy] = React.useState(false);
  const [deleteError, setDeleteError] = React.useState('');
  const [visibilityBusy, setVisibilityBusy] = React.useState<string | null>(null);
  const [visibilityError, setVisibilityError] = React.useState('');
  const [selectedCampaign, setSelectedCampaign] = React.useState<StoreCampaign | null>(null);
  const [members, setMembers] = React.useState<StoreMember[]>([]);
  const [memberIds, setMemberIds] = React.useState<string[]>([]);
  const [couponName, setCouponName] = React.useState('');
  const [discountAmount, setDiscountAmount] = React.useState('');
  const [minimumAmount, setMinimumAmount] = React.useState('');
  const [title, setTitle] = React.useState('');
  const [description, setDescription] = React.useState('');
  const [startsAt, setStartsAt] = React.useState('');
  const [endsAt, setEndsAt] = React.useState('');
  const createKey = React.useRef(crypto.randomUUID());
  const [query, setQuery] = React.useState('');
  const [status, setStatus] = React.useState('all');
  const [page, setPage] = React.useState(1);
  const [eventPage, setEventPage] = React.useState(1);
  const [refresh, setRefresh] = React.useState(0);
  React.useEffect(() => {
    const controller = new AbortController();
    setLoading(true); setError(false); setData(null); setCampaignData(null);
    void Promise.all([
      bookingRequest<StoreCoupons>(`/stores/${encodeURIComponent(storeId)}/memberships/coupons`, { signal: controller.signal }),
      bookingRequest<StoreCampaigns>(`/stores/${encodeURIComponent(storeId)}/campaigns`, { signal: controller.signal }),
    ]).then(([coupons, campaigns]) => { if (!controller.signal.aborted) { setData(coupons); setCampaignData(campaigns); } })
      .catch(() => { if (!controller.signal.aborted) { setData(null); setCampaignData(null); setError(true); } })
      .finally(() => { if (!controller.signal.aborted) setLoading(false); });
    return () => controller.abort();
  }, [storeId, refresh]);
  const term = query.trim().toLocaleLowerCase('ko-KR');
  const visible = data?.coupons.filter(coupon =>
    (status === 'all' || coupon.display_status === status)
    && (!term || coupon.name.toLocaleLowerCase('ko-KR').includes(term) || (coupon.customer_name ?? '').toLocaleLowerCase('ko-KR').includes(term))) ?? [];
  const pageCount = Math.max(1, Math.ceil(visible.length / 10));
  const activePage = Math.min(page, pageCount);
  const pageCoupons = visible.slice((activePage - 1) * 10, activePage * 10);
  const visibleCampaigns = campaignData?.campaigns.filter(campaign => !term || campaign.title.toLocaleLowerCase('ko-KR').includes(term)) ?? [];
  const eventPageCount = Math.max(1, Math.ceil(visibleCampaigns.length / 10));
  const activeEventPage = Math.min(eventPage, eventPageCount);
  const pageCampaigns = visibleCampaigns.slice((activeEventPage - 1) * 10, activeEventPage * 10);
  const openCampaign = async (campaign: StoreCampaign | null = null) => {
    setSelectedCampaign(campaign); setCreateError(''); setCreateOpen(true); setMemberIds([]);
    setTitle(campaign?.title ?? ''); setDescription(campaign?.description ?? '');
    setStartsAt(campaign ? toLocalDateTime(campaign.starts_at) : '');
    setEndsAt(campaign ? toLocalDateTime(campaign.ends_at) : '');
    setCouponName(campaign?.coupon_name ?? '');
    setDiscountAmount(campaign?.discount_amount?.toString() ?? '');
    setMinimumAmount(campaign?.minimum_payment_amount?.toString() ?? '');
    try {
      const result = await bookingRequest<StoreMembers>(`/stores/${encodeURIComponent(storeId)}/memberships`);
      setMembers(result.members);
      if (result.has_more) setCreateError('회원 목록은 처음 100명까지 표시됩니다. 목록에 없는 회원은 현재 화면에서 선택할 수 없습니다.');
    } catch (cause) { setCreateError(cause instanceof Error ? `회원 목록을 불러오지 못했습니다. (${cause.message})` : '회원 목록을 불러오지 못했습니다.'); }
  };
  const saveCampaign = async (issueNow: boolean) => {
    const startTime = new Date(startsAt).getTime();
    const endTime = new Date(endsAt).getTime();
    if (!selectedCampaign && (!title.trim() || !Number.isFinite(startTime) || !Number.isFinite(endTime) || startTime >= endTime)) {
      setCreateError('이벤트명과 시작·종료 시각을 확인해 주세요.'); return;
    }
    const discount = Number(discountAmount); const minimum = Number(minimumAmount);
    const hasTerms = couponName.trim() || discountAmount || minimumAmount;
    if (hasTerms && (!couponName.trim() || !Number.isInteger(discount) || discount < 1 || discount > 2147483647
      || !Number.isInteger(minimum) || minimum < discount || minimum > 2147483647)) {
      setCreateError('쿠폰명과 금액을 확인해 주세요. 할인액은 1원 이상, 최소 결제액은 할인액 이상이어야 합니다.'); return;
    }
    if (issueNow && (!hasTerms || memberIds.length === 0 || endTime <= Date.now())) {
      setCreateError('쿠폰 조건과 발행 대상 회원을 선택하고 이벤트 종료 시각을 확인해 주세요.'); return;
    }
    setCreateBusy(true); setCreateError('');
    try {
      const coupon = hasTerms ? { name: couponName.trim(), discount_amount: discount, minimum_payment_amount: minimum } : null;
      if (selectedCampaign) {
        await bookingRequest(`/stores/${encodeURIComponent(storeId)}/campaigns/${encodeURIComponent(selectedCampaign.id)}/issue`, {
          method: 'POST', body: JSON.stringify({ coupon, member_ids: memberIds }),
        });
      } else {
        await bookingRequest(`/stores/${encodeURIComponent(storeId)}/campaigns`, { method: 'POST', body: JSON.stringify({
          request_key: createKey.current, title: title.trim(), description: description.trim(),
          starts_at: new Date(startsAt).toISOString(), ends_at: new Date(endsAt).toISOString(),
          coupon, member_ids: issueNow ? memberIds : [],
        }) });
      }
      createKey.current = crypto.randomUUID();
      setCreateOpen(false); setSelectedCampaign(null); setTitle(''); setDescription(''); setStartsAt(''); setEndsAt(''); setEventPage(1);
      setRefresh(value => value + 1);
    } catch (cause) { setCreateError(cause instanceof Error ? `이벤트·쿠폰을 저장하지 못했습니다. (${cause.message})` : '이벤트·쿠폰을 저장하지 못했습니다.'); }
    finally { setCreateBusy(false); }
  };
  const removeItem = async () => {
    if (!deleteTarget) return;
    setDeleteBusy(true); setDeleteError('');
    const target = deleteTarget.kind === 'campaign'
      ? `/stores/${encodeURIComponent(storeId)}/campaigns/${encodeURIComponent(deleteTarget.id)}`
      : `/stores/${encodeURIComponent(storeId)}/memberships/coupons/${encodeURIComponent(deleteTarget.id)}`;
    try {
      await bookingRequest(target, { method: 'DELETE' });
      setDeleteTarget(null); setPage(1); setEventPage(1);
      setRefresh(value => value + 1);
    } catch (cause) { setDeleteError(cause instanceof Error ? `삭제하지 못했습니다. (${cause.message})` : '삭제하지 못했습니다.'); }
    finally { setDeleteBusy(false); }
  };
  const changeVisibility = async (campaign: StoreCampaign) => {
    setVisibilityBusy(campaign.id); setVisibilityError('');
    try {
      await bookingRequest(`/stores/${encodeURIComponent(storeId)}/campaigns/${encodeURIComponent(campaign.id)}/app-visibility`, {
        method: 'PATCH', body: JSON.stringify({ app_visible: !campaign.app_visible }),
      });
      setRefresh(value => value + 1);
    } catch (cause) {
      setVisibilityError(cause instanceof Error ? cause.message : '앱 공개 상태를 변경하지 못했습니다.');
    } finally { setVisibilityBusy(null); }
  };
  return <Stack spacing={2}>
    <CrmMetricCards items={[
      { label: '등록 이벤트', value: loading || error ? '—' : campaignData?.total ?? 0, detail: '매장 멤버십 전용', icon: 'event' },
      { label: '발행 쿠폰', value: loading || error ? '—' : data?.issued_total ?? 0, detail: '전체 발급 건수', icon: 'ticket' },
      { label: '오늘 사용', value: loading || error ? '—' : data?.used_today ?? 0, detail: '매장 현지 날짜 기준', icon: 'check' },
    ]} />
    <Stack direction="row" gap={1.25} flexWrap="wrap">
      <TextField size="small" placeholder="이벤트명·쿠폰명·고객명 검색" value={query} onChange={event => { setQuery(event.target.value); setPage(1); setEventPage(1); }} inputProps={{ 'aria-label': '이벤트명·쿠폰명·고객명 검색' }} InputProps={crmSearchAdornment} sx={{ flex: '0 1 340px' }} />
      <TextField size="small" select label="쿠폰 상태" value={status} onChange={event => { setStatus(event.target.value); setPage(1); }} sx={{ minWidth: 150 }}>
        <MenuItem value="all">전체</MenuItem><MenuItem value="available">사용 가능</MenuItem><MenuItem value="upcoming">사용 예정</MenuItem><MenuItem value="used">사용 완료</MenuItem><MenuItem value="expired">기간 만료</MenuItem><MenuItem value="member_inactive">회원 비활성</MenuItem>
      </TextField>
      <Button variant="outlined" disabled={loading} onClick={() => setRefresh(value => value + 1)} startIcon={<CrmGlyph name="refresh" />}>새로고침</Button>
    </Stack>
    {error && <Alert severity="error">이벤트·쿠폰 내역을 불러오지 못했습니다. 조회 권한과 서버 상태를 확인해 주세요.</Alert>}
    {visibilityError && <Alert severity="error">{visibilityError}</Alert>}
    {data?.has_more && <Typography variant="caption" color="text.secondary">최근 발급한 쿠폰 100건만 목록에 표시합니다. 위 집계는 전체 발급 건수입니다.</Typography>}
    {campaignData?.has_more && <Typography variant="caption" color="text.secondary">최근 등록한 이벤트 100건만 목록에 표시합니다. 위 집계는 전체 등록 건수입니다.</Typography>}
    <Box sx={{ ...crmReviewColumns, gridTemplateColumns: { xs: 'minmax(0,1fr)', lg: 'minmax(0, 1.85fr) minmax(0, 1fr)' } }}>
      <CrmReviewCard title="매장 이벤트·쿠폰" stretch>
        <Typography fontWeight={800}>매장 멤버십 이벤트 ({visibleCampaigns.length}{campaignData?.has_more ? '+' : ''})</Typography>
        {pageCampaigns.map(campaign => <Box key={campaign.id} sx={{ p: 1.5, border: '1px solid', borderColor: 'divider', borderRadius: 1.5 }}>
          <Stack direction="row" justifyContent="space-between" alignItems="center" gap={1}><Typography fontWeight={800}>{campaign.title}</Typography><Stack direction="row" gap={0.5}><Chip size="small" label={campaign.status === 'active' ? `발행 ${campaign.issued_count}건` : '초안'} />{campaign.app_visible && <Chip size="small" color="success" label="앱 공개" />}</Stack></Stack>
          {campaign.description && <Typography variant="body2" sx={{ whiteSpace: 'pre-wrap' }}>{campaign.description}</Typography>}
          {campaign.coupon_name && <Typography variant="body2">{campaign.coupon_name} · {campaign.discount_amount?.toLocaleString('ko-KR')}원 할인 · {campaign.minimum_payment_amount?.toLocaleString('ko-KR')}원 이상 결제</Typography>}
          <Typography variant="caption" color="text.secondary">{new Date(campaign.starts_at).toLocaleString('ko-KR')} ~ {new Date(campaign.ends_at).toLocaleString('ko-KR')} · {campaign.app_visible ? '연결된 매장 회원에게 공개' : '고객 앱 비공개'}</Typography>
          {campaignData?.can_create && <Stack direction="row" gap={1}>
            {new Date(campaign.ends_at).getTime() > Date.now() && <Button size="small" onClick={() => void openCampaign(campaign)}>대상 회원에게 쿠폰 발행</Button>}
            {campaign.status === 'active' && <Button size="small" variant="outlined" disabled={visibilityBusy === campaign.id} onClick={() => void changeVisibility(campaign)}>{campaign.app_visible ? '앱 공개 해제' : '앱에 공개'}</Button>}
            <Button size="small" color="error" onClick={() => { setDeleteError(''); setDeleteTarget({ kind: 'campaign', id: campaign.id, label: campaign.title, active: campaign.status === 'active' }); }}>{campaign.status === 'draft' ? '초안 삭제' : '이벤트 삭제'}</Button>
          </Stack>}
        </Box>)}
        {visibleCampaigns.length > 10 && <Stack alignItems="center" sx={{ pt: 1 }}><Pagination count={eventPageCount} page={activeEventPage} color="primary" showFirstButton showLastButton onChange={(_, next) => setEventPage(next)} aria-label="매장 이벤트 목록 페이지" /></Stack>}
        {!loading && !error && !visibleCampaigns.length && <Typography variant="body2" color="text.secondary">{campaignData?.campaigns.length ? '검색 조건에 맞는 이벤트가 없습니다.' : '등록한 매장 이벤트가 없습니다.'}</Typography>}
        <Typography fontWeight={800} sx={{ pt: 1 }}>발행 쿠폰 ({visible.length}{data?.has_more ? '+' : ''})</Typography>
        {loading ? <Typography color="text.secondary">쿠폰 내역을 불러오는 중입니다.</Typography> : !error && !visible.length ?
          <CrmReviewEmpty icon="ticket" title={data?.coupons.length ? '조건에 맞는 쿠폰이 없습니다.' : '발급된 쿠폰이 없습니다.'} detail="매장 멤버십 가입 쿠폰과 직접 발행한 쿠폰이 이곳에 표시됩니다." height={290} /> :
          <>{pageCoupons.map(coupon => <Box key={coupon.coupon_id} sx={{ p: 1.5, border: '1px solid', borderColor: 'divider', borderRadius: 1.5 }}>
            <Stack direction="row" justifyContent="space-between" gap={1} alignItems="center"><Typography fontWeight={800}>{coupon.name} · {coupon.discount_amount.toLocaleString('ko-KR')}원 할인</Typography><Chip size="small" label={couponStatus[coupon.display_status]} /></Stack>
            <Typography variant="body2" color="text.secondary">{coupon.customer_name || '이름 미등록'} · {coupon.minimum_payment_amount.toLocaleString('ko-KR')}원 이상 결제{coupon.campaign_title ? ` · ${coupon.campaign_title}` : ''}</Typography>
            <Typography variant="caption" color="text.secondary">발급 {new Date(coupon.issued_at).toLocaleString('ko-KR')} · 사용 시작 {new Date(coupon.valid_from).toLocaleString('ko-KR')} · 만료 {new Date(coupon.expires_at).toLocaleString('ko-KR')}</Typography>
            {campaignData?.can_create && coupon.display_status !== 'used' && <Button size="small" color="error" onClick={() => { setDeleteError(''); setDeleteTarget({ kind: 'coupon', id: coupon.coupon_id, label: coupon.name }); }}>쿠폰 삭제</Button>}
          </Box>)}{visible.length > 10 && <Stack alignItems="center" sx={{ pt: 1 }}><Pagination count={pageCount} page={activePage} color="primary" showFirstButton showLastButton onChange={(_, next) => setPage(next)} aria-label="쿠폰 목록 페이지" /></Stack>}</>}
      </CrmReviewCard>
      <CrmReviewCard title="빠른 작업">
        <Button variant="outlined" disabled={loading || !campaignData?.can_create} onClick={() => void openCampaign()} startIcon={<CrmGlyph name="event" />} sx={{ justifyContent: 'flex-start', py: 1.5 }}>이벤트 작성·쿠폰 발행</Button>
        <CrmNoticeBanner noticeId="campaigns-availability" severity="info">이벤트를 작성하고 대상 회원에게 쿠폰을 발행할 수 있습니다. 발행한 이벤트는 앱 공개 버튼을 눌러 연결된 매장 회원에게만 보여줄 수 있습니다.</CrmNoticeBanner>
      </CrmReviewCard>
    </Box>
    <Dialog open={createOpen} onClose={() => !createBusy && setCreateOpen(false)} fullWidth maxWidth="sm">
      <DialogTitle>{selectedCampaign ? `${selectedCampaign.title} · 쿠폰 발행` : '매장 멤버십 이벤트 작성·쿠폰 발행'}</DialogTitle>
      <DialogContent><Stack spacing={2} sx={{ pt: 1 }}>
        <Typography variant="body2" color="text.secondary">이벤트 기간이 쿠폰 사용 기간입니다. 쿠폰은 선택한 회원에게만 발행됩니다. 이벤트의 앱 공개는 발행 후 별도로 선택합니다.</Typography>
        <TextField autoFocus fullWidth label="이벤트명" value={title} disabled={!!selectedCampaign} onChange={event => { setTitle(event.target.value); createKey.current = crypto.randomUUID(); }} inputProps={{ maxLength: 120 }} />
        <TextField fullWidth multiline minRows={3} label="내용" value={description} disabled={!!selectedCampaign} onChange={event => { setDescription(event.target.value); createKey.current = crypto.randomUUID(); }} inputProps={{ maxLength: 2000 }} />
        <TextField fullWidth type="datetime-local" label="시작 시각" value={startsAt} disabled={!!selectedCampaign} onChange={event => { setStartsAt(event.target.value); createKey.current = crypto.randomUUID(); }} InputLabelProps={{ shrink: true }} />
        <TextField fullWidth type="datetime-local" label="종료 시각" value={endsAt} disabled={!!selectedCampaign} onChange={event => { setEndsAt(event.target.value); createKey.current = crypto.randomUUID(); }} InputLabelProps={{ shrink: true }} />
        <TextField fullWidth label="쿠폰명" value={couponName} disabled={!!selectedCampaign?.coupon_name} onChange={event => { setCouponName(event.target.value); createKey.current = crypto.randomUUID(); }} inputProps={{ maxLength: 120 }} />
        <TextField fullWidth type="number" label="할인액 (원)" value={discountAmount} disabled={!!selectedCampaign?.coupon_name} onChange={event => { setDiscountAmount(event.target.value); createKey.current = crypto.randomUUID(); }} inputProps={{ min: 1, max: 2147483647, step: 1 }} />
        <TextField fullWidth type="number" label="최소 결제액 (원)" value={minimumAmount} disabled={!!selectedCampaign?.coupon_name} onChange={event => { setMinimumAmount(event.target.value); createKey.current = crypto.randomUUID(); }} inputProps={{ min: 1, max: 2147483647, step: 1 }} />
        <FormControl fullWidth><InputLabel id="campaign-members-label">발행 대상 매장 회원</InputLabel>
          <Select labelId="campaign-members-label" multiple value={memberIds} label="발행 대상 매장 회원"
            onChange={event => { setMemberIds(typeof event.target.value === 'string' ? event.target.value.split(',') : event.target.value); createKey.current = crypto.randomUUID(); }}
            renderValue={selected => `${selected.length}명 선택`}>
            {members.map(member => <MenuItem key={member.membership_id} value={member.membership_id}>{member.name} · {member.membership_id.slice(-6)}</MenuItem>)}
          </Select>
        </FormControl>
        {createError && <Alert severity="error">{createError}</Alert>}
      </Stack></DialogContent>
      <DialogActions><Button disabled={createBusy} onClick={() => setCreateOpen(false)}>취소</Button>
        {!selectedCampaign && <Button disabled={createBusy || !title.trim() || !startsAt || !endsAt} onClick={() => void saveCampaign(false)}>초안 저장</Button>}
        <Button variant="contained" disabled={createBusy || !title.trim() || !startsAt || !endsAt || !couponName.trim() || memberIds.length === 0} onClick={() => void saveCampaign(true)}>{selectedCampaign ? '쿠폰 발행' : '작성하고 쿠폰 발행'}</Button>
      </DialogActions>
    </Dialog>
    <Dialog open={!!deleteTarget} onClose={() => !deleteBusy && setDeleteTarget(null)} fullWidth maxWidth="xs">
      <DialogTitle>{deleteTarget?.kind === 'campaign' ? '이벤트 삭제' : '쿠폰 삭제'}</DialogTitle>
      <DialogContent><Stack spacing={1} sx={{ pt: 1 }}>
        <Typography>{deleteTarget?.label}을(를) 삭제할까요?</Typography>
        {deleteTarget?.kind === 'campaign' && deleteTarget.active && <Typography variant="body2" color="text.secondary">이벤트가 목록에서 사라지고 사용 전 쿠폰도 취소됩니다. 사용된 쿠폰과 결제 이력은 보존됩니다.</Typography>}
        {deleteTarget?.kind === 'coupon' && <Typography variant="body2" color="text.secondary">쿠폰은 목록에서 사라지고 POS에서 사용할 수 없게 됩니다.</Typography>}
        {deleteError && <Alert severity="error">{deleteError}</Alert>}
      </Stack></DialogContent>
      <DialogActions><Button disabled={deleteBusy} onClick={() => setDeleteTarget(null)}>취소</Button><Button color="error" variant="contained" disabled={deleteBusy} onClick={() => void removeItem()}>삭제</Button></DialogActions>
    </Dialog>
  </Stack>;
}

function toLocalDateTime(value: string) {
  const date = new Date(value);
  return new Date(date.getTime() - date.getTimezoneOffset() * 60000).toISOString().slice(0, 16);
}
type StoreCampaign = { id: string; title: string; description: string; starts_at: string; ends_at: string; status: 'draft' | 'active'; app_visible: boolean; coupon_name: string | null; discount_amount: number | null; minimum_payment_amount: number | null; issued_count: number };
type StoreCampaigns = { total: number; campaigns: StoreCampaign[]; has_more: boolean; can_create: boolean };
type StoreCoupon = { coupon_id: string; kind: string; name: string; discount_amount: number; minimum_payment_amount: number; campaign_id: string | null; campaign_title: string | null; customer_name: string | null; display_status: 'available' | 'upcoming' | 'used' | 'expired' | 'member_inactive'; valid_from: string; issued_at: string; expires_at: string; used_at: string | null };
type StoreCoupons = { issued_total: number; available_total: number; used_total: number; used_today: number; has_more: boolean; coupons: StoreCoupon[] };
type StoreMember = { membership_id: string; name: string };
type StoreMembers = { members: StoreMember[]; total: number; has_more: boolean };
const couponStatus: Record<StoreCoupon['display_status'], string> = { available: '사용 가능', upcoming: '사용 예정', used: '사용 완료', expired: '기간 만료', member_inactive: '회원 비활성' };

type Complaint = { id: string; subject: string; status: string; created_at: string; submitted_by_account_id: string; is_unread: boolean; customer_profile?: CrmCustomerProfile };
type ComplaintDetail = Complaint & { body: string; messages: { id: string; visibility: string; body: string; created_at: string }[] };
const complaintLabels: Record<string, string> = { open: '접수 대기', resolved: '처리 완료' };

export function CrmComplaints({ storeId, refresh }: { storeId: string; refresh: number }) {
  const [query, setQuery] = React.useState('');
  const [rows, setRows] = React.useState<Complaint[] | null>(null);
  const [selected, setSelected] = React.useState('');
  const [detail, setDetail] = React.useState<ComplaintDetail | null>(null);
  const [error, setError] = React.useState(false);
  const [detailError, setDetailError] = React.useState(false);
  const [reply, setReply] = React.useState('');
  const [revision, setRevision] = React.useState(0);
  const [action, setAction] = React.useState<'reply' | 'resolve' | null>(null);
  const [feedback, setFeedback] = React.useState<{ severity: 'success' | 'error'; message: string } | null>(null);
  const writeInFlight = React.useRef(false);
  const replyKeys = React.useRef(new Map<string, string>());
  const base = `/stores/${encodeURIComponent(storeId)}/complaints`;
  const detailPath = `${base}/${encodeURIComponent(selected)}`;
  React.useEffect(() => {
    const controller = new AbortController();
    setError(false);
    void bookingRequest<Complaint[]>(base, { signal: controller.signal }).then(result => {
      if (!controller.signal.aborted) setRows(result);
    }).catch(() => {
      if (!controller.signal.aborted) { setError(true); setRows(null); }
    });
    return () => controller.abort();
  }, [base, refresh, revision]);
  React.useEffect(() => {
    setDetail(null); setDetailError(false);
    if (!selected) return;
    const controller = new AbortController();
    void bookingRequest<ComplaintDetail>(detailPath, { signal: controller.signal }).then(result => {
      if (!controller.signal.aborted) setDetail(result);
    }).catch(() => {
      if (!controller.signal.aborted) setDetailError(true);
    });
    return () => controller.abort();
  }, [detailPath, selected, refresh, revision]);

  const selectComplaint = (id: string) => {
    if (writeInFlight.current) return;
    if (id !== selected) setSelected(id);
    setReply('');
    setFeedback(null);
    const item = rows?.find(row => row.id === id);
    if (!item?.is_unread) return;
    void bookingRequest(`/stores/${encodeURIComponent(storeId)}/feedback/complaints/${encodeURIComponent(id)}/read`, { method: 'PATCH' })
      .then(() => {
        setRows(current => current?.map(row => row.id === id ? { ...row, is_unread: false } : row) ?? null);
        window.dispatchEvent(new Event('eatlog:crm-feedback-read'));
      })
      .catch(() => setFeedback({ severity: 'error', message: '불편 접수 확인 상태를 저장하지 못했습니다. 다시 눌러주세요.' }));
  };

  const updateComplaint = async (operation: 'reply' | 'resolve') => {
    const body = reply.trim();
    if (writeInFlight.current || !detail || detail.id !== selected ||
      (operation === 'reply' ? !body || body.length > 4000 : detail.status !== 'open')) return;
    writeInFlight.current = true;
    setAction(operation);
    setFeedback(null);
    try {
      if (operation === 'reply') {
        const fingerprint = JSON.stringify([selected, body]);
        const request_key = replyKeys.current.get(fingerprint) ?? crypto.randomUUID();
        replyKeys.current.set(fingerprint, request_key);
        await bookingRequest(`${detailPath}/messages`, { method: 'POST', body: JSON.stringify({ request_key, visibility: 'public', body }) });
        replyKeys.current.delete(fingerprint);
        setReply('');
      } else {
        await bookingRequest(`${detailPath}/resolve`, { method: 'POST' });
      }
      setDetail(null);
      setRevision(value => value + 1);
      setFeedback({ severity: 'success', message: operation === 'reply' ? '답변을 등록했습니다.' : '접수를 처리 완료했습니다.' });
    } catch {
      setFeedback({ severity: 'error', message: operation === 'reply' ? '공개 답변을 등록하지 못했습니다. 다시 시도해 주세요.' : '처리 완료에 실패했습니다. 다시 시도해 주세요.' });
    } finally {
      writeInFlight.current = false;
      setAction(null);
    }
  };
  const term = query.trim().toLocaleLowerCase();
  const visible = rows?.filter((row) => row.id.toLowerCase().includes(term) || row.subject.toLocaleLowerCase().includes(term)) ?? [];
  const count = (status: string) => {
    if (!rows) return '—';
    const value = rows.filter((row) => row.status === status).length;
    return rows.length === 100 ? (value ? `${value}+` : '—') : value;
  };
  return <Stack spacing={2}>
    <CrmMetricCards items={[
      { label: '접수 대기', value: count('open'), detail: '아직 종결되지 않은 접수', icon: 'message' },
      { label: '처리 중', value: '—', detail: '별도 처리 중 상태 미지원', icon: 'refresh' },
      { label: '처리 완료', value: count('resolved'), detail: '처리가 완료된 접수', icon: 'check' },
    ]} />
    <Stack direction="row" gap={1.25} flexWrap="wrap">
      <TextField size="small" placeholder="제목·접수번호 검색" value={query} disabled={Boolean(action)} onChange={(event) => { setQuery(event.target.value); selectComplaint(''); }} inputProps={{ 'aria-label': '제목·접수번호 검색' }} InputProps={crmSearchAdornment} sx={{ flex: '0 1 340px' }} />
      <Button variant="outlined" disabled startIcon={<CrmGlyph name="calendar" />}>기간 선택</Button>
      <Button variant="outlined" disabled startIcon={<CrmGlyph name="filter" />}>필터</Button>
    </Stack>
    <Box sx={crmReviewColumns}>
      <CrmReviewCard title="불편 접수 목록" stretch>
        {error ? <Alert severity="error">불편 접수 목록을 불러오지 못했습니다.</Alert> : !rows ? <Typography color="text.secondary">불편 접수 목록을 불러오는 중입니다.</Typography> : visible.length === 0 ?
          <CrmReviewEmpty icon="support" height={315} title={rows.length ? '조건에 맞는 불편 접수가 없습니다.' : '등록된 불편 접수가 없습니다.'} detail="고객이 접수한 불편 내용을 목록에서 확인할 수 있습니다.">
            <Button variant="outlined" disabled>＋ 불편 접수 등록</Button>
          </CrmReviewEmpty> : <TableContainer tabIndex={0} role="region" aria-label="불편 접수 표">
            <Table size="small" sx={{ minWidth: 480 }}>
              <TableHead><TableRow>
                 <TableCell scope="col">접수일</TableCell><TableCell scope="col">접수 고객</TableCell>
                <TableCell scope="col">접수 내용</TableCell><TableCell scope="col">처리 상태</TableCell>
              </TableRow></TableHead>
              <TableBody>{visible.map((row) => <TableRow key={row.id} hover selected={row.id === selected} sx={{ bgcolor: row.is_unread ? '#FFF6D8' : undefined, '&.Mui-selected': { bgcolor: row.is_unread ? '#FFF6D8' : '#ECF3FF' }, '&:hover, &.Mui-selected:hover': { bgcolor: row.is_unread ? '#FFF0BD' : '#E5EFFD' } }}>
                <TableCell sx={{ whiteSpace: 'nowrap' }}>{new Date(row.created_at).toLocaleString('ko-KR')}</TableCell>
                 <TableCell><Typography variant="body2" fontWeight={800}>{row.customer_profile?.display_name || '고객 CRM 미연결'}</Typography><CustomerIdentityBadges profile={row.customer_profile} /></TableCell>
                <TableCell component="th" scope="row" sx={{ overflowWrap: 'anywhere' }}>
                  <Button size="small" aria-pressed={row.id === selected} disabled={Boolean(action)} onClick={() => selectComplaint(row.id)} sx={{ textAlign: 'left', justifyContent: 'flex-start', p: 0 }}>{row.subject}</Button>
                  <Typography variant="caption" display="block" color="text.secondary">{row.id.slice(0, 8)}</Typography>
                </TableCell>
                <TableCell><Chip size="small" label={complaintLabels[row.status] ?? row.status} /></TableCell>
              </TableRow>)}</TableBody>
            </Table>
          </TableContainer>}
      </CrmReviewCard>
      <Stack spacing={2}>
        <CrmReviewCard title="접수 상세">
          {feedback && <Alert severity={feedback.severity} sx={{ mb: 1.5 }}>{feedback.message}</Alert>}
          {!selected ? <CrmReviewEmpty icon="note" title="목록에서 불편 접수를 선택하세요." detail="선택한 접수의 내용, 처리 상태, 메시지 이력을 확인할 수 있습니다." /> :
            detailError ? <Alert severity="error">접수 상세를 불러오지 못했습니다.</Alert> : !detail || detail.id !== selected ? <Typography>접수 상세를 불러오는 중입니다.</Typography> :
              <Stack spacing={1.5} sx={{ overflowWrap: 'anywhere' }}>
                 <Stack direction="row" gap={1} alignItems="center" flexWrap="wrap"><Typography fontWeight={800}>{detail.customer_profile?.display_name || '고객 CRM 미연결'}</Typography><CustomerIdentityBadges profile={detail.customer_profile} /></Stack>
                 <Typography fontWeight={800}>{detail.subject} · {complaintLabels[detail.status] ?? detail.status}</Typography>
                <Typography sx={{ whiteSpace: 'pre-wrap' }}>{detail.body}</Typography>
                {detail.messages.map((message) => <Box key={message.id} sx={{ p: 1.25, bgcolor: 'background.default', borderRadius: 2 }}>
                  <Typography variant="caption" color="text.secondary">{message.visibility === 'public' ? '고객 공개' : message.visibility === 'internal' ? '매장 내부' : message.visibility}</Typography>
                  <Typography sx={{ whiteSpace: 'pre-wrap' }}>{message.body}</Typography>
                </Box>)}
                <Stack component="form" spacing={1} aria-label="고객 공개 답변 등록" onSubmit={event => {
                  event.preventDefault();
                  void updateComplaint('reply');
                }}>
                  <TextField fullWidth label="고객 공개 답변" multiline minRows={3} value={reply} disabled={Boolean(action)}
                    inputProps={{ maxLength: 4000 }} onChange={event => setReply(event.target.value)} />
                  <Stack direction="row" justifyContent="flex-end" flexWrap="wrap" gap={1}>
                    <Button type="button" variant="outlined" disabled={Boolean(action) || detail.status !== 'open'}
                      onClick={() => void updateComplaint('resolve')}>{action === 'resolve' ? '처리 중…' : '처리 완료'}</Button>
                    <Button type="submit" variant="contained" disabled={Boolean(action) || !reply.trim()}>
                      {action === 'reply' ? '등록 중…' : '답변 등록'}
                    </Button>
                  </Stack>
                </Stack>
              </Stack>}
        </CrmReviewCard>
        <CrmReviewCard title="처리 가이드">
          <Box component="ul" sx={{ my: 0, pl: 2.5, color: 'text.secondary' }}>
            <li>접수 내용과 처리 상태를 확인하세요.</li>
            <li>고객에게 공개된 메시지와 매장 내부 기록을 확인하세요.</li>
          </Box>
        </CrmReviewCard>
      </Stack>
    </Box>
  </Stack>;
}
