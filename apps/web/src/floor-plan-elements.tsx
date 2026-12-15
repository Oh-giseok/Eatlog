import { Box, Button, Stack, TextField, Typography } from '@mui/material';

const spaceTools = [
  ['kitchen', '주방', 'M4 4h16v16H4zM9 4v16m4-10h4m-4 4h4'], ['entrance', '입구', 'M5 21V3h10v18m-4-9h11m-4-4 4 4-4 4'],
  ['window', '창문', 'M3 4h18v16H3zM12 4v16M3 12h18'], ['room', '룸', 'M3 21V3h18v18h-5m-6 0H3m7-7v7'],
  ['hall', '홀', 'M3 3h18v18H3zM7 7h3m4 0h3M7 17h3m4 0h3'], ['restroom', '화장실', 'M5 3v8m0 4v6m7-18v18m7-18v8m0 4v6'],
  ['counter', '카운터', 'M3 8h18v12H3zM6 8V4h12v4M3 12h18'], ['zone', '구역 이름', 'M4 5h16M12 5v14m-4 0h8'],
] as const;
const drawingTools = [
  ['wall', '벽', 'M3 8h18v8H3z'], ['partition', '칸막이', 'M4 4v16m5-13v10m6-10v10m5-13v16'],
  ['line', '실선', 'M3 12h18'], ['dashed', '점선', 'M3 12h4m3 0h4m3 0h4'],
  ['rectangle', '사각형', 'M4 5h16v14H4z'], ['circle', '원형', 'M20 12a8 8 0 1 1-16 0 8 8 0 1 1 16 0'],
  ['arrow', '화살표', 'M3 12h18m-7-7 7 7-7 7'], ['text', '텍스트', 'M4 5h16M12 5v14m-4 0h8'],
  ['thick', '굵은 선', 'M3 11h18v2H3z'],
  ['curve', '실선 곡선', 'M3 18Q4 6 21 6'],
  ['dashedCurve', '점선 곡선', 'M3 18Q4 6 21 6'],
] as const;
export type ElementKind = (typeof spaceTools | typeof drawingTools)[number][0];
export type FloorElement = { id: string; kind: ElementKind; name: string; x: number; y: number; width: number; height: number; rotation: number; color: string; stroke: number; bend?: number };
export const elementDragType = 'application/x-eatlog-floor-element';
const tools = [...spaceTools, ...drawingTools];
export const isElementKind = (value: string): value is ElementKind => tools.some(([kind]) => kind === value);
const insertableKinds = ['zone', 'wall', 'window', 'line', 'dashed', 'thick', 'curve', 'dashedCurve'] as const;
export const isInsertableKind = (value: string): value is ElementKind => insertableKinds.some((kind) => kind === value);
const isCurve = (kind: ElementKind) => kind === 'curve' || kind === 'dashedCurve';
const isLine = (kind: ElementKind) => isCurve(kind) || ['wall', 'partition', 'line', 'dashed', 'arrow', 'window', 'thick'].includes(kind);
const isText = (kind: ElementKind) => kind === 'text' || kind === 'zone';
const toolName = (kind: ElementKind) => tools.find(([value]) => value === kind)?.[1] ?? kind;

export function newFloorElement(kind: ElementKind, canvasWidth: number, canvasHeight: number, point?: { x: number; y: number }): FloorElement {
  const width = Math.max(1, Math.round(canvasWidth * .19));
  const height = Math.max(1, Math.round(canvasHeight * (isCurve(kind) ? .15 : isLine(kind) ? .07 : .11)));
  return { id: crypto.randomUUID(), kind, name: kind === 'zone' || isLine(kind) || kind === 'rectangle' || kind === 'circle' ? '' : toolName(kind),
    width, height, x: Math.round(Math.max(0, Math.min(canvasWidth - width, (point?.x ?? canvasWidth / 2) - width / 2))),
    y: Math.round(Math.max(0, Math.min(canvasHeight - height, (point?.y ?? canvasHeight / 2) - height / 2))),
    rotation: 0, color: isText(kind) || isLine(kind) ? '#405671' : '#DCE6F5', stroke: kind === 'wall' || kind === 'thick' ? 6 : 2,
    ...(isCurve(kind) && { bend: 75 }) };
}

export function FloorElementTools({ onAdd, disabled }: { onAdd: (kind: ElementKind) => void; disabled: boolean }) {
  return <Stack spacing={1.5} sx={{ mt: 2, p: 1.5, bgcolor: '#F7F9FD', border: '1px solid #DEE6F3', borderRadius: 2 }}>
      <Typography component="h3" fontWeight={850}>배치도 구성 요소</Typography>
      <Box sx={{ display: 'grid', gridTemplateColumns: { xs: 'repeat(4, minmax(0, 1fr))', md: 'repeat(8, minmax(0, 1fr))' }, gap: { xs: .4, sm: .75 } }}>
        {tools.filter(([kind]) => isInsertableKind(kind)).map(([kind, name, path]) => <Button key={kind} variant="outlined" disabled={disabled} draggable={!disabled}
          aria-label={`${name} 추가`} onClick={() => onAdd(kind)} onDragStart={(event) => {
            event.dataTransfer.setData(elementDragType, kind);
            event.dataTransfer.effectAllowed = 'copy';
          }}
          sx={{ px: .2, py: .75, minWidth: 0, height: { xs: 67, sm: 78 }, display: 'grid', placeItems: 'center', lineHeight: 1.2, wordBreak: 'keep-all', bgcolor: '#fff' }}>
          <Box component="span" sx={{ display: 'grid', justifyItems: 'center', gap: .5, minWidth: 0 }}>
            <svg aria-hidden width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={kind === 'thick' ? 2.6 : 1.6} strokeDasharray={kind === 'dashedCurve' ? '3 2' : undefined} strokeLinecap="round" strokeLinejoin="round"><path d={path} /></svg>
            <span>{name}</span>
          </Box>
        </Button>)}
      </Box>
  </Stack>;
}

