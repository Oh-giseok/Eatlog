import React from 'react';
import { Alert, Box, Button, ButtonBase, IconButton, Stack, TextField, Typography } from '@mui/material';
import { customerColors } from './theme';

// C05 예약 일정 선택(CM08). 날짜·인원·시간만 고르고, 좌석 선택(CM09~CM10)과 예약 쓰기 재검사는 기존 흐름을 그대로 쓴다.
// 날짜 칩 14일은 화면 표시 범위일 뿐 예약 가능 기간 정책이 아니다. 실제 가능 여부는 reservation-slots 응답이 정한다.
export type ReservationSlot = { scheduled_start: string; available_table_count: number };

const DATE_CHIP_COUNT = 14;
const PARTY_MIN = 1;
const PARTY_MAX = 100; // 웨이팅 신청과 같은 입력 범위. 매장별 최대 인원 정책은 서버가 판단한다.

/** 매장 시간대 기준 오늘 날짜(YYYY-MM-DD). */
export const todayInZone = (timeZone: string) => new Intl.DateTimeFormat('en-CA', { timeZone, year: 'numeric', month: '2-digit', day: '2-digit' }).format(new Date());

const addDays = (isoDate: string, days: number) => {
  const [y, m, d] = isoDate.split('-').map(Number);
  const date = new Date(Date.UTC(y, m - 1, d + days));
  return date.toISOString().slice(0, 10);
};
const weekdayOf = (isoDate: string) => ['일', '월', '화', '수', '목', '금', '토'][new Date(`${isoDate}T00:00:00Z`).getUTCDay()];
const hourIn = (value: string, timeZone: string) => Number(new Intl.DateTimeFormat('en-GB', { timeZone, hour: '2-digit', hourCycle: 'h23' }).format(new Date(value)));
const timeLabel = (value: string, timeZone: string) => new Date(value).toLocaleTimeString('ko-KR', { timeZone, hour: 'numeric', minute: '2-digit' });

const SLOT_GROUPS = [
  { key: 'morning', label: '오전', test: (h: number) => h < 12 },
  { key: 'afternoon', label: '오후', test: (h: number) => h >= 12 && h < 17 },
  { key: 'evening', label: '저녁', test: (h: number) => h >= 17 },
] as const;

type Props = {
  embedded?: boolean;
  confirmedFields?: readonly string[];
  readOnly?: boolean;
  storeName: string | null;
  timeZone: string;
  serviceDate: string;
  onServiceDateChange: (value: string) => void;
  party: number;
  onPartyChange: (value: number) => void;
  slots: ReservationSlot[];
  slotsLoading: boolean;
  slotsError: string;
  slotsNotice?: string;
  start: string;
  onStartChange: (value: string) => void;
  busy: boolean;
  onNext: () => void;
  onFindStore: () => void;
  /** 예약 변경(C06)일 때 기존 예약. 제목·현재 예약 요약·`현재` 표시에만 쓴다. */
  changeFrom?: { scheduled_start: string; party_size: number } | null;
};

