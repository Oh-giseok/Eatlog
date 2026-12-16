import type { CustomerPage } from './customer-pages';

// ── 스크롤 복원 ──────────────────────────────────────────────
// 화면을 옮길 때마다 지금 위치를 현재 기록에 적어 두고, 뒤로·앞으로 가면 그 위치로 돌려준다.
// 새 화면으로 갈 때는 맨 위에서 시작한다(SPA라 브라우저가 스크롤을 초기화하지 않는다).

if ('scrollRestoration' in window.history) window.history.scrollRestoration = 'manual';

/** 지금 스크롤 위치를 현재 기록 항목에 저장한다. pushState 직전에 부른다. */
export function rememberScroll() {
  window.history.replaceState({ ...window.history.state, scrollY: Math.round(window.scrollY) }, '');
}

// 뒤로 간 뒤 다시 앞으로 올 때를 위해, 스크롤을 멈추면 위치를 저장한다(자주 저장하지 않도록 지연).
let scrollTimer = 0;
window.addEventListener('scroll', () => {
  window.clearTimeout(scrollTimer);
  scrollTimer = window.setTimeout(rememberScroll, 400);
}, { passive: true });

let cancelRestore: (() => void) | null = null;

/** 기록에 저장된 위치로 돌아간다. 목록이 늦게 그려지므로 내용이 충분히 길어질 때까지 최대 2초 기다린다. */
export function restoreScroll(state: unknown) {
  cancelRestore?.();
  const target = typeof (state as { scrollY?: unknown } | null)?.scrollY === 'number' ? (state as { scrollY: number }).scrollY : 0;
  const startedAt = performance.now();
  let frame = 0;
  // 기다리는 동안 사용자가 직접 스크롤하면 복원을 멈춘다.
  const stop = () => { window.cancelAnimationFrame(frame); window.removeEventListener('wheel', stop); window.removeEventListener('touchstart', stop); cancelRestore = null; };
  window.addEventListener('wheel', stop, { passive: true });
  window.addEventListener('touchstart', stop, { passive: true });
  cancelRestore = stop;
  const attempt = () => {
    const reachable = document.documentElement.scrollHeight - window.innerHeight;
    if (reachable >= target || performance.now() - startedAt > 2000) {
      window.scrollTo({ top: Math.min(target, Math.max(reachable, 0)), behavior: 'instant' });
      stop();
      return;
    }
    frame = window.requestAnimationFrame(attempt);
  };
  frame = window.requestAnimationFrame(attempt);
}

/** 새 화면은 맨 위에서 시작한다. */
export function scrollToTop() {
  cancelRestore?.();
  window.scrollTo({ top: 0, behavior: 'instant' });
}

// ── 로그인 후 복귀 ──────────────────────────────────────────
// 로그인이 필요해 로그인 화면으로 보낼 때 원래 가려던 화면을 적어 두고, 로그인을 마치면 그 화면으로 보낸다.
// 소셜 로그인은 다른 사이트를 거쳐 돌아오므로 같은 탭의 sessionStorage에 둔다. 30분이 지나면 버린다.

const returnKey = 'eatlog:after-login';
const notReturnable: CustomerPage[] = ['home', 'login', 'signup'];
type ReturnTarget = { page: CustomerPage; catalogStoreId?: string; savedAt: number };

export function rememberReturnTarget(page: CustomerPage | null, catalogStoreId?: string | null) {
  if (!page || notReturnable.includes(page)) return;
  try {
    const target: ReturnTarget = { page, catalogStoreId: catalogStoreId || undefined, savedAt: Date.now() };
    sessionStorage.setItem(returnKey, JSON.stringify(target));
  } catch { /* 저장소를 못 쓰면 로그인 후 홈으로 간다 */ }
}

/** 저장된 복귀 화면을 꺼내고 지운다. 없거나 오래됐으면 null. */
export function takeReturnTarget(): Omit<ReturnTarget, 'savedAt'> | null {
  try {
    const raw = sessionStorage.getItem(returnKey);
    sessionStorage.removeItem(returnKey);
    if (!raw) return null;
    const target = JSON.parse(raw) as ReturnTarget;
    if (!target.page || notReturnable.includes(target.page) || Date.now() - target.savedAt > 30 * 60 * 1000) return null;
    return { page: target.page, catalogStoreId: target.catalogStoreId };
  } catch { return null; }
}
