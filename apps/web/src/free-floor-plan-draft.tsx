import React from 'react';
import { crmTabStyle } from './crm-page-ui';
import { Alert, Box, Button, Card, CardContent, Chip, Dialog, DialogActions, DialogContent, DialogTitle, IconButton, MenuItem, Stack, Tab, Tabs, Table, TableBody, TableCell, TableContainer, TableHead, TableRow, TextField, Typography } from '@mui/material';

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
  onAdd: () => number;
  editing: boolean;
  dirty: boolean;
  onEdit: () => void;
  onCancel: () => void;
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

export function FreeFloorPlanDraft({ tables, setTables, onAdd, editing, dirty, onEdit, onCancel, onSaveDraft, onPublish,
  busy, planStatus, previewOnly, canvasWidth, canvasHeight }: Props) {
  const [selectedId, setSelectedId] = React.useState<number | null>(null);
  const [list, setList] = React.useState(false);
  const [remove, setRemove] = React.useState<DraftTable | null>(null);
  const selected = tables.find((table) => table.id === selectedId);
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
    setSelectedId(table.id);
    if (!editing || table.x === null || table.y === null) return;
    const canvas = event.currentTarget.parentElement?.parentElement;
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

  const displayed = list ? tables : placed;
  const tableStatus = (table: DraftTable) => table.status === 'active' ? '사용' : '미사용';
  const selectRow = (table: DraftTable) => setSelectedId(table.id);
  const removeFromDraft = () => {
    if (!remove) return;
    if (remove.tableId) changeTable(remove.id, { x: null, y: null });
    else setTables((rows) => rows.filter((row) => row.id !== remove.id));
    setSelectedId(null);
    setRemove(null);
  };

  return <Stack spacing={2}>
    <Box sx={{ display: 'grid', gridTemplateColumns: { xs: '1fr', lg: 'minmax(0, 2.5fr) minmax(0, 1fr)' }, gap: 2 }}>
      <Card sx={{ minWidth: 0 }}><CardContent>
        <Stack direction="row" justifyContent="space-between" gap={1} flexWrap="wrap">
          <Typography variant="h6" fontWeight={800}>매장 배치도</Typography>
          {editing ? <Button variant="contained" disabled={busy} onClick={() => {
            const id = onAdd();
            setList(false);
            setSelectedId(id);
            togglePlacement(id);
          }}>＋ 테이블 추가</Button> : <Button variant="outlined" onClick={onEdit} disabled={busy}>수정하기</Button>}
        </Stack>
        <Tabs value={list} onChange={(_, value: boolean) => setList(value)} aria-label="배치도 보기" sx={crmTabStyle}>
          <Tab value={false} label="배치도 관리" /><Tab value={true} label="테이블 목록" />
        </Tabs>
        {list ? <TableContainer sx={{ mt: 2 }}><Table size="small" aria-label="테이블 목록">
          <TableHead sx={{ bgcolor: '#F5F7FA' }}><TableRow>{['테이블 이름', '최소 인원', '최대 인원', '사용 상태'].map((label) => <TableCell key={label}>{label}</TableCell>)}</TableRow></TableHead>
          <TableBody>{displayed.map((table) => <TableRow key={table.id} selected={selectedId === table.id}>
            <TableCell><Button onClick={() => selectRow(table)}>{table.name || '이름 없는 테이블'}</Button></TableCell><TableCell>{table.minimum}명</TableCell><TableCell>{table.maximum}명</TableCell><TableCell>{tableStatus(table)}</TableCell>
          </TableRow>)}</TableBody>
        </Table></TableContainer> : <>
          <Box sx={{ mt: 2, width: '100%', maxWidth: 960, mx: 'auto', aspectRatio: `${canvasWidth} / ${canvasHeight}`, position: 'relative', border: '1px solid #E2E8F0', bgcolor: '#F5F7FA' }}>
            {!placed.length && <Box sx={{ position: 'absolute', inset: 0, display: 'grid', placeItems: 'center', textAlign: 'center', p: 2 }}><Typography color="text.secondary">배치된 테이블이 없습니다.</Typography></Box>}
            {placed.map((table) => {
              const picked = selectedId === table.id;
              return <Box key={table.id} sx={{ position: 'absolute', left: `${table.x! / canvasWidth * 100}%`, top: `${table.y! / canvasHeight * 100}%`, width: `${table.width / canvasWidth * 100}%`, height: `${table.height / canvasHeight * 100}%` }}>
                {[{ top: -5, left: '18%' }, { top: -5, right: '18%' }, { bottom: -5, left: '18%' }, { bottom: -5, right: '18%' }].slice(0, Number(table.maximum)).map((position, index) => <Box key={index} aria-hidden sx={{ position: 'absolute', ...position, width: '20%', height: 5, bgcolor: '#CBD5E1', borderRadius: '1px' }} />)}
                <Box role="button" tabIndex={0} aria-pressed={picked} aria-label={table.name || '이름 없는 테이블'} onClick={() => selectRow(table)} onPointerDown={(event) => startDrag(event, table)} onPointerMove={moveDrag} onPointerUp={() => { drag.current = null; }} onPointerCancel={() => { drag.current = null; }} onKeyDown={(event) => {
                  if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); selectRow(table); return; }
                  if (!editing || !['ArrowLeft', 'ArrowRight', 'ArrowUp', 'ArrowDown'].includes(event.key)) return;
                  event.preventDefault(); selectRow(table);
                  changeTable(table.id, { x: table.x! + (event.key === 'ArrowLeft' ? -1 : event.key === 'ArrowRight' ? 1 : 0), y: table.y! + (event.key === 'ArrowUp' ? -1 : event.key === 'ArrowDown' ? 1 : 0) });
                }} sx={{ position: 'absolute', inset: 0, border: '1px solid', borderRadius: '3px', borderColor: overlappingIds.has(table.id) ? 'error.main' : '#AABDCF', bgcolor: picked ? '#E5EBF2' : '#fff', display: 'grid', placeContent: 'center', textAlign: 'center', touchAction: editing ? 'none' : 'auto', cursor: editing ? 'grab' : 'pointer', userSelect: 'none' }}>
                  <Typography variant="caption" fontWeight={800} noWrap>{table.name || '새 테이블'}</Typography><Typography variant="caption">{table.maximum}인</Typography>
                </Box>
                {editing && picked && <IconButton aria-label="배치도에서 테이블 제거" onClick={() => setRemove(table)} sx={{ position: 'absolute', right: -8, top: -8, width: 16, height: 16, p: 0, zIndex: 1, bgcolor: '#102841', color: '#fff', fontSize: 12, '&:hover': { bgcolor: '#233C55' } }}>×</IconButton>}
              </Box>;
            })}
          </Box>
          {editing && <Typography variant="caption" color="text.secondary" sx={{ display: 'block', mt: 1 }}>끌어서 이동하거나 화살표 키로 위치를 조정할 수 있습니다.</Typography>}
        </>}
      </CardContent></Card>
      <Card><CardContent><Stack spacing={2}>
        <Typography variant="h6" fontWeight={800}>선택한 테이블</Typography>
        {!selected ? <Typography color="text.secondary">테이블을 선택해 주세요.</Typography> : editing ? <>
          <TextField label="테이블 이름" size="small" value={selected.name} onChange={(event) => changeTable(selected.id, { name: event.target.value })} />
          <TextField label="최소 인원" type="number" size="small" value={selected.minimum} onChange={(event) => changeTable(selected.id, { minimum: event.target.value })} inputProps={{ min: 1 }} />
          <TextField label="최대 인원" type="number" size="small" value={selected.maximum} onChange={(event) => changeTable(selected.id, { maximum: event.target.value })} inputProps={{ min: 1 }} />
          <TextField select label="사용 상태" size="small" value={selected.status} onChange={(event) => changeTable(selected.id, { status: event.target.value })}><MenuItem value="active">사용</MenuItem><MenuItem value="inactive">미사용</MenuItem></TextField>
          {selected.x === null ? <Button variant="outlined" onClick={() => togglePlacement(selected.id)}>캔버스에 배치</Button> : <>
            <Typography fontWeight={800}>위치 및 크기</Typography>
            <Box sx={{ display: 'grid', gridTemplateColumns: 'repeat(2, minmax(0, 1fr))', gap: 1 }}>
              {(['x', 'y', 'width', 'height'] as const).map((field) => <TextField key={field} label={{ x: '가로 위치', y: '세로 위치', width: '너비', height: '높이' }[field]} type="number" size="small" value={selected[field]} onChange={(event) => changeTable(selected.id, { [field]: Number(event.target.value) })} inputProps={{ min: field === 'width' || field === 'height' ? 1 : 0, step: 1 }} />)}
            </Box>
          </>}
          {overlappingIds.has(selected.id) && <Chip color="warning" label="다른 테이블과 겹침" />}
        </> : <Stack component="dl" spacing={1} sx={{ m: 0 }}>
          {([['테이블 이름', selected.name], ['최소 인원', `${selected.minimum}명`], ['최대 인원', `${selected.maximum}명`], ['사용 상태', tableStatus(selected)]]).map(([label, value]) => <Stack key={label} direction="row" justifyContent="space-between" gap={1}><Typography component="dt" color="text.secondary">{label}</Typography><Typography component="dd" sx={{ m: 0 }} fontWeight={700}>{value}</Typography></Stack>)}
        </Stack>}
        {planStatus === 'draft' && <Alert severity="info">저장된 배치도 초안입니다. POS에는 발행된 배치도만 표시됩니다. 이전 배치에 진행 중인 방문·예약이 있으면 발행을 기다려야 합니다.</Alert>}
      </Stack></CardContent></Card>
    </Box>
    {overlappingIds.size > 0 && <Alert severity="warning">테이블이 겹쳐 있습니다. 위치를 조정해 주세요.</Alert>}
    {editing && <Stack direction="row" justifyContent="flex-end" gap={1} flexWrap="wrap">
      <Button variant="outlined" disabled={busy} onClick={onCancel}>취소</Button>
      <Button variant="outlined" disabled={busy || previewOnly || overlappingIds.size > 0} onClick={onSaveDraft}>저장하고 POS에 반영</Button>
      <Button variant="contained" disabled={busy || previewOnly || dirty || planStatus !== 'draft'} onClick={onPublish}>배치도 발행</Button>
    </Stack>}
    <Dialog open={Boolean(remove)} onClose={() => setRemove(null)} fullWidth maxWidth="xs" aria-labelledby="remove-draft-table">
      <DialogTitle id="remove-draft-table" sx={{ textAlign: 'center' }}>테이블을 삭제하시겠습니까?</DialogTitle>
      <DialogContent sx={{ textAlign: 'center' }}><Typography>{remove?.name || '새 테이블'}을(를) 편집 중인 배치도에서 제거합니다. 등록된 테이블과 기존 예약은 유지됩니다.</Typography></DialogContent>
      <DialogActions sx={{ justifyContent: 'center', pb: 3 }}><Button variant="outlined" onClick={() => setRemove(null)}>취소</Button><Button variant="contained" color="error" onClick={removeFromDraft}>삭제하기</Button></DialogActions>
    </Dialog>
  </Stack>;
}
