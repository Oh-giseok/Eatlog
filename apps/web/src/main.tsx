import React from 'react';
import 'pretendard/dist/web/variable/pretendardvariable-dynamic-subset.css';
import ReactDOM from 'react-dom/client';
import { Box, CssBaseline, GlobalStyles, ThemeProvider } from '@mui/material';
import { CustomerPage, CustomerPages } from './customer-pages';
import { CrmWorkspace } from './work-pages';
import { crmTheme, customerTheme } from './theme';

function App() {
  const [page, setPage] = React.useState<CustomerPage>(() => {
    const params = new URLSearchParams(window.location.search);
    return params.get('login') === 'phone' ? 'login' : (params.get('page') as CustomerPage) || 'home';
  });
  const changePage = (nextPage: CustomerPage) => {
    const params = new URLSearchParams(window.location.search);
    params.delete('login');
    if (nextPage === 'home') params.delete('page'); else params.set('page', nextPage);
    const query = params.toString();
    window.history.pushState({ page: nextPage }, '', `${window.location.pathname}${query ? `?${query}` : ''}`);
    setPage(nextPage);
  };
  React.useEffect(() => {
    const syncRoute = () => {
      const params = new URLSearchParams(window.location.search);
      setPage(params.get('login') === 'phone' ? 'login' : (params.get('page') as CustomerPage) || 'home');
    };
    window.addEventListener('popstate', syncRoute);
    return () => window.removeEventListener('popstate', syncRoute);
  }, []);
  const showCrm = ['crm', 'preview=crm'].includes(new URLSearchParams(window.location.search).get('mode') || '') || new URLSearchParams(window.location.search).get('preview') === 'crm';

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
        {showCrm ? (
          <ThemeProvider theme={crmTheme}><CrmWorkspace /></ThemeProvider>
        ) : (
          <ThemeProvider theme={customerTheme}>
            <CustomerPages page={page} onPageChange={changePage} />
          </ThemeProvider>
        )}
      </Box>
    </ThemeProvider>
  );
}

ReactDOM.createRoot(document.getElementById('root')!).render(<React.StrictMode><App /></React.StrictMode>);

