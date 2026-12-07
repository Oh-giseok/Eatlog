import React from 'react';
import { Alert, Box, Button, Card, CardContent, Chip, IconButton, MenuItem, Paper, Stack, TextField, Typography } from '@mui/material';

export type DraftTable = {
  id: number;
  tableId?: string;
  name: string;
  minimum: string;
  maximum: string;
  status: string;
  x: number | null;
  y: number | null;
  width: number;
  height: number;
};

type Props = {
  tables: DraftTable[];
  setTables: React.Dispatch<React.SetStateAction<DraftTable[]>>;
  onAdd: () => void;
  onSaveTable: (table: DraftTable) => void;
  onSaveDraft: () => void;
  onPublish: () => void;
  busy: boolean;
  planStatus: 'none' | 'draft' | 'published';
  previewOnly: boolean;
  canvasWidth: number;
  canvasHeight: number;
};

function intersects(first: DraftTable, second: DraftTable): boolean {
  if (first.x === null || first.y === null || second.x === null || second.y === null) return false;
  return first.x < second.x + second.width && first.x + first.width > second.x
    && first.y < second.y + second.height && first.y + first.height > second.y;
}

function limit(value: number, maximum: number): number {
  return Math.min(Math.max(Math.round(value), 0), maximum);
}

export function FreeFloorPlanDraft({ tables, setTables, onAdd, onSaveTable, onSaveDraft, onPublish,
  busy, planStatus, previewOnly, canvasWidth, canvasHeight }: Props) {
  const drag = React.useRef<{ id: number; pointerId: number; x: number; y: number; clientX: number; clientY: number; width: number } | null>(null);
  const placed = tables.filter((table) => table.x !== null && table.y !== null);
  const overlappingIds = new Set<number>();
  placed.forEach((table, index) => placed.slice(index + 1).forEach((other) => {
    if (intersects(table, other)) { overlappingIds.add(table.id); overlappingIds.add(other.id); }
  }));

  const changeTable = (id: number, change: Partial<DraftTable>) => setTables((rows) => rows.map((row) => {
    if (row.id !== id) return row;
    const width = limit(change.width ?? row.width, canvasWidth - 1) || 1;
    const height = limit(change.height ?? row.height, canvasHeight - 1) || 1;
    return { ...row, ...change, width, height,
      x: change.x === null || (row.x === null && change.x === undefined) ? null : limit(change.x ?? row.x ?? 0, canvasWidth - width),
      y: change.y === null || (row.y === null && change.y === undefined) ? null : limit(change.y ?? row.y ?? 0, canvasHeight - height),
    };
  }));

  const startDrag = (event: React.PointerEvent<HTMLDivElement>, table: DraftTable) => {
    if (table.x === null || table.y === null) return;
    const canvas = event.currentTarget.parentElement;
    if (!canvas) return;
    drag.current = { id: table.id, pointerId: event.pointerId, x: table.x, y: table.y,
      clientX: event.clientX, clientY: event.clientY, width: canvas.getBoundingClientRect().width };
    event.currentTarget.setPointerCapture(event.pointerId);
    event.preventDefault();
  };

  const moveDrag = (event: React.PointerEvent<HTMLDivElement>) => {
    const current = drag.current;
    if (!current || current.pointerId !== event.pointerId || current.width <= 0) return;
    changeTable(current.id, {
      x: current.x + (event.clientX - current.clientX) * canvasWidth / current.width,
      y: current.y + (event.clientY - current.clientY) * canvasWidth / current.width,
    });
  };

  const togglePlacement = (id: number) => setTables((rows) => {
    const target = rows.find((row) => row.id === id);
    if (!target) return rows;
    if (target.x !== null) return rows.map((row) => row.id === id ? { ...row, x: null, y: null } : row);
    for (let y = 20; y <= canvasHeight - target.height; y += 20) {
      for (let x = 20; x <= canvasWidth - target.width; x += 20) {
        const candidate = { ...target, x, y };
        if (!rows.some((row) => row.id !== id && intersects(candidate, row))) {
          return rows.map((row) => row.id === id ? candidate : row);
        }
      }
    }
    return rows;
  });

  return <Stack spacing={2}>
    <Card><CardContent>
      <Stack direction={{ xs: 'column', sm: 'row' }} justifyContent="space-between" gap={1}>
        <Box><Typography variant="h6" fontWeight={900}>1B 테이블 목록</Typography><Typography variant="body2" color="text.secondary">테이블을 저장한 뒤 배치도를 저장·발행하면 POS에 반영됩니다.</Typography></Box>
        <Button variant="outlined" onClick={onAdd}>＋ 임시 테이블 추가</Button>
      </Stack>
      {tables.length === 0 ? <Paper variant="outlined" sx={{ p: 3, mt: 2, textAlign: 'center', color: 'text.secondary' }}>등록된 테이블이 없습니다. 테이블을 추가해 자유 배치를 시작하세요.</Paper> :
        <Stack spacing={1.5} sx={{ mt: 2 }}>{tables.map((table) => <Paper variant="outlined" key={table.id} sx={{ p: 1.5 }}>
          <Stack direction={{ xs: 'column', md: 'row' }} spacing={1} alignItems={{ md: 'center' }}>
            <TextField label="테이블 이름" size="small" value={table.name} onChange={(event) => changeTable(table.id, { name: event.target.value })} sx={{ flex: 2 }} />
            <TextField label="최소 인원" type="number" size="small" value={table.minimum} onChange={(event) => changeTable(table.id, { minimum: event.target.value })} inputProps={{ min: 1 }} sx={{ flex: 1 }} />
            <TextField label="최대 인원" type="number" size="small" value={table.maximum} onChange={(event) => changeTable(table.id, { maximum: event.target.value })} inputProps={{ min: 1 }} sx={{ flex: 1 }} />
            <TextField select label="사용 상태" size="small" value={table.status} onChange={(event) => changeTable(table.id, { status: event.target.value })} sx={{ flex: 1, minWidth: 105 }}>
              <MenuItem value="">선택</MenuItem><MenuItem value="active">사용</MenuItem><MenuItem value="inactive">미사용</MenuItem>
            </TextField>
            <Button variant="outlined" onClick={() => togglePlacement(table.id)}>{table.x === null ? '캔버스에 배치' : '배치 해제'}</Button>
            <Button variant="contained" disabled={busy || previewOnly} onClick={() => onSaveTable(table)}>{table.tableId ? '테이블 수정 저장' : '테이블 등록'}</Button>
            {!table.tableId && <IconButton aria-label={`${table.name || '임시 테이블'} 삭제`} onClick={() => setTables((rows) => rows.filter((row) => row.id !== table.id))}>×</IconButton>}
          </Stack>
          {table.x !== null && table.y !== null && <Stack direction="row" spacing={1} flexWrap="wrap" useFlexGap sx={{ mt: 1.5 }}>
            {(['x', 'y', 'width', 'height'] as const).map((field) => <TextField key={field} size="small" type="number" label={{ x: '가로 위치', y: '세로 위치', width: '너비', height: '높이' }[field]} value={table[field]} onChange={(event) => changeTable(table.id, { [field]: Number(event.target.value) })} inputProps={{ min: field === 'width' || field === 'height' ? 1 : 0, step: 1 }} sx={{ width: 120 }} />)}
            {overlappingIds.has(table.id) && <Chip color="warning" label="다른 테이블과 겹침" />}
          </Stack>}
        </Paper>)}</Stack>}
      {previewOnly && <Typography variant="caption" color="text.secondary">개발 미리보기에서는 저장하지 않습니다.</Typography>}
    </CardContent></Card>

    <Card><CardContent>
      <Stack direction={{ xs: 'column', sm: 'row' }} justifyContent="space-between" gap={1}>
        <Box><Typography variant="h6" fontWeight={900}>자유 배치도 초안</Typography><Typography variant="body2" color="text.secondary">테이블을 드래그하거나 좌표를 입력하세요. 캔버스 {canvasWidth} × {canvasHeight}. 현재 상태: {planStatus === 'none' ? '미생성' : planStatus === 'draft' ? '초안' : '발행됨'}.</Typography></Box>
        <Stack direction="row" spacing={1}><Button variant="outlined" disabled={busy || previewOnly || placed.length === 0 || overlappingIds.size > 0} onClick={onSaveDraft}>{planStatus === 'draft' ? '초안 저장' : '새 초안 저장'}</Button><Button variant="contained" disabled={busy || previewOnly || planStatus !== 'draft'} onClick={onPublish}>배치도 발행</Button></Stack>
      </Stack>
      {overlappingIds.size > 0 && <Alert severity="warning" sx={{ mt: 1.5 }}>테이블이 겹쳐 있습니다. 위치를 조정해 주세요.</Alert>}
      <Box sx={{ mt: 2, width: '100%', maxWidth: 960, mx: 'auto', aspectRatio: `${canvasWidth} / ${canvasHeight}`, position: 'relative', overflow: 'hidden', border: '1px dashed', borderColor: 'divider', borderRadius: 1, bgcolor: '#fafcfb' }}>
        {placed.length === 0 && <Box sx={{ position: 'absolute', inset: 0, display: 'grid', placeItems: 'center', textAlign: 'center', p: 2 }}><Typography color="text.secondary">테이블을 추가한 뒤 ‘캔버스에 배치’를 누르세요.<br />고정된 칸 없이 원하는 위치로 이동할 수 있습니다.</Typography></Box>}
        {placed.map((table) => <Paper key={table.id} variant="outlined" role="button" tabIndex={0} aria-label={`${table.name || '이름 없는 테이블'} 위치 조정`} onPointerDown={(event) => startDrag(event, table)} onPointerMove={moveDrag} onPointerUp={() => { drag.current = null; }} onPointerCancel={() => { drag.current = null; }} onKeyDown={(event) => {
          if (!['ArrowLeft', 'ArrowRight', 'ArrowUp', 'ArrowDown'].includes(event.key)) return;
          event.preventDefault();
          changeTable(table.id, { x: table.x! + (event.key === 'ArrowLeft' ? -1 : event.key === 'ArrowRight' ? 1 : 0), y: table.y! + (event.key === 'ArrowUp' ? -1 : event.key === 'ArrowDown' ? 1 : 0) });
        }} sx={{ position: 'absolute', left: `${table.x! / canvasWidth * 100}%`, top: `${table.y! / canvasHeight * 100}%`, width: `${table.width / canvasWidth * 100}%`, height: `${table.height / canvasHeight * 100}%`, minWidth: 0, p: 0.5, display: 'grid', placeItems: 'center', textAlign: 'center', touchAction: 'none', cursor: 'grab', userSelect: 'none', bgcolor: overlappingIds.has(table.id) ? '#fff1e8' : '#e8f4f1', borderColor: overlappingIds.has(table.id) ? 'warning.main' : '#70a89b' }}>
          <Box sx={{ overflow: 'hidden' }}><Typography variant="caption" fontWeight={800} noWrap display="block">{table.name || '이름 없는 테이블'}</Typography><Typography variant="caption" color="text.secondary">{table.maximum || '?'}인</Typography></Box>
        </Paper>)}
      </Box>
      <Typography variant="caption" color="text.secondary" sx={{ display: 'block', mt: 1 }}>화살표 키로 선택한 테이블을 1단위씩 이동할 수 있습니다. 초안을 저장하고 발행해야 예약·POS에 반영됩니다.</Typography>
    </CardContent></Card>
  </Stack>;
}
