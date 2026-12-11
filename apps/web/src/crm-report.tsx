import React from 'react';
import { Box, Button, Chip, Stack, Typography } from '@mui/material';
import { bookingRequest } from './crm-booking-data';
import { CrmAnalysisReport } from './crm-analysis-report';
import { CrmAiHistory } from './crm-ai-history';
import { settingsColors } from './crm-settings-theme';

export type MoneyTotal = { currency: string; paid_amount: string };
export type RefundTotal = { currency: string; refund_amount: string };
export type NetTotal = { currency: string; net_amount: string };
export type DailyReport = {
  store_id: string; timezone: string; days: number; period_start: string; period_end: string;
  visit_count: number; visitor_count: number; paid_totals_by_currency: MoneyTotal[]; refund_totals_by_currency?: RefundTotal[]; net_totals_by_currency?: NetTotal[];
  daily: { date: string; visit_count: number; visitor_count: number; paid_totals_by_currency: MoneyTotal[]; refund_totals_by_currency?: RefundTotal[]; net_totals_by_currency?: NetTotal[] }[];
};

export type NoShowReport = { store_id: string; timezone: string; days: number; period_start: string; period_end: string; reservation_count: number; no_show_count: number; grace_expired_count: number; cancelled_count: number; daily: { date: string; reservation_count: number; no_show_count: number; grace_expired_count: number; cancelled_count: number }[] };
export type SummaryReport = { store_id: string; period_start: string; period_end: string; visit_count: number; completed_visit_count: number; paid_totals_by_currency: { currency: string; paid_amount: string | number; refund_amount: string | number; net_amount: string | number }[] };

export const reportAmount = (amount: string | number, currency: string) =>
  `${currency === 'KRW' ? '₩' : `${currency} `}${Number(amount).toLocaleString('ko-KR', { maximumFractionDigits: 2 })}`;

export const totalsFor = (items: { currency: string; [key: string]: string | number }[], field: string) => items.map((item) => reportAmount(item[field] ?? 0, item.currency)).join(' · ') || '₩0';

export function ReportTotals({ totals }: { totals: MoneyTotal[] }) {
  return <Stack direction="row" gap={1} flexWrap="wrap">
    {totals.length ? totals.map((item) => <Chip key={item.currency} label={reportAmount(item.paid_amount, item.currency)} />)
      : <Chip label="₩0" />}
  </Stack>;
}

