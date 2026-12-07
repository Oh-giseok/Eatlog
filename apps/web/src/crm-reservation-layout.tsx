import React from 'react';
import { CrmEmptyState } from './crm-page-ui';
import { Alert, Box, Button, Card, CardContent, Chip, Stack, Typography } from '@mui/material';
import { bookingRequest, seatColor, seatState, type LiveTable } from './crm-booking-data';
import { settingsColors } from './crm-settings-theme';

export function CrmReservationLayout({ base, refresh, onEdit, onOpenPos }: {
  base: string; refresh: number; onEdit: () => void; onOpenPos: (visitId: string) => void;
}) {
  const [tables, setTables] = React.useState<LiveTable[] | null>(null);
  const [loading, setLoading] = React.useState(true);
  const [selectedId, setSelectedId] = React.useState<string>();
  React.useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    void bookingRequest<LiveTable[]>(`${base}/visits/tables`, { signal: controller.signal })
      .then((rows) => { if (!controller.signal.aborted) setTables(rows); })
      .catch(() => { if (!controller.signal.aborted) setTables(null); })
      .finally(() => { if (!controller.signal.aborted) setLoading(false); });
    return () => controller.abort();
  }, [base, refresh]);
  const canvas = tables?.[0];
  const selected = tables?.find((table) => table.table_id === selectedId);
  return <Box sx={{ display: 'grid', gridTemplateColumns: { xs: '1fr', lg: 'minmax(185px, 1fr) minmax(0, 2fr) minmax(175px, 0.85fr)' }, gap: 1.5 }}>
    <Card><CardContent><Stack spacing={1.5}>
      <Stack direction="row" justifyContent="space-between" alignItems="center" gap={1} flexWrap="wrap">
        <Typography variant="h6" fontWeight={900}>테이블 목록{tables ? ` (${tables.length}개)` : ''}</Typography>
        <Button size="small" variant="outlined" onClick={onEdit}>배치도 설정</Button>
      </Stack>
      {loading ? <Typography color="text.secondary">불러오는 중입니다.</Typography> :
        !tables ? <Alert severity="error">테이블 목록을 불러오지 못했습니다.</Alert> :
        !tables.length ? <CrmEmptyState title="발행된 테이블이 없습니다." /> :
        <Stack component="ul" spacing={0.5} sx={{ p: 0, m: 0, listStyle: 'none' }}>{tables.map((table) => <Box component="li" key={table.table_id}>
          <Button fullWidth aria-pressed={selectedId === table.table_id} onClick={() => setSelectedId(table.table_id)} sx={{ justifyContent: 'space-between', gap: 1, bgcolor: selectedId === table.table_id ? settingsColors.selected : undefined }}>
            <Box component="span" sx={{ overflowWrap: 'anywhere' }}>{table.label} · {table.max_capacity}인</Box>
            <Chip component="span" size="small" label={seatState(table)} sx={{ bgcolor: seatColor(table) }} />
          </Button>
        </Box>)}</Stack>}
    </Stack></CardContent></Card>
    <Card sx={{ minWidth: 0 }}><CardContent><Stack spacing={1.5}>
      <Stack direction="row" alignItems="center" justifyContent="space-between" gap={1} flexWrap="wrap"><Typography variant="h6" fontWeight={900}>좌석 배치도</Typography><Chip size="small" label="발행된 좌석 보기" variant="outlined" /></Stack>
      {canvas ? <Box className="crm-floor-plan-canvas" sx={{ position: 'relative', aspectRatio: `${canvas.canvas_width} / ${canvas.canvas_height}`, width: '100%', bgcolor: '#F5F7FA', border: '1px solid #CBD5E1', borderRadius: 1 }}>
        {tables?.map((table) => <Button key={table.table_id} variant="outlined" aria-label={`${table.label} · ${table.max_capacity}인 · ${seatState(table)}`} aria-pressed={selectedId === table.table_id} onClick={() => setSelectedId(table.table_id)}
          sx={{ position: 'absolute', left: `${Number(table.x) / canvas.canvas_width * 100}%`, top: `${Number(table.y) / canvas.canvas_height * 100}%`, width: `${Number(table.width) / canvas.canvas_width * 100}%`, height: `${Number(table.height) / canvas.canvas_height * 100}%`, transform: `rotate(${Number(table.rotation)}deg)`, minWidth: 0, p: 0, flexDirection: 'column', lineHeight: 1.15, bgcolor: seatColor(table), borderWidth: selectedId === table.table_id ? 2 : 1, overflow: 'clip' }}>
          <Typography component="span" fontWeight={900} fontSize={{ xs: 10, sm: 13 }} noWrap>{table.label}</Typography><Typography component="span" fontSize={{ xs: 9, sm: 12 }}>{table.max_capacity}인</Typography>
        </Button>)}
      </Box> : <Stack alignItems="center" justifyContent="center" sx={{ minHeight: 220, bgcolor: settingsColors.background }}><Typography>{loading ? '배치도를 불러오는 중입니다.' : tables ? '발행된 배치도가 없습니다.' : '배치도를 불러오지 못했습니다.'}</Typography></Stack>}
    </Stack></CardContent></Card>
    <Card><CardContent><Stack spacing={1.5}>
      <Typography variant="h6" fontWeight={900}>테이블 정보</Typography>
      {selected ? <>
        <Stack component="dl" spacing={1} sx={{ m: 0 }}>
          {[['테이블명', selected.label], ['수용 인원', `${selected.min_capacity}~${selected.max_capacity}명`], ['좌석 상태', seatState(selected)], ...(selected.current_party_size != null ? [['현재 인원', `${selected.current_party_size}명`]] : [])].map(([label, value]) => <Stack direction="row" justifyContent="space-between" gap={1} key={label} sx={{ borderBottom: '1px solid', borderColor: 'divider', pb: 1 }}><Typography component="dt" color="text.secondary">{label}</Typography><Typography component="dd" fontWeight={800} sx={{ m: 0, overflowWrap: 'anywhere' }}>{value}</Typography></Stack>)}
        </Stack>
        {selected.visit_id && <Button variant="contained" onClick={() => onOpenPos(selected.visit_id!)}>POS 방문 열기</Button>}
      </> : <Typography color="text.secondary">테이블을 선택해 주세요.</Typography>}
      <Stack direction="row" flexWrap="wrap" gap={0.5} sx={{ pt: 1, borderTop: '1px solid', borderColor: 'divider' }}>{['이용 가능', '예약·호출 보류', '이용 중'].map((label, i) => <Chip key={label} label={label} size="small" sx={{ bgcolor: ['#E5EDF8', '#FFF2CD', '#FBE6EB'][i] }} />)}</Stack>
    </Stack></CardContent></Card>
  </Box>;
}