export function FloorElementGraphic({ item }: { item: FloorElement }) {
  const line = isLine(item.kind);
  const textWidth = Math.max(1, [...item.name].length);
  return <>
    {line && <svg aria-hidden viewBox="0 0 100 30" preserveAspectRatio="none" width="100%" height="100%" style={{ display: 'block' }}>
      <path d={isCurve(item.kind) ? `M4 15 Q50 ${15 - (item.bend ?? 75) * .23} 96 15` : item.kind === 'arrow' ? 'M4 15H96m-12-9 12 9-12 9' : item.kind === 'window' ? 'M4 10H96M4 20H96' : 'M4 15H96'}
        stroke={item.color} strokeWidth={item.stroke} strokeDasharray={item.kind === 'dashed' || item.kind === 'dashedCurve' ? '6 5' : item.kind === 'partition' ? '15 5' : undefined} strokeLinecap="round" vectorEffect="non-scaling-stroke" fill="none" />
    </svg>}
    {!line && !isText(item.kind) && <Box aria-hidden sx={{ position: 'absolute', inset: 0, borderRadius: item.kind === 'circle' ? '50%' : 1.25, bgcolor: item.color, border: `${item.stroke}px solid #7790AB` }} />}
    {item.name && <Typography component="span" fontWeight={800} sx={{ position: 'absolute', inset: 0, display: 'grid',
      placeItems: 'center', textAlign: 'center', fontSize: `min(13px, ${92 / textWidth}cqw, 70cqh)`,
      lineHeight: 1, whiteSpace: 'nowrap', color: isText(item.kind) ? item.color : '#102841', pointerEvents: 'none' }}>{item.name}</Typography>}
  </>;
}

export function PublishedFloorElements({ elements, width, height }: { elements?: FloorElement[] | null; width: number; height: number }) {
  return <>{elements?.map(item => <Box key={item.id} data-floor-element={item.kind} sx={{
    position: 'absolute', left: `${item.x / width * 100}%`, top: `${item.y / height * 100}%`,
    width: `${item.width / width * 100}%`, height: `${item.height / height * 100}%`,
    transform: `rotate(${item.rotation}deg)`, containerType: 'size', pointerEvents: 'none',
  }}><FloorElementGraphic item={item} /></Box>)}</>;
}

export function FloorElementFields({ item, canvasWidth, canvasHeight, onChange }: {
  item: FloorElement; canvasWidth: number; canvasHeight: number; onChange: (change: Partial<FloorElement>) => void;
}) {
  const fields = [
    ['x', '가로 위치', 0, canvasWidth - item.width], ['y', '세로 위치', 0, canvasHeight - item.height],
    ['width', isLine(item.kind) ? '길이' : '너비', 1, canvasWidth], ['height', '높이', 1, canvasHeight], ['rotation', '각도', -180, 180],
    ...(!isText(item.kind) ? [['stroke', '선 굵기', 1, 16] as const] : []),
    ...(isCurve(item.kind) ? [['bend', '굽은 정도', -100, 100] as const] : []),
  ] as const;
  return <Stack spacing={1.5}>
    <Typography fontWeight={800}>{toolName(item.kind)}</Typography>
    <TextField size="small" label={item.kind === 'zone' ? '구역 이름' : '요소 이름'} value={item.name} inputProps={{ maxLength: 100 }} onChange={(event) => onChange({ name: event.target.value })} />
    <Box sx={{ display: 'grid', gridTemplateColumns: 'repeat(2,minmax(0,1fr))', gap: 1 }}>
      {fields.map(([key, label, min, max]) => <TextField key={key} size="small" label={label} type="number" value={item[key] ?? 75}
        inputProps={{ min, max }} onChange={(event) => { if (event.target.value !== '') onChange({ [key]: Math.min(max, Math.max(min, Number(event.target.value))) }); }} />)}
      <TextField size="small" label="색상" type="color" value={item.color} onChange={(event) => onChange({ color: event.target.value })} />
    </Box>
  </Stack>;
}

export function floorElementStorageKey(storeId: string) {
  return `eatlog.1b.elements.v1.${storeId}`;
}

export function loadFloorElements(storeId: string): FloorElement[] {
  try {
    const key = floorElementStorageKey(storeId);
    const source = sessionStorage.getItem(key);
    if (source) {
      try { localStorage.setItem(`${key}.backup`, source); } catch { /* The existing session copy is still available. */ }
    }
    const rows: unknown = JSON.parse(source ?? localStorage.getItem(`${key}.backup`) ?? '[]');
    return Array.isArray(rows) ? rows.filter((item) => item && typeof item.id === 'string' && isElementKind(item.kind)
      && typeof item.name === 'string' && /^#[0-9a-f]{6}$/i.test(item.color)
      && ['x', 'y', 'width', 'height', 'rotation', 'stroke'].every((key) => Number.isFinite(item[key]))
      && (item.bend === undefined || (Number.isFinite(item.bend) && Math.abs(item.bend) <= 100))) : [];
  } catch { return []; }
}
