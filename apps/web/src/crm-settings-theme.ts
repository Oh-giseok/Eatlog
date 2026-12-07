import { createTheme } from '@mui/material/styles';
import './crm-settings.css';

export const settingsColors = {
  navy: '#102841',
  selected: '#E5EBF2',
  background: '#F5F7FA',
  border: '#E2E8F0',
  icon: '#E5EEFC',
  tableHeader: '#EBF0F8',
};

export const settingsFont = '"SUIT Variable", Pretendard, sans-serif';

export const settingsTheme = createTheme({
  palette: {
    primary: { main: settingsColors.navy },
    text: { primary: settingsColors.navy, secondary: '#516479' },
    divider: settingsColors.border,
    background: { default: settingsColors.background, paper: '#fff' },
  },
  typography: { fontFamily: settingsFont },
  shape: { borderRadius: 6 },
  components: {
    MuiButton: { defaultProps: { disableElevation: true }, styleOverrides: { root: { textTransform: 'none', fontWeight: 700 } } },
    MuiCard: { styleOverrides: { root: { boxShadow: 'none', border: `1px solid ${settingsColors.border}` } } },
    MuiDialog: { styleOverrides: { paper: { boxShadow: 'none' } } },
    MuiOutlinedInput: { styleOverrides: { notchedOutline: { borderColor: '#CED9E5' } } },
  },
});
