import React from 'react';
import ReactDOM from 'react-dom/client';
import {
  Alert, Box, Card, CardContent, Chip, Container, CssBaseline, Divider,
  InputBase, Paper, Stack, Table, TableBody, TableCell, TableContainer,
  TableHead, TableRow, ThemeProvider, Typography,
} from '@mui/material';
import { crmTheme, customerTheme } from './theme';

function CustomerPreview() {
  return (
    <ThemeProvider theme={customerTheme}>
      <Box component="section" aria-label="고객 메인페이지 디자인 미리보기" sx={{ width: '100%', maxWidth: 390, mx: 'auto', bgcolor: 'background.paper', border: '1px solid #e5ebe7', borderRadius: 2, overflow: 'hidden' }}>
        <Box sx={{ px: 2.5, pt: 3, pb: 2.5 }}>
          <Typography variant="caption" color="primary.main" fontWeight={700}>EatLog · 고객 메인</Typography>
          <Typography variant="h5" component="h2" fontWeight={700} sx={{ mt: 1 }}>오늘 어디서 먹을까요?</Typography>
          <Typography variant="body2" color="text.secondary" sx={{ mt: 0.5 }}>가까운 음식점을 가볍게 둘러보세요.</Typography>
          <Box sx={{ mt: 2.5, px: 1.5, py: 1, border: '1px solid #dbe5df', borderRadius: 1, bgcolor: '#f7faf8' }}>
            <InputBase fullWidth readOnly placeholder="음식점이나 메뉴 검색" inputProps={{ 'aria-label': '검색창 미리보기' }} />
          </Box>
          <Stack direction="row" spacing={1} sx={{ mt: 2, overflowX: 'auto', pb: 0.5 }}>
            {['전체', '한식', '중식', '일식', '카페'].map((label, index) => (
              <Chip key={label} label={label} size="small" color={index === 0 ? 'primary' : 'default'} variant={index === 0 ? 'filled' : 'outlined'} />
            ))}
          </Stack>
          <Typography variant="subtitle1" fontWeight={700} sx={{ mt: 3, mb: 1.5 }}>주변 음식점</Typography>
          <Stack spacing={1.25}>
            {['음식점 목록 예시', '매장 정보 예시'].map((label) => (
              <Card key={label} variant="outlined">
                <CardContent sx={{ display: 'flex', gap: 1.5, alignItems: 'center', '&:last-child': { pb: 2 } }}>
                  <Box sx={{ width: 64, height: 64, flexShrink: 0, borderRadius: 1, bgcolor: '#edf2ee' }} />
                  <Box>
                    <Typography variant="subtitle2" fontWeight={700}>{label}</Typography>
                    <Typography variant="body2" color="text.secondary">메뉴 · 위치 · 영업 정보</Typography>
                  </Box>
                </CardContent>
              </Card>
            ))}
          </Stack>
        </Box>
        <Divider />
        <Stack direction="row" justifyContent="space-around" sx={{ py: 1.75 }}>
          {['홈', '검색', '예약', '마이'].map((label) => <Typography key={label} variant="caption" color={label === '홈' ? 'primary.main' : 'text.secondary'} fontWeight={label === '홈' ? 700 : 400}>{label}</Typography>)}
        </Stack>
      </Box>
    </ThemeProvider>
  );
}

function CrmPreview() {
  return (
    <ThemeProvider theme={crmTheme}>
      <Box component="section" aria-label="매장 CRM 대시보드 디자인 미리보기" sx={{ bgcolor: 'background.default', border: '1px solid #e1e8e3', borderRadius: 2, overflow: 'hidden' }}>
        <Stack direction="row" minHeight={410}>
          <Paper square elevation={1} sx={{ display: { xs: 'none', sm: 'block' }, width: 145, flexShrink: 0, p: 2, borderRight: '1px solid #e4eae6' }}>
            <Typography variant="subtitle1" color="primary.main" fontWeight={800}>EatLog CRM</Typography>
            <Stack spacing={1.5} sx={{ mt: 4 }}>
              {['대시보드', '예약·좌석', '방문·고객', '분석'].map((label, index) => (
                <Typography key={label} variant="body2" color={index === 0 ? 'primary.main' : 'text.secondary'} fontWeight={index === 0 ? 700 : 400}>{label}</Typography>
              ))}
            </Stack>
          </Paper>
          <Box sx={{ flex: 1, minWidth: 0, p: { xs: 2, sm: 2.5 } }}>
            <Paper elevation={1} sx={{ px: 2, py: 1.5, mb: 2.5 }}>
              <Typography variant="subtitle1" fontWeight={700}>매장 운영 대시보드</Typography>
              <Typography variant="caption" color="text.secondary">운영 상태를 한곳에서 확인하는 화면 예시</Typography>
            </Paper>
            <Stack direction={{ xs: 'column', sm: 'row' }} spacing={1.5} sx={{ mb: 2.5 }}>
              {['오늘 예약', '현재 대기', '방문 기록'].map((label) => (
                <Card key={label} elevation={1} sx={{ flex: 1 }}>
                  <CardContent>
                    <Typography variant="body2" color="text.secondary">{label}</Typography>
                    <Typography variant="h5" fontWeight={700} sx={{ mt: 1 }}>—</Typography>
                  </CardContent>
                </Card>
              ))}
            </Stack>
            <TableContainer component={Paper} elevation={1}>
              <Table size="small" aria-label="예약 목록 디자인 예시">
                <TableHead><TableRow><TableCell>예약 목록</TableCell><TableCell>시간</TableCell><TableCell>상태</TableCell></TableRow></TableHead>
                <TableBody><TableRow><TableCell>예시 예약</TableCell><TableCell>—</TableCell><TableCell><Chip label="접수 예시" size="small" color="info" variant="outlined" /></TableCell></TableRow></TableBody>
              </Table>
            </TableContainer>
          </Box>
        </Stack>
      </Box>
    </ThemeProvider>
  );
}

function App() {
  return (
    <ThemeProvider theme={crmTheme}>
      <CssBaseline />
      <Container maxWidth="lg" sx={{ py: 5 }}>
        <Stack spacing={4}>
          <Box>
            <Chip label="디자인 방향 미리보기" color="primary" size="small" />
            <Typography variant="h4" component="h1" sx={{ mt: 1.5 }}>EatLog 화면 방향</Typography>
          </Box>
          <Alert severity="info">두 화면은 디자인 방향을 확인하는 정적 예시입니다. 표시된 데이터와 탐색·예약·CRM 기능은 아직 구현되지 않았습니다.</Alert>
          <Stack direction={{ xs: 'column', md: 'row' }} spacing={3} alignItems="flex-start">
            <Box sx={{ width: { xs: '100%', md: 390 }, flexShrink: 0 }}>
              <Typography variant="h6" sx={{ mb: 1 }}>고객 메인 · 플랫 모바일</Typography>
              <CustomerPreview />
            </Box>
            <Box sx={{ flex: 1, minWidth: 0, width: '100%' }}>
              <Typography variant="h6" sx={{ mb: 1 }}>매장 CRM · 머티리얼 대시보드</Typography>
              <CrmPreview />
            </Box>
          </Stack>
        </Stack>
      </Container>
    </ThemeProvider>
  );
}

ReactDOM.createRoot(document.getElementById('root')!).render(<React.StrictMode><App /></React.StrictMode>);
