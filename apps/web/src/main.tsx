import React from 'react';
import 'pretendard/dist/web/variable/pretendardvariable-dynamic-subset.css';
import ReactDOM from 'react-dom/client';
import { Alert, Box, CssBaseline, GlobalStyles, ThemeProvider } from '@mui/material';
import { CustomerPage, CustomerPages } from './customer-pages';
import { CrmWorkspace } from './work-pages';
import { crmTheme, customerTheme } from './theme';
import { AuthApiError, checkStoreAccess, CurrentUser, getCurrentUser } from './auth-client';

const validPages: CustomerPage[] = ['home', 'login', 'signup', 'search', 'detail', 'reservation', 'reservation-form', 'reservation-done', 'waiting', 'waiting-done', 'booking-list', 'history', 'coupons', 'membership', 'preferences', 'support', 'ai', 'account'];
function pageFromUrl(): CustomerPage {
  const value = new URLSearchParams(window.location.search).get('page');
  return value && validPages.includes(value as CustomerPage) ? value as CustomerPage : 'home';
}

function App() {
  const [page, setPage] = React.useState<CustomerPage>(pageFromUrl);
  const [user, setUser] = React.useState<CurrentUser | null>(null);
  const [loading, setLoading] = React.useState(true);
  const [error, setError] = React.useState('');
  const [storeId, setStoreId] = React.useState<string | null>(null);

  const navigate = React.useCallback((nextPage: CustomerPage, selectedStore?: string, replace = false) => {
    const params = new URLSearchParams();
    if (selectedStore) { params.set('mode', 'crm'); params.set('store', selectedStore); }
    else if (nextPage !== 'home') params.set('page', nextPage);
    window.history[replace ? 'replaceState' : 'pushState']({}, '', `${window.location.pathname}${params.size ? `?${params}` : ''}`);
    setPage(nextPage);
    setStoreId(selectedStore || null);
  }, []);

  React.useEffect(() => {
    let cancelled = false;
    const loadSession = async () => {
      try {
        const current = await getCurrentUser();
        if (cancelled) return;
        setUser(current);
        const params = new URLSearchParams(window.location.search);
        if (params.get('mode') === 'crm') {
          const store = current.available_stores.find((item) => item.store_id === params.get('store')) || (!params.has('store') ? current.available_stores[0] : undefined);
          if (store) {
            try {
              await checkStoreAccess(store.store_id);
              if (!cancelled) navigate('home', store.store_id, true);
            } catch {
              if (!cancelled) {
                setError('이 매장에 접근할 권한이 없습니다.');
                navigate('home', undefined, true);
              }
            }
          } else {
            setError('접근 가능한 매장이 없습니다.');
            navigate('home', undefined, true);
          }
        } else if (pageFromUrl() === 'login' || pageFromUrl() === 'signup') navigate('home', undefined, true);
      } catch (cause) {
        if (cancelled) return;
        setUser(null);
        if (!(cause instanceof AuthApiError && cause.code === 'AUTH_REQUIRED')) setError(cause instanceof Error ? cause.message : '인증 상태를 확인할 수 없습니다.');
        navigate(pageFromUrl() === 'signup' ? 'signup' : 'login', undefined, true);
      } finally { if (!cancelled) setLoading(false); }
    };
    void loadSession();
    return () => { cancelled = true; };
  }, [navigate]);

  React.useEffect(() => {
    const syncRoute = () => {
      const params = new URLSearchParams(window.location.search);
      if (!user) { navigate(pageFromUrl() === 'signup' ? 'signup' : 'login', undefined, true); return; }
      if (params.get('mode') === 'crm') {
        const store = user.available_stores.find((item) => item.store_id === params.get('store'));
        if (store) void checkStoreAccess(store.store_id).then(() => setStoreId(store.store_id)).catch(() => { setError('이 매장에 접근할 권한이 없습니다.'); navigate('home', undefined, true); });
        else navigate('home', undefined, true);
      } else { setStoreId(null); setPage(pageFromUrl()); }
    };
    window.addEventListener('popstate', syncRoute);
    return () => window.removeEventListener('popstate', syncRoute);
  }, [navigate, user]);

  const changePage = (nextPage: CustomerPage) => navigate(!user && nextPage !== 'signup' ? 'login' : user && (nextPage === 'login' || nextPage === 'signup') ? 'home' : nextPage);
  const onAuthenticated = async () => {
    const current = await getCurrentUser();
    setUser(current);
    setError('');
    const store = current.account.preferred_mode === 'store' ? current.available_stores[0] : undefined;
    if (store) {
      try { await checkStoreAccess(store.store_id); navigate('home', store.store_id, true); }
      catch { setError('매장 권한을 확인할 수 없어 고객 화면으로 이동했습니다.'); navigate('home', undefined, true); }
    } else navigate('home', undefined, true);
  };
  const enterStore = async () => {
    const store = user?.available_stores[0];
    if (!store) return;
    try { await checkStoreAccess(store.store_id); navigate('home', store.store_id); }
    catch (cause) { setError(cause instanceof Error ? cause.message : '매장 권한을 확인할 수 없습니다.'); }
  };
  const store = user?.available_stores.find((item) => item.store_id === storeId);

  return (
    <ThemeProvider theme={crmTheme}>
      <CssBaseline />
      <GlobalStyles styles={{
        '.customer-screen.MuiBox-root': { boxShadow: '0 0 20px #0000000d' },
        'button:hover, button:active, a:hover, a:active, .MuiButtonBase-root:hover, .MuiButtonBase-root:active': {
          backgroundColor: 'transparent !important',
          backgroundImage: 'none !important',
        },
      }} />
      <Box sx={{ minHeight: '100dvh', width: '100%', bgcolor: '#fff' }}>
        {error && <Alert severity="error" onClose={() => setError('')} sx={{ position: 'fixed', top: 8, left: '50%', transform: 'translateX(-50%)', zIndex: 2000, maxWidth: 480, width: 'calc(100% - 24px)' }}>{error}</Alert>}
        {loading ? null : store ? (
          <ThemeProvider theme={crmTheme}><CrmWorkspace store={store} onExit={() => navigate('home')} /></ThemeProvider>
        ) : (
          <ThemeProvider theme={customerTheme}>
            <CustomerPages page={user ? page : page === 'signup' ? 'signup' : 'login'} onPageChange={changePage} onAuthenticated={onAuthenticated} user={user} onEnterStore={enterStore} onLoggedOut={() => { setUser(null); navigate('login', undefined, true); }} />
          </ThemeProvider>
        )}
      </Box>
    </ThemeProvider>
  );
}

ReactDOM.createRoot(document.getElementById('root')!).render(<React.StrictMode><App /></React.StrictMode>);

