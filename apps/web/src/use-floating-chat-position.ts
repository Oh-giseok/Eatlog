import * as React from 'react';

export const resizeEdges = ['n', 's', 'e', 'w', 'ne', 'nw', 'se', 'sw'] as const;
type Edge = typeof resizeEdges[number];
type Bounds = { x: number; y: number; width: number; height: number };
type Gesture = { id: number; edge: Edge | 'move'; x: number; y: number; initial: Bounds };
const storageKey = 'eatlog:merchant-chat-bounds:v1';
const clamp = (v: number, low: number, high: number) => Math.max(low, Math.min(high, v));

function restore(): Bounds | null {
  try {
    const b = JSON.parse(localStorage.getItem(storageKey) || 'null');
    return b && [b.x,b.y,b.width,b.height].every(Number.isFinite) && b.width > 0 && b.height > 0 ? b : null;
  } catch { return null; }
}

export function useFloatingChatPosition(open: boolean) {
  const [minimized, setMinimized] = React.useState(false);
  const dragged = React.useRef(false);
  const messageScroll = React.useRef<number | null>(null);
  const panel = React.useRef<HTMLElement>(null);
  const saved = React.useRef<Bounds | null>(null);
  const gesture = React.useRef<Gesture | null>(null);
  const apply = React.useCallback((bounds: Bounds) => {
    const node = panel.current;
    if (!node || window.innerWidth < 600) return;
    const vw = document.documentElement.clientWidth, vh = window.innerHeight;
    const width = clamp(bounds.width, Math.min(320, vw), vw);
    const height = clamp(bounds.height, Math.min(window.innerWidth <= 1024 ? 360 : 400, vh), vh);
    const x = clamp(bounds.x, 0, vw - width), y = clamp(bounds.y, 0, vh - (minimized ? Math.min(60,vh) : height));
    saved.current = { x, y, width, height };
    for (const [key,value] of Object.entries(saved.current))
      node.style.setProperty('--chat-' + key, value + 'px');
  }, [minimized]);

  const toggle = React.useCallback(() => {
    if (!open) return;
    const bounds = panel.current?.getBoundingClientRect();
    if (!minimized) {
      messageScroll.current = panel.current?.querySelector('[role="log"]')?.scrollTop ?? null;
    }
    if (!minimized && bounds) apply({x:bounds.left,y:bounds.top,width:bounds.width,height:bounds.height});
    setMinimized(value => !value);
  }, [open,minimized,apply]);

  React.useLayoutEffect(() => {
    if (!open) return;
    saved.current ??= restore();
    const resize = () => { if (saved.current) apply(saved.current); };
    resize();
    if (!minimized && messageScroll.current !== null) {
      const log = panel.current?.querySelector('[role="log"]');
      log?.scrollTo({ top: messageScroll.current, behavior: 'instant' });
      messageScroll.current = null;
    }
    const move = (event: PointerEvent) => {
      const g = gesture.current;
      if (!g || g.id !== event.pointerId || window.innerWidth < 600) return;
      const b = g.initial, dx = event.clientX - g.x, dy = event.clientY - g.y;
      if (g.edge === 'move') {
        if (!dragged.current && Math.hypot(dx,dy) < 6) return;
        dragged.current = true;
        apply({ ...b, x:b.x+dx, y:b.y+dy });
        return;
      }
      const vw = document.documentElement.clientWidth, vh = window.innerHeight;
      const minW = Math.min(320,vw), minH = Math.min(window.innerWidth <= 1024 ? 360 : 400,vh);
      const left = g.edge.includes('w') ? clamp(b.x+dx,0,b.x+b.width-minW) : b.x;
      const top = g.edge.includes('n') ? clamp(b.y+dy,0,b.y+b.height-minH) : b.y;
      const right = g.edge.includes('e') ? clamp(b.x+b.width+dx,left+minW,vw) : b.x+b.width;
      const bottom = g.edge.includes('s') ? clamp(b.y+b.height+dy,top+minH,vh) : b.y+b.height;
      apply({x:left,y:top,width:right-left,height:bottom-top});
    };
    const stop = (event: PointerEvent) => {
      const active = gesture.current;
      if (!active || active.id !== event.pointerId) return;
      gesture.current = null;
      if (active.edge === 'move' && event.type === 'pointerup' && !dragged.current &&
          Math.hypot(event.clientX-active.x,event.clientY-active.y) < 6) {
        toggle();
        return;
      }
      if (saved.current) {
        try { localStorage.setItem(storageKey,JSON.stringify(saved.current)); } catch { /* In-memory geometry remains available. */ }
      }
    };
    window.addEventListener('resize',resize);
    window.addEventListener('pointermove',move);
    window.addEventListener('pointerup',stop);
    window.addEventListener('pointercancel',stop);
    window.addEventListener('lostpointercapture',stop);
    return () => {
      window.removeEventListener('resize',resize);
      window.removeEventListener('pointermove',move);
      window.removeEventListener('pointerup',stop);
      window.removeEventListener('pointercancel',stop);
      window.removeEventListener('lostpointercapture',stop);
      gesture.current=null;
    };
  }, [open,apply,toggle]);

  function begin(event: React.PointerEvent<HTMLElement>, edge: Edge | 'move') {
    const bounds = panel.current?.getBoundingClientRect();
    if (!open || !bounds || window.innerWidth < 600 || !event.isPrimary || event.button !== 0) return;
    if (edge === 'move' && (event.target as Element).closest('button,[role="menu"],input,a')) return;
    dragged.current = false;
    event.currentTarget.setPointerCapture(event.pointerId);
    gesture.current = { id:event.pointerId, edge, x:event.clientX,y:event.clientY,
      initial:{x:bounds.left,y:bounds.top,width:bounds.width,height:minimized && saved.current ? saved.current.height : bounds.height} };
    event.preventDefault();
  }

  function reset() {
    setMinimized(false);
    saved.current=null;
    for (const key of ['x','y','width','height']) panel.current?.style.removeProperty('--chat-'+key);
    try { localStorage.removeItem(storageKey); } catch { /* Reset still applies in this window. */ }
  }
  return { panel, reset, begin, minimized, toggle, expand: () => setMinimized(false), header: {
    onPointerDown: (event: React.PointerEvent<HTMLElement>) => begin(event,'move'),
    onClick: (event: React.MouseEvent<HTMLElement>) => {
      const target = event.target as Element;
      if (!event.currentTarget.contains(target) || target.closest('button,[role="menu"],input,a')) return;
      if (event.detail === 0 || window.innerWidth < 600) toggle();
    },
  } };
}