export function ReservationSchedulePicker(props: Props) {
  const { storeName, timeZone, serviceDate, onServiceDateChange, party, onPartyChange, slots, slotsLoading, slotsError, start, onStartChange, busy, onNext, onFindStore, changeFrom } = props;
  const embedded = props.embedded;
  const visible = (field:string) => !embedded || !props.confirmedFields?.includes(field);
  const currentDate = changeFrom ? new Intl.DateTimeFormat('en-CA', { timeZone, year: 'numeric', month: '2-digit', day: '2-digit' }).format(new Date(changeFrom.scheduled_start)) : '';
  const isCurrent = (slotStart: string) => Boolean(changeFrom) && new Date(slotStart).getTime() === new Date(changeFrom!.scheduled_start).getTime();
  const today = todayInZone(timeZone);
  const dates = React.useMemo(() => Array.from({ length: DATE_CHIP_COUNT }, (_, i) => addDays(today, i)), [today]);
  const outsideChips = serviceDate && !dates.includes(serviceDate);
  const [calendarOpen, setCalendarOpen] = React.useState(false);
  const selectedRef = React.useRef<HTMLButtonElement | null>(null);
  React.useEffect(() => { if (embedded) {
    const el = selectedRef.current;
    if (el?.parentElement) el.parentElement.scrollLeft = el.offsetLeft - el.parentElement.offsetLeft - el.parentElement.clientWidth / 2 + el.clientWidth / 2;
  } else selectedRef.current?.scrollIntoView({ block: 'nearest', inline: 'center' }); }, [serviceDate, embedded]);

  const groups = SLOT_GROUPS.map(group => ({ ...group, slots: slots.filter(slot => group.test(hourIn(slot.scheduled_start, timeZone))) })).filter(group => group.slots.length > 0);
  const allFull = slots.length > 0 && slots.every(slot => slot.available_table_count === 0);
  const selectedSlot = slots.find(slot => slot.scheduled_start === start);
  const setPartySafe = (value: number) => onPartyChange(Math.min(embedded ? 50 : PARTY_MAX, Math.max(PARTY_MIN, value)));

  return <Box sx={{ pb: embedded ? 0 : 10, minWidth: 0 }}>
    {!embedded && <Typography variant="h5" fontWeight={800} letterSpacing="-0.04em">{changeFrom ? '예약 변경' : '예약 일정 선택'}</Typography>}
    {(!embedded || !props.confirmedFields?.length) && <Typography variant="body2" color="text.secondary" sx={{ mt: 0.75, mb: changeFrom ? 1.5 : 2.5 }}>{storeName || '매장 선택 필요'}</Typography>}
    {changeFrom && <Box sx={{ mb: 2.5, px: 1.5, py: 1.25, borderRadius: '10px', bgcolor: customerColors.secondaryBackground }}>
      <Typography variant="caption" color="text.secondary" sx={{ display: 'block' }}>현재 예약</Typography>
      <Typography variant="body2" fontWeight={700}>{Number(currentDate.slice(5, 7))}.{Number(currentDate.slice(8))}({weekdayOf(currentDate)}) · {timeLabel(changeFrom.scheduled_start, timeZone)} · {changeFrom.party_size}명</Typography>
      <Typography variant="caption" color="text.secondary" sx={{ display: 'block', mt: 0.25 }}>새 일정을 고르고 좌석까지 선택하면 변경돼요. 그전까지 기존 예약은 유지돼요.</Typography>
    </Box>}

    {!storeName && <Alert severity="info" sx={{ mb: 2 }} action={<Button color="inherit" size="small" onClick={onFindStore}>매장 찾기</Button>}>예약할 매장을 먼저 선택해 주세요.</Alert>}

    {visible('service_date') && <>
    <Stack direction="row" alignItems="center" justifyContent="space-between" sx={{ mb: 1 }}>
      <Typography variant="subtitle2" fontWeight={800}>날짜</Typography>
      <Button size="small" onClick={() => setCalendarOpen(open => !open)} sx={{ color: customerColors.secondaryText, fontWeight: 700, minWidth: 0 }}>{calendarOpen ? '닫기' : '다른 날짜'}</Button>
    </Stack>
    {calendarOpen && <TextField fullWidth size="small" type="date" value={serviceDate} inputProps={{ min: today, 'aria-label': '방문 날짜 직접 선택' }} onChange={event => { if (event.target.value && (!embedded || event.target.value >= today)) { onServiceDateChange(event.target.value); setCalendarOpen(false); } }} sx={{ mb: 1.25 }} />}
    <Box role="radiogroup" aria-label="방문 날짜" sx={{ display: 'flex', gap: 0.75, overflowX: 'auto', mx: embedded ? 0 : -2, px: embedded ? 0 : 2, pb: 0.5, scrollbarWidth: 'none', '&::-webkit-scrollbar': { display: 'none' } }}>
      {dates.map((date, index) => {
        const selected = date === serviceDate;
        const weekday = weekdayOf(date);
        const weekendColor = weekday === '일' ? '#D14343' : weekday === '토' ? '#2F6FD1' : customerColors.secondaryText;
        return <ButtonBase key={date} ref={selected ? selectedRef : undefined} role="radio" aria-checked={selected} onClick={() => onServiceDateChange(date)}
          sx={{ flex: '0 0 auto', width: 52, py: 1, borderRadius: '10px', flexDirection: 'column', gap: 0.25, border: `1px solid ${selected ? customerColors.navy : customerColors.border}`, bgcolor: selected ? customerColors.navy : customerColors.background, color: selected ? '#fff' : customerColors.text }}>
          <Typography component="span" variant="caption" fontWeight={700} sx={{ color: selected ? 'inherit' : weekendColor }}>{index === 0 ? '오늘' : index === 1 ? '내일' : weekday}</Typography>
          <Typography component="span" fontWeight={800} sx={{ fontSize: 17, lineHeight: 1.2 }}>{Number(date.slice(8))}</Typography>
        </ButtonBase>;
      })}
    </Box>
    {outsideChips && <Typography variant="caption" color="text.secondary" sx={{ display: 'block', mt: 0.75 }}>선택한 날짜: {Number(serviceDate.slice(5, 7))}월 {Number(serviceDate.slice(8))}일 ({weekdayOf(serviceDate)})</Typography>}

    </>}
    {visible('party_size') && <>
    <Stack direction="row" alignItems="center" justifyContent="space-between" sx={{ mt: visible('service_date') ? 3 : 0, py: 1.25, px: 1.5, borderRadius: '10px', bgcolor: customerColors.secondaryBackground }}>
      <Typography variant="subtitle2" fontWeight={800}>인원</Typography>
      <Stack direction="row" alignItems="center" spacing={1.5}>
        <IconButton aria-label="인원 줄이기" size="small" disabled={party <= PARTY_MIN} onClick={() => setPartySafe(party - 1)} sx={{ border: `1px solid ${customerColors.border}`, bgcolor: '#fff', width: 32, height: 32, fontSize: 18, fontWeight: 700 }}>−</IconButton>
        <Typography aria-live="polite" fontWeight={800} sx={{ minWidth: 36, textAlign: 'center' }}>{party}명</Typography>
        <IconButton aria-label="인원 늘리기" size="small" disabled={party >= (embedded ? 50 : PARTY_MAX)} onClick={() => setPartySafe(party + 1)} sx={{ border: `1px solid ${customerColors.border}`, bgcolor: '#fff', width: 32, height: 32, fontSize: 18, fontWeight: 700 }}>+</IconButton>
      </Stack>
    </Stack>

    </>}
    {visible('requested_time') && <>
    <Typography variant="subtitle2" fontWeight={800} sx={{ mt: visible('party_size') || visible('service_date') ? 3 : 0, mb: 1 }}>시간</Typography>
    {slotsLoading && <Box role="status" sx={{ display: 'grid', gridTemplateColumns: 'repeat(4, minmax(0, 1fr))', gap: 0.75 }}>
      {Array.from({ length: 8 }, (_, i) => <Box key={i} sx={{ height: 40, borderRadius: '10px', bgcolor: customerColors.secondaryBackground }} />)}
    </Box>}
    {!slotsLoading && slotsError && <Alert severity="error">{slotsError}</Alert>}
    {!slotsLoading && !slotsError && props.slotsNotice && <Alert severity="info" sx={{ mb: 1.5 }}>{props.slotsNotice}</Alert>}
    {storeName && !slotsLoading && !slotsError && !props.slotsNotice && slots.length === 0 && <Alert severity="info">이 날짜에는 예약 가능한 시간이 없어요. 다른 날짜를 골라 주세요.</Alert>}
    {!slotsLoading && !slotsError && !props.slotsNotice && allFull && <Alert severity="info" sx={{ mb: 1.5 }}>이 날짜는 모든 시간이 마감됐어요. 날짜나 인원을 바꿔 보세요.</Alert>}
    {!slotsLoading && !slotsError && groups.map(group => <Box key={group.key} sx={{ mb: 2 }}>
      <Typography variant="caption" fontWeight={700} color="text.secondary" sx={{ display: 'block', mb: 0.75 }}>{group.label}</Typography>
      <Box role="radiogroup" aria-label={`${group.label} 예약 시간`} sx={{ display: 'grid', gridTemplateColumns: embedded ? 'repeat(auto-fit,minmax(max(76px, 23%),1fr))' : 'repeat(4, minmax(0, 1fr))', gap: 0.75 }}>
        {group.slots.map(slot => {
          const selected = slot.scheduled_start === start;
          const full = slot.available_table_count === 0;
          return <ButtonBase key={slot.scheduled_start} role="radio" aria-checked={selected} disabled={full} onClick={() => onStartChange(slot.scheduled_start)}
            // 전체 기본 글꼴(body)은 CRM 테마라 inherit하면 날짜(고객 테마 SUIT)와 달라진다. 고객 테마 글꼴을 직접 쓴다.
            sx={{ height: 40, borderRadius: '10px', fontFamily: (theme) => theme.typography.fontFamily, fontWeight: 550, fontSize: 14, border: `1px solid ${selected ? customerColors.navy : customerColors.border}`, bgcolor: selected ? customerColors.navy : full ? customerColors.secondaryBackground : '#fff', color: selected ? '#fff' : full ? customerColors.disabledText : customerColors.text, textDecoration: full ? 'line-through' : 'none' }}>
            {timeLabel(slot.scheduled_start, timeZone)}
            {isCurrent(slot.scheduled_start) && <Box component="span" sx={{ position: 'absolute', top: -7, right: 4, px: 0.5, borderRadius: '4px', fontSize: 10, fontWeight: 700, lineHeight: 1.5, bgcolor: customerColors.navy, color: '#fff', textDecoration: 'none' }}>현재</Box>}
          </ButtonBase>;
        })}
      </Box>
    </Box>)}

    </>}
    {/* 하단 고정 버튼: 하단 메뉴 위에 붙는다. */}
    <Box sx={embedded ? { mt: 1 } : { position: 'fixed', left: 0, right: 0, bottom: 'calc(64px + env(safe-area-inset-bottom))', zIndex: 5, pointerEvents: 'none' }}>
      <Box sx={{ maxWidth: embedded ? 'none' : 480, mx: 'auto', px: embedded ? 0 : 2, pb: embedded ? 0 : 1.5, pt: embedded ? 0 : 1, bgcolor: '#fff', borderTop: embedded ? 'none' : `1px solid ${customerColors.border}`, pointerEvents: 'auto' }}>
        {!embedded && <Typography variant="caption" color="text.secondary" sx={{ display: 'block', mb: 0.75, minHeight: 18 }}>
          {selectedSlot ? `${Number(serviceDate.slice(5, 7))}.${Number(serviceDate.slice(8))}(${weekdayOf(serviceDate)}) · ${timeLabel(selectedSlot.scheduled_start, timeZone)} · ${party}명${embedded ? '' : ` · 남은 테이블 ${selectedSlot.available_table_count}개`}` : '시간을 선택해 주세요.'}
        </Typography>}
        <Button fullWidth variant="contained" disabled={busy || props.readOnly || !storeName || !selectedSlot || selectedSlot.available_table_count <= 0} onClick={onNext} sx={{ minHeight: 48, borderRadius: '10px', fontWeight: 800 }}>{busy ? '좌석 확인 중…' : changeFrom ? '변경할 좌석 선택' : '좌석 선택하기'}</Button>
      </Box>
    </Box>
  </Box>;
}
