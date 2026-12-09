import type { ReactNode } from 'react';
import { Alert, Box, Button, Card, CardContent, Divider, MenuItem, Stack, Table, TableBody, TableCell, TableContainer, TableHead, TableRow, TextField, Typography } from '@mui/material';
import { CrmPageHeading, crmPagePadding } from './crm-page-ui';
import { CrmGlyph } from './crm-review-ui';
import { CrmTrendBars, totalsFor, type DailyReport, type NoShowReport, type SummaryReport } from './crm-report';
import { settingsColors } from './crm-settings-theme';

const lines = {
  sales: 'M3 6c0-4 18-4 18 0s-18 4-18 0Zm0 0v12c0 4 18 4 18 0V6M3 10c0 4 18 4 18 0M3 14c0 4 18 4 18 0',
  clock: 'M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0ZM12 5v7l5 3',
  light: 'M9 19h6m-5 3h4m-5-6v-2a6 6 0 1 1 6 0v2M12 1v2M3 5l2 2m14 0 2-2M1 12h2m18 0h2',
  down: 'm6 9 6 6 6-6',
};

function ReportIcon({ name, size = 24 }: { name: keyof typeof lines; size?: number }) {
  return <svg aria-hidden width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.55" strokeLinecap="round" strokeLinejoin="round"><path d={lines[name]} /></svg>;
}

const filters = [
  { label: '비교 기준 선택', icon: 'chart' },
  { label: '다운로드 형식', icon: 'download' },
] as const;

function ReportCard({ title, trailing, children }: { title: string; trailing?: ReactNode; children: ReactNode }) {
  return <Card component="article" sx={{ minWidth: 0, p: 2 }}>
    <Stack spacing={1.5}>
      <Stack direction="row" justifyContent="space-between" alignItems="center" flexWrap="wrap" gap={1}>
        <Typography component="h2" variant="h6" fontWeight={900}>{title}</Typography>
        {trailing}
      </Stack>
      <Divider />
      {children}
    </Stack>
  </Card>;
}

function PanelState({ icon, title, detail, compact }: { icon: ReactNode; title: string; detail: string; compact?: boolean }) {
  return <Stack alignItems="center" justifyContent="center" spacing={.75} sx={{ position: 'relative', textAlign: 'center', flex: 1, minHeight: compact ? 82 : 188, px: 1 }}>
    <Stack direction={compact ? 'row' : 'column'} alignItems="center" spacing={compact ? 1.25 : 1}>
      <Box aria-hidden sx={{ display: 'grid', placeItems: 'center', width: compact ? 42 : 80, height: compact ? 42 : 80, bgcolor: settingsColors.icon, borderRadius: '50%', flexShrink: 0 }}>
        {icon}
      </Box>
      <Typography fontWeight={900} fontSize={compact ? 17 : 19}>{title}</Typography>
    </Stack>
    <Typography variant="body2" color="text.secondary">{detail}</Typography>
  </Stack>;
}