export function CrmTrendBars({ report, showVisits = false }: { report: DailyReport; showVisits?: boolean }) {
  const currencies = [...new Set([...report.paid_totals_by_currency, ...(report.refund_totals_by_currency ?? []), ...(report.net_totals_by_currency ?? [])].map((item) => item.currency))];
  const [choice, setChoice] = React.useState('KRW');
  const currency = currencies.includes(choice) ? choice : currencies.includes('KRW') ? 'KRW' : currencies[0] ?? 'KRW';
  const amounts = report.daily.map((day) => Number(day.net_totals_by_currency?.find((item) => item.currency === currency)?.net_amount ?? day.paid_totals_by_currency.find((item) => item.currency === currency)?.paid_amount ?? 0));
  const max = Math.max(1, ...amounts);
  const maxVisits = Math.max(1, ...report.daily.map((day) => day.visit_count));
  if (showVisits) {
    const positiveMax = Math.max(1, ...amounts, 0);
    const negativeMax = Math.max(0, ...amounts.map((amount) => -amount));
    const topHeight = 200;
    const bottomHeight = negativeMax > 0 ? 52 : 0;
    return <Stack spacing={1.5}>
      <Typography variant="body2" color="text.secondary">매장 시간대 {report.timezone} · 순매출은 결제일 결제액에서 환불 처리일 환불액을 뺀 금액입니다.</Typography>
      {currencies.length > 1 && <Stack direction="row" gap={0.5} flexWrap="wrap">{currencies.map((item) =>
        <Button key={item} size="small" variant={currency === item ? 'contained' : 'outlined'} onClick={() => setChoice(item)}>{item}</Button>)}</Stack>}
      <Stack direction="row" gap={2} alignItems="center"><Typography variant="caption" fontWeight={800}>순매출 ({currency})</Typography><Typography variant="caption" fontWeight={800} sx={{ ml: 'auto' }}>방문 (건)</Typography></Stack>
      <Stack direction="row" alignItems="flex-start" gap={1}>
      <Box sx={{ width: 70, height: topHeight + bottomHeight, flexShrink: 0, position: 'relative' }}>
        <Typography variant="caption" sx={{ position: 'absolute', top: 0, right: 0 }}>{reportAmount(positiveMax, currency)}</Typography>
        <Typography variant="caption" sx={{ position: 'absolute', top: topHeight / 2, right: 0 }}>{reportAmount(positiveMax / 2, currency)}</Typography>
        <Typography variant="caption" sx={{ position: 'absolute', top: topHeight - 10, right: 0 }}>{reportAmount(0, currency)}</Typography>
        {negativeMax > 0 && <Typography variant="caption" sx={{ position: 'absolute', bottom: 0, right: 0 }}>{reportAmount(-negativeMax, currency)}</Typography>}
      </Box>
      <Box sx={{ overflowX: 'auto', pb: 1, flex: 1, minWidth: 0 }}>
        <Box sx={{ minWidth: Math.max(560, report.daily.length * 52), position: 'relative' }}>
          <Box sx={{ position: 'absolute', top: 0, left: 0, right: 0, height: topHeight, pointerEvents: 'none', backgroundImage: 'linear-gradient(to bottom, #E8EDF5 1px, transparent 1px)', backgroundSize: '100% 25%' }} />
          <Box sx={{ position: 'absolute', top: topHeight, left: 0, right: 0, borderTop: '1px solid', borderColor: 'text.secondary', pointerEvents: 'none' }} />
          <Box sx={{ display: 'flex', borderBottom: 1, borderColor: 'divider', height: topHeight + bottomHeight }}>
            {report.daily.map((day, index) => {
              const amount = amounts[index];
              const positive = Math.max(0, amount);
              const negative = Math.max(0, -amount);
              return <Box key={day.date} sx={{ flex: 1, minWidth: 0, position: 'relative', display: 'flex', alignItems: 'flex-end', justifyContent: 'center', gap: '12%', px: .5, pb: `${bottomHeight}px`, boxSizing: 'border-box' }}>
                <Box role="img" aria-label={`${day.date} 순매출 ${reportAmount(amount, currency)}`} title={`${day.date} 순매출 ${reportAmount(amount, currency)}`}
                  sx={{ position: 'relative', width: '35%', maxWidth: 32, height: positive ? `${positive / positiveMax * topHeight}px` : 0, minHeight: positive ? 3 : 0, bgcolor: '#2769CF', borderRadius: '4px 4px 0 0' }} />
                {negative > 0 && <Box role="img" aria-label={`${day.date} 순매출 ${reportAmount(amount, currency)}`} title={`${day.date} 순매출 ${reportAmount(amount, currency)}`}
                  sx={{ position: 'absolute', left: '16%', bottom: 0, width: '35%', maxWidth: 32, height: `${negative / negativeMax * bottomHeight}px`, bgcolor: '#2769CF', borderRadius: '0 0 4px 4px' }} />}
                <Box role="img" aria-label={`${day.date} 방문 ${day.visit_count}건`} title={`${day.date} 방문 ${day.visit_count}건`}
                  sx={{ width: '35%', maxWidth: 32, height: day.visit_count ? `${day.visit_count / maxVisits * topHeight}px` : 0, minHeight: day.visit_count ? 3 : 0, bgcolor: '#72D8C5', borderRadius: '4px 4px 0 0' }} />
              </Box>;
            })}
          </Box>
          <Box sx={{ display: 'flex', pt: 1 }}>{report.daily.map((day) => <Typography key={day.date} variant="caption" align="center" sx={{ flex: 1, minWidth: 0 }}>{day.date.slice(5)}</Typography>)}</Box>
        </Box>
      </Box>
      <Box sx={{ width: 42, height: topHeight, flexShrink: 0, display: 'flex', flexDirection: 'column', justifyContent: 'space-between' }}>
        <Typography variant="caption">{maxVisits}건</Typography><Typography variant="caption">{Math.round(maxVisits / 2)}건</Typography><Typography variant="caption">0건</Typography>
      </Box>
      </Stack>
      <Stack direction="row" gap={2} flexWrap="wrap"><Typography variant="caption"><Box component="span" sx={{ display: 'inline-block', width: 10, height: 10, mr: .75, bgcolor: '#2769CF' }} />순매출</Typography><Typography variant="caption"><Box component="span" sx={{ display: 'inline-block', width: 10, height: 10, mr: .75, bgcolor: '#72D8C5' }} />방문</Typography></Stack>
    </Stack>;
  }
  return <Stack spacing={1.25}>
    <Typography variant="body2" color="text.secondary">방문일 및 환불 처리일 기준 · 매장 시간대 {report.timezone} · 차트는 순매출</Typography>
    {currencies.length > 1 && <Stack direction="row" gap={0.5} flexWrap="wrap">{currencies.map((item) =>
      <Button key={item} size="small" variant={currency === item ? 'contained' : 'outlined'} onClick={() => setChoice(item)}>{item}</Button>)}</Stack>}
    {report.daily.map((day, index) => <Stack key={day.date} direction="row" alignItems="center" gap={1}>
      <Typography variant="caption" sx={{ width: 49, flexShrink: 0 }}>{day.date.slice(5)}</Typography>
      <Box sx={{ height: 14, flex: 1, bgcolor: settingsColors.background, borderRadius: 1, overflow: 'hidden' }}
        role="img" aria-label={`${day.date} 순매출 ${reportAmount(amounts[index], currency)}`}>
        <Box sx={{ height: '100%', width: `${amounts[index] / max * 100}%`, bgcolor: showVisits ? '#2769CF' : settingsColors.navy }} />
      </Box>
      {showVisits && <Box role="img" aria-label={`${day.date} 방문 ${day.visit_count}건`} sx={{ flex: 1, height: 14, bgcolor: settingsColors.background, borderRadius: 1, overflow: 'hidden' }}><Box sx={{ height: '100%', width: `${day.visit_count / maxVisits * 100}%`, bgcolor: '#91B9F6' }} /></Box>}
      <Typography variant="caption" fontWeight={800} sx={{ minWidth: 80, textAlign: 'right' }}>{reportAmount(amounts[index], currency)}</Typography>
      <Typography variant="caption" color="text.secondary" sx={{ minWidth: 38, textAlign: 'right' }}>{day.visit_count}건</Typography>
    </Stack>)}
  </Stack>;
}

