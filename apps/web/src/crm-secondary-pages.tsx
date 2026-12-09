import { CrmNoticeBanner } from './crm-notice-banner';
import React from 'react';
import { Alert, Box, Button, Chip, Stack, Table, TableBody, TableCell, TableContainer, TableHead, TableRow, TextField, Typography } from '@mui/material';
import { bookingRequest } from './crm-booking-data';
import { crmSearchAdornment } from './crm-page-ui';
import { CrmGlyph, CrmMetricCards, CrmReviewCard, CrmReviewEmpty, crmReviewColumns } from './crm-review-ui';

export function CrmCampaigns() {
  return <Stack spacing={2}>
    <CrmMetricCards items={[
      { label: '진행 중 이벤트', value: '—', detail: '이벤트 데이터 미연결', icon: 'event' },
      { label: '발행 쿠폰', value: '—', detail: '쿠폰 데이터 미연결', icon: 'ticket' },
      { label: '오늘 사용', value: '—', detail: '사용 내역 미연결', icon: 'check' },
    ]} />
    <Stack direction="row" gap={1.25} flexWrap="wrap">
      <TextField size="small" placeholder="이벤트명·쿠폰명 검색" inputProps={{ 'aria-label': '이벤트명·쿠폰명 검색' }} InputProps={crmSearchAdornment} disabled sx={{ flex: '0 1 420px' }} />
      <Button variant="outlined" disabled startIcon={<CrmGlyph name="calendar" />}>기간 선택</Button>
      <Button variant="outlined" disabled startIcon={<CrmGlyph name="filter" />}>필터</Button>
    </Stack>
    <Box sx={{ ...crmReviewColumns, gridTemplateColumns: { xs: 'minmax(0,1fr)', lg: 'minmax(0, 1.85fr) minmax(0, 1fr)' } }}>
      <CrmReviewCard title="이벤트·쿠폰 목록" stretch><CrmReviewEmpty icon="ticket" title="이벤트·쿠폰 목록이 연결되지 않았습니다." detail="이벤트와 쿠폰 데이터가 연결되면 목록에 표시됩니다." height={290} /></CrmReviewCard>
      <CrmReviewCard title="빠른 작업">
        <Button variant="outlined" disabled startIcon={<CrmGlyph name="event" />} sx={{ justifyContent: 'flex-start', py: 1.5 }}>이벤트 만들기</Button>
        <Button variant="outlined" disabled startIcon={<CrmGlyph name="ticket" />} sx={{ justifyContent: 'flex-start', py: 1.5 }}>쿠폰 발행</Button>
        <CrmNoticeBanner noticeId="campaigns-availability" severity="info">이벤트 만들기와 쿠폰 발행은 아직 연결되지 않았습니다.</CrmNoticeBanner>
      </CrmReviewCard>
    </Box>
  </Stack>;
}

type Complaint = { id: string; subject: string; status: string; created_at: string; submitted_by_account_id: string };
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
    if (writeInFlight.current || id === selected) return;
    setSelected(id);
    setReply('');
    setFeedback(null);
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
      setFeedback({ severity: 'success', message: operation === 'reply' ? '공개 답변을 등록했습니다.' : '접수를 처리 완료했습니다.' });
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
                <TableCell scope="col">접수일</TableCell><TableCell scope="col">제출 계정</TableCell>
                <TableCell scope="col">접수 내용</TableCell><TableCell scope="col">처리 상태</TableCell>
              </TableRow></TableHead>
              <TableBody>{visible.map((row) => <TableRow key={row.id} hover selected={row.id === selected}>
                <TableCell sx={{ whiteSpace: 'nowrap' }}>{new Date(row.created_at).toLocaleString('ko-KR')}</TableCell>
                <TableCell>{row.submitted_by_account_id.slice(0, 8)}</TableCell>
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
