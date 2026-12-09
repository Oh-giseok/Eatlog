import React from 'react';
import { Box, Button, Card, CardContent, Chip, Stack, Table, TableBody, TableCell, TableContainer, TableHead, TableRow, Typography } from '@mui/material';
import { bookingRequest, localDate, reservationName, reservationStatus, type LiveTable, type Reservation, type StoreDay, type Waiting } from './crm-booking-data';
import { settingsColors } from './crm-settings-theme';
import { CrmEmptyState, CrmPageHeading, crmPagePadding } from './crm-page-ui';
import { CrmTrendBars, reportAmount, type DailyReport } from './crm-report';

type DashboardData = {
  day: StoreDay | null; reservations: Reservation[] | null; waiting: Waiting[] | null;
  report: DailyReport | null; tables: LiveTable[] | null;
};
type DashboardProps = {
  storeId: string; storeName: string; onOpenPos: () => void; onExport: () => void;
  onReservations: () => void; onWaitlist: () => void; onTables: () => void;
};
const emptyData: DashboardData = { day: null, reservations: null, waiting: null, report: null, tables: null };
const failed = '조회할 수 없습니다.';
const iconPath = {
  calendar: 'M4 6h16a1 1 0 0 1 1 1v13H3V7a1 1 0 0 1 1-1ZM7 3v6m10-6v6M3 11h18',
  people: 'M15 8a3 3 0 1 1-6 0 3 3 0 0 1 6 0ZM5 20v-2a5 5 0 0 1 5-5h4a5 5 0 0 1 5 5v2M2 18v-1a4 4 0 0 1 3-4m17 5v-1a4 4 0 0 0-3-4',
  shop: 'M3 10l2-5h14l2 5M4 10v10h16V10M3 10a3 3 0 0 0 6 0 3 3 0 0 0 6 0 3 3 0 0 0 6 0M10 20v-5h4v5',
  sales: 'M4 6c0-2 16-2 16 0s-16 2-16 0Zm0 0v5c0 2 16 2 16 0V6M4 11v5c0 2 16 2 16 0v-5M4 16v3c0 2 16 2 16 0v-3',
  chart: 'M4 20h16M7 16v-4m5 4V8m5 8V4',
  seat: 'M3 7h18v5H3zM6 12l-2 6m14-6 2 6M12 12v6',
};

function DashboardIcon({ name }: { name: keyof typeof iconPath }) {
  return <Box aria-hidden sx={{ width: 48, height: 48, flexShrink: 0, borderRadius: 2, bgcolor: settingsColors.selected, display: 'grid', placeItems: 'center' }}>
    <svg width="25" height="25" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round"><path d={iconPath[name]} /></svg>
  </Box>;
}

