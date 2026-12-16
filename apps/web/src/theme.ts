import { createTheme } from '@mui/material/styles';

const crmFontFamily = '"Pretendard Variable", Pretendard, -apple-system, BlinkMacSystemFont, system-ui, sans-serif';
const customerFontFamily = '"SUIT Variable", SUIT, -apple-system, BlinkMacSystemFont, system-ui, sans-serif';

export const customerHomeHeading = { fontSize: 21, fontWeight: 850, lineHeight: 1.35 } as const;

export const customerColors = {
  navy: '#102841',
  navyPressed: '#091C30',
  selected: '#E5EBF2',
  background: '#FFFFFF',
  secondaryBackground: '#F5F7FA',
  border: '#E2E8F0',
  text: '#20242A',
  secondaryText: '#64748B',
  disabledText: '#94A3B8',
  benefitBackground: '#F7F4EE',
  benefit: '#A18353',
  benefitText: '#80663F',
  successBackground: '#EDF5F1',
  success: '#397A65',
  warningBackground: '#FAF4E9',
  warning: '#92713D',
  errorBackground: '#FBEFF0',
  error: '#B33D46',
} as const;

// Customer and CRM screens share brand color but use different surface styles.
export const customerTheme = createTheme({
  palette: {
    primary: { main: customerColors.navy, dark: customerColors.navyPressed, light: customerColors.selected, contrastText: '#FFFFFF' },
    background: { default: customerColors.background, paper: customerColors.background },
    text: { primary: customerColors.text, secondary: customerColors.secondaryText, disabled: customerColors.disabledText },
  },
  typography: { fontFamily: customerFontFamily },
  shape: { borderRadius: 8 },
  components: {
    MuiButtonBase: { defaultProps: { disableRipple: true } },
    MuiCard: { styleOverrides: { root: { boxShadow: 'none', border: `1px solid ${customerColors.border}` } } },
    MuiPaper: { styleOverrides: { root: { boxShadow: 'none' } } },
    MuiButton: {
      defaultProps: { disableElevation: true },
      styleOverrides: {
        root: { borderRadius: 12, fontWeight: 700, transition: 'none' },
        contained: { '&:hover, &:active': { backgroundColor: customerColors.navyPressed } },
        outlined: { borderColor: customerColors.border, '&:hover, &:active': { backgroundColor: 'transparent' } },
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
  typography: { fontFamily: crmFontFamily },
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
