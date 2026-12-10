import { Box, Button } from '@mui/material';
import { customerColors } from './theme';

type Table = { table_id: string; label: string; max_capacity: number; is_available: boolean; x: number; y: number; width: number; height: number; rotation: number; shape_code: string };
export type Plan = { canvas_width: number; canvas_height: number; tables: Table[] };

export function ReservationFloorPlan({plan, tableId, setTableId}: {
  plan: Plan; tableId: string; setTableId: (id: string) => void;
}) {
  return <Box sx={{ position: 'relative', width: '100%', aspectRatio: `${plan.canvas_width} / ${plan.canvas_height}`, bgcolor: customerColors.secondaryBackground, border: `1px solid ${customerColors.border}`, borderRadius: 2, mb: 2, overflow: 'hidden' }}>
          {plan.tables.map(t => <Button key={t.table_id} aria-label={`${t.label} 테이블, 최대 ${t.max_capacity}명, ${t.is_available ? '예약 가능' : '예약 불가'}`} variant={tableId === t.table_id ? 'contained' : 'outlined'} disabled={!t.is_available} aria-pressed={tableId === t.table_id} onClick={() => setTableId(t.table_id)} sx={{ position: 'absolute', left: `${Number(t.x) / plan.canvas_width * 100}%`, top: `${Number(t.y) / plan.canvas_height * 100}%`, width: `${Number(t.width) / plan.canvas_width * 100}%`, height: `${Number(t.height) / plan.canvas_height * 100}%`, minWidth: 0, minHeight: 0, p: 0.25, fontSize: 12, fontWeight: 800, lineHeight: 1, borderRadius: ['circle', 'round'].includes(t.shape_code) ? '50%' : 1.5, transform: `rotate(${Number(t.rotation)}deg)`, bgcolor: tableId === t.table_id ? undefined : '#fff' }}>{t.label}</Button>)}
        </Box>;
}