function EmptyPanel({ icon, label, detail }: { icon: keyof typeof iconPath; label: string; detail?: string }) {
  return <CrmEmptyState title={label} detail={detail} icon={<svg width="30" height="30" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round"><path d={iconPath[icon]} /></svg>} />;
}

const valueOf = <T,>(result: PromiseSettledResult<T>) => result.status === 'fulfilled' ? result.value : null;
const amount = (count: number | null, unit: string, capped = false) => count === null || (capped && count === 0)
  ? '—' : `${count.toLocaleString('ko-KR')}${unit}${capped ? ' 이상' : ''}`;
const tableSlices = [
  { label: '이용 가능', color: '#BFD3EB' },
  { label: '예약·호출 보류', color: '#4777A8' },
  { label: '이용 중', color: '#102841' },
];

export function CrmDashboard({ storeId, storeName, onOpenPos, onExport, onReservations, onWaitlist, onTables }: DashboardProps) {
  const [data, setData] = React.useState(emptyData);
  const [loading, setLoading] = React.useState(true);
  const [refresh, setRefresh] = React.useState(0);
  const base = `/stores/${encodeURIComponent(storeId)}`;
  React.useEffect(() => {
    const controller = new AbortController();
    const read = <T,>(path: string) => bookingRequest<T>(`${base}${path}`, { signal: controller.signal });
    setLoading(true);
    void Promise.allSettled([read<StoreDay>('/pos/hours'), read<Reservation[]>('/reservations'), read<Waiting[]>('/waitlist'), read<DailyReport>('/crm/daily-report?days=7'), read<LiveTable[]>('/visits/tables')]).then(([day, reservations, waiting, report, tables]) => {
      if (controller.signal.aborted) return;
      setData({ day: valueOf(day), reservations: valueOf(reservations), waiting: valueOf(waiting), report: valueOf(report), tables: valueOf(tables) });
      setLoading(false);
    });
    return () => controller.abort();
  }, [base, refresh]);
  const day = data.report
    ? { local_date: data.report.daily.at(-1)?.date ?? '', timezone: data.report.timezone }
    : data.day;
  const sameDay = (value: string) => day !== null && localDate(value, day.timezone) === day.local_date;
  const reservations = day && data.reservations?.filter((row) => sameDay(row.scheduled_start));
  const queue = data.waiting?.filter((row) => row.status === 'waiting' || row.status === 'called');
  const admissions = day && data.waiting?.filter((row) => row.status === 'admitted' && row.service_date === day.local_date);
  const todayReport = data.report?.daily.at(-1);
  const sales = todayReport?.paid_totals_by_currency ?? [];
  const refunds = todayReport?.refund_totals_by_currency ?? [];
  const net = todayReport?.net_totals_by_currency ?? [];
  const tableCounts = data.tables && [
    data.tables.filter((table) => !table.is_blocked && !table.is_occupied).length,
    data.tables.filter((table) => table.is_blocked && !table.is_occupied).length,
    data.tables.filter((table) => table.is_occupied).length,
  ];
  const tableTotal = data.tables?.length ?? 0;
  const tableGradient = tableCounts && tableTotal
    ? `conic-gradient(${tableSlices.map(({ color }, i) => `${color} ${tableCounts.slice(0, i).reduce((sum, count) => sum + count, 0) / tableTotal * 100}% ${tableCounts.slice(0, i + 1).reduce((sum, count) => sum + count, 0) / tableTotal * 100}%`).join(', ')})`
    : undefined;
  const indicators = [
    { label: '오늘 예약', icon: 'calendar', value: amount(reservations?.length ?? null, '건', data.reservations?.length === 200), detail: reservations ? '오늘 예약 목록 기준' : failed },
    { label: '현재 웨이팅', icon: 'people', value: amount(queue?.length ?? null, '팀', data.waiting?.length === 200), detail: queue ? '대기·호출 중인 팀' : failed },
    { label: '오늘 방문', icon: 'shop', value: amount(todayReport?.visitor_count ?? null, '명'), detail: todayReport ? '실제 입장한 방문 인원' : failed },
    { label: '오늘 매출', icon: 'sales', value: todayReport ? `순매출 ${net.length ? net.map((item) => reportAmount(item.net_amount, item.currency)).join(' · ') : sales.length ? sales.map((item) => reportAmount(item.paid_amount, item.currency)).join(' · ') : '₩0'}` : '—', detail: todayReport ? `결제 ${sales.length ? sales.map((item) => reportAmount(item.paid_amount, item.currency)).join(' · ') : '₩0'} · 환불 ${refunds.length ? refunds.map((item) => reportAmount(item.refund_amount, item.currency)).join(' · ') : '₩0'}` : failed },
  ] as const;
  return <Stack spacing={2} sx={{ p: crmPagePadding, minWidth: 0 }}>
    <CrmPageHeading title="대시보드" description={`${storeName} 운영과 고객관리를 한곳에서 확인하세요.`}>
      <Stack direction="row" gap={1} flexWrap="wrap" alignItems="center">
        {day && <Chip icon={<span aria-hidden>▦</span>} label={new Date(`${day.local_date}T00:00:00Z`).toLocaleDateString('ko-KR', { timeZone: 'UTC', year: 'numeric', month: '2-digit', day: '2-digit', weekday: 'short' })} variant="outlined" />}
        <Button variant="outlined" onClick={onOpenPos}>가상 POS 열기</Button>
        <Button variant="outlined" onClick={onExport}>내보내기</Button>
        <Button variant="contained" disabled={loading} onClick={() => setRefresh((value) => value + 1)}>새로고침</Button>
      </Stack>
    </CrmPageHeading>
    <Box sx={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(min(100%, 195px), 1fr))', gap: 1.5 }}>
      {indicators.map((item) => <Card key={item.label}><CardContent><Stack direction="row" spacing={1.5}>
        <DashboardIcon name={item.icon} /><Stack sx={{ minWidth: 0 }}><Typography fontWeight={800}>{item.label}</Typography>
        <Typography variant="h5" fontWeight={900}>{loading ? '—' : item.value}</Typography>
        <Typography variant="caption" color="text.secondary">{loading ? '불러오는 중' : item.detail}</Typography></Stack>
      </Stack></CardContent></Card>)}
    </Box>
    <Box sx={{ display: 'grid', gridTemplateColumns: { xs: '1fr', lg: 'minmax(0, 1.1fr) minmax(0, 1fr)' }, gap: 1.5 }}>
      <Card><CardContent><Typography variant="h6" fontWeight={900} gutterBottom>매출 · 방문 추이</Typography>{data.report
        ? <CrmTrendBars report={data.report} />
        : <EmptyPanel icon="chart" label={loading ? '추이를 불러오는 중입니다.' : '추이를 불러오지 못했습니다.'} detail={loading ? undefined : '리포트 조회 권한과 API 연결을 확인해 주세요.'} />}</CardContent></Card>
      <Card><CardContent>
        <Stack direction="row" justifyContent="space-between" gap={1}><Typography variant="h6" fontWeight={900}>오늘 예약 현황</Typography><Button size="small" onClick={onReservations}>전체보기 ›</Button></Stack>
        {loading || !reservations?.length ? <EmptyPanel icon="calendar" label={loading ? '예약을 불러오는 중입니다.' : reservations ? '오늘 등록된 예약이 없습니다.' : '예약 현황을 불러오지 못했습니다.'} /> :
          <TableContainer tabIndex={0} role="region" aria-label="오늘 예약 표" sx={{ mt: 1 }}><Table size="small" sx={{ whiteSpace: 'nowrap' }}><TableHead sx={{ bgcolor: settingsColors.background }}><TableRow>{['시간', '고객명', '인원', '테이블', '상태'].map((text) => <TableCell key={text}>{text}</TableCell>)}</TableRow></TableHead><TableBody>
            {reservations.slice(0, 5).map((row) => <TableRow key={row.reservation_id}><TableCell>{new Date(row.scheduled_start).toLocaleTimeString('ko-KR', { timeZone: day?.timezone, hour: '2-digit', minute: '2-digit' })}</TableCell><TableCell component="th" scope="row">{reservationName(row)}</TableCell><TableCell>{row.party_size}명</TableCell><TableCell>{row.table_label ?? '미배정'}</TableCell><TableCell><Chip size="small" label={reservationStatus(row.status)} /></TableCell></TableRow>)}
          </TableBody></Table></TableContainer>}
      </CardContent></Card>
    </Box>
    <Box sx={{ display: 'grid', gridTemplateColumns: { xs: '1fr', md: 'repeat(2, minmax(0, 1fr))', lg: 'repeat(3, minmax(0, 1fr))' }, gap: 1.5 }}>
      <Card><CardContent><Stack direction="row" justifyContent="space-between"><Typography variant="h6" fontWeight={900}>웨이팅 현황</Typography><Button size="small" onClick={onWaitlist}>전체보기 ›</Button></Stack>
        <Stack direction="row" justifyContent="space-around" spacing={1} sx={{ bgcolor: settingsColors.background, borderRadius: 2, py: 2, mt: 1, textAlign: 'center' }}>
          {[{ label: '대기 중', rows: queue?.filter((row) => row.status === 'waiting') }, { label: '호출 중', rows: queue?.filter((row) => row.status === 'called') }, { label: '입장 완료', rows: admissions }].map(({ label, rows }) => <Box key={label}><Typography variant="body2">{label}</Typography><Typography variant="h6" fontWeight={900}>{amount(loading ? null : rows?.length ?? null, '팀', data.waiting?.length === 200)}</Typography>{!loading && !rows && <Typography variant="caption" color="text.secondary">{failed}</Typography>}</Box>)}
        </Stack>
      </CardContent></Card>
      <Card><CardContent><Stack direction="row" justifyContent="space-between"><Typography variant="h6" fontWeight={900}>테이블 현황</Typography><Button size="small" onClick={onTables}>전체보기 ›</Button></Stack>
        {loading || !tableCounts || !tableTotal ? <EmptyPanel icon="seat" label={loading ? '불러오는 중입니다.' : tableCounts ? '발행된 배치도에 테이블이 없습니다.' : failed} /> :
          <Stack direction="row" alignItems="center" spacing={2} sx={{ mt: 2 }}>
            <Box sx={{ width: 82, height: 82, flexShrink: 0, p: '8px', borderRadius: '50%', background: tableGradient }}>
              <Box sx={{ height: '100%', bgcolor: '#fff', display: 'grid', placeContent: 'center', textAlign: 'center', borderRadius: '50%' }}><Typography variant="caption">전체</Typography><Typography fontWeight={900}>{tableTotal}개</Typography></Box>
            </Box>
            <Stack flex={1} spacing={0.5}>{tableSlices.map(({ label, color }, i) => <Stack direction="row" key={label} justifyContent="space-between" gap={1}><Stack direction="row" alignItems="center" gap={0.75}><Box aria-hidden sx={{ bgcolor: color, width: 9, height: 9, flexShrink: 0, borderRadius: '50%' }} /><Typography variant="body2">{label}</Typography></Stack><Typography variant="body2" fontWeight={800}>{tableCounts[i]}개</Typography></Stack>)}</Stack>
          </Stack>}
      </CardContent></Card>
      <Card><CardContent><Typography variant="h6" fontWeight={900}>다음 고객관리 행동</Typography><EmptyPanel icon="people" label="고객 추천 미연결" detail="추천 데이터가 연결되면 표시됩니다." /></CardContent></Card>
    </Box>
  </Stack>;
}
