import { Box } from '@mui/material';

export const seatWidth = (count: number) => 72 + 17 * Math.ceil(count / 2) + 4 * count;
export const seatHeight = (count: number) => 78 + 4 * count;
export const tableCorner = (shape?: string) => ['circle', 'round'].includes(shape ?? '') ? '50%' : '11px';

type TableGeometry = { x: number | string; y: number | string; width: number | string; height: number | string; rotation?: number | string };
export function floorTablePosition(table: TableGeometry, width: number, height: number) {
  return {
    position: 'absolute' as const, left: `${Number(table.x) / width * 100}%`, top: `${Number(table.y) / height * 100}%`,
    width: `${Number(table.width) / width * 100}%`, height: `${Number(table.height) / height * 100}%`,
    containerType: 'inline-size' as const, transform: `rotate(${Number(table.rotation) || 0}deg)`,
  };
}

export function FloorTableChairs({ capacity }: { capacity: number }) {
  const visibleSeats = Math.min(capacity, 100);
  return <>{[Math.ceil(visibleSeats / 2), Math.floor(visibleSeats / 2)].map((count, row) => <Box key={row} aria-hidden sx={{
                  position: 'absolute', left: '7%', right: '7%', ...(row === 0 ? { top: 0, transform: 'translateY(-76%)' } : { bottom: 0, transform: 'translateY(76%)' }),
                  display: 'flex', justifyContent: 'space-evenly', gap: count > 12 ? 0 : '1px', pointerEvents: 'none',
                }}>
                  {Array.from({length: count}, (_, index) => <Box key={index} data-floor-chair sx={{ flex: '0 1 24px', minWidth: 0, height: 'clamp(8px, 14cqw, 17px)', bgcolor: '#E3E6EA', boxShadow: 'inset 0 0 0 1px #929AA6', borderRadius: '6px' }} />)}
                </Box>)}</>;
}