export function CrmAnalysisReport({ report, summaryReport, noShowReport, loading, error, noShowError, days, onDaysChange, onRefresh }: {
  report: DailyReport | null; summaryReport: SummaryReport | null; noShowReport: NoShowReport | null; loading: boolean; error: string; noShowError: string; days: number;
  onDaysChange: (days: number) => void; onRefresh: () => void;
}) {
  const paid = summaryReport?.paid_totals_by_currency ?? report?.paid_totals_by_currency ?? [];
  const refunds = summaryReport?.paid_totals_by_currency ?? report?.refund_totals_by_currency ?? [];
  const net = summaryReport?.paid_totals_by_currency ?? report?.net_totals_by_currency ?? [];
  const values = [
    report ? totalsFor(paid, 'paid_amount') : '—',
    report ? totalsFor(refunds, 'refund_amount') : '—',
    report ? totalsFor(net, 'net_amount') : '—',
    report ? report.visit_count.toLocaleString('ko-KR') + '건' : '—',
  ];
  const hasActivity = Boolean(report?.daily.some((day) => day.visit_count > 0 || day.paid_totals_by_currency.some((item) => Number(item.paid_amount) !== 0) || (day.refund_totals_by_currency ?? []).some((item) => Number(item.refund_amount) !== 0)));
  return <Stack component="section" spacing={2.5} sx={{ p: crmPagePadding }}>
    <CrmPageHeading title="분석 리포트" description="실제 방문과 가상 POS 결제 기록을 매장 영업일 기준으로 확인합니다.">
      <Stack direction="row" flexWrap="wrap" gap={1}>
        <Button variant="outlined" startIcon={<CrmGlyph name="refresh" />} disabled={loading} onClick={onRefresh}>새로고침</Button>
        <Button variant="contained" startIcon={<CrmGlyph name="download" />} disabled>내보내기</Button>
      </Stack>
    </CrmPageHeading>
    <Stack direction="row" gap={1.25} flexWrap="wrap" alignItems="center">
      <TextField select size="small" label="기간 선택" value={days} onChange={(event) => onDaysChange(Number(event.target.value))} sx={{ minWidth: 195 }}>
        <MenuItem value={7}>최근 7일</MenuItem><MenuItem value={30}>최근 30일</MenuItem>
      </TextField>
      {filters.map(({ label, icon }) => <Button key={label} variant="outlined" disabled startIcon={<CrmGlyph name={icon} size={19} />} endIcon={<ReportIcon name="down" size={17} />}
        sx={{ minWidth: 195, justifyContent: 'flex-start', '& .MuiButton-endIcon': { ml: 'auto', pl: 2 } }}>{label}</Button>)}
      <Typography variant="body2" color="text.secondary">비교 기준·다운로드 미연결</Typography>
    </Stack>
    {loading && <Alert severity="info">리포트를 불러오는 중입니다.</Alert>}
    {error && <Alert severity="error">리포트를 불러오지 못했습니다: {error}</Alert>}
    {report && <Typography variant="body2" color="text.secondary">{report.daily[0]?.date} ~ {report.daily.at(-1)?.date} · 총 방문 인원 {report.visitor_count.toLocaleString('ko-KR')}명 · 방문은 입장일, 결제는 결제일 기준입니다.</Typography>}
    <Box sx={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(min(100%, 190px), 1fr))', gap: 1.5 }}>
    {[{ label: '결제액', detail: '선택 기간의 결제 합계', icon: <ReportIcon name="sales" size={30} /> }, { label: '환불액', detail: '선택 기간의 환불 합계', icon: <CrmGlyph name="refresh" size={30} /> }, { label: '순매출', detail: '결제액에서 환불액을 제외한 금액', icon: <CrmGlyph name="chart" size={30} /> }, { label: '총방문', detail: '선택 기간의 총 방문 수', icon: <CrmGlyph name="people" size={30} /> }].map(({ label, detail, icon }, index) => <Card component="article" key={label} sx={{ minHeight: 120, p: 2 }}>
        <Stack direction="row" gap={1.5}>
          <Box aria-hidden sx={{ display: 'grid', placeItems: 'center', width: 51, height: 51, bgcolor: settingsColors.icon, borderRadius: 2, flexShrink: 0 }}>{icon}</Box>
          <Box>
            <Typography component="h2" fontWeight={800}>{label}</Typography>
            <Typography fontSize={27} fontWeight={900} lineHeight={1.25} aria-label={index > 1 ? '집계 미연결' : undefined}>{values[index]}</Typography>
            <Typography variant="body2" color="text.secondary">{detail}</Typography>
          </Box>
        </Stack>
      </Card>)}
    </Box>
    <ReportCard title={`예약·노쇼 현황 · 최근 ${days}일`}>
      {noShowError && <Alert severity="error">노쇼 현황을 불러오지 못했습니다: {noShowError}</Alert>}
      {noShowReport ? <Box sx={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(140px, 1fr))', gap: 1.5 }}>
        {([{ label: '예약', count: noShowReport.reservation_count }, { label: '유예 만료', count: noShowReport.grace_expired_count }, { label: '확정 노쇼', count: noShowReport.no_show_count }, { label: '취소', count: noShowReport.cancelled_count }]).map(({ label, count }) => <Card key={label} variant="outlined" sx={{ p: 1.5 }}><Typography variant="body2" color="text.secondary">{label}</Typography><Typography variant="h5" fontWeight={900}>{count.toLocaleString('ko-KR')}건</Typography></Card>)}
      </Box> : <Typography color="text.secondary">{loading ? '노쇼 현황을 불러오는 중입니다.' : '노쇼 현황을 확인할 수 없습니다.'}</Typography>}
    </ReportCard>
    <Box sx={{ display: 'grid', gridTemplateColumns: { xs: 'minmax(0,1fr)', lg: 'minmax(0, 1.85fr) minmax(0,1fr)' }, gap: 1.5 }}>
      <ReportCard title="매출·방문 추이" trailing={<Stack direction="row" spacing={2}>
        {[['순매출', '#2769CF'], ['방문', '#91B9F6']].map(([label, color]) => <Stack key={label} direction="row" spacing={.6} alignItems="center">
          <Box aria-hidden sx={{ width: 10, height: 10, borderRadius: '50%', bgcolor: color }} /><Typography variant="caption">{label}</Typography>
        </Stack>)}
      </Stack>}>
        {report && hasActivity ? <CrmTrendBars report={report} showVisits /> : <Box sx={{ position: 'relative', display: 'flex', alignItems: 'stretch', minHeight: 224 }}>
          <Box aria-hidden sx={{ position: 'absolute', inset: '14% 2% 5% 4%', borderLeft: 1, borderBottom: 1, borderColor: 'divider', backgroundImage: 'linear-gradient(to bottom, #E8EDF5 1px, transparent 1px)', backgroundSize: '100% 25%', pointerEvents: 'none' }} />
          <PanelState icon={<CrmGlyph name="chart" size={36} />} title={loading ? '분석 데이터를 불러오는 중입니다.' : error ? '분석 데이터를 불러오지 못했습니다.' : '분석 데이터가 아직 없습니다.'} detail={report ? '선택한 기간의 방문 및 결제 기록이 없습니다.' : '위의 조회 상태를 확인해 주세요.'} />
        </Box>}
      </ReportCard>
      <ReportCard title="시간대 분석">
        <Box sx={{ display: 'flex', minHeight: 224 }}>
          <PanelState icon={<ReportIcon name="clock" size={38} />} title="시간대 분석이 연결되지 않았습니다." detail="시간대별 집계가 연결되면 매출과 방문 분포를 표시합니다." />
        </Box>
      </ReportCard>
    </Box>
    <ReportCard title="인사이트 요약">
      <PanelState compact icon={<ReportIcon name="light" size={28} />} title="인사이트 생성이 연결되지 않았습니다." detail="분석 기능이 연결되면 매출과 고객 행동 변화에 대한 요약을 표시합니다." />
    </ReportCard>
    {report && <>
      <Card><CardContent><Typography variant="h6" fontWeight={900} gutterBottom>일별 방문·매출 기록</Typography>
        <TableContainer tabIndex={0} role="region" aria-label="일별 분석 리포트"><Table size="small"><TableHead><TableRow><TableCell>매장 날짜</TableCell><TableCell align="right">방문</TableCell><TableCell align="right">인원</TableCell><TableCell align="right">결제액</TableCell><TableCell align="right">환불액</TableCell><TableCell align="right">순매출</TableCell></TableRow></TableHead><TableBody>
          {report.daily.map((day) => <TableRow key={day.date}><TableCell>{day.date}</TableCell><TableCell align="right">{day.visit_count}건</TableCell><TableCell align="right">{day.visitor_count}명</TableCell><TableCell align="right">{totalsFor(day.paid_totals_by_currency, 'paid_amount')}</TableCell><TableCell align="right">{totalsFor(day.refund_totals_by_currency ?? [], 'refund_amount')}</TableCell><TableCell align="right">{totalsFor(day.net_totals_by_currency ?? day.paid_totals_by_currency.map((item) => ({ currency: item.currency, net_amount: item.paid_amount })), 'net_amount')}</TableCell></TableRow>)}
        </TableBody></Table></TableContainer>
      </CardContent></Card>
    </>}
  </Stack>;
}
