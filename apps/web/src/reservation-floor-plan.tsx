import { Box, Button } from '@mui/material';
import { customerColors } from './theme';
import { PublishedFloorElements, type FloorElement } from './floor-plan-elements';
import { FloorTableChairs, floorTablePosition, tableCorner } from './floor-table-chairs';

type Table = { table_id: string; label: string; max_capacity: number; is_available: boolean; x: number; y: number; width: number; height: number; rotation: number; shape_code: string };
export type Plan = { canvas_width: number; canvas_height: number; tables: Table[]; elements?: FloorElement[] };

export function ReservationFloorPlan({plan, tableId, setTableId}: {
  plan: Plan; tableId: string; setTableId: (id: string) => void;
}) {
  return <Box sx={{ position: 'relative', width: '100%', aspectRatio: `${plan.canvas_width} / ${plan.canvas_height}`, bgcolor: customerColors.secondaryBackground, border: `1px solid ${customerColors.border}`, borderRadius: 2, mb: 2, overflow: 'hidden' }}>
          <PublishedFloorElements elements={plan.elements} width={plan.canvas_width} height={plan.canvas_height} />
          {plan.tables.map(t => <Box key={t.table_id} sx={{ ...floorTablePosition(t, plan.canvas_width, plan.canvas_height), zIndex: tableId === t.table_id ? 2 : 1 }}>
            <FloorTableChairs capacity={t.max_capacity} />
            <Button aria-label={`${t.label} 테이블, 최대 ${t.max_capacity}명, ${t.is_available ? '예약 가능' : '예약 불가'}`} variant={tableId === t.table_id ? 'contained' : 'outlined'} disabled={!t.is_available} aria-pressed={tableId === t.table_id} onClick={() => setTableId(t.table_id)} sx={{ position: 'absolute', inset: 0, minWidth: 0, minHeight: 0, p: 0.25, fontSize: 'clamp(9px, 23cqw, 14px)', fontWeight: 800, lineHeight: 1, borderRadius: tableCorner(t.shape_code), bgcolor: tableId === t.table_id ? undefined : '#fff' }}>
              <Box component="span" sx={{ transform: `rotate(${-(Number(t.rotation) || 0)}deg)` }}>{t.label}</Box>
            </Button>
          </Box>)}
        </Box>;
}
