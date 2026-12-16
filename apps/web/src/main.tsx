import React from 'react';
import 'pretendard/dist/web/variable/pretendardvariable-dynamic-subset.css';
import ReactDOM from 'react-dom/client';
import { Alert, Box, CssBaseline, GlobalStyles, ThemeProvider } from '@mui/material';
import { CustomerPage, CustomerPages } from './customer-pages';
import { CrmWorkspace } from './work-pages';
import { CrmStoreSettings } from './crm-store-settings';
import { crmTheme, customerTheme } from './theme';
import { AuthApiError, checkStoreAccess, CurrentUser, getCurrentUser, logoutLocal, registerStore, StoreAccess } from './auth-client';
import { clearAiSessionOnLogout } from './ai-chat-client';
import { StaffInvite } from './staff-invite';
import { rememberReturnTarget, rememberScroll, restoreScroll, scrollToTop, takeReturnTarget } from './navigation-memory';

const pendingInviteKey = 'eatlog:pending-staff-invite';

function App() {
  const [page, setPage] = React.useState<CustomerPage>('login');
  const [user, setUser] = React.useState<CurrentUser | null>(null);
  const [selectedStore, setSelectedStore] = React.useState<StoreAccess | null>(null);
  const [loading, setLoading] = React.useState(true);
  const [authNotice, setAuthNotice] = React.useState('');
  const [crm, setCrm] = React.useState(false);
  const [settingsPreview, setSettingsPreview] = React.useState(false);
  const [inviteToken, setInviteToken] = React.useState(() => {
    const token = new URLSearchParams(window.location.hash.slice(1)).get('staff-invite');
    if (token) {
      sessionStorage.setItem(pendingInviteKey, token);
      window.history.replaceState(window.history.state, '', window.location.pathname + window.location.search);
    }
    return token || sessionStorage.getItem(pendingInviteKey) || '';
  });
  const closeInvite = () => { sessionStorage.removeItem(pendingInviteKey); setInviteToken(''); };

  const writeCustomerRoute = React.useCallback((nextPage: CustomerPage, replace = false, catalogStoreId?: string) => {
    const params = new URLSearchParams(window.location.search);
    params.delete('mode'); params.delete('store_id'); params.delete('preview'); params.delete('status'); params.delete('login');
    if (catalogStoreId) params.set('catalog_store_id', catalogStoreId);
    else if (!['detail', 'reservation', 'reservation-form', 'reservation-done', 'waiting', 'waiting-done'].includes(nextPage)) params.delete('catalog_store_id');
    if (nextPage === 'home') params.delete('page'); else params.set('page', nextPage);
    const query = params.toString();
    const url = `${window.location.pathname}${query ? `?${query}` : ''}`;
    // depth: 앱 안에서 몇 번 이동했는지. 헤더의 뒤로 가기가 0이면 앱 밖으로 나가지 않고 홈으로 간다.
    const depth = typeof window.history.state?.depth === 'number' ? window.history.state.depth : 0;
    if (replace) window.history.replaceState({ page: nextPage, depth }, '', url);
    else { rememberScroll(); window.history.pushState({ page: nextPage, depth: depth + 1 }, '', url); }
    setCrm(false); setSelectedStore(null); setPage(nextPage);
    scrollToTop();
  }, []);

  const openCrmForStore = React.useCallback((store: StoreAccess, replace = false) => {
    const params = new URLSearchParams(window.location.search);
    params.delete('page'); params.delete('preview'); params.set('mode', 'crm'); params.set('store_id', store.store_id);
    const url = `${window.location.pathname}?${params.toString()}`;
    if (replace) window.history.replaceState({ mode: 'crm', store_id: store.store_id }, '', url);
    else { rememberScroll(); window.history.pushState({ mode: 'crm', store_id: store.store_id }, '', url); }
    setSelectedStore(store); setCrm(true); setAuthNotice('');
  }, []);

  const findStore = (current: CurrentUser, id: string): StoreAccess | undefined => current.available_stores.find((store) => store.store_id === id);

  const selectStore = React.useCallback(async (storeId: string) => {
    try {
      const fresh = await getCurrentUser(); setUser(fresh);
      const store = findStore(fresh, storeId);
      if (!store) throw new AuthApiError(403, 'STORE_ACCESS_DENIED', '현재 이 매장에 접근할 수 없습니다.');
      await checkStoreAccess(storeId);
      openCrmForStore(store);
    } catch (error) {
      setAuthNotice(error instanceof Error ? error.message : '매장 권한을 확인하지 못했습니다.');
      writeCustomerRoute('account');
    }
  }, [openCrmForStore, writeCustomerRoute]);

  const routeFromCurrentSession = React.useCallback(async (current: CurrentUser, directCrm: boolean, requestedStoreId?: string | null, replace = true) => {
    setUser(current);
    if (!directCrm) { setCrm(false); setSelectedStore(null); return; }
    if (requestedStoreId) {
      const store = findStore(current, requestedStoreId);
      if (store) {
        try { await checkStoreAccess(store.store_id); openCrmForStore(store, replace); return; }
        catch { setAuthNotice('매장 소속이 없거나 권한이 변경되어 CRM에 들어갈 수 없습니다.'); }
      } else setAuthNotice('이 계정에 해당 매장의 현재 접근 권한이 없습니다.');
      writeCustomerRoute('account', true); return;
    }
    if (current.available_stores.length === 0) { writeCustomerRoute('store-register', true); return; }
    if (current.available_stores.length === 1) { await selectStore(current.available_stores[0].store_id); return; }
    writeCustomerRoute('store-select', true);
  }, [openCrmForStore, selectStore, writeCustomerRoute]);

  React.useEffect(() => {
    let active = true;
    const boot = async () => {
      const params = new URLSearchParams(window.location.search);
      const oauthStatus = params.get('status');
      try {
        if (import.meta.env.DEV && params.get('preview') === 'crm-settings') {
          try {
            const current = await getCurrentUser();
            if (!active) return;
            const requestedStore = params.get('store_id');
            const store = requestedStore
              ? current.available_stores.find((item) => item.store_id === requestedStore)
              : current.available_stores.length === 1 ? current.available_stores[0] : null;
            if (store) {
              await checkStoreAccess(store.store_id);
              setUser(current);
              setSelectedStore(store);
            }
          } catch {
            // A signed-out preview remains read-only.
          }
          setSettingsPreview(true);
          return;
        }
        const current = await getCurrentUser();
        if (!active) return;
        if (oauthStatus === 'linked') {
          setUser(current); writeCustomerRoute('account', true); return;
        }
        if (oauthStatus === 'authenticated') {
          const target = takeReturnTarget();
          setUser(current); writeCustomerRoute(target?.page ?? 'home', true, target?.catalogStoreId); return;
        }
        const isCrmRoute = params.get('mode') === 'crm' || params.get('preview') === 'crm';
        await routeFromCurrentSession(current, isCrmRoute, params.get('store_id'));
        if (!isCrmRoute) {
          const requestedPage = params.get('page') as CustomerPage | null;
          if (requestedPage === 'login' || requestedPage === 'signup') writeCustomerRoute('home', true);
          else setPage(requestedPage || 'home');
        }
      } catch (error) {
        if (!active) return;
        setUser(null); setCrm(false); setSelectedStore(null);
        const next = oauthStatus === 'signup_required' || params.get('page') === 'signup' ? 'signup' : 'login';
        // 링크로 바로 들어왔는데 로그인이 필요하면, 로그인 후 그 화면으로 돌려보낸다.
        if (next === 'login') rememberReturnTarget(params.get('page') as CustomerPage | null, params.get('catalog_store_id'));
        writeCustomerRoute(next, true);
        if (oauthStatus === 'cancelled') setAuthNotice('소셜 로그인이 취소됐습니다. 다시 시도해 주세요.');
        else if (oauthStatus === 'authenticated' && error instanceof AuthApiError && error.status === 401) setAuthNotice('소셜 로그인 후 세션을 확인하지 못했습니다. 웹과 API 주소가 모두 localhost인지 확인해 주세요.');
        else if (error instanceof AuthApiError && error.status !== 401) setAuthNotice(error.message);
      } finally { if (active) setLoading(false); }
    };
    void boot();
    const onPopState = (event: PopStateEvent) => {
      const params = new URLSearchParams(window.location.search);
      const savedState = event.state;
      if (params.get('mode') === 'crm') {
        void getCurrentUser().then((current) => routeFromCurrentSession(current, true, params.get('store_id'))).catch(() => { setUser(null); writeCustomerRoute('login', true); });
      } else {
        void getCurrentUser().then((current) => {
          setUser(current); setCrm(false); setSelectedStore(null);
          const requestedPage = params.get('page') as CustomerPage | null;
          if (requestedPage === 'login' || requestedPage === 'signup') writeCustomerRoute('home', true);
          else { setPage(requestedPage || 'home'); restoreScroll(savedState); }
        }).catch(() => {
          setUser(null);
          if (params.get('page') !== 'signup') rememberReturnTarget(params.get('page') as CustomerPage | null, params.get('catalog_store_id'));
          writeCustomerRoute(params.get('page') === 'signup' ? 'signup' : 'login', true);
        });
      }
    };
    window.addEventListener('popstate', onPopState);
    return () => { active = false; window.removeEventListener('popstate', onPopState); };
  }, [routeFromCurrentSession, writeCustomerRoute]);

  const changePage = (next: CustomerPage) => {
    if (!user && next !== 'signup' && next !== 'login') rememberReturnTarget(next, new URLSearchParams(window.location.search).get('catalog_store_id'));
    writeCustomerRoute(user && (next === 'login' || next === 'signup') ? 'account' : !user && next !== 'signup' ? 'login' : next);
  };
  // 로그인을 마치면 로그인 전에 가려던 화면으로, 없으면 홈으로 간다.
  const authenticated = async () => {
    const current = await getCurrentUser();
    const target = takeReturnTarget();
    setUser(current); setAuthNotice(''); writeCustomerRoute(target?.page ?? 'home', true, target?.catalogStoreId);
  };
  const enterStoreMode = async () => {
    try {
      const fresh = await getCurrentUser(); setUser(fresh);
      if (fresh.available_stores.length === 0) { writeCustomerRoute('store-register'); return; }
      if (fresh.available_stores.length === 1) { await selectStore(fresh.available_stores[0].store_id); return; }
      writeCustomerRoute('store-select');
    } catch { setUser(null); writeCustomerRoute('login'); }
  };
  const createStoreAndEnter = async (name: string, address: string, key: string) => {
    const created = await registerStore({ name, address }, key);
    const fresh = await getCurrentUser(); setUser(fresh);
    const store = findStore(fresh, created.store_id);
    if (!store || store.role_code !== 'owner') throw new AuthApiError(403, 'STORE_ACCESS_DENIED', '등록된 매장 소속을 확인하지 못했습니다.');
    await checkStoreAccess(store.store_id);
    openCrmForStore(store);
  };
  const logout = async () => {
    try { await logoutLocal(); } finally { if (user) clearAiSessionOnLogout(user.account.id); setUser(null); setSelectedStore(null); writeCustomerRoute('login'); }
  };
  const acceptStaffInvite = async (storeId: string) => {
    try {
      const fresh = await getCurrentUser(); setUser(fresh);
      const store = findStore(fresh, storeId);
      if (!store) throw new AuthApiError(403, 'STORE_ACCESS_DENIED', '직원 소속을 확인하지 못했습니다.');
      await checkStoreAccess(storeId);
      openCrmForStore(store);
    } catch (cause) {
      setAuthNotice(cause instanceof Error ? cause.message : '소속을 다시 불러오지 못했습니다. 매장 모드에서 재확인해 주세요.');
      writeCustomerRoute('account', true);
    }
  };

  return (
    <ThemeProvider theme={crmTheme}>
      <CssBaseline />
      <GlobalStyles styles={{
        '@font-face': [{ fontFamily: 'SUIT Variable', src: 'url(/fonts/SUIT-Variable.woff2) format("woff2")', fontStyle: 'normal', fontWeight: '100 900', fontDisplay: 'swap' }],
        // 페이지 길이에 따라 세로 스크롤바가 생겼다 사라지며 가운데 정렬 화면이 좌우로 밀리지 않도록 자리를 항상 확보한다.
        html: { scrollbarGutter: 'stable' },
        '.customer-screen.MuiBox-root': { boxShadow: '0 0 20px #0000000d' },
        // 전체 기본 글꼴(body)은 CRM 테마라, 고객 화면에서 Typography 밖에 바로 쓴 글자(ButtonBase 버튼 등)가 CRM 글꼴로 나왔다.
        // 고객 화면 루트에 고객 테마 글꼴을 주고, 브라우저가 글꼴을 물려주지 않는 폼 요소도 따라가게 한다.
        '.customer-screen': { fontFamily: customerTheme.typography.fontFamily },
        '.customer-screen :is(button, input, textarea, select)': { fontFamily: 'inherit' },
        '.customer-screen .Mui-focusVisible': { outline: '2px solid #102841', outlineOffset: '-2px' },
        'button:hover, button:active, a:hover, a:active, .MuiButtonBase-root:hover, .MuiButtonBase-root:active': { backgroundImage: 'none !important' },
      }} />
      <Box sx={{ minHeight: '100dvh', width: '100%', bgcolor: '#fff' }}>
        {!loading && inviteToken && !user && <Alert severity="info" sx={{ maxWidth: 480, mx: 'auto' }}>직원 초대를 받으려면 EatLog 계정으로 먼저 로그인해 주세요.</Alert>}
        {!loading && inviteToken && user && <ThemeProvider theme={customerTheme}><StaffInvite token={inviteToken} onClose={closeInvite} onAccepted={acceptStaffInvite} /></ThemeProvider>}
        {loading ? <Box sx={{ p: 4, textAlign: 'center' }}>EatLog 계정 상태를 확인하고 있습니다…</Box> : settingsPreview ? (
          <ThemeProvider theme={crmTheme}><CrmStoreSettings store={selectedStore} previewOnly={!selectedStore} /></ThemeProvider>
        ) : crm && selectedStore ? (
          <ThemeProvider theme={crmTheme}><CrmWorkspace store={selectedStore} accountId={user?.account.id || ''} onExit={() => writeCustomerRoute('home')} onLogin={() => { setUser(null); writeCustomerRoute('login'); }} /></ThemeProvider>
        ) : (
          <ThemeProvider theme={customerTheme}>
            {authNotice && <Box sx={{ maxWidth: 480, mx: 'auto', px: 2, pt: 1 }}><Alert severity="warning">{authNotice}</Alert></Box>}
            <CustomerPages page={page} onPageChange={changePage} onAiStoreNavigate={(id, destination) => writeCustomerRoute(destination, false, id)} onAuthenticated={authenticated} user={user} stores={user?.available_stores || []} onEnterStore={enterStoreMode} onSelectStore={selectStore} onRegisterStore={createStoreAndEnter} onLogout={logout} />
          </ThemeProvider>
        )}
      </Box>
    </ThemeProvider>
  );
}

ReactDOM.createRoot(document.getElementById('root')!).render(<React.StrictMode><App /></React.StrictMode>);
