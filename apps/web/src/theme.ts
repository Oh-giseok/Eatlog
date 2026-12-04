import { createTheme } from '@mui/material/styles';

const fontFamily = '"Pretendard Variable", Pretendard, -apple-system, BlinkMacSystemFont, system-ui, sans-serif';

// Customer and CRM screens share brand color but use different surface styles.
export const customerTheme = createTheme({
  palette: {
    primary: { main: '#275f4f' },
    background: { default: '#ffffff', paper: '#ffffff' },
    text: { primary: '#17231e', secondary: '#64716b' },
  },
  typography: { fontFamily },
  shape: { borderRadius: 8 },
  components: {
    MuiButtonBase: { defaultProps: { disableRipple: true } },
    MuiCard: { styleOverrides: { root: { boxShadow: 'none', border: '1px solid #e5ebe7' } } },
    MuiPaper: { styleOverrides: { root: { boxShadow: 'none' } } },
    MuiButton: {
      defaultProps: { disableElevation: true },
      styleOverrides: {
        root: { transition: 'none' },
        contained: { '&:hover, &:active': { backgroundColor: 'var(--variant-containedBg)' } },
        outlined: { '&:hover, &:active': { backgroundColor: 'transparent' } },
        text: { '&:hover, &:active': { backgroundColor: 'transparent' } },
      },
    },
  },
});

export const crmTheme = createTheme({
  palette: {
    primary: { main: '#275f4f' },
    background: { default: '#f4f6f5', paper: '#ffffff' },
    text: { primary: '#17231e', secondary: '#607069' },
  },
  typography: { fontFamily },
  shape: { borderRadius: 12 },
  components: {
    MuiButtonBase: { defaultProps: { disableRipple: true } },
    MuiCard: { styleOverrides: { root: { border: '1px solid #e8eeea' } } },
    MuiButton: {
      defaultProps: { disableElevation: true },
      styleOverrides: {
        root: { transition: 'none' },
        contained: { '&:hover, &:active': { backgroundColor: 'var(--variant-containedBg)' } },
        outlined: { '&:hover, &:active': { backgroundColor: 'transparent' } },
        text: { '&:hover, &:active': { backgroundColor: 'transparent' } },
      },
    },
  },
});
