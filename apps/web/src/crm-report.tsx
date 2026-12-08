import React from 'react';
import { Alert, Box, Button, Card, CardContent, Chip, Stack, Table, TableBody, TableCell, TableContainer, TableHead, TableRow, Typography } from '@mui/material';
import { bookingRequest } from './crm-booking-data';
import { CrmPageHeading, crmPagePadding } from './crm-page-ui';
import { settingsColors } from './crm-settings-theme';

export type MoneyTotal = { currency: string; paid_amount: string };
export type DailyReport = {
  store_id: string; timezone: string; days: number; period_start: string; period_end: string;
  visit_count: number; visitor_count: number; paid_totals_by_currency: MoneyTotal[];
  daily: { date: string; visit_count: number; visitor_count: number; paid_totals_by_currency: MoneyTotal[] }[];
};

export const reportAmount = (amount: string | number, currency: string) =>
  `${currency === 'KRW' ? '₩' : `${currency} `}${Number(amount).toLocaleString('ko-KR', { maximumFractionDigits: 2 })}`;

export function ReportTotals({ totals }: { totals: MoneyTotal[] }) {
  return <Stack direction="row" gap={1} flexWrap="wrap">
    {totals.length ? totals.map((item) => <Chip key={item.currency} label={reportAmount(item.paid_amount, item.currency)} />)
      : <Chip label="₩0" />}
  </Stack>;
}

export function CrmTrendBars({ report }: { report: DailyReport }) {
  const currencies = [...new Set(report.paid_totals_by_currency.map((item) => item.currency))];
  const [choice, setChoice] = React.useState('KRW');
  const currency = currencies.includes(choice) ? choice : currencies.includes('KRW') ? 'KRW' : currencies[0] ?? 'KRW';
  const amounts = report.daily.map((day) => Number(day.paid_totals_by_currency.find((item) => item.currency === currency)?.paid_amount ?? 0));
  const max = Math.max(1, ...amounts);
  return <Stack spacing={1.25}>
    <Typography variant="body2" color="text.secondary">결제일 기준 · 매장 시간대 {report.timezone} · 환불 미반영</Typography>
    {currencies.length > 1 && <Stack direction="row" gap={0.5} flexWrap="wrap">{currencies.map((item) =>
      <Button key={item} size="small" variant={currency === item ? 'contained' : 'outlined'} onClick={() => setChoice(item)}>{item}</Button>)}</Stack>}
    {report.daily.map((day, index) => <Stack key={day.date} direction="row" alignItems="center" gap={1}>
      <Typography variant="caption" sx={{ width: 49, flexShrink: 0 }}>{day.date.slice(5)}</Typography>
      <Box sx={{ height: 14, flex: 1, bgcolor: settingsColors.background, borderRadius: 1, overflow: 'hidden' }}
        role="img" aria-label={`${day.date} 결제 ${reportAmount(amounts[index], currency)}`}>
        <Box sx={{ height: '100%', width: `${amounts[index] / max * 100}%`, bgcolor: settingsColors.navy }} />
      </Box>
      <Typography variant="caption" fontWeight={800} sx={{ minWidth: 80, textAlign: 'right' }}>{reportAmount(amounts[index], currency)}</Typography>
      <Typography variant="caption" color="text.secondary" sx={{ minWidth: 38, textAlign: 'right' }}>{day.visit_count}건</Typography>
    </Stack>)}
  </Stack>;
}

export function CrmReport({ storeId }: { storeId: string }) {
  const [days, setDays] = React.useState(7);
  const [refresh, setRefresh] = React.useState(0);
  const [report, setReport] = React.useState<DailyReport | null>(null);
  const [loading, setLoading] = React.useState(true);
  const [error, setError] = React.useState('');
  React.useEffect(() => {
    const controller = new AbortController();
    setLoading(true); setError(''); setReport(null);
    void bookingRequest<DailyReport>(`/stores/${encodeURIComponent(storeId)}/crm/daily-report?days=${days}`, { signal: controller.signal })
      .then((result) => { if (!controller.signal.aborted) setReport(result); })
      .catch((cause) => { if (!controller.signal.aborted) setError(cause instanceof Error ? cause.message : '조회 실패'); })
      .finally(() => { if (!controller.signal.aborted) setLoading(false); });
    return () => controller.abort();
  }, [storeId, days, refresh]);
  return <Stack spacing={2} sx={{ p: crmPagePadding }}>
    <CrmPageHeading title="분석 리포트" description="실제 방문과 가상 POS 결제 기록을 매장 영업일 기준으로 확인합니다.">
      <Stack direction="row" gap={1} flexWrap="wrap">
        {[7, 30].map((value) => <Button key={value} variant={days === value ? 'contained' : 'outlined'} onClick={() => setDays(value)}>최근 {value}일</Button>)}
        <Button variant="outlined" onClick={() => setRefresh((value) => value + 1)}>새로고침</Button>
      </Stack>
    </CrmPageHeading>
    {loading && <Alert severity="info">리포트를 불러오는 중입니다.</Alert>}
    {error && <Alert severity="error">리포트를 불러오지 못했습니다: {error}</Alert>}
    {report && <>
      <Typography variant="body2" color="text.secondary">{report.daily[0]?.date} ~ {report.daily.at(-1)?.date} · 방문은 입장일, 결제는 결제일 기준입니다.</Typography>
      <Box sx={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(180px, 1fr))', gap: 1.5 }}>
        <Card><CardContent><Typography color="text.secondary">실제 방문</Typography><Typography variant="h5" fontWeight={900}>{report.visit_count.toLocaleString('ko-KR')}건</Typography></CardContent></Card>
        <Card><CardContent><Typography color="text.secondary">방문 인원</Typography><Typography variant="h5" fontWeight={900}>{report.visitor_count.toLocaleString('ko-KR')}명</Typography></CardContent></Card>
        <Card><CardContent><Typography color="text.secondary">가상 POS 결제액</Typography><ReportTotals totals={report.paid_totals_by_currency} /></CardContent></Card>
      </Box>
      <Card><CardContent><Typography variant="h6" fontWeight={900} gutterBottom>날짜별 결제 추이</Typography><CrmTrendBars report={report} /></CardContent></Card>
      <Card><CardContent><Typography variant="h6" fontWeight={900} gutterBottom>일별 방문·결제 기록</Typography>
        <TableContainer tabIndex={0} role="region" aria-label="일별 분석 리포트"><Table size="small"><TableHead><TableRow><TableCell>매장 날짜</TableCell><TableCell align="right">방문</TableCell><TableCell align="right">인원</TableCell><TableCell align="right">결제액</TableCell></TableRow></TableHead><TableBody>
          {report.daily.map((day) => <TableRow key={day.date}><TableCell>{day.date}</TableCell><TableCell align="right">{day.visit_count}건</TableCell><TableCell align="right">{day.visitor_count}명</TableCell><TableCell align="right">{day.paid_totals_by_currency.length ? day.paid_totals_by_currency.map((item) => reportAmount(item.paid_amount, item.currency)).join(' · ') : '₩0'}</TableCell></TableRow>)}
        </TableBody></Table></TableContainer>
      </CardContent></Card>
    </>}
  </Stack>;
}
