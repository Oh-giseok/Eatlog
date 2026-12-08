import { CrmNoticeBanner } from './crm-notice-banner';
import { FloorTableChairs, seatHeight, seatWidth } from './floor-table-chairs';
import React from 'react';
import { Alert, Box, Button, Card, CardContent, Chip, IconButton, MenuItem, Stack, TextField, Typography } from '@mui/material';
import { MessageDialog } from './site-message';
import { elementDragType, FloorElementFields, FloorElementGraphic, FloorElementTools, isInsertableKind, newFloorElement, type ElementKind, type FloorElement } from './floor-plan-elements';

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
  rotation: number;
  lastCapacity?: number;
};

type Props = {
  tables: DraftTable[];
  setTables: React.Dispatch<React.SetStateAction<DraftTable[]>>;
  elements: FloorElement[];
  setElements: React.Dispatch<React.SetStateAction<FloorElement[]>>;
  onAdd: (width: number, height: number) => number;
  editing: boolean;
  onEdit: () => void;
  onCancel: () => void;
  onSave: () => void;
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

const fields = [
  { key: 'x', label: '가로 위치' }, { key: 'y', label: '세로 위치' },
  { key: 'width', label: '너비' }, { key: 'height', label: '높이' },
] as const;
const pair = { display: 'grid', gridTemplateColumns: 'repeat(2, minmax(0, 1fr))', gap: 1.5 };
const detailBox = { p: 1.5, border: '1px solid #DEE6F3', borderRadius: 2, bgcolor: '#F7F8FC' };
const capacity = (table: DraftTable) => Math.max(1, Math.floor(Number(table.maximum) || table.lastCapacity || 1));
const normalizeAngle = (value: number) => ((Math.round(value) + 180) % 360 + 360) % 360 - 180;
const pointerAngle = (x: number, y: number, centerX: number, centerY: number) => Math.atan2(y - centerY, x - centerX) * 180 / Math.PI;
const guideKey = 'eatlog.1b.canvas-guide.dismissed.v1';

function RotateHandle({ label, angle, disabled, onRotate }: { label: string; angle: number; disabled: boolean; onRotate: (angle: number) => void }) {
  const active = React.useRef<{ pointer: number; centerX: number; centerY: number; start: number; rotation: number } | null>(null);
  return <IconButton aria-label={label} title="끌거나 좌우 화살표 키로 회전" disabled={disabled}
    onPointerDown={(event) => {
      if (event.button !== 0) return;
      event.stopPropagation();
      const bounds = event.currentTarget.parentElement!.getBoundingClientRect();
      const centerX = bounds.left + bounds.width / 2, centerY = bounds.top + bounds.height / 2;
      active.current = { pointer: event.pointerId, centerX, centerY, start: pointerAngle(event.clientX, event.clientY, centerX, centerY), rotation: angle };
      event.currentTarget.setPointerCapture(event.pointerId);
    }}
    onPointerMove={(event) => {
      const gesture = active.current;
      if (!gesture || gesture.pointer !== event.pointerId) return;
      onRotate(normalizeAngle(gesture.rotation + pointerAngle(event.clientX, event.clientY, gesture.centerX, gesture.centerY) - gesture.start));
    }}
    onLostPointerCapture={() => { active.current = null; }}
    onClick={(event) => event.stopPropagation()}
    onKeyDown={(event) => {
      if (event.key !== 'ArrowLeft' && event.key !== 'ArrowRight') return;
      event.preventDefault();
      onRotate(normalizeAngle(angle + (event.key === 'ArrowLeft' ? -5 : 5)));
    }}
    sx={{ position: 'absolute', right: -10, top: -12, width: 28, height: 28, p: 0, zIndex: 1, bgcolor: '#fff', border: '1px solid #CBD3DE', color: '#102841', transform: `rotate(${-angle}deg)`, touchAction: 'none', cursor: 'grab', '&:hover': { bgcolor: '#F5F8FD' } }}>
    <svg aria-hidden width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.3" strokeLinecap="round" strokeLinejoin="round" style={{ transform: 'rotate(110deg)' }}><path d="M20 8a8 8 0 1 0 0 8M20 4v5h-5" /></svg>
  </IconButton>;
}

function findTableSpace(target: DraftTable, others: DraftTable[], canvasWidth: number, canvasHeight: number, gap: number) {
  const limitX = canvasWidth - target.width;
  const limitY = canvasHeight - target.height;
  const xs = [...new Set([target.x ?? gap, gap, 0, ...others.flatMap((row) => [row.x! + row.width + gap, row.x! - target.width - gap])].map((x) => limit(x, limitX)))];
  const ys = [...new Set([target.y ?? gap, gap, 0, ...others.flatMap((row) => [row.y! + row.height + gap, row.y! - target.height - gap])].map((y) => limit(y, limitY)))];
  const distance = (x: number, y: number) => Math.hypot(x - (target.x ?? gap), y - (target.y ?? gap));
  let best: DraftTable | null = null;
  for (const y of ys) for (const x of xs) {
    if (best && distance(x, y) >= distance(best.x!, best.y!)) continue;
    const padded = { ...target, x: x - gap, y: y - gap, width: target.width + gap * 2, height: target.height + gap * 2 };
    if (!others.some((row) => intersects(padded, row))) best = { ...target, x, y };
  }
  return best;
}

function DetailField({ label, children }: { label: string; children: (id: string) => React.ReactNode }) {
  const id = React.useId();
  return <Stack spacing={.4} sx={{ minWidth: 0 }}>
    <Typography component="label" htmlFor={id} fontSize={14} fontWeight={700}>{label}</Typography>
    {children(id)}
  </Stack>;
}

export function FreeFloorPlanDraft({ tables, setTables, elements, setElements, onAdd, editing, onEdit, onCancel, onSave, onPublish,
  busy, planStatus, previewOnly, canvasWidth, canvasHeight }: Props) {
  const [selectedId, setSelectedId] = React.useState<number | null>(null);
  const [remove, setRemove] = React.useState<{ table: DraftTable } | { element: FloorElement } | null>(null);
  const [elementId, setElementId] = React.useState('');
  const [capacityError, setCapacityError] = React.useState('');
  React.useLayoutEffect(() => {
    if (editing) return;
    setSelectedId(null);
    setElementId('');
    setCapacityError('');
  }, [editing]);
  const selectedElement = elements.find((item) => item.id === elementId);
  const canvasRef = React.useRef<HTMLDivElement>(null);
  const editorRef = React.useRef<HTMLDivElement>(null);
  const [showGuide, setShowGuide] = React.useState(() => {
    try { return localStorage.getItem(guideKey) !== '1'; }
    catch { return true; }
  });
  const elementDrag = React.useRef<{ item: FloorElement; pointer: number; clientX: number; clientY: number } | null>(null);
  const selected = tables.find((table) => table.id === selectedId);
  const drag = React.useRef<{ id: number; pointerId: number; x: number; y: number; clientX: number; clientY: number; width: number } | null>(null);
  const placed = tables.filter((table) => table.x !== null && table.y !== null);
  const unplaced = tables.filter((table) => table.x === null || table.y === null);
  const overlappingIds = new Set<number>();
  const typical = [...placed].sort((a, b) => a.width * a.height - b.width * b.height)[Math.floor((placed.length - 1) / 2)];
  const defaultWidth = Math.max(1, limit(typical?.width ?? canvasWidth * .12, Math.max(1, Math.floor(canvasWidth * .2))));
  const defaultHeight = Math.max(1, limit(typical?.height ?? canvasHeight * .14, Math.max(1, Math.floor(canvasHeight * .3))));
  placed.forEach((table, index) => placed.slice(index + 1).forEach((other) => {
    if (intersects(table, other)) { overlappingIds.add(table.id); overlappingIds.add(other.id); }
  }));

  React.useEffect(() => {
    if (!editing || busy || remove) return;
    const isOutside = (target: EventTarget | null) => target instanceof Element
      && (!editorRef.current?.contains(target) || Boolean(target.closest('[data-floor-header]')))
      && !target.closest('button, a, input, select, textarea, label, [role="button"], [role="dialog"], .MuiModal-root');
    let pressedOutside = false;
    const onPointerDown = (event: PointerEvent) => { pressedOutside = event.button === 0 && isOutside(event.target); };
    const onClick = (event: MouseEvent) => {
      if (pressedOutside && isOutside(event.target)) onCancel();
      pressedOutside = false;
    };
    document.addEventListener('pointerdown', onPointerDown, true);
    document.addEventListener('click', onClick, true);
    return () => {
      document.removeEventListener('pointerdown', onPointerDown, true);
      document.removeEventListener('click', onClick, true);
    };
  }, [editing, busy, remove, onCancel]);

  const clearSelection = () => { setSelectedId(null); setElementId(''); setCapacityError(''); };
  const selectRow = (table: DraftTable) => { setSelectedId(table.id); setElementId(''); setCapacityError(''); };
  const selectElement = (id: string) => { setElementId(id); setSelectedId(null); setCapacityError(''); };
  const addElement = (kind: ElementKind, point?: { x: number; y: number }) => {
    const item = newFloorElement(kind, canvasWidth, canvasHeight, point);
    setElements((rows) => [...rows, item]);
    selectElement(item.id);
  };
  const changeElement = (id: string, change: Partial<FloorElement>) => setElements((rows) => rows.map((row) => {
    if (row.id !== id) return row;
    const width = Math.max(1, limit(change.width ?? row.width, canvasWidth));
    const height = Math.max(1, limit(change.height ?? row.height, canvasHeight));
    return { ...row, ...change, width, height, x: limit(change.x ?? row.x, canvasWidth - width), y: limit(change.y ?? row.y, canvasHeight - height) };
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

  const changeCapacity = (table: DraftTable, value: string) => {
    setCapacityError('');
    const next = Number(value);
    const previous = capacity(table);
    if (!Number.isInteger(next) || next < 1) {
      changeTable(table.id, { maximum: value, lastCapacity: previous });
      return;
    }
    if (next === previous) {
      changeTable(table.id, { maximum: value, lastCapacity: next });
      return;
    }
    const width = Math.max(1, Math.round(table.width * seatWidth(next) / seatWidth(previous)));
    const height = Math.max(1, Math.round(table.height * seatHeight(next) / seatHeight(previous)));
    if (width >= canvasWidth || height >= canvasHeight) {
      setCapacityError('배치도에 해당 인원을 수용할 크기의 공간이 없습니다.');
      return;
    }
    const resized = { ...table, maximum: value, lastCapacity: next, width, height };
    const gap = Math.max(2, Math.ceil(canvasWidth / (canvasRef.current?.clientWidth || canvasWidth) * 15));
    const fitted = table.x === null ? resized : findTableSpace(resized, placed.filter((row) => row.id !== table.id), canvasWidth, canvasHeight, gap);
    if (!fitted) { setCapacityError('의자와 테이블이 겹치지 않게 배치할 빈 공간이 없습니다. 위치를 조정한 뒤 다시 시도해 주세요.'); return; }
    changeTable(table.id, fitted);
  };

  const startDrag = (event: React.PointerEvent<HTMLDivElement>, table: DraftTable) => {
    selectRow(table);
    if (!editing || busy || table.x === null || table.y === null) return;
    const canvas = event.currentTarget.closest('[data-testid="settings-floor-plan"]');
    if (!canvas) return;
    drag.current = { id: table.id, pointerId: event.pointerId, x: table.x, y: table.y,
      clientX: event.clientX, clientY: event.clientY, width: canvas.clientWidth };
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
    const others = rows.filter((row) => row.id !== id && row.x !== null && row.y !== null);
    for (const gap of [Math.max(2, Math.round(canvasWidth * .018)), 0]) {
      const xs = [...new Set([gap, ...others.map((row) => row.x! + row.width + gap)])].sort((a, b) => a - b);
      const ys = [...new Set([gap, ...others.map((row) => row.y! + row.height + gap)])].sort((a, b) => a - b);
      for (const y of ys) for (const x of xs) {
        if (x + target.width > canvasWidth || y + target.height > canvasHeight) continue;
        const candidate = { ...target, x, y };
        const padded = { ...candidate, x: x - gap, y: y - gap, width: target.width + gap * 2, height: target.height + gap * 2 };
        if (!others.some((row) => intersects(padded, row))) {
          return rows.map((row) => row.id === id ? candidate : row);
        }
      }
    }
    return rows;
  });

  const tableStatus = (table: DraftTable) => table.status === 'active' ? '사용 중' : '미사용';
  const removeFromDraft = () => {
    if (!remove) return;
    if ('element' in remove) setElements((rows) => rows.filter((row) => row.id !== remove.element.id));
    else if (remove.table.tableId) changeTable(remove.table.id, { x: null, y: null });
    else setTables((rows) => rows.filter((row) => row.id !== remove.table.id));
    clearSelection();
    setRemove(null);
  };
  const actionButtons = <>
    <Button variant="outlined" color="error" disabled={busy || (!selected && !selectedElement)}
      onClick={() => { if (selectedElement) setRemove({ element: selectedElement }); else if (selected) setRemove({ table: selected }); }}
      sx={{ minWidth: 72, bgcolor: '#fff', borderColor: 'error.main' }}>삭제</Button>
    <Button variant="contained" disabled={busy || previewOnly || overlappingIds.size > 0} onClick={onSave} sx={{ minWidth: 72 }}>저장하고 POS에 반영</Button>
  </>;

  return <Stack ref={editorRef} spacing={2}>
    <Box sx={{ display: 'grid', gridTemplateColumns: { xs: 'minmax(0, 1fr)', lg: 'minmax(0, 1.7fr) minmax(0, 1fr)' }, gap: 2 }}>
      <Card component="article" sx={{ minWidth: 0 }}><CardContent sx={{ p: { xs: 1.5, sm: 2.5 }, pt: 0 }}>
        <Stack data-floor-header direction="row" justifyContent="space-between" alignItems="center" gap={1} flexWrap="wrap"
          sx={{ pt: { xs: 1.5, sm: 2.5 }, pb: 2.5, mx: { xs: -1.5, sm: -2.5 }, px: { xs: 1.5, sm: 2.5 } }}>
          <Typography component="h2" variant="h6" fontWeight={900}>매장 배치도</Typography>
          <Stack direction="row" gap={1} flexWrap="wrap">
            <Button variant="outlined" disabled={busy} onClick={() => {
              if (!editing) onEdit();
              const id = onAdd(defaultWidth, defaultHeight);
              setSelectedId(id); setElementId(''); setCapacityError('');
              togglePlacement(id);
            }}>＋ 테이블 추가</Button>
            <Button variant="outlined" onClick={onEdit} disabled={busy || editing} sx={editing ? { '&.Mui-disabled': { bgcolor: '#DCE8FA', color: '#102841', borderColor: 'transparent' } } : undefined}>수정하기</Button>
          </Stack>
        </Stack>
        {editing && <Stack direction="row" gap={1} justifyContent="flex-end" sx={{ display: { xs: 'flex', lg: 'none' }, mt: 1 }}>{actionButtons}</Stack>}
          <Box ref={canvasRef} data-testid="settings-floor-plan" onClick={(event) => { if (event.target === event.currentTarget) clearSelection(); }}
            onDragOver={(event) => { if (editing && !busy && event.dataTransfer.types.includes(elementDragType)) { event.preventDefault(); event.dataTransfer.dropEffect = 'copy'; } }}
            onDrop={(event) => {
              const kind = event.dataTransfer.getData(elementDragType);
              if (!editing || busy || !isInsertableKind(kind)) return;
              event.preventDefault();
              const rect = event.currentTarget.getBoundingClientRect();
              addElement(kind, { x: (event.clientX - rect.left) * canvasWidth / rect.width, y: (event.clientY - rect.top) * canvasHeight / rect.height });
            }}
            sx={{ width: '100%', maxWidth: 960, mx: 'auto', aspectRatio: `${canvasWidth} / ${canvasHeight}`, position: 'relative', border: '1px solid #CDD5E1', borderRadius: 2.5, bgcolor: '#F9FAFC' }}>
            {!placed.length && !elements.length && <Box sx={{ position: 'absolute', inset: 0, display: 'grid', placeItems: 'center', textAlign: 'center', p: 2, pointerEvents: 'none' }}><Typography color="text.secondary">배치된 테이블이 없습니다.</Typography></Box>}
            {elements.map((item) => <Box key={item.id} sx={{ position: 'absolute', left: `${item.x / canvasWidth * 100}%`, top: `${item.y / canvasHeight * 100}%`, width: `${item.width / canvasWidth * 100}%`, height: `${item.height / canvasHeight * 100}%`, transform: `rotate(${item.rotation}deg)`, zIndex: elementId === item.id ? 2 : 0 }}>
              <Box component="button" type="button" aria-label={item.name || '도면 요소'} aria-pressed={elementId === item.id} onClick={() => selectElement(item.id)}
              onPointerDown={(event) => {
                selectElement(item.id);
                if (!editing || busy || event.button !== 0) return;
                elementDrag.current = { item, pointer: event.pointerId, clientX: event.clientX, clientY: event.clientY };
                event.currentTarget.setPointerCapture(event.pointerId);
              }}
              onPointerMove={(event) => {
                const drag = elementDrag.current;
                const rect = canvasRef.current?.getBoundingClientRect();
                if (!drag || drag.pointer !== event.pointerId || !rect?.width || !rect.height) return;
                changeElement(item.id, { x: drag.item.x + (event.clientX - drag.clientX) * canvasWidth / rect.width, y: drag.item.y + (event.clientY - drag.clientY) * canvasHeight / rect.height });
              }}
              onLostPointerCapture={() => { elementDrag.current = null; }}
              onKeyDown={(event) => {
                if (!editing || busy) return;
                const offset = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }[event.key];
                if (!offset) return;
                event.preventDefault();
                selectElement(item.id);
                changeElement(item.id, { x: item.x + offset[0], y: item.y + offset[1] });
              }}
              sx={{ position: 'absolute', inset: 0, width: '100%', height: '100%', bgcolor: 'transparent', border: 0, p: 0, outline: elementId === item.id ? '2px solid #102841' : undefined, outlineOffset: 1,
                cursor: editing ? 'grab' : 'pointer', touchAction: editing ? 'none' : 'auto', userSelect: 'none' }}>
              <FloorElementGraphic item={item} />
              </Box>
              {editing && elementId === item.id && <RotateHandle label="도면 요소 회전" angle={item.rotation} disabled={busy} onRotate={(rotation) => changeElement(item.id, { rotation })} />}
            </Box>)}
            {placed.map((table) => {
              const picked = selectedId === table.id;
              const seats = capacity(table);
              return <Box key={table.id} sx={{ position: 'absolute', left: `${table.x! / canvasWidth * 100}%`, top: `${table.y! / canvasHeight * 100}%`, width: `${table.width / canvasWidth * 100}%`, height: `${table.height / canvasHeight * 100}%`, display: 'grid', placeItems: 'center', pointerEvents: 'none', zIndex: picked ? 3 : 1 }}>
                <Box title={seats > 100 ? `${seats}인 · 개별 의자는 100개까지 표시` : table.name} sx={{ position: 'relative', width: `min(100%, ${seatWidth(seats)}px)`, height: `min(100%, ${seatHeight(seats)}px)`, containerType: 'inline-size', pointerEvents: 'auto', transform: `rotate(${table.rotation}deg)` }}>
                <FloorTableChairs capacity={seats} />
                <Box role="button" tabIndex={0} aria-pressed={picked} aria-label={table.name || '이름 없는 테이블'} onClick={() => selectRow(table)} onPointerDown={(event) => startDrag(event, table)} onPointerMove={moveDrag} onPointerUp={() => { drag.current = null; }} onPointerCancel={() => { drag.current = null; }} onKeyDown={(event) => {
                  if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); selectRow(table); return; }
                  if (!editing || !['ArrowLeft', 'ArrowRight', 'ArrowUp', 'ArrowDown'].includes(event.key)) return;
                  event.preventDefault(); selectRow(table);
                  changeTable(table.id, { x: table.x! + (event.key === 'ArrowLeft' ? -1 : event.key === 'ArrowRight' ? 1 : 0), y: table.y! + (event.key === 'ArrowUp' ? -1 : event.key === 'ArrowDown' ? 1 : 0) });
                }} sx={{ position: 'absolute', inset: 0, border: '1px solid', borderRadius: '11px', borderColor: overlappingIds.has(table.id) ? 'error.main' : picked ? '#102841' : '#858D98', boxShadow: picked && !overlappingIds.has(table.id) ? 'inset 0 0 0 1.5px #102841' : undefined, bgcolor: picked ? '#DEEAFB' : '#fff', display: 'grid', alignItems: 'center', textAlign: 'center', touchAction: editing ? 'none' : 'auto', cursor: editing ? 'grab' : 'pointer', userSelect: 'none' }}>
                  <Stack data-floor-table-label sx={{ minWidth: 0, px: .25, transform: `rotate(${-table.rotation}deg)`, pointerEvents: 'none' }}>
                  <Typography component="span" fontWeight={900} fontSize="clamp(12px, 24cqw, 22px)" lineHeight={1.15} noWrap>{table.name || '새 테이블'}</Typography>
                  <Typography component="span" fontWeight={650} fontSize="clamp(10px, 17cqw, 16px)" lineHeight={1.2} noWrap>{table.maximum}인</Typography>
                  </Stack>
                </Box>
                {editing && picked && <RotateHandle label="테이블 회전" angle={table.rotation} disabled={busy} onRotate={(rotation) => changeTable(table.id, { rotation })} />}
                </Box>
              </Box>;
            })}
          </Box>
          {showGuide && <Alert severity="info" sx={{ mt: 2 }} closeText="배치도 안내 닫기" onClose={() => {
            setShowGuide(false);
            try { localStorage.setItem(guideKey, '1'); } catch { /* The banner stays hidden for this visit. */ }
          }}>빈 공간을 클릭하면 선택이 해제됩니다. 테이블을 끌거나 화살표 키로 위치를 조정할 수 있습니다.</Alert>}
          {(editing || elements.length > 0) && <Typography variant="caption" color="text.secondary" sx={{ display: 'block', mt: 1 }}>도면 요소는 저장을 눌러도 이 브라우저 탭에만 보관되며 서버와 POS에 반영되지 않습니다.</Typography>}
          {editing && <FloorElementTools disabled={busy} onAdd={addElement} />}
      </CardContent></Card>
      <Card component="article" sx={{ minWidth: 0 }}><CardContent sx={{ p: { xs: 1.5, sm: 2.5 } }}><Stack spacing={2.25}>
        <Stack direction="row" alignItems="center" justifyContent="space-between" flexWrap="wrap" gap={1}>
          <Typography component="h2" variant="h6" fontWeight={900}>{selectedElement ? '선택한 도면 요소' : '선택한 테이블'}</Typography>
          {editing && <Stack direction="row" gap={1} sx={{ display: { xs: 'none', lg: 'flex' } }}>{actionButtons}</Stack>}
        </Stack>
        {unplaced.length > 0 && !selectedElement && <TextField select label="미배치 테이블 선택" size="small" value={selected && unplaced.includes(selected) ? selected.id : ''} onChange={(event) => { setSelectedId(Number(event.target.value)); setCapacityError(''); }}>
          {unplaced.map((table) => <MenuItem key={table.id} value={table.id}>{table.name || '이름 없는 테이블'}</MenuItem>)}
        </TextField>}
        {selectedElement ? <Stack spacing={1.5} sx={detailBox}>
          {editing ? <>
            <FloorElementFields item={selectedElement} canvasWidth={canvasWidth} canvasHeight={canvasHeight} onChange={(change) => changeElement(selectedElement.id, change)} />
          </> : <Typography fontWeight={800}>{selectedElement.name || '도면 요소'} · 이 탭에서만 표시</Typography>}
        </Stack> : !selected ? <Box sx={detailBox}><Typography color="text.secondary">배치도에서 테이블을 선택해 주세요.</Typography></Box> : <>
          <Box component="dl" sx={{ ...detailBox, m: 0, display: 'grid', gridTemplateColumns: 'repeat(4, minmax(0, 1fr))', gap: .5, textAlign: 'center', alignItems: 'center' }}>
            <Box sx={{ minWidth: 0 }}><Typography component="dt" variant="caption">테이블 번호</Typography>
              <Typography component="dd" title={selected.name} noWrap sx={{ m: 0, mx: .25, py: .25, borderRadius: 2, bgcolor: '#E6EEFC', fontSize: { xs: 18, sm: 24 }, fontWeight: 900 }}>{selected.name || '—'}</Typography>
            </Box>
            {[['수용 인원', selected.maximum ? `${selected.maximum}인` : '—'], ['좌석 구역', '—'], ['사용 상태', tableStatus(selected)]].map(([label, value]) =>
              <Box key={label} sx={{ borderLeft: '1px solid #D5DFEA', minWidth: 0 }}>
                <Typography component="dt" variant="caption" sx={{ display: 'block' }}>{label}</Typography>
                <Box component="dd" sx={{ m: 0, mt: .35 }}><Chip size="small" label={value} sx={{ fontWeight: 750, bgcolor: label === '사용 상태' && selected.status === 'active' ? '#DDF1E7' : '#EAEEF5' }} /></Box>
              </Box>)}
          </Box>
          <Stack spacing={1}>
            <Typography component="h3" fontSize={18} fontWeight={900}>기본 정보</Typography>
            <Stack spacing={1.35} sx={detailBox}>
              <DetailField label="테이블 이름">{(id) => <TextField id={id} size="small" value={selected.name} onChange={(event) => changeTable(selected.id, { name: event.target.value })} InputProps={{ readOnly: !editing }} />}</DetailField>
              <Box sx={pair}>
                {([{ key: 'minimum', label: '최소 인원' }, { key: 'maximum', label: '최대 인원' }] as const).map(({ key, label }) =>
                  <DetailField key={key} label={label}>{(id) => <TextField id={id} type="number" size="small" value={selected[key]} onChange={(event) => key === 'maximum' ? changeCapacity(selected, event.target.value) : changeTable(selected.id, { [key]: event.target.value })} InputProps={{ readOnly: !editing || busy }} inputProps={{ min: 1 }} />}</DetailField>)}
              </Box>
              {editing && capacityError && <Alert severity="warning">{capacityError}</Alert>}
              <DetailField label="사용 상태">{(id) => editing ?
                <TextField id={id} select size="small" value={selected.status} SelectProps={{ inputProps: { 'aria-label': '사용 상태' } }} onChange={(event) => changeTable(selected.id, { status: event.target.value })}><MenuItem value="active">사용 중</MenuItem><MenuItem value="inactive">미사용</MenuItem></TextField> :
                <TextField id={id} size="small" value={tableStatus(selected)} InputProps={{ readOnly: true }} />}</DetailField>
            </Stack>
          </Stack>
          <Stack spacing={1}>
            <Typography component="h3" fontSize={18} fontWeight={900}>위치 및 크기</Typography>
            <Box sx={{ ...detailBox, ...pair }}>
              {fields.map(({ key, label }) => {
                const editable = editing && (selected.x !== null || key === 'width' || key === 'height');
                return <DetailField key={key} label={label}>{(id) => <TextField id={id} type={editable ? 'number' : 'text'} size="small" value={selected[key] ?? '—'}
                  onChange={(event) => changeTable(selected.id, { [key]: Number(event.target.value) })} InputProps={{ readOnly: !editable }} inputProps={{ min: key === 'width' || key === 'height' ? 1 : 0, step: 1 }} />}</DetailField>;
              })}
            </Box>
            {editing && selected.x === null && <Button variant="outlined" onClick={() => togglePlacement(selected.id)}>캔버스에 배치</Button>}
          </Stack>
          {overlappingIds.has(selected.id) && <Chip color="warning" label="다른 테이블과 겹침" />}
        </>}
        {!editing && planStatus === 'draft' && <CrmNoticeBanner noticeId="floor-publish-draft" severity="info" action={<Button size="small" onClick={onPublish} disabled={busy || previewOnly}>발행</Button>}>저장한 배치도를 발행하면 POS에 반영됩니다.</CrmNoticeBanner>}
      </Stack></CardContent></Card>
    </Box>
    {overlappingIds.size > 0 && <Alert severity="warning">테이블이 겹쳐 있습니다. 위치를 조정해 주세요.</Alert>}
    <MessageDialog open={Boolean(remove) && editing} onClose={() => setRemove(null)} tone="delete" title={remove && 'element' in remove ? '도면 요소를 삭제하시겠습니까?' : '테이블을 삭제하시겠습니까?'}
      description={remove && 'element' in remove ? '선택한 도면 요소를 편집 중인 배치도에서 제거합니다.' : <>{remove?.table.name || '새 테이블'}을(를) 편집 중인 배치도에서 제거합니다.<br />등록된 테이블과 기존 예약은 유지됩니다.</>}>
      <Button autoFocus variant="outlined" onClick={() => setRemove(null)}>취소</Button>
      <Button variant="contained" color="error" onClick={removeFromDraft}>삭제하기</Button>
    </MessageDialog>
  </Stack>;
}