export function CrmReport({ storeId, accountId, canManageFolders, onLoadAi, onDeleteAi, onOpenAi }: { storeId: string; accountId: string; canManageFolders: boolean; onLoadAi: (id: string) => void; onDeleteAi: (id: string) => void; onOpenAi: () => void }) {
  const [days, setDays] = React.useState(7);
  const [refresh, setRefresh] = React.useState(0);
  const [report, setReport] = React.useState<DailyReport | null>(null);
  const [noShowReport, setNoShowReport] = React.useState<NoShowReport | null>(null);
  const [summaryReport, setSummaryReport] = React.useState<SummaryReport | null>(null);
  const [loading, setLoading] = React.useState(true);
  const [error, setError] = React.useState('');
  const [noShowError, setNoShowError] = React.useState('');
  React.useEffect(() => {
    const controller = new AbortController();
    setLoading(true); setError(''); setNoShowError(''); setReport(null); setNoShowReport(null); setSummaryReport(null);
    const base = `/stores/${encodeURIComponent(storeId)}/crm`;
    const tasks = [
      bookingRequest<DailyReport>(`${base}/daily-report?days=${days}`, { signal: controller.signal }).then(async (result) => {
        if (controller.signal.aborted) return;
        setReport(result);
        const params = new URLSearchParams({ start: result.period_start, end: result.period_end });
        try { setSummaryReport(await bookingRequest<SummaryReport>(`${base}/summary?${params}`, { signal: controller.signal })); }
        catch (cause) { if (!controller.signal.aborted) setError(cause instanceof Error ? cause.message : '요약 조회 실패'); }
      }).catch((cause) => { if (!controller.signal.aborted) setError(cause instanceof Error ? cause.message : '조회 실패'); }),
      bookingRequest<NoShowReport>(`${base}/no-show-report?days=${days}`, { signal: controller.signal }).then(setNoShowReport).catch((cause) => { if (!controller.signal.aborted) setNoShowError(cause instanceof Error ? cause.message : '조회 실패'); }),
    ];
    void Promise.all(tasks).finally(() => { if (!controller.signal.aborted) setLoading(false); });
    return () => controller.abort();
  }, [storeId, days, refresh]);
  return <>
    <CrmAnalysisReport report={report} summaryReport={summaryReport} noShowReport={noShowReport} loading={loading} error={error} noShowError={noShowError} days={days} onDaysChange={setDays} onRefresh={() => setRefresh((value) => value + 1)} />
    <CrmAiHistory key={`${accountId}:${storeId}`} storeId={storeId} accountId={accountId} canManageFolders={canManageFolders} onLoad={onLoadAi} onDelete={onDeleteAi} onOpen={onOpenAi} embedded />
  </>;
}
