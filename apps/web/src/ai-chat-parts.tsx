import { FloorTableChairs, floorTablePosition, tableCorner } from './floor-table-chairs';
import { ReportFileMenu } from './ai-report-menu';
import React from 'react';
import { ReservationSchedulePicker, todayInZone, type ReservationSlot } from './customer-reservation-picker';
import { StaffRosterCard } from './crm-staff';
import { DecisionCard } from './ai-decision-card';
import { CampaignForm, ReviewVisits, PhoneBookingForm, type FormProps } from './ai-entry-forms';
import { phoneLookup, type PhoneLookup } from './ai-chat-client';
import { createPortal } from 'react-dom';
import { Box, Button, Dialog, DialogContent, DialogTitle, Stack, SvgIcon, Typography } from '@mui/material';
import { ReservationFloorPlan, type Plan } from './reservation-floor-plan';
import { CustomerStoreHeading } from './customer-store-heading';
import { decideAiConfirmation, listAiMessages, listAiSessions, type AiSession } from './ai-chat-client';
import type { AiScreenContext, AiReadView, AiWritePreview, AiMode, StoreCard, MerchantPageOptions } from './ai-chat-client';

export function Avatar() {
  return <img className="eatlog-ai-avatar" src='/images/eatlog-ai-avatar.png' alt="" width="32" height="32" />;
}

const messageClock = new Intl.DateTimeFormat('ko-KR', {timeZone:'Asia/Seoul', hour:'numeric', minute:'2-digit', hour12:true});
export function MessageTime({value}:{value?:string|null}) {
  if (!value || !Number.isFinite(Date.parse(value))) return null;
  return <time className="eatlog-ai-message-time" dateTime={value}>{messageClock.format(new Date(value))}</time>;
}

function waitDuration(value: unknown) {
  const n = Number(value), minutes = Math.round(n);
  if (value == null || !Number.isFinite(n)) return '계산 불가';
  return n < 60 ? String(n)+'분' : (minutes !== n ? '약 ' : '') + Math.floor(minutes/60)+'시간 '+minutes%60+'분';
}

// Only format explicit unit-bearing values outside links and code. Keep the saved text unchanged.
function messageUnits(content: string) {
  return content.split(/(```[\s\S]*?```|`[^`]*`|https?:\/\/\S+)/g).map((part,i) => i%2 ? part : part
    .replace(/(?<![\d.,])([0-9]+(?:\.[0-9]+)?)\s*KRW\b/g, (_,n)=>displayMoney(n,'KRW'))
    .replace(/(\d+)\.(\d+)\s*개/g, (_,whole,digits)=>whole+(digits.replace(/0+$/,'') ? '.'+digits.replace(/0+$/,'') : '')+'개')
    .replace(/(?<![\d.,])(?:약\s*)?(\d[\d,]*\.\d+)분(?!의)/g,(raw,n)=>Number(n.replaceAll(',',''))>=60 ? waitDuration(n.replaceAll(',','')) : raw)
  ).join('');
}

export function ChatMessage({role,content,appliedMode,children,displayAt,decision}:{
  decision?:boolean;
  role:'user'|'assistant'; content:string; displayAt?:string|null; appliedMode?:keyof typeof modeLabels|null; children?:React.ReactNode
}) {
  return <div className={`eatlog-ai-row eatlog-ai-row-${role}`}>{role==='assistant' && <Avatar/>}
    <div className="eatlog-ai-response">{role==='assistant' && <AnswerAuthor mode={appliedMode}/>}
      <div className="eatlog-ai-bubble">{decision
        ? <div className="eatlog-ai-advice">{messageUnits(content).split(/\n\s*\n|(?<=\*\*)\n/).map((part,i)=>
          <div key={i}><Markdown content={part}/></div>)}</div>
        : <Markdown content={role==='assistant' ? messageUnits(content) : content}/>}</div>{children}<MessageTime value={displayAt}/>
    </div></div>;
}
export function ChatProgress({progress}:{progress:import('./ai-chat-client').AiProgress[]}) {
  return <div className="eatlog-ai-row eatlog-ai-row-assistant" role="status"><Avatar /><div className="eatlog-ai-response"><span className="eatlog-ai-name">EatLog AI</span><div className="eatlog-ai-bubble eatlog-ai-progress">{progress.map((item, i) => <div key={`${item.tool}-${i}`} className={item.stage === 'completed' ? 'eatlog-ai-progress-done' : ''}><span aria-hidden="true">{item.stage === 'completed' ? '✓' : '·'}</span>{item.message}</div>)}</div></div></div>;
}

const modeLabels = { realistic:'현실', balanced:'균형', data: '데이터', analysis: '분석', strategy: '전략', creative: '창의' } as const;
export function AnswerAuthor({ mode }: { mode?: keyof typeof modeLabels | null }) {
  return <span className="eatlog-ai-name">EatLog AI{mode && Object.prototype.hasOwnProperty.call(modeLabels, mode) &&
    <small className="eatlog-ai-answer-mode"> · {modeLabels[mode]} 모드</small>}</span>;
}

// Format service calendar dates without converting them into browser-local instants.
function calendarDate(value: unknown, exclusiveEnd = false) {
  if (typeof value !== 'string' || !/^\d{4}-\d{2}-\d{2}$/.test(value)) return '—';
  const day = new Date(value + 'T00:00:00Z');
  if (!Number.isFinite(day.getTime())) return '—';
  if (exclusiveEnd) day.setUTCDate(day.getUTCDate() - 1);
  const year = new Intl.DateTimeFormat('en', { year: 'numeric', timeZone: 'Asia/Seoul' }).format(new Date());
  return day.toLocaleDateString('ko-KR', { timeZone: 'UTC', year: String(day.getUTCFullYear()) === year ? undefined : 'numeric', month: 'long', day: 'numeric' });
}

const displayDate = (value: unknown, timeZone = 'Asia/Seoul') => {
  if (typeof value !== 'string') return '—';
  const parsed = new Date(value);
  return Number.isNaN(parsed.getTime()) ? value : new Intl.DateTimeFormat('ko-KR', { timeZone, year: 'numeric', month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit' }).format(parsed);
};
const displayCompactDate = (value: unknown, timeZone = 'Asia/Seoul') => {
  if (typeof value !== 'string') return '—';
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) return value;
  const currentYear = new Intl.DateTimeFormat('en-US', { timeZone, year: 'numeric' }).format(new Date());
  const recordYear = new Intl.DateTimeFormat('en-US', { timeZone, year: 'numeric' }).format(parsed);
  return new Intl.DateTimeFormat('ko-KR', { timeZone, ...(recordYear === currentYear ? {} : { year: 'numeric' }), month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit' }).format(parsed);
};
const displayMoney = (amount: unknown, currency: unknown) => `${Number(amount).toLocaleString('ko-KR', { maximumFractionDigits: 20 })}${currency === 'KRW' ? '원' : ' ' + String(currency ?? '')}`;
const displayZone = (zone: unknown) => String(zone ?? '').toLowerCase() === 'asia/seoul' ? '한국 시간' : String(zone ?? '매장 현지 시간');
const displayClock = (value: unknown) => typeof value === 'string' ? value.slice(0, 5) : '—';
const weekdays = ['월', '화', '수', '목', '금', '토', '일'];
const localDay = (value: unknown, timeZone: string) => {
  const parsed = new Date(String(value ?? ''));
  return Number.isNaN(parsed.getTime()) ? '' : new Intl.DateTimeFormat('en-CA', { timeZone, year: 'numeric', month: '2-digit', day: '2-digit' }).format(parsed);
};
const displayQueueMoment = (value: unknown, asOf: unknown, timeZone: string) => {
  if (!value) return '—';
  const parsed = new Date(String(value));
  if (Number.isNaN(parsed.getTime())) return '—';
  return localDay(value, timeZone) === localDay(asOf, timeZone)
    ? new Intl.DateTimeFormat('ko-KR', { timeZone, hour: '2-digit', minute: '2-digit' }).format(parsed)
    : displayCompactDate(value, timeZone);
};

const fieldLabels: Record<string, string> = {
  customer_label: '고객명·호칭',
  queue_number: '대기 번호', party_size: '인원', status: '상태', table_label: '배정 테이블',
  scheduled_start: '예약 시각', scheduled_end: '종료 예정', registered_at: '신청 시각',
  called_at: '호출 시각', admitted_at: '입장 시각', arrived_at: '방문 시각',
  completed_at: '이용 완료', entry_channel: '방문 경로', visit_count: '방문 건수',
  last_visited_at: '최근 방문', service_date: '이용일', wait_minutes: '대기시간',
};
const waitlistStatuses: Record<string, string> = {
  confirmed: '확정', called: '호출 중', grace_expired: '지각 유예 만료', pending: '접수', completed: '완료',
  active: '활성', inactive: '비활성', published: '게시', deleted: '삭제',
  // placed: POS 주문이 들어왔지만 아직 결제 전인 상태
  open: '접수', resolved: '처리 완료', failed: '실패', paid: '결제 완료', placed: '주문 접수',
  refunded: '환불 완료', partially_refunded: '부분 환불',
  waiting: '대기 중', admitted: '입장 완료', arrived: '입장',
  available: '가능', unavailable: '불가', used: '사용 완료',
  cancelled: '취소', no_show: '노쇼', call_expired: '호출 만료',
};
const visitChannels: Record<string, string> = { reservation: '예약', waitlist: '웨이팅', walk_in: '현장 입장', pos: 'POS 입장' };
const visitChannel = (value: unknown) => visitChannels[String(value).toLowerCase()] ?? '기타 방문';
const displayStatus = (value: unknown) => waitlistStatuses[String(value)] ?? String(value ?? '—');
const statusTone = (value: unknown) => ['cancelled', 'no_show', 'call_expired', 'grace_expired', 'failed', 'deleted'].includes(String(value)) ? 'negative' : ['admitted', 'completed', 'confirmed', 'active', 'published', 'paid', 'resolved'].includes(String(value)) ? 'positive' : 'pending';
function StatusBadge({ value }: { value: unknown }) {
  return <span className={`eatlog-ai-status eatlog-ai-status-${statusTone(value)}`}>{displayStatus(value)}</span>;
}
const names: Record<string, string> = {
  store_reservations: '예약 조회 목록', store_reservation: '예약 상세',
  store_waitlist: '웨이팅 조회 목록', store_waitlist_entry: '웨이팅 상세',
  store_visits: '방문 조회 목록', store_visit: '방문 상세',
  store_customers: '고객 조회 목록', store_customer: '고객 정보',
  store_customer_overview: '고객 현황', store_visit_summary: '조회 기간 방문 현황',
};

function Fact({ label, value }: { label: string; value: React.ReactNode }) {
  return <div className="eatlog-ai-fact"><span>{label}</span><strong>{value}</strong></div>;
}

type ItemPage<T> = { items: T[]; moreResults: boolean; total?: number };

export function PagedItems<T>({ items, identity, renderItem, total, moreResults = false, loadPage, limitedMessage, pageSize = 5 }: {
  items: T[];
  pageSize?: number;
  identity: (item: T) => string;
  renderItem: (item: T, index: number) => React.ReactNode;
  total?: number;
  moreResults?: boolean;
  loadPage?: (offset: number) => Promise<ItemPage<T>>;
  limitedMessage?: string;
}) {
  const [rows, setRows] = React.useState(items);
  const [shown, setShown] = React.useState(Math.min(pageSize, items.length));
  const [hasMore, setHasMore] = React.useState(moreResults);
  const [allCount, setAllCount] = React.useState(total);
  const [busy, setBusy] = React.useState(false);
  const [failed, setFailed] = React.useState(false);
  const moreAvailable = shown < rows.length || (hasMore && Boolean(loadPage));
  const expand = async () => {
    if (busy) return;
    setFailed(false);
    if (shown < rows.length) { setShown(count => Math.min(count + pageSize, rows.length)); return; }
    if (!hasMore || !loadPage) return;
    setBusy(true);
    try {
      const next = await loadPage(rows.length);
      const known = new Set(rows.map(identity));
      const added = next.items.filter(item => { const key = identity(item); if (known.has(key)) return false; known.add(key); return true; });
      const merged = [...rows, ...added];
      setRows(merged);
      setShown(count => Math.min(count + pageSize, merged.length));
      setAllCount(next.total ?? allCount);
      setHasMore(added.length > 0 && next.moreResults);
    } catch { setFailed(true); }
    finally { setBusy(false); }
  };
  return <div className="eatlog-ai-paged-list">
    {rows.slice(0, shown).map((item, index) => <React.Fragment key={identity(item)}>{renderItem(item, index)}</React.Fragment>)}
    {(hasMore || shown < rows.length || shown > pageSize || (allCount != null && allCount !== shown)) && <div className="eatlog-ai-list-footer" aria-live="polite"><small>{allCount == null ? `조회된 ${rows.length}건 중 ${shown}건 표시${hasMore ? ' · 추가 결과 있음' : ''}` : `전체 ${allCount}건 · ${shown}건 표시`}</small>
      <div>{moreAvailable && <button type="button" disabled={busy} onClick={() => void expand()}>{busy ? '불러오는 중' : '더 보기'}</button>}{shown > pageSize && <button type="button" className="eatlog-ai-collapse" onClick={() => setShown(Math.min(pageSize, rows.length))}>접기</button>}</div>
    </div>}
    {failed && <small role="alert">추가 결과를 불러오지 못했습니다. 다시 시도해 주세요.</small>}
    {hasMore && !loadPage && shown >= rows.length && <small>{limitedMessage ?? '추가 기록은 현재 AI 목록에서 조회할 수 없습니다.'}</small>}
  </div>;
}

export const customerCardTitles: Record<string, string> = {
  search_public_menus_by_price: '가격 조건에 맞는 메뉴',
  get_public_store_detail: '매장 정보', my_reservations: '내 예약', my_reservation: '예약 상세',
  my_waitlist: '내 웨이팅', my_waitlist_entry: '웨이팅 상세', my_visits: '내 방문', my_reviewable_visits:'리뷰를 작성할 수 있는 방문', my_review_receipts:'내 리뷰 영수증', my_visit: '방문 상세',
  reservation_floor_plan: '예약 가능 좌석', reservation_available_times: '예약 가능 시간',
  public_booking_policy: '예약 이용 조건',
  my_notifications: '내 알림', my_reviews: '내 리뷰', public_store_reviews: '공개 리뷰',
  my_complaint_list: '내 문의', my_complaint_detail: '문의 상세', search_external_places: '매장 검색 결과',
};

const visitDate = (at:string, timeZone:string) => new Date(at).toLocaleDateString('ko-KR',{timeZone,dateStyle:'full'});
const visitTime = (at:string, timeZone:string) => new Date(at).toLocaleTimeString('ko-KR',{timeZone,hour:'numeric',minute:'2-digit',hour12:true});
type BookingRow = Record<string, unknown>;
function ScheduleCard({report, rows, zone, initial, onSelection}: {
  report: BookingRow; rows: BookingRow[]; zone: string; initial?: string;
  onSelection?: (message: string, selection: AiScreenContext) => void;
}) {
  const store = String(report.store_id);
  const today = todayInZone(zone);
  const original = String(report.service_date ?? today);
  const [day,setDay] = React.useState(original < today ? today : original);
  const [party,setParty] = React.useState(Number(report.party_size));
  const [slots,setSlots] = React.useState(rows as unknown as ReservationSlot[]);
  const [picked,setStart] = React.useState('');
  const [editing,setEditing] = React.useState(false);
  const known = !editing && Array.isArray(report.confirmed_fields) ? report.confirmed_fields : [];
  const matching = known.includes('requested_time') && slots.find(s=>s.available_table_count>0 &&
    new Date(s.scheduled_start).toLocaleTimeString('en-GB',{timeZone:zone,hour:'2-digit',minute:'2-digit'})===report.requested_time);
  const start = matching ? matching.scheduled_start : picked;
  const [loading,setLoading] = React.useState(false);
  const [error,setError] = React.useState('');
  const [revision,refresh] = React.useReducer((n:number) => n+1, original < today ? 1 : 0);
  const pending = React.useRef<AbortController | null>(null);
  const canSend = React.useRef(onSelection);
  canSend.current = onSelection;
  function reset() {
    pending.current?.abort();
    setStart(''); setSlots([]); setLoading(true); setError(''); refresh();
  }
  async function load(verify: boolean, at=start) {
    if (verify && (pending.current || !at || !canSend.current)) return;
    const controller = new AbortController();
    pending.current = controller;
    setLoading(true); setError('');
    try {
      const res = await fetch(`/api/customer/stores/${encodeURIComponent(store)}/reservation-slots?service_date=${encodeURIComponent(day)}&party_size=${party}`,
        {credentials:'include',signal:controller.signal,cache:'no-store'});
      if (!res.ok) throw Error();
      const data = await res.json();
      if (controller.signal.aborted) return;
      if (data.store_id !== store || data.service_date !== day || data.timezone !== zone || !Array.isArray(data.slots)) throw Error();
      setSlots(data.slots);
      if (verify) {
        if (!data.slots.some((s: ReservationSlot) => s.available_table_count > 0 && Date.parse(s.scheduled_start) === Date.parse(at)) || Date.parse(at) <= Date.now()) {
          setStart(''); setError('예약 가능 상태가 바뀌었어요. 다른 시간을 선택해 주세요.'); return;
        }
        canSend.current?.(`${day} ${party}명 ${new Date(at).toLocaleTimeString('ko-KR',{timeZone:zone,hour:'numeric',minute:'2-digit'})} 좌석을 선택할게요.`,
          {page:'reservation',reservation_step:'choose_seat',selected_store_id:store,reservation_start:at,party_size:party});
      }
    } catch {
      if (!controller.signal.aborted) { setStart(''); setError('일정을 확인하지 못했어요. 날짜와 인원을 확인해 주세요.'); }
    } finally {
      if (pending.current === controller) { pending.current=null; setLoading(false); }
    }
  }
  React.useEffect(() => {
    const timer = revision ? setTimeout(() => void load(false),180) : undefined;
    return () => { clearTimeout(timer); pending.current?.abort(); pending.current=null; };
  },[day,party,revision,store]);
  return <section className="eatlog-ai-read-card eatlog-ai-schedule">
    <strong>{initial && !revision ? '예약 조건 확인' : '예약 가능 시간 선택'}</strong>
    {report.requested_available_table_count===0 && !revision && <small>요청하신 시간은 예약 불가</small>}
    {known.length>0 && <>
      <div className="eatlog-ai-preview-details">
        {[
          ['매장',report.store_name],
          ['방문 날짜',known.includes('service_date') && original===day && visitDate(day+'T12:00:00Z','UTC')],
          ['방문 인원',known.includes('party_size') && party+'명'],
          ['방문 시간',matching && visitTime(matching.scheduled_start,zone)]
        ].map(([label,value])=>value ? <div className="eatlog-ai-preview-field" key={String(label)}>
          <span>{String(label)}</span><div><strong>{String(value)}</strong></div>
        </div> : null)}
      </div>
      {onSelection && <Button fullWidth variant="outlined" disabled={loading} onClick={()=>{setStart('');setEditing(true)}}>정보 수정</Button>}
    </>}
    {known.includes('requested_time') && !matching && !loading && !error && <small>요청 시간에 가능한 좌석이 없어요. 다른 시간을 선택해 주세요.</small>}
    <ReservationSchedulePicker embedded confirmedFields={known.filter(k=>k==='service_date'?original===day:k!=='requested_time'||matching||loading)} readOnly={!onSelection} storeName={String(report.store_name || '선택한 매장')} timeZone={zone}
      serviceDate={day} onServiceDateChange={d=>{if(d!==day){reset();setDay(d);}}}
      party={party} onPartyChange={n=>{if(n!==party){reset();setParty(n);}}}
      slots={slots} slotsLoading={loading} slotsError={error.includes('다른 시간') ? '' : error} start={start} onStartChange={time=>{
        setStart(time); setError('');
        if(known.includes('service_date') && known.includes('party_size') && onSelection) void load(true,time);
      }}
      busy={loading} onNext={()=>void load(true)} onFindStore={()=>{}} />
    {error && <><small role="status">{error}</small><Button onClick={reset}>다시 조회</Button></>}
    {!onSelection && <small>최신 대화에서만 예약을 진행할 수 있어요.</small>}
  </section>;
}

function BookingReadCard({ report, rows, zone, onSelection }: {
  report: BookingRow; rows: BookingRow[]; zone: string;
  onSelection?: (message: string, selection: AiScreenContext) => void;
}) {
  const [selected, setSelected] = React.useState('');
  const floor = report.kind === 'reservation_floor_plan';
  const requested = report.requested_time;
  const slots = rows.filter(row => Number(row.available_table_count) > 0);
  const clock = (value: unknown) => new Date(String(value)).toLocaleTimeString('en-GB', {timeZone: zone, hour: '2-digit', minute: '2-digit'});
  const exact = report.display_variant !== 'alternatives' && slots.find(row => clock(row.scheduled_start) === requested);
  if (!floor && report.store_id && report.party_size && !['unavailable','not_found'].includes(String(report.status)))
    return <ScheduleCard report={report} rows={rows} zone={zone} initial={exact ? String(exact.scheduled_start) : undefined} onSelection={onSelection} />;
  const start = floor ? report.scheduled_start : undefined;
  const invoke = (step: AiScreenContext['reservation_step'], at: unknown, message: string, table?: BookingRow) => {
    if (typeof report.store_id !== 'string' || typeof at !== 'string' || typeof report.party_size !== 'number') return;
    onSelection?.(message, {page:'reservation', reservation_step:step, selected_store_id:report.store_id, reservation_start:at,
      party_size:report.party_size, selected_table_id:table ? String(table.table_id) : undefined});
  };
  const choose = (id: string) => {
    const table = rows.find(row => row.table_id === id && row.is_available === true);
    if (!table) return;
    setSelected(id);

  };
  const available = rows.filter(row => row.is_available === true);
  const table = available.find(row => row.table_id === selected);
  const published = floor && Number(report.canvas_width) > 0 && Number(report.canvas_height) > 0;
  return <section className="eatlog-ai-read-card eatlog-ai-booking-card">
    <strong>{floor ? '예약 가능 좌석' : exact ? '예약 조건 확인' : '예약 가능 시간'}</strong>
    <div className={floor ? 'eatlog-ai-visit-summary' : undefined} style={floor ? undefined : {display:'contents'}}>
    {typeof report.store_name === 'string' && <Fact label="매장" value={report.store_name} />}
    {start ? <><Fact label="방문 날짜" value={new Date(String(start)).toLocaleDateString('ko-KR', {timeZone:zone, dateStyle:'full'})} />
      <Fact label="방문 시간" value={new Date(String(start)).toLocaleTimeString('ko-KR', {timeZone:zone,hour:'numeric',minute:'2-digit'})} /></> : typeof report.service_date === 'string' && <Fact label="방문 날짜" value={calendarDate(report.service_date)} />}
    {typeof report.party_size === 'number' && <Fact label="방문 인원" value={`${report.party_size}명`} />}
    </div>
    {floor && published && <>
      <strong className="eatlog-ai-layout-title">매장 테이블 배치 <small>예약 가능 {available.length}개</small></strong>
      <ReservationFloorPlan plan={{canvas_width:Number(report.canvas_width), canvas_height:Number(report.canvas_height), tables:rows as unknown as Plan['tables']}}
        tableId={selected} setTableId={choose} />
      <div className="eatlog-ai-seat-key"><span>예약 가능</span><span>예약 불가</span><span>선택 좌석</span></div>
      <div aria-live="polite" className="eatlog-ai-selected-seat">{table
        ? <><span aria-hidden="true">✓</span> <strong>{String(table.label)}</strong> · 최대 {String(table.max_capacity)}명</>
        : available.length ? '배치도에서 원하는 테이블을 선택해 주세요.' : '선택 가능한 테이블이 없습니다.'}</div>
      <Button className="eatlog-ai-booking-primary" variant="contained" disabled={!table || !onSelection}
        onClick={() => table && invoke('select_table', start, `${String(table.label)} 테이블로 예약 내용을 확인할게요.`, table)}>이 테이블로 예약하기</Button>
    </>}
    {floor && !published && report.status === 'ok' && <span>최신 좌석 배치를 다시 조회해 주세요.</span>}
    {['unavailable','not_found'].includes(String(report.status)) && <span>{report.plan_state === 'not_published' ? '이 시간에 공개된 테이블 배치도가 없습니다.' : '현재 예약 정보를 확인할 수 없습니다.'}</span>}
  </section>;
}

export function CustomerReadView({ formMessage, view, onStoreNavigate, onCustomerNavigate, onSelection, onPrepareForm, upload, receiptPreview }: FormProps & { formMessage?:string; receiptPreview?:string; upload?:(visitId:string,file:File)=>Promise<string>;
  onSelection?: (message: string, selection: AiScreenContext) => void;
  view: AiReadView;
  onStoreNavigate?: (id: string, page: 'detail' | 'reservation') => void;
  onCustomerNavigate?: (page: 'history' | 'notifications' | 'support' | 'booking-list') => void;
}) {
  const report = view as unknown as Record<string, unknown>;
  const title = customerCardTitles[view.kind];
  if (view.kind === 'public_waitlist_policy') {
    const storeId = typeof report.store_id === 'string' ? report.store_id : undefined;
    const walkIn = report.detail_code === 'WALK_IN';
    const active = report.detail_code === 'ALREADY_WAITING';
    const join = report.detail_code === 'AVAILABLE';
    const hours = ['CLOSED','BREAK','TEMP_CLOSED','NO_SCHEDULE_TODAY'].includes(String(report.detail_code));
    if (!walkIn && !active && !join && !hours) return null;
    return <section className="eatlog-ai-read-card">
      <strong>{String(report.store_name ?? '')}{report.preview_size ? ' · 1인 기준' : report.party_size != null ? ' · ' + String(report.party_size) + '인' : ''}</strong>
      <p>{walkIn ? '조회 당시 웨이팅 없이 입장 가능한 좌석이 있었어요.' : active ? '조회 당시 신청 중인 웨이팅이 있었어요.' : join ? '조회 당시 웨이팅 신청이 가능했어요.' : '조회 당시 영업시간 외 또는 휴식 시간이었어요.'}</p>
      {typeof report.checked_at === 'string' && <small>조회 시각 {new Date(report.checked_at).toLocaleString('ko-KR')}</small>}
      {join && storeId && !active && !walkIn && !hours && typeof report.party_size === 'number' && !report.preview_size
        ? <button type="button" className="eatlog-ai-read-link" disabled={!onSelection}
            onClick={() => onSelection?.(String(report.party_size) + '명 웨이팅 신청해 줘', {page:'store_detail', selected_store_id:storeId})}>웨이팅 신청하기</button>
        : !active && storeId && onStoreNavigate && <button type="button" className="eatlog-ai-read-link" onClick={() => onStoreNavigate(storeId, 'detail')}>{hours ? '영업시간 확인' : '매장 상세보기'}</button>}
      {active && onCustomerNavigate && <button type="button" className="eatlog-ai-read-link" onClick={() => onCustomerNavigate('booking-list')}>내 웨이팅 확인</button>}
    </section>;
  }
  if(view.kind==='my_review_receipts') {
    const receipts=Array.isArray(report.receipts)?report.receipts:[];
    return <section className="eatlog-ai-read-card"><strong>내 리뷰 영수증</strong>
      {receipts.length===0 && <p>리뷰에 첨부한 영수증이 없습니다.</p>}
      {receipts.map(row=><div key={row.asset_id} className="eatlog-ai-read-entry"><strong>{row.store_name}</strong>
        <span>{new Date(row.visited_at).toLocaleString('ko-KR')}</span>
        <a href={receiptPreview ?? '/api/review-images/'+encodeURIComponent(row.asset_id)+'/full'} target="_blank" rel="noopener noreferrer">첨부한 영수증 보기</a></div>)}
    </section>;
  }
  if(view.kind==='my_reviewable_visits') return <ReviewVisits original={formMessage} visits={Array.isArray(report.visits)?report.visits:[]} onPrepareForm={onPrepareForm} upload={upload}/>;
  if (view.kind === 'reservation_completed') {
    const date = new Date(String(report.scheduled_start));
    const zone = typeof report.timezone === 'string' ? report.timezone : 'Asia/Seoul';
    return <section className="eatlog-ai-read-card eatlog-ai-reservation-receipt">
      <strong>예약 완료 <span aria-hidden="true">✓</span></strong>
      <div className="eatlog-ai-visit-summary"><strong>{String(report.store_name)}</strong>
        <div><SuggestionIcon category="예약" />{date.toLocaleDateString('ko-KR',{timeZone:zone,month:'long',day:'numeric',weekday:'long'})} · {date.toLocaleTimeString('ko-KR',{timeZone:zone,hour:'numeric',minute:'2-digit'})}</div>
        <div><SuggestionIcon category="고객 관리" />{String(report.party_size)}명 · {String(report.table_label)}</div>
      </div>
      <Button className="eatlog-ai-booking-primary" variant="contained" onClick={() => onCustomerNavigate?.('booking-list')}>내 예약 확인하기</Button>
    </section>;
  }
  if (!title) return null;
  const obj = (value: unknown): Record<string, unknown> => value && typeof value === 'object' && !Array.isArray(value) ? value as Record<string, unknown> : {};
  const list = (value: unknown): Record<string, unknown>[] => Array.isArray(value) ? value.filter(item => item && typeof item === 'object') as Record<string, unknown>[] : [];
  const listKey = ({ id, reservation_id, entry_id, visit_id, table_id, scheduled_start, name }: Record<string, unknown>) => String(id ?? reservation_id ?? entry_id ?? visit_id ?? table_id ?? scheduled_start ?? name);
  const sections = Array.isArray(report.display_sections) ? report.display_sections : ['store', 'menu', 'hours'];
  if (view.kind === 'get_public_store_detail' && sections.length === 0) return null;
  const rows = list(view.kind === 'reservation_floor_plan' ? report.tables : report.reservations ?? report.entries ?? report.visits ?? report.slots ?? report.notifications ?? report.reviews ?? report.complaints ?? report.places ?? report.tables ?? (sections.includes('menu') ? report.menu : undefined));
  const single = obj(report.reservation ?? report.entry ?? report.visit ?? report.complaint);
  const store = obj(report.store);
  const actionPage = view.kind.startsWith('my_reservation') || view.kind.startsWith('my_waitlist') ? 'booking-list'
    : view.kind.startsWith('my_visit') ? 'history' : view.kind === 'my_notifications' ? 'notifications'
    : view.kind.startsWith('my_complaint') ? 'support' : null;
  const cancelBooking = (row: Record<string, unknown>, kind: 'reservation' | 'waitlist') => {
    const id = row[kind === 'reservation' ? 'reservation_id' : 'entry_id'];
    const states = kind === 'reservation' ? ['confirmed', 'called', 'grace_expired'] : ['waiting', 'called', 'call_expired'];
    if (!onSelection || typeof id !== 'string' || !states.includes(String(row.status))) return null;
    return <Button size="small" variant={kind === 'reservation' ? 'outlined' : 'text'}
      onClick={() => onSelection(`선택한 ${kind === 'reservation' ? '예약' : '웨이팅'}의 취소 내용을 보여 주세요.`,
        { page: kind === 'reservation' ? 'reservations' : 'waitlist', selected_booking_ref: id, selected_booking_kind: kind })}>
      {kind === 'reservation' ? '취소하기' : '취소 내용 확인'}
    </Button>;
  };
  const renderRow = (row: Record<string, unknown>) => {
    if (view.kind === 'my_notifications') return <div className="eatlog-ai-read-entry eatlog-ai-compact-entry"><strong>{String(row.store_name ?? '알림')} · {row.event_type === 'reservation_start_called' ? '예약 시간 도착' : row.source_type === 'reservation' ? '예약' : row.source_type === 'waitlist' ? '웨이팅' : '앱'} 알림</strong><span>{row.read_at ? '읽음' : '읽지 않음'} · {displayCompactDate(row.created_at)}</span></div>;
    if (view.kind === 'my_reviews' || view.kind === 'public_store_reviews') return <div className="eatlog-ai-read-entry eatlog-ai-compact-entry"><strong>평점 {String(row.rating ?? '—')} · {displayCompactDate(row.created_at)}</strong>{Boolean(row.body) && <span>{String(row.body)}</span>}{Boolean(obj(row.store_reply).body) && <span>매장 답변: {String(obj(row.store_reply).body)}</span>}</div>;
    if (view.kind === 'my_complaint_list') return <div className="eatlog-ai-read-entry eatlog-ai-compact-entry"><strong>{String(row.subject ?? '문의')} · {displayStatus(row.status)}</strong><span>{displayCompactDate(row.created_at)}</span></div>;
    if (view.kind === 'search_external_places') return <div className="eatlog-ai-read-entry eatlog-ai-compact-entry"><strong>{String(row.name ?? row.place_name ?? '매장')}</strong><span>{String(row.address ?? row.road_address ?? row.road_address_name ?? row.address_name ?? '')}</span></div>;
    if (view.kind === 'get_public_store_detail') return <div className="eatlog-ai-read-entry eatlog-ai-compact-entry"><strong>{row.is_representative === true && '대표 · '}{row.is_best === true && 'BEST · '}{String(row.name)} · {displayMoney(row.price, row.currency)}</strong>{typeof row.menu_group === 'string' && <small>{row.menu_group}</small>}{typeof row.description === 'string' && row.description.trim().length > 0 && <span>{row.description}</span>}</div>;
    if (view.kind.startsWith('my_visit')) return <div className="eatlog-ai-read-entry eatlog-ai-compact-entry"><strong>{String(row.store_name ?? '방문')} · {displayCompactDate(row.visited_at)}</strong>{list(row.personal_payments).length ? <span>내 결제 금액 · {list(row.personal_payments).map(item => displayMoney(item.amount, item.currency)).join(' · ')}</span> : <span>내 결제 기록 없음</span>}</div>;
    if (view.kind.startsWith('my_waitlist')) return <div className="eatlog-ai-read-entry eatlog-ai-compact-entry"><strong>{String(row.store_name ?? '내 웨이팅')}{row.position != null && ` · 대기 ${String(row.position)}번째`} · <StatusBadge value={row.status} /></strong>{(row.teams_ahead != null || row.wait_minutes != null || !!row.is_called) && <span>{[row.teams_ahead != null && `내 앞 ${row.teams_ahead}팀`, row.wait_minutes != null && `경과 ${row.wait_minutes}분`, row.is_called && '호출됨'].filter(Boolean).join(' · ')}</span>}{cancelBooking(row, 'waitlist')}</div>;
    return <div className="eatlog-ai-read-entry eatlog-ai-reservation-entry">
      <div>
        <strong>{String(row.store_name ?? '예약')}</strong>
        <span>{displayCompactDate(row.scheduled_start)} · {String(row.party_size ?? '—')}명</span>
      </div>
      <div className="eatlog-ai-reservation-actions">
        <StatusBadge value={row.status} />
        {cancelBooking(row, 'reservation')}
      </div>
    </div>;
  };
  const zone = typeof report.timezone === 'string' ? report.timezone : 'Asia/Seoul';
  if (view.kind === 'reservation_floor_plan' || view.kind === 'reservation_available_times') {
    return <BookingReadCard key={JSON.stringify([report.store_id, report.scheduled_start, report.service_date, report.party_size])}
      report={report} rows={rows} zone={zone} onSelection={onSelection} />;
  }
  const todayWeekday = new Date().toLocaleDateString('en-US', { timeZone: zone, weekday: 'short' });
  const todayIndex = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'].indexOf(todayWeekday);
  const weekly = list(report.weekly_hours);
  const groupedHours = weekdays.map((label, day) => ({ label, day, periods: weekly.filter(period => Number(period.weekday) === day) })).filter(item => item.periods.length > 0);
  const exceptionDays = Array.from(list(report.hours_exceptions).reduce((groups, item) => {
    const day = String(item.service_date);
    const previous = groups.get(day);
    groups.set(day, { service_date: day, is_closed: item.is_closed === true || previous?.is_closed === true,
      periods: [...(previous?.periods ?? []), ...list(item.periods)] });
    return groups;
  }, new Map<string, { service_date: string; is_closed: boolean; periods: Record<string, unknown>[] }>()).values());
  return <section className="eatlog-ai-read-card"><strong>{view.kind === 'get_public_store_detail' && sections.length === 1 ? sections[0] === 'menu' ? '메뉴 및 가격' : sections[0] === 'hours' ? '영업시간' : title : view.kind === 'reservation_available_times' && report.display_variant === 'alternatives' ? '다른 예약 가능 시간' : title}</strong>
    {view.kind === 'my_notifications' && typeof report.unread_count === 'number' && <small>전체 미확인 알림 {report.unread_count}건</small>}
    {report.day != null && view.kind.startsWith('my_') && <small>조회일 {calendarDate(report.day)}</small>}
    {report.source_may_be_truncated === true && !rows.length && <small>최근 조회 범위에서 일치하는 기록이 없습니다.</small>}
    {view.kind === 'public_booking_policy' && view.status === 'ok' && <div className="eatlog-ai-facts"><Fact label="이용시간" value={`${String(report.reservation_duration_minutes)}분`} /><Fact label="예약 간격" value={`${String(report.reservation_interval_minutes)}분`} /><Fact label="예약 유예" value={`${String(report.reservation_grace_minutes)}분`} /></div>}
    {Boolean(store.name) && (view.kind !== 'get_public_store_detail' || sections.includes('store')) && <div className="eatlog-ai-read-entry eatlog-ai-compact-entry"><strong>{String(store.name)}</strong><span>{String(store.address ?? '')}</span>{Boolean(store.introduction) && <span>{String(store.introduction)}</span>}</div>}
    {view.kind === 'get_public_store_detail' && !sections.includes('store') && Boolean(store.name) && <small>{String(store.name)}</small>}
    {view.kind === 'search_public_menus_by_price' && <small>{displayMoney(report.max_price, report.currency)} {report.inclusive === false ? '미만' : '이하'} · 실제 등록 메뉴</small>}
    {view.kind === 'search_public_menus_by_price' && <PagedItems items={list(report.stores)} identity={item => String(item.id)} moreResults={report.more_results === true} limitedMessage="추가 매장은 검색 조건을 좁혀 확인해 주세요." renderItem={item => <div className="eatlog-ai-read-entry eatlog-ai-compact-entry"><strong>{String(item.name)}</strong><span>{String(item.address ?? '')}</span>{list(item.menu).map((menu, index) => <span key={index}>{String(menu.name)} · {displayMoney(menu.price, menu.currency)}</span>)}{item.menu_more_results === true && <small>해당 매장의 메뉴는 일부만 표시합니다.</small>}{onStoreNavigate && <button type="button" className="eatlog-ai-read-link" onClick={() => onStoreNavigate(String(item.id), 'detail')}>매장 상세로 가기</button>}</div>} />}
    {Object.keys(single).length > 0 && view.kind !== 'my_complaint_detail' && renderRow(single)}
    {view.kind === 'my_complaint_detail' && Boolean(single.subject) && <div className="eatlog-ai-read-entry eatlog-ai-compact-entry"><strong>{String(single.subject)} · {displayStatus(single.status)}</strong>{Boolean(single.body) && <span>{String(single.body)}</span>}</div>}
    {view.kind === 'my_complaint_detail' && list(single.public_replies).length > 0 && <PagedItems items={list(single.public_replies)} identity={listKey} renderItem={row => <div className="eatlog-ai-read-entry eatlog-ai-compact-entry"><strong>공개 답변 · {displayCompactDate(row.published_at)}</strong><span>{String(row.body ?? '')}</span></div>} />}
    {view.kind === 'get_public_store_detail' && sections.includes('hours') && groupedHours.length > 0 && <><small>주간 영업시간</small><div className="eatlog-ai-weekly-hours">{groupedHours.map(item =>
      <div key={item.day} className={item.day === todayIndex ? 'eatlog-ai-hours-today' : ''}>
        <strong>{item.label}요일{item.day === todayIndex ? ' · 오늘' : ''}</strong>
        <div className="eatlog-ai-hours-periods">{item.periods.map((period, index) =>
          <span key={index}>{period.kind === 'break' ? '브레이크 ' : ''}{displayClock(period.starts_at)}–{displayClock(period.ends_at)}{period.crosses_midnight ? ' (다음 날)' : ''}</span>
        )}</div>
      </div>
    )}</div></>}
    {view.kind === 'get_public_store_detail' && sections.includes('hours') && exceptionDays.length > 0 && <><small>예외 영업·휴무</small><PagedItems items={exceptionDays} identity={row => row.service_date} renderItem={row => <div className="eatlog-ai-read-entry eatlog-ai-compact-entry"><strong>{row.service_date} · {row.is_closed ? '휴무' : '예외 영업'}</strong>{row.periods.map((period, index) => <span key={index}>{displayClock(period.starts_at)}–{displayClock(period.ends_at)}</span>)}</div>} /></>}
    {rows.length > 0 && <PagedItems items={rows} identity={listKey} renderItem={renderRow} moreResults={view.more_results === true || view.source_may_be_truncated === true || report.menu_more_results === true} limitedMessage="추가 결과는 해당 화면에서 확인해 주세요." />}
    {view.status === 'no_results' && <p>조회된 결과가 없어요.</p>}
    {view.status === 'not_found' && <p>조회할 수 없는 기록입니다.</p>}
    {view.status === 'unavailable' && <p>현재 조회할 수 없습니다.</p>}
    {view.kind === 'get_public_store_detail' && Boolean(store.id) && onStoreNavigate && <button type="button" className="eatlog-ai-read-link" onClick={() => onStoreNavigate(String(store.id), 'detail')}>매장 상세로 가기</button>}
    {actionPage && onCustomerNavigate && <button type="button" className="eatlog-ai-read-link" onClick={() => onCustomerNavigate(actionPage)}>{actionPage === 'booking-list' ? '예약·웨이팅으로' : actionPage === 'history' ? '이용 기록으로' : actionPage === 'notifications' ? '알림함으로' : '문의로'} 가기</button>}
  </section>;
}

function ExternalReferences({data}: Pick<AiReadView, 'data' | 'scope'>) {
  const [expanded, setExpanded] = React.useState(false);
  const seen = new Set<string>();
  const sources = (Array.isArray(data) ? data : []).flatMap(row => {
    if (!row || typeof row.url !== 'string' || !/^https?:\/\//i.test(row.url) || typeof row.title !== 'string' || !row.title.trim()
        || typeof row.excerpt !== 'string' || !row.excerpt.trim() || /[\\\s]/.test(row.url)) return [];
    try {
      const url = new URL(row.url);
      if (!['https:', 'http:'].includes(url.protocol) || url.username || url.password || seen.has(url.href)) return [];
      seen.add(url.href);
      return [{url, title:row.title, excerpt:row.excerpt, date:typeof row.published_date === 'string' ? row.published_date : null}];
    } catch { return []; }
  }).slice(0, 5);
  if (!sources.length) return null;
  return <section className="eatlog-ai-read-card eatlog-ai-references" aria-label="참고한 외부 자료">
    <details>
      <summary className="eatlog-ai-card-title">
        <svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" aria-hidden="true"><path d="M10 13a5 5 0 0 0 7 0l4-4a5 5 0 0 0-7-7l-2 2M14 11a5 5 0 0 0-7 0l-4 4a5 5 0 0 0 7 7l2-2"/></svg>
        참고한 외부 자료 {sources.length}개
        <svg width="16" height="16" viewBox="0 0 16 16" stroke="currentColor" fill="none" aria-hidden="true"><path d="m3 6 5 5 5-5"/></svg>
      </summary>
    {(expanded ? sources : sources.slice(0, 3)).map(({url, title, date}) => <article key={url.href}>
      <small>{url.hostname}</small><strong>{title}</strong>
      {date && <small>발행일 <time dateTime={date}>{date}</time></small>}
      <a href={url.href} target="_blank" rel="noopener noreferrer" aria-label={title + ' 원문 보기 (새 탭)'}><svg aria-hidden="true" width="14" height="14" viewBox="0 0 16 16" fill="none" stroke="currentColor"><path d="M3.5 1.5h6l3 3v10h-9zM9 2v3h3M5.5 8h5M5.5 11h5"/></svg>원문 보기 <span aria-hidden="true">↗</span></a>
    </article>)}
    {sources.length > 3 && <button type="button" aria-expanded={expanded} onClick={() => setExpanded(!expanded)}>
      {expanded ? '접기 ⌃' : '자료 ' + (sources.length - 3) + '개 더 보기 ⌄'}</button>}
    </details>
  </section>;
}

export function MerchantResults({views,render}:{views:AiReadView[];render:(v:AiReadView,i:number,views:AiReadView[])=>React.ReactNode}) {
  const distinct = [...new Map(views.map(v => [JSON.stringify(v), v])).values()];
  // Only fold the same customer's all-time analysis into their profile.
  const folded = new Set<AiReadView>();
  const unique = distinct.map(view => {
    if (view.kind !== 'store_customer') return view;
    const ref = (view.data as {customer_ref?: string} | undefined)?.customer_ref;
    if (!ref) return view;
    const analyses = distinct.filter(candidate => {
      const row = candidate as Record<string, unknown>;
      return candidate.kind === 'store_customer_visit_analysis' && row.customer_ref === ref && !row.period;
    });
    if (analyses.length !== 1) return view;
    folded.add(analyses[0]);
    return { ...view, visitAnalysis: analyses[0] };
  }).filter(view => !folded.has(view));
  const main:React.ReactNode[]=[], more:React.ReactNode[]=[], payments:React.ReactNode[]=[];
  const decisions:React.ReactNode[]=[];
  const advisory=unique.some(v=>v.kind==='decision_options');
  unique.forEach((v,i)=>{
    const label=String((v as Record<string,unknown>).comparison_label??'');
    const content=<React.Fragment key={i}>{render(v,i,unique)}</React.Fragment>;
    if(v.kind==='decision_options') decisions.push(content);
    else if(advisory && ['store_pos_report','store_pos_segments','store_menu_settings','store_pos_menu'].includes(v.kind)) more.push(content);
    else if(label && v.kind==='store_recorded_payments') payments.push(content);
    else if(label) more.push(<details key={i}><summary>{label} · {v.kind==='store_pos_segments'?'시간대별 주문':'방문·예약·웨이팅'}</summary>{content}</details>);
    else if(i<2 || v.kind.includes('candidate') || ['external_references','store_phone_booking_form','campaign_input','decision_options','store_pos_segments'].includes(v.kind)) main.push(content);
    else more.push(content);
  });
  return <div className="eatlog-ai-results">
    {decisions}
    {payments.length>0 && <><strong>기간별 결제·환불 비교</strong>{payments}<small>순결제액은 결제일 결제액에서 환불일 환불액을 뺀 금액입니다.</small></>}
    {main}
    {more.length>0 && <details className="eatlog-ai-more-result"><summary>{advisory?'매장 데이터 상세 보기':payments.length?'시간대별 주문 및 방문 비교':'추가 조회 결과'} · {more.length}건</summary>{more}</details>}
  </div>;
}

function VisitFacts({report}: {report: Record<string, unknown>}) {
  return <><div className="eatlog-ai-facts">{report.cancelled_count != null && <><Fact label="실제 입장" value={String(report.attended_count)+'건'} /><Fact label="취소" value={String(report.cancelled_count)+'건'} /></>}<Fact label="방문 기록(취소 포함)" value={`${report.visit_count}건`} /><Fact label="최초 방문" value={displayDate(report.first_visit)} /><Fact label="최근 방문" value={displayDate(report.last_visit)} /><Fact label="평균 방문 간격" value={report.average_interval_days == null ? '계산 불가' : `${report.average_interval_days}일 (${report.interval_sample}간격)`} /><Fact label="기간 중 최근 30일 입장" value={`${report.visits_last_30_days}건`} /></div><small>주요 요일 {Array.isArray(report.weekday_names) ? report.weekday_names.join(', ') || '표본 없음' : Array.isArray(report.top_weekdays) ? report.top_weekdays.join(', ') : '표본 없음'} · 주요 시간 {Array.isArray(report.top_hours) ? report.top_hours.join(', ') : '표본 없음'}시 · {displayZone(report.timezone)}</small></>;
}

function ContactPhone({row}: {row: Record<string, unknown>}) {
  const phone = typeof row.display_phone === 'string' ? row.display_phone.trim() : '';
  const digits = phone.replace(/[^0-9]/g, '');
  const display = /^0\d{8,10}$/.test(digits)
    ? digits.replace(/^(02|0\d{2})(\d{3,4})(\d{4})$/, '$1-$2-$3')
    : phone;
  return <div className="eatlog-ai-contact-phone">연락처 <strong>{display || '미등록'}</strong></div>;
}

function CrmDisplayName({labels, customer}: {labels: unknown; customer: Record<string, unknown>}) {
  if (!labels || typeof labels !== 'object') return null;
  const label = (labels as Record<string, unknown>)[String(customer.customer_ref)];
  return typeof label === 'string' && label
    ? <div className="eatlog-ai-crm-name"><span>CRM 등록명</span><strong>{label}</strong></div>
    : null;
}

function SeatLayout({layout, total, tables, children}: {
  total: React.ReactNode;
  layout: unknown;
  tables: { name: string; state: string; label: string; capacity: number }[];
  children: React.ReactNode;
}) {
  const [mode, setMode] = React.useState<'map' | 'list'>('map');
  const heading = <strong>테이블별 현황 <span>{total}개</span></strong>;
  const plan = layout as { width: number; height: number; placements: Array<Parameters<typeof floorTablePosition>[0] & {shape_code?: string}> } | undefined;
  if (!plan || !tables.length || !Array.isArray(plan.placements) || plan.placements.length !== tables.length ||
      !(plan.width > 0 && plan.height > 0) || !plan.placements.every(p =>
        p && [p.x,p.y,p.width,p.height].every(v => Number.isFinite(Number(v))) && Number(p.width)>0 && Number(p.height)>0)) {
    return <>{heading}{children}</>;
  }
  const ratio = plan.width / plan.height;
  return <div className="eatlog-ai-floor" data-layout={mode}>
    <div className="eatlog-ai-floor-switch">
      {heading}
      <button type="button" className="show-list" onClick={() => setMode('list')}>목록 보기</button>
      <button type="button" className="show-map" onClick={() => setMode('map')}>배치도 보기</button>
    </div>
    <div className="eatlog-ai-floor-map" role="region" aria-label="테이블 배치도">
      <div style={{position:'relative', aspectRatio: ratio, width: `min(100%, ${ratio * 350}px, ${ratio * 40}dvh)`, margin:'auto'}}>
        {plan.placements.map((place, i) => {
          const table = tables[i];
          return <div key={i} style={floorTablePosition(place, plan.width, plan.height)} data-seat={table.state}
            title={`${table.name} · ${table.label} · 최대 ${table.capacity}명`}>
            <FloorTableChairs capacity={table.capacity} />
            <div className="eatlog-ai-floor-table" style={{borderRadius:tableCorner(place.shape_code)}}>
              <div style={{transform:`rotate(${-Number(place.rotation || 0)}deg)`}}>
                <strong>{table.name}</strong><span>{table.label}</span>
              </div>
            </div>
          </div>;
        })}
      </div>
    </div>
    <div className="eatlog-ai-floor-list">{children}</div>
  </div>;
}

export function MerchantReadView({ onQueueList, answer, formMessage, view, onSelectCustomer, onSelectBooking, loadPage, sessionId, lookup, onPrepareForm }: FormProps & {answer?:string;formMessage?:string;sessionId?:string;lookup?:PhoneLookup; view: AiReadView; onQueueList?: (status: "waiting" | "called") => void; onSelectCustomer?: (ref: string) => void; onSelectBooking?: (kind: 'reservation' | 'waitlist', ref: string) => void; loadPage?: (kind: string, offset: number, options?: MerchantPageOptions) => Promise<AiReadView> }) {
  const report = view as unknown as Record<string, unknown>;
  const object = (value: unknown): Record<string, unknown> => value && typeof value === 'object' && !Array.isArray(value) ? value as Record<string, unknown> : {};
  const listRows = (value: unknown): Record<string, unknown>[] => Array.isArray(value) ? value.filter(item => item && typeof item === 'object') as Record<string, unknown>[] : [];
  if (view.kind === 'store_staff_summary') return <StaffRosterCard rows={listRows(view.data)} />;
  if (view.kind === 'store_coupon_history') {
    const states: Record<string,string> = {used:'사용',available:'사용 가능',expired:'만료',member_inactive:'회원 비활성',upcoming:'사용 예정'};
    return <section className="eatlog-ai-read-card"><strong>쿠폰 발급·사용 내역</strong>
      <small>회수 제외 {String(report.issued_count)}건 · 사용 {String(report.redeemed_count)}건</small>
      {listRows(report.entries).map((r,i)=><div key={i} className="eatlog-ai-read-entry">
        <strong>{String(r.name)} · {states[String(r.display_status)] ?? '상태 확인 필요'}</strong>
        <span>{displayMoney(r.discount_amount,'KRW')} 할인 · 최소 {displayMoney(r.minimum_payment_amount,'KRW')}</span>
        <small>발급 {displayCompactDate(r.issued_at)} · 만료 {displayCompactDate(r.expires_at)}{r.used_at ? ' · 사용 '+displayCompactDate(r.used_at) : ''}</small>
      </div>)}
      {(view.more_results || view.source_may_be_truncated) && <small>최근 100건 이내 일부 내역입니다.</small>}</section>;
  }
  if (view.kind === 'store_pos_arrivals' || view.kind === 'store_conversation_index') {
    const labels: Record<string,string> = {empty:'비어 있음',occupied:'사용 중',held:'배정 중',reserved:'예약',paid:'결제 완료',waiting:'대기',called:'호출',arrived:'입장',expired:'만료',cancelled:'취소'};
    const lines = view.kind === 'store_pos_arrivals' ? listRows(report.arrivals).map(t =>
      `${t.business_date} · ${t.receipt_number ?? '번호 없음'} · ${t.party_size}명 · ${labels[String(t.status)] ?? '상태 확인 필요'}`)
      : [...listRows(report.folders).map(f => '폴더 · ' + f.name), ...listRows(report.records).map(r => '대화 · ' + r.title)];
    return <section className="eatlog-ai-read-card"><strong>{view.kind === 'store_pos_arrivals' ? 'POS 접수 현황' : '대화 및 폴더'}</strong>
      {lines.length ? lines.map((line,i)=><div className="eatlog-ai-read-entry" key={i}>{line}</div>) : <span>조회 결과가 없습니다.</span>}
      {view.more_results && <small>추가 내역이 있습니다.</small>}</section>;
  }
  if(view.kind==='decision_options') return <DecisionCard report={report} answer={answer}/>;
  if(view.kind==='campaign_input') return <CampaignForm store={String(report.store_name)} coupon={report.coupon===true}
    fields={object(report.fields)} onPrepareForm={onPrepareForm}/>;
  if(view.kind==='store_phone_booking_form') {
    const storeId=String(report.store_id);
    return <PhoneBookingForm original={formMessage} fields={object(report.booking_fields)} storeId={storeId} name={String(report.store_name)} onPrepareForm={onPrepareForm}
      lookup={lookup ?? (sessionId ? phoneLookup(sessionId,storeId) : undefined)}/>;
  }
  if (view.kind === 'external_references') return <ExternalReferences data={view.data} scope={view.scope}/>;
  if (view.kind === 'store_selected_customer_membership') return <section className="eatlog-ai-read-card"><strong>선택 고객 멤버십</strong>
    {report.status === 'not_found' ? <p>이 고객에게 명시적으로 연결된 멤버십이 없습니다.</p> : <>
      <div className="eatlog-ai-facts"><Fact label="회원 상태" value={displayStatus(report.member_status)} /><Fact label="가입일" value={displayCompactDate(report.joined_at)} /><Fact label="보유 포인트" value={`${String(report.points_balance ?? '—')}P`} /><Fact label="기간 내 미사용 쿠폰" value={`${String(report.available_coupon_count ?? '—')}장`} /></div>
      <small>포인트 변동</small><PagedItems items={listRows(report.points)} identity={row => String(row.id)} moreResults={report.points_more_results === true} limitedMessage="원장 목록은 최근 20건까지만 조회됩니다." renderItem={row => <div className="eatlog-ai-read-entry eatlog-ai-compact-entry"><strong>{({ earned: '적립', spent: '사용', earn_reversed: '환불로 적립 취소', spend_restored: '환불로 사용 복원' } as Record<string, string>)[String(row.event_type)] ?? String(row.event_type)} · {String(row.points_delta)}P</strong><span>{displayCompactDate(row.occurred_at)}</span></div>} />
      <small>발급 쿠폰</small><PagedItems items={listRows(report.coupons)} identity={row => String(row.id)} moreResults={report.coupons_more_results === true} limitedMessage="쿠폰 목록은 최근 20건까지만 조회됩니다." renderItem={row => <div className="eatlog-ai-read-entry eatlog-ai-compact-entry"><strong>{row.kind === 'welcome_1000' ? '가입 1,000원 쿠폰' : String(row.kind)} · {row.status === 'available' && new Date(String(row.expires_at)).getTime() <= Date.now() ? '만료' : displayStatus(row.status)}</strong><span>{displayCompactDate(row.issued_at)} ~ {displayCompactDate(row.expires_at)}</span></div>} />
      <small>결제 혜택</small><PagedItems items={listRows(report.benefits)} identity={row => String(row.payment_id)} moreResults={report.benefits_more_results === true} limitedMessage="결제 혜택은 최근 20건까지만 조회됩니다." renderItem={row => <div className="eatlog-ai-read-entry eatlog-ai-compact-entry"><strong>쿠폰 할인 {String(row.coupon_discount)} {String(row.currency)} · 사용 {String(row.points_spent)}P</strong><span>적립 {String(row.points_earned)}P · {displayCompactDate(row.created_at)}</span></div>} />
    </>}
  </section>;
  const pageFor = (kind: string, key: string, options?: MerchantPageOptions, moreKey = 'more_results', totalKey?: string) => loadPage ? async (offset: number) => {
    const next = await loadPage(kind, offset, options);
    const data = next as unknown as Record<string, unknown>;
    const labels = object(data.display_labels);
    const items = listRows(data[key]).map(item => kind === 'store_field_customer_candidates' || kind === 'store_customer_name_candidates'
      ? { ...item, ui_label: labels[String(item.record_id ?? item.customer_ref)] } : item);
    const count = data[totalKey ?? 'total'];
    return { items, moreResults: data[moreKey] === true,
      total: typeof count === 'number' ? count : typeof data.total_active === 'number' ? data.total_active : typeof data.visit_count === 'number' ? data.visit_count : undefined };
  } : undefined;
  const period = object(report.period);
  const zoneToday = period.timezone ? todayInZone(String(period.timezone)) : '';
  const periodLabel = period.start_date && period.end_date ? `${calendarDate(period.start_date)} ~ ${calendarDate(period.end_date)}${zoneToday && String(period.start_date)<=zoneToday && zoneToday<=String(period.end_date) ? ' · 오늘 포함' : zoneToday && String(period.end_date)<zoneToday ? ' · 오늘 제외' : ''}${period.timezone && String(period.timezone).toLowerCase() !== 'asia/seoul' ? ` · ${displayZone(period.timezone)}` : ''}` : '';
  const formatAmount = (value: unknown) => {
    const parts = /^(-?)(\d+)(?:\.(\d+))?$/.exec(String(value ?? ''));
    if (!parts) return '확인 불가';
    const fraction = parts[3]?.replace(/0+$/, '');
    return parts[1] + parts[2].replace(/\B(?=(\d{3})+(?!\d))/g, ',') + (fraction ? '.' + fraction : '');
  };
  const duration = waitDuration;
  const moneyField = (value: unknown, field: string) => listRows(value).map(item => {
    const amount = formatAmount(item[field] ?? (field === 'paid_amount' ? item.amount : undefined));
    return item.currency === 'KRW' ? amount + '원' : [amount, item.currency].filter(Boolean).join(' ');
  }).join(' · ') || '기록 없음';
  const money = (value: unknown) => moneyField(value, 'paid_amount');
  const queueSize = (state: 'waiting' | 'called') => {
    const people = report[`${state}_people`];
    return `${report[`${state}_teams`] ?? 0}팀` + (typeof people === 'number' ? ` (${people}명)` : '');
  };
  const selectReservation = (id: unknown) => onSelectBooking && typeof id === 'string' && id
    ? <button type="button" className="eatlog-ai-read-link eatlog-ai-select-button"
        onClick={() => onSelectBooking('reservation', id)}>선택</button> : null;
  if (view.kind === 'store_today_reservation_people') return <section className="eatlog-ai-read-card"><strong>오늘 예약 고객 목록</strong>
    <small>{calendarDate(report.date)} 기준{report.timezone && String(report.timezone).toLowerCase() !== 'asia/seoul' ? ` · ${displayZone(report.timezone)}` : ''} · {String(report.scope === 'not_admitted' ? '미입장 확정 예약' : report.scope === 'cancelled' ? '취소' : report.scope === 'no_show' ? '노쇼' : '전체')} · 총 {String(report.total ?? 0)}건</small>
    {listRows(report.reservations).length === 0 && <p>해당 예약 기록이 없어요.</p>}
    <PagedItems items={listRows(report.reservations)} identity={item => String(item.reservation_id)} total={Number(report.total ?? 0)} moreResults={report.more_results === true}
      loadPage={pageFor(view.kind, 'reservations', { scope: String(report.scope ?? 'all') })}
      renderItem={item => <div className="eatlog-ai-read-entry">
        <div className="eatlog-ai-person-result-foot"><strong>{String(item.customer_label ?? '익명 고객')}</strong><StatusBadge value={item.status} /></div>
        <ContactPhone row={item} />
        <div className="eatlog-ai-person-result-foot"><span>{displayCompactDate(item.scheduled_start, String(report.timezone ?? 'Asia/Seoul'))} · {String(item.party_size)}명</span>
          {selectReservation(item.reservation_id)}</div>
      </div>} />
  </section>;
  if (view.kind === 'store_current_visitor_people') return <section className="eatlog-ai-read-card"><strong>현재 체류 고객</strong><small>실제 입장 후 이용 완료 전 방문 {String(report.visit_count ?? 0)}건</small>
    {listRows(report.visits).length === 0 && <p>현재 체류 중인 방문이 없어요.</p>}
    <PagedItems items={listRows(report.visits)} identity={item => String(item.visit_id)} total={Number(report.visit_count ?? 0)} moreResults={report.more_results === true} loadPage={pageFor(view.kind, 'visits')}
      renderItem={item => <div className="eatlog-ai-read-entry eatlog-ai-compact-entry"><strong>{Array.isArray(item.customer_labels) ? item.customer_labels.join(', ') : '익명 고객'}</strong><span>{String(item.party_size)}명 · 입장 {displayCompactDate(item.arrived_at)}</span></div>} />
  </section>;
  if (view.kind === 'store_active_waitlist') {
    const status = report.queue_status === 'waiting' || report.queue_status === 'called' ? report.queue_status : 'all';
    const title = status === 'waiting' ? '대기 중인 고객' : status === 'called' ? '호출 중인 고객' : '현재 웨이팅 고객';
    return <section className="eatlog-ai-read-card"><strong>{title}</strong>
    <small>{displayCompactDate(report.as_of, String(report.timezone ?? 'Asia/Seoul'))} 조회 · 전체 {String(report.total_active ?? 0)}팀 · 대기 중 {queueSize('waiting')} · 호출 중 {queueSize('called')}</small>
    {listRows(report.entries).length === 0 && <p>{status === 'waiting' ? '대기 중인' : status === 'called' ? '호출 중인' : '대기 또는 호출 중인'} 팀이 없어요.</p>}
    <PagedItems items={listRows(report.entries)} identity={item => String(item.entry_id)} total={Number(report.total ?? report.total_active ?? 0)} moreResults={report.more_results === true}
      loadPage={pageFor(view.kind, 'entries', {status})}
      renderItem={item => <div className="eatlog-ai-queue-entry">
        <div className="eatlog-ai-queue-line"><strong>{String(item.queue_number ?? '—')}번 · {String(item.customer_label ?? '익명 고객')} · {String(item.party_size ?? '—')}명</strong><StatusBadge value={item.status} /></div>
        <ContactPhone row={item} />
        <div className="eatlog-ai-queue-body">
          <dl>
            <div><dt>이용일</dt><dd>{calendarDate(item.service_date)}</dd></div>
            <div><dt>등록 시각</dt><dd>{displayQueueMoment(item.registered_at, report.as_of, String(report.timezone ?? 'Asia/Seoul'))}</dd></div>
            <div><dt>대기 시간</dt><dd>{item.wait_minutes == null ? '—' : `${String(item.wait_minutes)}분`}</dd></div>
            <div><dt>호출 시각</dt><dd>{item.called_at ? displayQueueMoment(item.called_at, report.as_of, String(report.timezone ?? 'Asia/Seoul')) : '미호출'}</dd></div>
            <div><dt>테이블</dt><dd>{String(item.table_label ?? '미배정')}</dd></div>
          </dl>
        </div>
      </div>} />

  </section>;
  }
  if (view.kind === 'store_recall_candidates') {
    const entries=listRows(report.entries);
    return <section className="eatlog-ai-read-card"><strong>재호출 대상 선택</strong>
      <PagedItems items={entries} identity={item=>String(item.entry_id)} renderItem={item=>
        <div className="eatlog-ai-booking-row"><span>{calendarDate(item.service_date)} · {String(item.queue_number)}번 · {String(item.party_size)}명</span>
          <Button variant="outlined" disabled={!onSelectBooking} onClick={()=>onSelectBooking?.('waitlist',String(item.entry_id))}>선택</Button></div>}/>
    </section>;
  }
  if (view.kind === 'store_field_customer_candidates') {
    const labels = object(report.display_labels);
    const candidates = listRows(report.candidates).map(item => ({ ...item, ui_label: labels[String(item.record_id)] }));
    return <section className="eatlog-ai-read-card"><strong>고객 검색 결과 · {String(report.total ?? candidates.length)}건</strong>
      {candidates.length === 0 && <p>일치하는 예약·웨이팅 기록이 없어요.</p>}
      <PagedItems items={candidates} identity={item => String(item.record_id)} total={Number(report.total ?? candidates.length)} moreResults={report.more_results === true}
        loadPage={typeof report.page_query === 'string' ? pageFor(view.kind, 'candidates', { name: report.page_query }) : undefined}
        renderItem={item => <div className="eatlog-ai-read-entry eatlog-ai-person-result">
        <div className="eatlog-ai-person-result-head"><strong>{String(item.ui_label ?? '익명 고객')}</strong><StatusBadge value={item.status} /></div>
        <ContactPhone row={item} />
        <div className="eatlog-ai-person-result-meta">{item.kind === 'reservation' ? '예약' : '웨이팅'} · {String(item.party_size ?? '—')}명</div>
        <div className="eatlog-ai-person-result-foot"><time>{displayCompactDate(item.event_at)}</time>{onSelectBooking && typeof item.record_id === 'string' && (item.kind === 'reservation' || item.kind === 'waitlist') && <button type="button" className="eatlog-ai-read-link eatlog-ai-select-button" onClick={() => onSelectBooking(item.kind as 'reservation' | 'waitlist', item.record_id as string)}>선택</button>}</div>
      </div>} />
    </section>;
  }
  if (view.kind === 'get_own_store_operations') {
    const store = object(report.store);
    const periods = listRows(report.weekly_hours);
    const exceptions = listRows(report.hours_exceptions);
    const info = [['업종', store.category], ['주소', store.address], ['대표 전화', store.contact_phone],
      ['매장 소개', store.introduction], ['예약', typeof store.reservation_enabled === 'boolean' ? (store.reservation_enabled ? '지원' : '미지원') : null],
      ['웨이팅', typeof store.waitlist_enabled === 'boolean' ? (store.waitlist_enabled ? '지원' : '미지원') : null]];
    return <section className="eatlog-ai-read-card eatlog-ai-store-hours"><strong>{String(store.name ?? '매장 정보')}</strong>
      <dl>{info.filter(([,value]) => value != null && value !== '').map(([label,value]) =>
        <React.Fragment key={String(label)}><dt>{String(label)}</dt><dd>{String(value)}</dd></React.Fragment>)}</dl>
      <strong>주간 영업시간</strong>
      {report.hours_as_of != null && <small>{displayCompactDate(report.hours_as_of)} 조회 기준</small>}
      <div className="eatlog-ai-weekly-hours">{Array.from('월화수목금토일').map((day, index) => {
        const rows = periods.filter(row => Number(row.weekday) === index);
        return <div key={day}><strong>{day}요일</strong><div className="eatlog-ai-hours-periods">{rows.length
          ? rows.map((row, i) => <span key={i}>{row.kind === 'break' ? '브레이크 ' : ''}{displayClock(row.starts_at)}–{displayClock(row.ends_at)}{row.crosses_midnight ? ' (다음 날)' : ''}</span>)
          : <span>{report.weekly_hours_more_results ? '추가 확인 필요' : periods.length ? '정기휴무' : '미등록'}</span>}</div></div>;
      })}</div>
      {exceptions.length > 0 && <><strong>날짜별 영업 예외</strong>
        <PagedItems items={exceptions} identity={row => JSON.stringify(row)} moreResults={report.exceptions_more_results === true}
          renderItem={row => <div className="eatlog-ai-hours-exception"><strong>{String(row.service_date)}</strong>
            <span>{row.is_closed ? '임시 휴무' : [displayClock(row.starts_at), displayClock(row.ends_at)].join('–')}</span></div>}/></>}
    </section>;
  }
  if (report.comparison_label && view.kind==='store_recorded_payments') return <section className="eatlog-ai-read-card">
    <strong>{String(report.comparison_label)}</strong><small>{periodLabel}</small>
    {listRows(report.current).length ? <div className="eatlog-ai-facts">
      <Fact label="결제액" value={moneyField(report.current,'paid_amount')}/>
      <Fact label="환불액" value={moneyField(report.current,'refund_amount')}/>
      <Fact label="순결제액" value={moneyField(report.current,'net_amount')}/>
    </div> : <small>결제 기록 없음</small>}
  </section>;
  if (view.kind === 'store_operations_report') {
    const reservation = object(report.reservation_by_status), waiting = object(report.waitlist_by_status);
    return <section className="eatlog-ai-read-card"><strong>예약·웨이팅·방문 기간 보고서</strong><small>{periodLabel}</small><div className="eatlog-ai-facts"><Fact label="예약 기록" value={`${report.reservation_total}건`} /><Fact label="웨이팅 기록" value={`${report.waitlist_total}건`} /><Fact label="실제 방문" value={`${report.visit_count}건 · ${report.guest_count}명`} /><Fact label="예약 취소율" value={report.cancellation_percent == null ? '계산 불가' : `${report.cancellation_percent}%`} /><Fact label="예약 노쇼율" value={report.no_show_percent == null ? '계산 불가' : `${report.no_show_percent}%`} /><Fact label="평균 등록→입장" value={report.average_wait_minutes == null ? '계산 불가' : `${duration(report.average_wait_minutes)} (${report.admitted_sample}건)`} /><Fact label="평균 마지막 호출→입장" value={report.average_call_to_admit_minutes == null ? '계산 불가' : `${duration(report.average_call_to_admit_minutes)} (${report.call_sample}건)`} /></div>
      {report.median_wait_minutes != null && <small>등록→입장 중앙값 {duration(report.median_wait_minutes)} · 최장 {duration(report.max_wait_minutes)}</small>}
      {Number(report.over_day_count)>0 && <small>24시간 초과 {String(report.over_day_count)}건 포함 · 실제 대기와 처리 지연은 구분할 수 없습니다.</small>}
      <small>예약 상태: {Object.entries(reservation).map(([key, value]) => `${displayStatus(key)} ${value}건`).join(' · ') || '기록 없음'} · 웨이팅 상태: {Object.entries(waiting).map(([key, value]) => `${displayStatus(key)} ${value}건`).join(' · ') || '기록 없음'}</small>
      <PagedItems items={listRows(report.hourly_arrivals)} identity={item => String(item.hour)} renderItem={item => <div className="eatlog-ai-read-entry eatlog-ai-compact-entry">{String(item.hour)}시 · 입장 {String(item.visit_count)}건 / {String(item.guest_count)}명</div>} /><small>취소·노쇼율은 현재 상태 기준 잠정 지표입니다. 시간대별 수치는 입장 기록이며 좌석 점유율이 아닙니다.</small></section>;
  }
  if (view.kind === 'store_booking_comparison') {
    const current = object(report.current), previous = object(report.previous);
    const currentPeriod = object(report.current_period), previousPeriod = object(report.previous_period);
    return <section className="eatlog-ai-read-card"><strong>동일 기간 운영 비교</strong>
      {[[current, currentPeriod], [previous, previousPeriod]].map(([counts, dates], i) =>
        <div className="eatlog-ai-visit-period" key={i}>
          <span>{i === 0 ? '현재 기간' : '이전 기간'} · {calendarDate(dates.start_date)} ~ {calendarDate(dates.end_date)}</span>
          <div className="eatlog-ai-facts">{([['예약 기록', 'reservation_total', '건'], ['웨이팅 기록', 'waitlist_total', '건'],
            ['실제 방문', 'visit_count', '건'], ['방문 인원', 'guest_count', '명']]).map(([label, field, unit]) =>
              <Fact key={field} label={label} value={typeof counts[field] === 'number' ? `${counts[field].toLocaleString('ko-KR')}${unit}` : '확인 불가'} />)}</div>
        </div>)}
      {currentPeriod.timezone && String(currentPeriod.timezone).toLowerCase() !== 'asia/seoul' ? <small>{displayZone(currentPeriod.timezone)}</small> : null}
    </section>;
  }
  if (view.kind === 'store_booking_status_list') return <section className="eatlog-ai-read-card"><strong>{report.booking_kind === 'reservation' ? '예약' : '웨이팅'} 상태별 목록</strong><small>{periodLabel} · 상태: {report.status_filter ? displayStatus(report.status_filter) : '전체'}</small>{listRows(report.records).length === 0 && <p>해당 조건의 기록이 없어요.</p>}<PagedItems items={listRows(report.records)} identity={item => String(item.record_id)} total={Number(report.total ?? 0)} moreResults={report.more_results === true}
    loadPage={pageFor(view.kind, 'records', { booking_kind: report.booking_kind === 'reservation' ? 'reservation' : 'waitlist', status: typeof report.status_filter === 'string' ? report.status_filter : undefined, start_date: String(period.start_date ?? ''), end_date: String(period.end_date ?? '') })}
    renderItem={item => <div className="eatlog-ai-read-entry eatlog-ai-compact-entry"><StatusBadge value={item.status} /><ContactPhone row={item} /><span>{String(item.party_size)}명 · {displayCompactDate(item.event_at)}</span></div>} /></section>;
  if (view.kind === 'store_booking_name_candidates') return <section className="eatlog-ai-read-card"><strong>{report.kind === 'reservation' ? '예약' : '웨이팅'} 검색 결과</strong>{listRows(report.candidates).length ? <PagedItems items={listRows(report.candidates)} identity={item => String(item.record_id ?? item.entry_id ?? item.reservation_id)} moreResults={report.more_results === true} renderItem={item => <div className="eatlog-ai-read-entry eatlog-ai-compact-entry"><StatusBadge value={item.status} /><span>{String(item.party_size)}명 · {displayCompactDate(item.event_at)}</span></div>} /> : <p>일치하는 기록이 없어요.</p>}</section>;
  if (view.kind === 'store_unsettled_orders') return <section className="eatlog-ai-read-card"><strong>결제 미완료 POS 주문</strong><Fact label="주문" value={`${String(report.unsettled_count)}건`} /><small>{report.start_date ? `${report.start_date} ~ ${report.end_date} 주문 기준` : '현재 전체 주문 기준'} · 부분 결제 포함</small></section>;
  if (view.kind === 'store_phone_groups' || view.kind === 'store_anonymous_visits') {
    const phone = view.kind === 'store_phone_groups';
    return <section className="eatlog-ai-read-card"><strong>{phone ? '전화예약 고객 그룹' : '익명 방문'}</strong>
      <span>{phone ? `${report.group_count}그룹 · 예약 ${report.reservation_count}건 · 재방문 ${report.repeated_groups}그룹` : `방문 인원 ${report.party_total}명`}</span>
      <span>방문 {String(report.visit_count)}건</span><small>{String(report.basis)}</small></section>;
  }
  if (view.kind === 'store_pos_segments') return <section className="eatlog-ai-read-card">
    <strong>{report.dimension === 'hour' ? '시간대별' : '요일별'} POS 주문 · {String(report.menu_name ?? '전체 메뉴')}</strong>
    <small>{periodLabel}</small>
    {listRows(report.segments).map(row => <div className="eatlog-ai-read-entry" key={String(row.currency) + String(row.bucket)}>
      <strong>{report.dimension === 'hour' ? String(row.bucket) + '시' : '월화수목금토일'[Number(row.bucket)-1] + '요일'}</strong>
      <span>주문 {String(row.orders)}건 · 수량 {formatAmount(row.units)}개 · 항목 금액 <data value={String(row.item_amount)}>{formatAmount(row.item_amount)}</data>{row.currency === 'KRW' ? '원' : ' ' + String(row.currency)}</span>
    </div>)}<small>{String(report.basis)}</small></section>;
  if (view.kind === 'store_pos_report') return <section className="eatlog-ai-read-card"><strong>POS 주문과 판매 수량</strong><small>{periodLabel}</small><small>주문 상태: {Object.entries(object(report.orders_by_status)).map(([key, value]) => `${displayStatus(key)} ${value}건`).join(' · ') || '기록 없음'}</small>{listRows(report.popular_menu).length === 0 && <p>해당 기간의 판매 수량 기록이 없어요.</p>}<PagedItems items={listRows(report.popular_menu)} identity={item => String(item.name)} renderItem={(item, i) => <div className="eatlog-ai-read-entry eatlog-ai-compact-entry eatlog-ai-value-row"><strong>{i + 1}. {String(item.name)}</strong><span>{String(item.quantity).replace(/(\.\d*?[1-9])0+$|\.0+$/, '$1')}개</span></div>} /><small>판매 수량 기준 · 취소 제외 · 환불 미반영</small></section>;
  if (view.kind === 'store_recorded_payments') return <section className="eatlog-ai-read-card"><strong>기록 결제·환불·순액 비교</strong><small>{periodLabel}</small>{[['현재 기간', report.current], ['직전 동일 기간', report.previous]].map(([label, rows]) => <div className="eatlog-ai-read-entry" key={String(label)}><strong>{String(label)}</strong><div className="eatlog-ai-facts"><Fact label="결제일 결제액" value={moneyField(rows, 'paid_amount')} /><Fact label="환불일 환불액" value={moneyField(rows, 'refund_amount')} /><Fact label="기간 순액" value={moneyField(rows, 'net_amount')} /></div></div>)}<small>기간 순액 = 결제일 결제액 − 환불일 환불액 · 회계상 확정 매출과 다를 수 있어요.</small></section>;
  if (view.kind === 'store_refunds') return <section className="eatlog-ai-read-card"><strong>환불 기록</strong><small>{periodLabel}</small>{listRows(report.totals).length ? listRows(report.totals).map((item, i) => <div className="eatlog-ai-read-entry" key={i}>{String(item.currency)} · {String(item.count)}건 · {formatAmount(item.amount)} · 전액 도달 {String(item.full_count)}건 / 부분 {String(item.partial_count)}건</div>) : <p>조회 기간의 환불 기록이 없어요.</p>}<PagedItems items={listRows(report.refunds)} identity={item => String(item.refund_ref)} total={Number(report.total ?? 0)} moreResults={report.more_results === true}
    loadPage={pageFor(view.kind, 'refunds', { start_date: String(period.start_date ?? ''), end_date: String(period.end_date ?? '') })}
    renderItem={item => <div className="eatlog-ai-read-entry eatlog-ai-compact-entry"><strong>{formatAmount(item.amount)} {String(item.currency)}</strong><span>{displayCompactDate(item.occurred_at)} · {item.type === 'full_after_refund' ? '전액 환불 도달' : '부분 환불'}</span></div>} /></section>;
  if (view.kind === 'store_no_show_report') return <section className="eatlog-ai-read-card"><strong>예약·노쇼 현황</strong><small>{displayZone(report.timezone)} · {displayDate(report.period_start)} ~ {displayDate(report.period_end)}</small><div className="eatlog-ai-facts"><Fact label="예약 기록" value={`${report.reservation_count}건`} /><Fact label="유예 만료" value={`${report.grace_expired_count}건`} /><Fact label="확정 노쇼" value={`${report.no_show_count}건`} /><Fact label="취소" value={`${report.cancelled_count}건`} /></div><small>예약 예정일·현재 상태 기준 · 유예 만료와 확정 노쇼 별도 집계</small></section>;
  if (view.kind === 'store_daily_report') return <section className="eatlog-ai-read-card"><strong>일일 운영 보고서</strong><small>{displayZone(report.timezone)} · {displayDate(report.period_start)} ~ {displayDate(report.period_end)}</small><div className="eatlog-ai-facts"><Fact label="실제 방문" value={`${report.visit_count}건 · ${report.visitor_count}명`} /><Fact label="결제액" value={moneyField(report.paid_totals_by_currency, 'paid_amount')} /><Fact label="환불액" value={moneyField(report.refund_totals_by_currency, 'refund_amount')} /><Fact label="기간 순액" value={moneyField(report.net_totals_by_currency, 'net_amount')} /></div><PagedItems items={listRows(report.daily)} identity={item => String(item.date)} renderItem={item => <div className="eatlog-ai-read-entry eatlog-ai-compact-entry"><strong>{String(item.date)} · 방문 {String(item.visit_count)}건 / {String(item.visitor_count)}명</strong><span>결제 {moneyField(item.paid_totals_by_currency, 'paid_amount')} · 환불 {moneyField(item.refund_totals_by_currency, 'refund_amount')} · 순액 {moneyField(item.net_totals_by_currency, 'net_amount')}</span></div>} /><small>가상 POS 기록 기준이며 회계상 확정 매출이 아닙니다.</small></section>;
  if (view.kind === 'store_current_waiting') return <section className="eatlog-ai-read-card"><strong>현재 대기 현황</strong><small>{calendarDate(report.date)} 기준{report.timezone && String(report.timezone).toLowerCase() !== 'asia/seoul' ? ` · ${displayZone(report.timezone)}` : ''}</small><div className="eatlog-ai-queue-summary-grid">
      {(['waiting', 'called'] as const).map(state => <div key={state}>
        <span>{state === 'waiting' ? '대기 중' : '호출 중'}</span>
        <strong>{queueSize(state)}</strong>
        {onQueueList && Number(report[state + '_teams']) > 0 && <button type="button"
          aria-label={state === 'waiting' ? '대기 목록 보기' : '호출 목록 보기'}
          onClick={() => onQueueList(state)}>목록 보기</button>}
      </div>)}
    </div></section>;
  if (view.kind === 'store_current_visits') return <section className="eatlog-ai-read-card"><strong>현재 입장·체류 현황</strong><div className="eatlog-ai-facts"><Fact label="체류 중 방문" value={`${report.visit_count}건`} /><Fact label="체류 인원" value={`${report.guest_count}명`} /></div><PagedItems items={listRows(report.visits)} identity={item => String(item.visit_id)} total={Number(report.visit_count ?? 0)} moreResults={report.more_results === true} loadPage={pageFor(view.kind, 'visits', undefined, 'more_results', 'visit_count')} renderItem={item => <div className="eatlog-ai-read-entry eatlog-ai-compact-entry">{visitChannel(item.entry_channel)} · {String(item.party_size)}명 · {displayCompactDate(item.arrived_at)} 입장</div>} /></section>;
  if (view.kind === 'store_repeat_visits') return <section className="eatlog-ai-read-card"><strong>매장 고객 재방문</strong><small>{periodLabel}</small><div className="eatlog-ai-facts"><Fact label="방문 귀속 고객" value={`${report.identified_customers}명`} /><Fact label="기록 2건 이상" value={`${report.returning_customers}명`} />{report.cancelled_count != null && <><Fact label="재방문율(기록 기준)" value={report.return_rate_pct == null ? '표본 없음' : String(report.return_rate_pct)+'%'} /><Fact label="포함된 취소" value={String(report.cancelled_count)+'건'} /></>}</div><small>{report.cancelled_count == null ? '해당 고객의 방문만 집계 · 익명 방문 제외' : '활성 회원의 취소 포함 방문 기록 기준 · 실제 입장률과 다름'}</small></section>;
  if (view.kind === 'store_order_detail') {
    const order = object(report.order);
    return <section className="eatlog-ai-read-card"><strong>POS 주문 상세</strong>{report.status === 'not_found' ? <p>해당 매장의 주문을 찾지 못했어요.</p> : <><div className="eatlog-ai-facts"><Fact label="상태" value={displayStatus(order.status)} /><Fact label="기록 주문액" value={`${formatAmount(order.net_amount)} ${String(order.currency)}`} /></div><PagedItems items={listRows(order.items)} identity={item => String(item.item_id ?? item.order_item_id ?? item.name)} renderItem={item => <div className="eatlog-ai-read-entry eatlog-ai-compact-entry"><strong>{String(item.name)} · {String(item.quantity).replace(/(\.\d*?[1-9])0+$|\.0+$/, '$1')}개</strong><span>{formatAmount(item.line_amount)} {String(order.currency)} · {displayStatus(item.status)}</span></div>} /></>}<small>기록 주문액은 환불 반영 순매출이 아닙니다.</small></section>;
  }
  if (view.kind === 'store_customer_name_candidates' || view.kind === 'store_customers') {
    const roster = view.kind === 'store_customers';
    const names = object(report.display_labels);
    const candidates = listRows(roster ? view.data : report.candidates).map(item => ({ ...item, ui_label: names[String(item.customer_ref)] }));
    return <section className="eatlog-ai-read-card"><strong>{roster ? '고객 조회 목록' : '고객 검색 결과'} · {String(report.total ?? candidates.length)}명{roster && report.more_results ? ' 표시' : ''}</strong>
      {candidates.length === 0 && <p>일치하는 매장 고객이 없어요.</p>}
      <PagedItems items={candidates} identity={item => String(item.customer_ref)} total={Number(report.total ?? candidates.length)} moreResults={report.more_results === true || report.source_may_be_truncated === true}
        limitedMessage={roster ? '추가 고객은 고객 CRM 화면에서 확인해 주세요.' : undefined}
        loadPage={typeof report.page_query === 'string' ? pageFor(view.kind, 'candidates', { name: report.page_query }) : undefined}
        renderItem={item => <div className="eatlog-ai-read-entry eatlog-ai-person-result">
          <div className="eatlog-ai-person-result-head"><strong>{String(item.ui_label ?? '고객')}</strong><StatusBadge value={item.status} /></div>
          <ContactPhone row={item} />
          <div className="eatlog-ai-person-result-meta">{roster ? '방문' : '방문 기록(취소 포함)'} {String(item.visit_count ?? 0)}회</div>
          <div className="eatlog-ai-person-result-foot"><time>최근 {displayCompactDate(item.last_visited_at)}</time>{onSelectCustomer && typeof item.customer_ref === 'string' && <button type="button" className="eatlog-ai-read-link eatlog-ai-select-button" onClick={() => onSelectCustomer(item.customer_ref as string)}>선택</button>}</div>
        </div>} />
    </section>;
  }
  if (view.kind === 'store_review_report') return <section className="eatlog-ai-read-card"><strong>공개 리뷰·답변 현황</strong><small>{periodLabel}</small><div className="eatlog-ai-facts"><Fact label="공개 리뷰" value={`${report.review_count}건`} /><Fact label="답변 완료" value={`${report.replied_count}건`} /><Fact label="미답변" value={`${report.unanswered_count}건`} /><Fact label="평균 별점" value={report.average_rating == null ? '계산 불가' : String(report.average_rating)} /></div><PagedItems items={listRows(report.reviews)} identity={item => String(item.review_ref ?? item.review_id ?? item.created_at)} moreResults={report.source_may_be_truncated === true} limitedMessage="리뷰 목록은 서버 조회 범위까지 표시합니다. 나머지는 리뷰 관리 화면에서 확인해 주세요." renderItem={item => <div className="eatlog-ai-read-entry eatlog-ai-compact-entry"><strong>평점 {String(item.rating)} · {item.reply_published ? '답변 완료' : '미답변'}</strong><span>{displayCompactDate(item.created_at)}</span>{Boolean(item.reply_published && object(item.store_reply).body) && <span>공개 답변: {String(object(item.store_reply).body)}</span>}</div>} /></section>;
  if (view.kind === 'store_customer_visit_analysis') return <section className="eatlog-ai-read-card"><strong>선택 고객 방문 분석</strong><small>{report.period ? periodLabel : '전체 기간'}</small><VisitFacts report={report} /><PagedItems items={Array.isArray(report.recent_visits) ? report.recent_visits : []} identity={date => String(date)} renderItem={date => <div className="eatlog-ai-read-entry eatlog-ai-compact-entry">{displayCompactDate(date)}</div>} /><small>방문 기록에는 취소가 포함됩니다. 날짜·간격·시간대는 실제 입장 기준입니다.</small></section>;
  if (view.kind === 'store_customer_booking_analysis') return <section className="eatlog-ai-read-card"><strong>선택 고객 예약·웨이팅</strong><div className="eatlog-ai-facts"><Fact label="명시 귀속 예약" value={`${report.reservation_count}건`} /><Fact label="명시 귀속 웨이팅" value={`${report.waitlist_count}건`} /></div><small>예약: {Object.entries(object(report.reservation_by_status)).map(([k, v]) => `${displayStatus(k)} ${v}건`).join(' · ') || '기록 없음'}</small><small>웨이팅: {Object.entries(object(report.waitlist_by_status)).map(([k, v]) => `${displayStatus(k)} ${v}건`).join(' · ') || '기록 없음'}</small></section>;
  if (view.kind === 'store_customer_payment_menu_analysis') return <section className="eatlog-ai-read-card"><strong>선택 고객 귀속 결제·환불·메뉴</strong>{listRows(report.payment_totals).length ? <PagedItems items={listRows(report.payment_totals)} identity={item => String(item.currency)} renderItem={item => <div className="eatlog-ai-read-entry eatlog-ai-compact-entry"><strong>{String(item.currency)} · 결제 {formatAmount(item.gross_amount)} / 환불 {formatAmount(item.refund_amount)}</strong><span>잔액 {formatAmount(item.remaining_amount)} · 결제 방문 {String(item.paid_visit_count)}건 · 방문당 평균 {formatAmount(item.average_per_paid_visit)}</span></div>} /> : <p>명시 귀속 결제 기록이 없습니다. 실제 지출 0원을 뜻하지 않습니다.</p>}{listRows(report.attributed_menus).length ? <PagedItems items={listRows(report.attributed_menus)} identity={item => String(item.menu_ref ?? item.name)} renderItem={item => <div className="eatlog-ai-read-entry eatlog-ai-compact-entry"><strong>{String(item.name)} · 개인 귀속 {String(item.quantity).replace(/(\.\d*?[1-9])0+$|\.0+$/, '$1')}개</strong><span>주문 {String(item.order_count)}건</span></div>} /> : listRows(report.paid_order_menus).length ? <>
    <strong>이 고객이 결제한 주문의 메뉴 순위</strong>
    <small>동행인 메뉴가 포함될 수 있어 개인 선호도와 구분합니다.</small>
    <PagedItems items={listRows(report.paid_order_menus)} identity={item => String(item.name)} renderItem={item =>
      <div className="eatlog-ai-read-entry eatlog-ai-compact-entry"><strong>{String(item.name)} · {Number(item.quantity)}개</strong><span>주문 {String(item.order_count)}건</span></div>} />
    </> : <small>개인에게 연결된 메뉴나 단독 결제한 주문의 메뉴 기록이 없습니다.</small>}<small>결제별 환불 후 잔액입니다. 팀 전체 결제나 메뉴별 환불액을 배분하지 않았습니다.</small></section>;
  if (view.kind === 'store_reviews') return <section className="eatlog-ai-read-card"><strong>매장 리뷰</strong>{listRows(report.reviews).length ? <PagedItems items={listRows(report.reviews)} identity={item => String(item.review_ref ?? item.review_id ?? item.created_at)} moreResults={report.more_results === true || report.source_may_be_truncated === true} limitedMessage="추가 리뷰는 리뷰 관리 화면에서 확인해 주세요." renderItem={item => <div className="eatlog-ai-read-entry eatlog-ai-compact-entry"><strong>평점 {String(item.rating)} · {displayStatus(item.status)}</strong><span>{displayCompactDate(item.created_at)}</span></div>} /> : <p>조회된 리뷰가 없어요.</p>}</section>;
  if (view.kind === 'store_complaint_summary') return <section className="eatlog-ai-read-card"><strong>불편 접수 상태</strong><div className="eatlog-ai-facts">{listRows(report.complaint_counts).map((item, i) => <Fact key={i} label={String(item.status)} value={`${item.count}건`} />)}</div>{listRows(report.complaint_counts).length === 0 && <p>접수 기록이 없어요.</p>}</section>;
  if (view.kind === 'store_complaints' || view.kind === 'store_complaint') {
    const items = view.kind === 'store_complaint' ? [object(report.complaint)] : listRows(report.complaints);
    return <section className="eatlog-ai-read-card"><strong>불편 접수 {view.kind === 'store_complaint' ? '상세' : '목록'}</strong>{items.filter(item => item.status).length ? <PagedItems items={items} identity={item => String(item.complaint_ref ?? item.complaint_id ?? item.created_at)} moreResults={report.more_results === true || report.source_may_be_truncated === true} limitedMessage="추가 접수는 문의 관리 화면에서 확인해 주세요." renderItem={item => <div className="eatlog-ai-read-entry eatlog-ai-compact-entry"><strong>{displayStatus(item.status)}</strong><span>{displayCompactDate(item.created_at)}</span></div>} /> : <p>조회된 접수가 없어요.</p>}</section>;
  }
  if (view.kind === 'store_customer_attributed_payments') return <section className="eatlog-ai-read-card"><strong>고객별 명시적 귀속 결제</strong><div className="eatlog-ai-facts"><Fact label="환불 차감 후 귀속액" value={money(report.personal_payment_totals_by_currency)} /></div><small>귀속 기록이 없으면 실제 지출이 0원이라는 뜻이 아닙니다.</small></section>;
  if (view.kind === 'store_customer') {
    const customer = object(view.data);
    return <section className="eatlog-ai-read-card">
      <strong>고객 정보</strong>
      <CrmDisplayName labels={report.display_labels} customer={customer} />
      <ContactPhone row={customer} />
      <div className="eatlog-ai-facts">
        <Fact label="상태" value={displayStatus(customer.status)} />
        <Fact label="방문 기록" value={String(customer.visit_count ?? 0) + '건'} />
      </div>
      <details>
        <summary>방문 이력 보기</summary>
        <PagedItems items={listRows(report.visits)} identity={item => String(item.visit_id ?? item.arrived_at)} moreResults={customer.more_visits === true} limitedMessage="추가 방문 이력은 CRM 화면에서 확인해 주세요." renderItem={item => <div className="eatlog-ai-read-entry eatlog-ai-compact-entry"><strong>{displayCompactDate(item.arrived_at)}</strong><span>{visitChannel(item.entry_channel)} · {displayStatus(item.status)}</span></div>} />
      </details>
      {Boolean(report.visitAnalysis) && <details>
        <summary>방문 분석 보기</summary>
        <VisitFacts report={object(report.visitAnalysis)} />
      </details>}
    </section>;
  }
  if ((view.kind === 'store_menu_settings' || view.kind === 'store_pos_menu') && view.menus) {
    return <section className="eatlog-ai-read-card"><strong>매장 메뉴와 판매 가격</strong>
      <div className="eatlog-ai-facts"><Fact label="판매 중인 메뉴" value={`${view.active_count ?? 0}개`} />
        {typeof view.registered_count === 'number' && <><Fact label="전체 등록 메뉴" value={`${view.registered_count}개`} /><Fact label="판매하지 않는 메뉴" value={`${view.inactive_count ?? 0}개`} /></>}</div>
      {view.menus.length === 0 && <p>조회 조건에 맞는 메뉴가 없어요.</p>}
      <PagedItems items={view.menus as unknown as Record<string, unknown>[]} identity={menu => String(menu.menu_ref ?? `${menu.name}:${menu.price}:${menu.currency}`)} total={view.matched_count} moreResults={view.more_results}
        loadPage={pageFor(view.kind, 'menus', { query: typeof report.page_query === 'string' ? report.page_query : undefined }, 'more_results', 'matched_count')}
        renderItem={menu => <div className="eatlog-ai-read-entry eatlog-ai-compact-entry"><strong>{String(menu.name)}</strong><strong>{displayMoney(menu.price, menu.currency)}</strong><span>{menu.is_active ? '판매 중' : '판매하지 않음'}{menu.description ? ` · ${String(menu.description)}` : ''}</span></div>} />
      {view.kind === 'store_pos_menu' && <small>판매 중인 메뉴만 표시합니다.</small>}
    </section>;
  }
  if (view.kind === 'store_current_policy') {
    if (view.status !== 'ok' || !view.policy) return <section className="eatlog-ai-read-card"><strong>현재 운영 정책</strong><p>현재 적용 중인 정책이 설정되지 않았어요.</p></section>;
    const policy = view.policy;
    const fields: [string, string, string?][] = [
      ['version', '현재 버전'], ['reservation_enabled', '예약 사용'], ['waitlist_enabled', '웨이팅 사용'],
      ['slot_minutes', '예약 간격', '분'], ['occupancy_minutes', '예상 이용시간', '분'],
      ['no_show_grace_minutes', '예약 입장 유예', '분'], ['waitlist_call_grace_minutes', '호출 후 입장 유예', '분'],
      ['confirmation_mode', '예약 확정 방식'], ['booking_unit', '예약 단위'], ['cancellation_rule', '취소 정책'],
    ];
    return <section className="eatlog-ai-read-card"><strong>현재 운영 정책</strong><small>적용 시작: {displayDate(policy.effective_from)}</small><div className="eatlog-ai-facts">{fields.map(([key, label, unit]) => <Fact key={key} label={label} value={policy[key] == null ? '미설정' : typeof policy[key] === 'boolean' ? (policy[key] ? '사용' : '사용 안 함') : `${({ instant: '즉시 확정', table: '테이블 단위' }[String(policy[key]) as 'instant' | 'table'] ?? String(policy[key]))}${unit ?? ''}`} />)}</div><small>기존 예약에는 예약 당시의 정책이 적용될 수 있어요.</small></section>;
  }
  if (view.kind === 'store_layout_overview' && view.tables) {
    return <section className="eatlog-ai-read-card"><strong>등록 테이블과 현재 배치</strong><div className="eatlog-ai-facts"><Fact label="전체 등록" value={`${view.registered_count}개`} /><Fact label="활성 테이블" value={`${view.active_count}개`} /><Fact label="비활성 테이블" value={`${view.inactive_count}개`} /><Fact label="활성 하위 테이블 최대 수용 인원 합" value={`${view.max_capacity_without_parent_duplicates}명`} /></div>
      <small>{view.plan_status === 'current' ? `현재 적용된 배치도 ${view.plan_version}판` : view.plan_status === 'ambiguous' ? '현재 배치도가 중복되어 확인이 필요해요.' : '현재 적용된 배치도가 없어요.'}</small>
      <PagedItems items={view.tables as unknown as Record<string, unknown>[]} identity={table => String(table.table_ref ?? table.name)} total={view.registered_count} moreResults={view.tables_more_results} loadPage={pageFor(view.kind, 'tables', undefined, 'tables_more_results', 'registered_count')}
        renderItem={table => <div className="eatlog-ai-read-entry eatlog-ai-compact-entry"><strong>{String(table.name)}</strong><span>{String(table.min_capacity)}~{String(table.max_capacity)}명 · {table.is_active ? '활성' : '비활성'}</span></div>} />
      {Boolean(view.placements?.length) && <><small>현재 배치</small><PagedItems items={view.placements as unknown as Record<string, unknown>[]} identity={item => String(item.table_ref ?? item.name)} moreResults={view.placements_more_results} loadPage={pageFor(view.kind, 'placements', undefined, 'placements_more_results')}
        renderItem={item => <div className="eatlog-ai-read-entry eatlog-ai-compact-entry">{String(item.name)}</div>} /></>}
    </section>;
  }
  if (view.kind === 'store_current_seats' || view.kind === 'store_pos_tables') {
    const pos = view.kind === 'store_pos_tables';
    if (!pos && (view.status !== 'ok' || !view.counts)) return <section className="eatlog-ai-read-card"><strong>현재 좌석 현황</strong><p>{view.status === 'ambiguous' ? '현재 적용 배치도가 중복되어 좌석 상태를 확인할 수 없어요.' : '현재 적용된 배치도가 없어 좌석 상태를 확인할 수 없어요.'}</p></section>;
    const tables = listRows(report.tables);
    const labels: Record<string, string> = pos
      ? {empty: '빈자리', occupied: '이용 중', held: '호출·입장 대기', reserved: '예약 예정', paid: '결제 완료', unknown: '확인 필요'}
      : { free: '빈자리', occupied: '이용 중', reservation_hold: '예약 배정', waitlist_hold: '웨이팅 배정', restricted: '사용 제한', unknown: '확인 필요' };
    const stateOf = (table: Record<string, unknown>) => {
      const state = String(pos ? table.pos_state : table.state);
      return Object.hasOwn(labels, state) ? state : 'unknown';
    };
    const counts: Record<string, number> = pos ? {} : view.counts ?? {};
    if (pos) for (const table of tables) {
      const state = stateOf(table);
      counts[state] = (counts[state] ?? 0) + 1;
    }
    const total = pos ? tables.length : view.active_placed_count;
    return <section className="eatlog-ai-read-card eatlog-ai-seats">
      <header><strong>{pos ? 'POS 테이블 현황' : '현재 좌석 현황'}</strong><small>{pos ? '답변 당시 조회 기준' : displayCompactDate(view.as_of) + ' 기준'}</small></header>
      {pos && !total && <p>조회된 POS 테이블이 없습니다.</p>}
      {typeof report.waiting_people === 'number' && <div className="eatlog-ai-queue-summary">대기 중 <b>{queueSize('waiting')}</b> · 호출 중 <b>{queueSize('called')}</b></div>}
      <dl>{Object.entries(labels).map(([key, label]) => <div key={key} data-seat={key}>
        <dt>{label}</dt><dd>{counts[key] ?? 0}개</dd>
      </div>)}</dl>
      <SeatLayout total={total} layout={report.seat_layout} tables={tables.map(table => ({
        name: String(pos ? table.label : table.name), state: stateOf(table),
        label: labels[stateOf(table)], capacity: Number(table.max_capacity) || 0,
      }))}>
      <PagedItems pageSize={12} items={tables} identity={table => String(pos ? tables.indexOf(table) : table.table_ref ?? table.name)} total={total} moreResults={view.more_results} loadPage={pos ? undefined : pageFor(view.kind, 'tables', undefined, 'more_results', 'active_placed_count')}
        renderItem={table => {
          const state = stateOf(table);
          return <div className="eatlog-ai-seat-tile" data-seat={state}>
            <strong>{String(pos ? table.label : table.name)}</strong><span>{labels[state]}</span>
            {pos && table.max_capacity != null && <small>{table.min_capacity === table.max_capacity || table.min_capacity == null ? '' : String(table.min_capacity) + '~'}{String(table.max_capacity)}명</small>}
          </div>;
        }} />
      </SeatLayout>
    </section>;
  }
  if (view.kind === 'store_today_operations' && typeof view.reservation_count === 'number') {
    const metrics = [
      { key: 'reservation_count', label: '오늘 예약 기록', unit: '건', category: '예약' },
      { key: 'waiting_teams', label: '대기 중', unit: '팀', category: '웨이팅' },
      { key: 'called_teams', label: '호출 중', unit: '팀', category: '웨이팅' },
      { key: 'guest_count', label: '오늘 방문 인원', unit: '명', category: '방문 관리' },
      { key: 'not_admitted_reservations', label: '미입장 확정 예약', unit: '건', category: '예약' },
      { key: 'visit_count', label: '오늘 방문 건수', unit: '건', category: '방문 관리' },
    ] as const;
    const selected = metrics.filter(metric => !view.display_metrics?.length || view.display_metrics.includes(metric.key));
    const visible = selected.length ? selected : metrics;
    const title = visible.length === 1 && visible[0].key === 'not_admitted_reservations' ? '미입장 예약 현황' : visible.length === 1 ? visible[0].label : visible.every(metric => metric.category === '웨이팅') ? '오늘 웨이팅 현황' : visible.every(metric => metric.category === '방문 관리') ? '오늘 방문 현황' : '오늘 매장 현황';
    return <section className="eatlog-ai-read-card"><strong className="eatlog-ai-card-title"><SuggestionIcon category={visible.length === 6 ? '매장 운영' : visible[0].category} />{title}</strong><small>{view.date ? `${calendarDate(view.date)} 기준` : '오늘 기준'}</small>
      <div className={`eatlog-ai-facts${visible.length === 1 ? ' eatlog-ai-facts-single' : ''}`}>{visible.map(metric => <div className="eatlog-ai-fact" key={metric.key}><span className="eatlog-ai-metric-label"><SuggestionIcon category={metric.category} />{metric.label}</span><strong>{typeof view[metric.key] === 'number' ? `${view[metric.key]}${metric.unit}` : '확인 불가'}</strong></div>)}</div>
      {visible.some(metric => metric.key === 'reservation_count') && <small>예약 기록에는 취소·노쇼가 포함될 수 있습니다. 방문은 실제 입장만 집계합니다.</small>}
    </section>;
  }
  if (view.kind === 'store_visit_comparison' && view.current && view.previous) {
    const { current, previous } = view;
    const max = Math.max(current.guest_count, previous.guest_count, 1);
    return <section className="eatlog-ai-read-card" aria-label="기간별 방문객 비교">
      <strong>최근 {view.period_days}일 방문객 비교</strong>
      <small>오늘 제외 · 완료된 날짜 기준</small>
      {[current, previous].map((period, i) => <div className="eatlog-ai-visit-period" key={period.start}>
        <span>{i === 0 ? '최근 기간' : '이전 기간'} · {calendarDate(period.start)} ~ {calendarDate(period.end_exclusive, true)}</span>
        <div><strong>{period.guest_count.toLocaleString('ko-KR')}명</strong> · 방문 {period.visit_count.toLocaleString('ko-KR')}건</div>
        <div className="eatlog-ai-chart-track" aria-hidden="true"><div style={{ width: `${100 * period.guest_count / max}%` }} /></div>
      </div>)}
      {typeof view.guest_difference === 'number' && <p>{view.guest_difference === 0 ? '이전 기간과 같은 방문 인원' :
        `이전 기간 대비 ${Math.abs(view.guest_difference).toLocaleString('ko-KR')}명 ${view.guest_difference > 0 ? '증가' : '감소'}`}
        {previous.guest_count > 0 && view.guest_change_percent != null && ` (${view.guest_change_percent}%)`}</p>}
    </section>;
  }
  if (view.kind === 'store_visit_summary' && typeof view.visit_count === 'number')
    return <section className="eatlog-ai-read-card"><strong>조회 기간 방문·결제·환불</strong><div className="eatlog-ai-facts"><Fact label="방문 건수" value={`${view.visit_count}건`} /><Fact label="결제액" value={moneyField(view.paid_totals_by_currency, 'paid_amount')} /><Fact label="환불액" value={moneyField(view.paid_totals_by_currency, 'refund_amount')} /><Fact label="기간 순액" value={moneyField(view.paid_totals_by_currency, 'net_amount')} /></div><small>{displayDate(view.start)} ~ {displayDate(view.end)} · 결제일 결제액에서 환불일 환불액을 뺀 가상 POS 기록입니다.</small></section>;
  if (view.kind === 'store_customer_overview' && typeof view.customer_count === 'number')
    return <section className="eatlog-ai-read-card"><strong>고객 현황</strong><div className="eatlog-ai-facts"><Fact label="등록된 매장 고객" value={`${view.customer_count}명`} /></div></section>;
  if (!(view.kind in names) || view.data === undefined) return null;
  const rows = Array.isArray(view.data) ? view.data : [view.data];
  const isWaitlist = view.kind === 'store_waitlist' || view.kind === 'store_waitlist_entry';
  return <section className="eatlog-ai-read-card"><strong>{names[view.kind]}</strong>
    {isWaitlist && view.as_of && <small>{displayDate(view.as_of)} 기준</small>}
    {rows.length === 0 && <p>조회 범위에 해당하는 기록이 없어요.</p>}
    <PagedItems items={rows} identity={(row) => String(row.entry_id ?? row.reservation_id ?? row.visit_id ?? row.customer_ref ?? JSON.stringify(row))}
      moreResults={view.more_results === true || view.source_may_be_truncated === true} limitedMessage="추가 기록은 해당 관리 화면에서 확인해 주세요."
      renderItem={(row) => <div className="eatlog-ai-read-entry eatlog-ai-compact-entry">
        {Object.entries(row).filter(([key]) => key in fieldLabels).map(([key, value]) => <div key={key}><span>{fieldLabels[key]}</span><strong>{key === 'status' ? <StatusBadge value={value} /> : key === 'entry_channel' ? visitChannel(value) : value == null ? (key === 'table_label' ? '미배정' : '—') : key.endsWith('_at') || key.startsWith('scheduled_') ? displayCompactDate(value) : key === 'party_size' ? `${value}명` : key === 'wait_minutes' ? `${value}분` : String(value)}</strong></div>)}
        {(isWaitlist || view.kind === 'store_reservations' || view.kind === 'store_reservation') && <ContactPhone row={row} />}
        {view.kind === 'store_reservations' && selectReservation(row.reservation_id)}
      </div>} />
    {view.scope && <small>{view.scope === 'service_date_from_server_yesterday' ? '어제 이후 접수' : view.scope === 'scheduled_start_from_last_seven_days' ? '최근 7일 이후 예약' : '제한된 조회 목록'}</small>}
  </section>;
}

export function SuggestionIcon({ category }: { category: string }) {
  const paths: Record<string, React.ReactNode> = {
    '음식점 찾기': <><circle cx="10.5" cy="10.5" r="6.5" /><path d="m15.5 15.5 5 5" /></>,
    '예약': <><rect x="3" y="5" width="18" height="16" rx="2" /><path d="M7 3v4m10-4v4M3 10h18m-14 4h4" /></>,
    '웨이팅': <><circle cx="12" cy="12" r="9" /><path d="M12 7v5l3 2" /></>,
    '이용 기록': <><path d="M5 3h14v18l-3-2-4 2-4-2-3 2V3Zm3 5h8m-8 4h8m-8 4h5" /></>,
    '매장 운영': <><path d="M3 9h18l-2-5H5L3 9Zm1 0v11h16V9m-11 11v-7h6v7" /></>,
    '예약·웨이팅': <><rect x="3" y="5" width="17" height="16" rx="2" /><path d="M7 3v4m9-4v4M3 10h17m-9 4v3l2 1" /></>,
    '방문 관리': <><path d="M4 21h16M6 21V3h12v18M10 12h4m-2-2v4m6 0h2" /></>,
    '고객 관리': <><circle cx="9" cy="8" r="3" /><path d="M2 20v-2a7 7 0 0 1 14 0v2m1-15a3 3 0 0 1 0 6m1 3a5 5 0 0 1 4 5v1" /></>,
    '운영 분석': <><path d="M3 21h18M5 17v-5h3v5m3 0V7h3v10m3 0V3h3v14" /></>,
  };
  return <span className="eatlog-ai-example-icon" aria-hidden="true"><svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">{paths[category]}</svg></span>;
}

export function Markdown({ content }: { content: string }) {
  const inline = (value: string) => value.split(/(\*\*[^*\n]+\*\*)/g).map((part, i) => part.startsWith('**') && part.endsWith('**') ? <strong key={i}>{part.slice(2, -2)}</strong> : part);
  const lines = content.split('\n');
  const blocks: React.ReactNode[] = [];
  for (let index = 0; index < lines.length;) {
    if (lines[index].includes('|') && index + 1 < lines.length && /^\s*\|?\s*:?-{3,}/.test(lines[index + 1])) {
      const headers = lines[index].replace(/^\||\|$/g, '').split('|').map(cell => cell.trim());
      const rows: string[][] = [];
      index += 2;
      while (index < lines.length && lines[index].includes('|')) rows.push(lines[index++].replace(/^\||\|$/g, '').split('|').map(cell => cell.trim()));
      blocks.push(<div className="eatlog-ai-table-scroll" key={`table-${index}`}><table><thead><tr>{headers.map((cell, i) => <th key={i}>{inline(cell)}</th>)}</tr></thead><tbody>{rows.map((row, i) => <tr key={i}>{headers.map((_, j) => <td key={j}>{inline(row[j] || '')}</td>)}</tr>)}</tbody></table></div>);
    } else if (/^\s*(?:[-*] |\d+\. )/.test(lines[index])) {
      const ordered = /^\s*\d+\. /.test(lines[index]);
      const items: string[] = [];
      while (index < lines.length && /^\s*(?:[-*] |\d+\. )/.test(lines[index])) items.push(lines[index++].replace(/^\s*(?:[-*] |\d+\. )/, ''));
      const children = items.map((item, i) => <li key={i}>{inline(item)}</li>);
      blocks.push(ordered ? <ol key={index}>{children}</ol> : <ul key={index}>{children}</ul>);
    } else { blocks.push(<React.Fragment key={index}>{inline(lines[index])}{index < lines.length - 1 && <br />}</React.Fragment>); index++; }
  }
  return <>{blocks}</>;
}

type StoreActions = { onNavigate?: (id: string, page: 'detail' | 'reservation') => void; onAsk: (card: StoreCard) => void };

const shortCategory = (category?: string | null) => category?.split('>').map(s => s.trim()).filter(Boolean).at(-1);

export function PlaceDetailContent({place}: {place: StoreCard}) {
  const url = place.place_url;
  const mapUrl = url && /^https?:\/\/place\.map\.kakao\.com\/\d+\/?$/.test(url) ? url.replace(/^http:/, 'https:') : undefined;
  return <>
    <Box className="eatlog-ai-store-image eatlog-ai-store-placeholder" sx={{ mb: 2 }} role="img" aria-label="매장 사진 없음">매장 사진 없음</Box>
    <CustomerStoreHeading name={place.name} address={place.address} />
    {place.category && <Typography>{shortCategory(place.category)}</Typography>}
    {place.phone && <Typography>전화 {place.phone}</Typography>}
    {place.latitude != null && place.longitude != null && <Typography variant="body2">위도 {place.latitude} · 경도 {place.longitude}</Typography>}
    <Typography variant="caption">{mapUrl ? <a href={mapUrl} target="_blank" rel="noopener noreferrer">카카오맵에서 위치 보기</a> : '카카오맵'}</Typography>
    <Stack direction="row" spacing={1} sx={{ my: 2 }}><Button disabled variant="contained">예약하기</Button><Button disabled>웨이팅 신청</Button></Stack>
  </>;
}

type PlaceLookup = { query?: string; regions?: string[]; categories?: string[] };
const placeKey = (text: string) => text.normalize('NFKC').toLowerCase().replace(/\s+/g, '');

export function matchesPlace(card: StoreCard, lookup: PlaceLookup) {
  const categories = (card.category ?? '').split('>').map(placeKey);
  const address = placeKey(card.address);
  const regions = lookup.regions ?? [];
  const kinds = lookup.categories ?? [];
  if (!regions.every(region => region.endsWith('역')
    ? card.address.split(/[^가-힣a-zA-Z0-9]+/).includes(region)
    : address.includes(placeKey(region)))) return false;
  if (!kinds.every(kind => categories.includes(placeKey(kind)))) return false;
  return (lookup.query ?? '').split(/\s+/).every(term =>
    regions.includes(term) || kinds.includes(term) ||
    (term.endsWith('역') ? card.address.split(/[^가-힣a-zA-Z0-9]+/).includes(term)
      : [card.name, card.address, ...categories].some(field => placeKey(field).includes(placeKey(term)))));
}

export function StoreResults({ local, lookup, legacy, limited, ...actions }: StoreActions & {
  local: StoreCard[]; lookup?: PlaceLookup; legacy: StoreCard[]; limited: boolean;
}) {
  const query = local.length < 5 ? lookup?.query : undefined;
  const [external, setExternal] = React.useState<StoreCard[]>(legacy);
  const [limit, setLimit] = React.useState(5);
  const [page, setPage] = React.useState<number | null>(query ? 1 : null);
  const [requested, setRequested] = React.useState(query ? 1 : 0);
  const [loading, setLoading] = React.useState(Boolean(query));
  const [error, setError] = React.useState(false);
  const [retry, setRetry] = React.useState(0);
  const detailKey = React.useId();
  const [place, setPlace] = React.useState<StoreCard | null>(null);
  const selected = React.useRef<StoreCard | null>(null);
  React.useEffect(() => {
    const restore = () => setPlace(window.history.state?.aiPlaceDetail === detailKey ? selected.current : null);
    window.addEventListener('popstate', restore);
    return () => window.removeEventListener('popstate', restore);
  }, [detailKey]);
  function openPlace(item: StoreCard) {
    selected.current = item;
    window.history.pushState({ ...window.history.state, aiPlaceDetail: detailKey }, '');
    setPlace(item);
  }
  React.useEffect(() => {
    if (!query || !requested) return;
    const controller = new AbortController();
    async function fetchPage() {
      try {
        const params = new URLSearchParams({ q: query!, page: String(requested), size: '10' });
        const response = await fetch('/api/customer/places/search?' + params, { signal: controller.signal, cache: 'no-store' });
        if (!response.ok) throw new Error();
        const body = await response.json() as { items: StoreCard[]; next_page: number | null; external_error?: string };
        if (body.external_error) throw new Error();
        if (!controller.signal.aborted) {
          setExternal(prev => [...prev, ...body.items.filter(item => item.source === 'kakao')]);
          setPage(body.next_page);
        }
      } catch {
        if (!controller.signal.aborted) setError(true);
      } finally { if (!controller.signal.aborted) setLoading(false); }
    }
    void fetchPage();
    return () => controller.abort();
  }, [query, requested, retry]);
  const knownIds = new Set<string>();
  const keyOf = (item: StoreCard) => JSON.stringify([placeKey(item.name), placeKey(item.address)]);
  const knownPlaces = new Set(local.map(keyOf));
  const rows = [...local, ...external.filter(item => !lookup || matchesPlace(item, lookup))].filter(item => {
    const id = (item.source ?? 'eatlog') + ':' + item.id;
    if (knownIds.has(id) || (item.source === 'kakao' && knownPlaces.has(keyOf(item)))) return false;
    knownPlaces.add(keyOf(item));
    knownIds.add(id);
    return true;
  });
  const shown = Math.min(limit, rows.length);
  function more() {
    if (page && limit + 5 > rows.length) { setLoading(true); setRequested(page); }
    setLimit(limit + 5);
  }
  return <section className="eatlog-ai-paged-list eatlog-ai-store-results"><strong>매장 검색 결과</strong>
    {rows.slice(0, shown).map(card => <StoreCardView key={(card.source ?? 'eatlog') + card.id} card={card} onPlaceDetail={openPlace} {...actions} />)}
    {lookup?.regions?.some(region => region.endsWith('역')) && <small>주소에 역명이 확인되는 매장만 표시합니다. 실제 거리는 확인되지 않았습니다.</small>}
    {loading && <small>카카오맵에서 추가 매장을 찾고 있어요.</small>}
    {error && <small>지도 검색 결과를 불러오지 못했습니다. <button type="button" onClick={() => { setError(false); setLoading(true); setRetry(value => value + 1); }}>다시 시도</button></small>}
    {!loading && !error && !rows.length && <small>조건에 맞는 매장이 없습니다.</small>}
    {(rows.length > 5 || limited || page !== null || error || limit > 5) && <div className="eatlog-ai-list-footer"><small>{(rows.length > 5 || limited || page !== null || Boolean(error)) && `조회된 ${rows.length}건 중 ${shown}건 표시`}{limited && ' · 등록 매장 최대 20곳'}</small><div>
      {(shown < rows.length || (page !== null && !error)) && <button type="button" disabled={loading} onClick={more}>더 보기</button>}
      {limit > 5 && <button type="button" className="eatlog-ai-collapse" onClick={() => setLimit(5)}>접기</button>}
    </div></div>}
    {place && <Dialog open fullWidth maxWidth="sm" aria-labelledby={detailKey} onClose={() => window.history.back()}>
      <DialogTitle id={detailKey}>매장 상세</DialogTitle>
      <DialogContent><PlaceDetailContent place={place} /><Button onClick={() => window.history.back()}>검색 결과로 돌아가기</Button></DialogContent>
    </Dialog>}
  </section>;
}

export function StoreCardView({ card, onNavigate, onAsk, onPlaceDetail }: StoreActions & { card: StoreCard; onPlaceDetail: (item: StoreCard) => void }) {
  const image = card.image_url?.startsWith('/customer/') ? `/api${card.image_url}` : null;
  const [failedImage, setFailedImage] = React.useState<string | null>(null);
  const kakao = card.source === 'kakao';
  const bookable = !kakao && card.booking_supported === true;
  return <article className="eatlog-ai-store-card">
    {image && image !== failedImage ? <img className="eatlog-ai-store-image" src={image} loading="lazy" decoding="async" onError={() => setFailedImage(image)} alt={`${card.name} 매장 사진`} /> : <div className="eatlog-ai-store-image eatlog-ai-store-placeholder" role="img" aria-label="매장 사진 없음">매장 사진 없음</div>}
    <div className="eatlog-ai-store-details"><strong>{card.name}</strong><span>{kakao ? card.address : card.address?.replace(/ +\((?:테스트 주소|가상 매장)\)\s*$/, '')}</span>{card.category && <small>{shortCategory(card.category)}</small>}<small>{kakao ? '카카오맵 · 외부 매장' : 'EatLog 등록 매장'}</small>{card.menu?.length > 0 && <div className="eatlog-ai-store-menu">{card.menu.slice(0, 2).map((item, i) => <span key={i}>{item.is_representative && '대표 · '}{item.is_best && 'BEST · '}{item.name}{item.price && item.currency ? ` · ${displayMoney(item.price, item.currency)}` : ''}</span>)}</div>}</div>
    <div className="eatlog-ai-store-actions"><button type="button" onClick={() => kakao ? onPlaceDetail(card) : onNavigate?.(card.id, 'detail')}>상세보기</button><button type="button" disabled={!bookable} title={bookable ? undefined : '예약 연동을 지원하지 않습니다'} onClick={() => bookable && onNavigate?.(card.id, 'reservation')}>{kakao ? '예약하기' : '직접 예약하기'}</button></div>
    {bookable && <button type="button" className="eatlog-ai-store-ask" onClick={() => onAsk(card)}><img src="/images/eatlog-ai-avatar.png" alt="" width="17" height="17" /> AI에게 예약 요청하기</button>}
  </article>;
}

const historyTitle = (value: string | null | undefined) => {
  const safe = (value ?? '').replace(/\b[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}\b/g, '이메일')
    .replace(/\b01[016789][\s.-]?\d{3,4}[\s.-]?\d{4}\b/g, '연락처')
    .replace(/\b[0-9a-f]{8}-[0-9a-f-]{27,}\b/gi, '식별자')
    .replace(/[가-힣]{2,5}\s*고객(?:님)?/g, '고객')
    .replace(/\s+/g, ' ').trim();
  return safe ? `${Array.from(safe).slice(0, 32).join('')}${Array.from(safe).length > 32 ? '…' : ''}` : '새 대화';
};
const historyDay = (value: string) => new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Seoul', year: 'numeric', month: '2-digit', day: '2-digit' }).format(new Date(value));
const historyDate = (value: string) => new Intl.DateTimeFormat('ko-KR', { timeZone: 'Asia/Seoul', year: 'numeric', month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit' }).format(new Date(value));

function clearMenuPress(event: React.PointerEvent<HTMLDivElement>) {
  event.currentTarget.querySelector('[data-touch-pressed]')?.removeAttribute('data-touch-pressed');
}

export function AiNewConversationMenu({ onConfirm, onLoad, onDeleteCurrent, accountId, storeId = null, mode = 'customer', currentSessionId, currentSessionMessageCount = 0, currentSessionTitle, currentSessionBusy = false }: { onConfirm: () => void; onLoad?: (id: string) => void; onDeleteCurrent?: (id: string) => Promise<void>; accountId?: string; storeId?: string | null; mode?: 'customer' | 'merchant'; currentSessionId?: string | null; currentSessionMessageCount?: number; currentSessionTitle?: string | null; currentSessionBusy?: boolean }) {
  const [open, setOpen] = React.useState(false);
  const menuRoot = React.useRef<HTMLDivElement>(null);
  React.useEffect(() => {
    if (!open) return;
    const outside = (event: Event) => {
      if (menuRoot.current && !event.composedPath().includes(menuRoot.current)) setOpen(false);
    };
    const escape = (event: KeyboardEvent) => {
      if (event.key !== 'Escape') return;
      event.preventDefault();
      setOpen(false);
      menuRoot.current?.querySelector('button')?.focus();
    };
    document.addEventListener('pointerdown', outside, true);
    document.addEventListener('click', outside, true);
    document.addEventListener('keydown', escape);
    return () => {
      document.removeEventListener('pointerdown', outside, true);
      document.removeEventListener('click', outside, true);
      document.removeEventListener('keydown', escape);
    };
  }, [mode, open]);
  const [confirm, setConfirm] = React.useState(false);
  const [historyOpen, setHistoryOpen] = React.useState(false);
  const [sessions, setSessions] = React.useState<AiSession[]>([]);
  const [titles, setTitles] = React.useState<Record<string, string>>({});
  const [historyError, setHistoryError] = React.useState(false);
  const [deleteTarget, setDeleteTarget] = React.useState<{ id: string; title: string } | null>(null);
  const [deleteBusy, setDeleteBusy] = React.useState(false);
  const [deleteError, setDeleteError] = React.useState('');
  const scope = `${accountId ?? ''}:${mode}:${storeId ?? ''}`;
  const scopeRef = React.useRef(scope);
  scopeRef.current = scope;
  const historyRequest = React.useRef(0);
  const historyController = React.useRef<AbortController | null>(null);
  const refreshHistory = React.useCallback(() => {
    if (mode !== 'customer') return;
    historyController.current?.abort();
    const request = ++historyRequest.current;
    if (!accountId) { setSessions([]); return; }
    const requestedScope = `${accountId}:${mode}:${storeId ?? ''}`;
    const controller = new AbortController();
    historyController.current = controller;
    setHistoryError(false);
    void listAiSessions(controller.signal).then(rows => { if (historyRequest.current === request && scopeRef.current === requestedScope) setSessions(rows.filter(row => row.mode === mode && row.store_id === storeId)); })
      .catch(() => { if (!controller.signal.aborted && historyRequest.current === request && scopeRef.current === requestedScope) setHistoryError(true); });
  }, [accountId, mode, storeId]);
  React.useEffect(() => { refreshHistory(); }, [refreshHistory]);
  React.useEffect(() => () => historyController.current?.abort(), []);
  const sessionVersion = `${currentSessionId ?? ''}:${currentSessionMessageCount}`;
  const previousSessionVersion = React.useRef(sessionVersion);
  React.useEffect(() => {
    if (mode === 'customer' && previousSessionVersion.current !== sessionVersion) {
      previousSessionVersion.current = sessionVersion;
      refreshHistory();
    }
  }, [mode, refreshHistory, sessionVersion]);
  React.useEffect(() => {
    if (mode !== 'customer' || !historyOpen || !accountId) return;
    const controller = new AbortController();
    const requestedScope = scope;
    const unresolved = sessions.filter(item => !item.title && titles[item.id] === undefined);
    void (async () => {
      for (const item of unresolved) {
        if (controller.signal.aborted || scopeRef.current !== requestedScope) return;
        try {
          const history = await listAiMessages(item.id, controller.signal);
          if (controller.signal.aborted || scopeRef.current !== requestedScope) return;
          if (history.session.id !== item.id || history.session.mode !== 'customer' || history.session.store_id !== null) continue;
          const first = history.messages.find(message => message.role === 'user');
          setTitles(current => ({ ...current, [item.id]: historyTitle(first?.content) }));
        } catch { if (!controller.signal.aborted) setTitles(current => ({ ...current, [item.id]: '대화' })); }
      }
    })();
    return () => controller.abort();
  }, [accountId, historyOpen, mode, scope, sessions]);
  const titleFor = (item: AiSession) => historyTitle(item.title || titles[item.id]);
  const today = historyDay(new Date().toISOString());
  const yesterday = historyDay(new Date(Date.now() - 86400000).toISOString());
  const deleteCurrent = async () => {
    if (!deleteTarget || !onDeleteCurrent || deleteBusy || currentSessionBusy || currentSessionId !== deleteTarget.id) return;
    setDeleteBusy(true); setDeleteError('');
    try { await onDeleteCurrent(deleteTarget.id); setDeleteTarget(null); setOpen(false); setHistoryOpen(false); refreshHistory(); }
    catch (error) { setDeleteError(error instanceof Error ? error.message : '대화를 삭제하지 못했습니다. 다시 시도해 주세요.'); }
    finally { setDeleteBusy(false); }
  };
  const dialog = <div className={`eatlog-ai-dialog-backdrop${mode === 'merchant' ? ' eatlog-ai-merchant-dialog-backdrop' : ''}`} role="presentation"><div className="eatlog-ai-dialog" role="dialog" aria-modal="true" aria-labelledby="eatlog-ai-new-title"><h2 id="eatlog-ai-new-title">새 대화를 시작할까요?</h2><p>기존 대화는 서버에 보관됩니다. 새 대화에서는 이전 문맥을 사용하지 않아요.</p><div><button type="button" onClick={() => setConfirm(false)}>취소</button><button type="button" onClick={() => { setConfirm(false); onConfirm(); }}>새 대화 시작</button></div></div></div>;
  return <div ref={menuRoot} className={`eatlog-ai-header-menu eatlog-ai-header-menu-${mode}`}><button type="button" aria-label="AI 대화 메뉴" aria-expanded={open} aria-haspopup="menu" onClick={() => { if (!open && mode === 'customer') refreshHistory(); setHistoryOpen(false); setOpen(value => !value); }}><svg width="24" height="24" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><circle cx="6" cy="12" r="2" /><circle cx="12" cy="12" r="2" /><circle cx="18" cy="12" r="2" /></svg></button>
    {(open || mode === 'merchant') && <div hidden={!open} className={open ? "eatlog-ai-menu-popover" : undefined} role={open ? "menu" : undefined}
      onPointerDown={event => {
        if (mode !== 'merchant' || event.pointerType !== 'touch') return;
        const row = (event.target as Element).closest('button:enabled');
        if (row) row.setAttribute('data-touch-pressed', '');
      }}
      onPointerUp={clearMenuPress} onPointerCancel={clearMenuPress} onPointerLeave={clearMenuPress}>
      <button type="button" role="menuitem" className="eatlog-ai-menu-delete" disabled={!currentSessionId || currentSessionBusy || deleteBusy || !onDeleteCurrent} onClick={() => { if (!currentSessionId) return; const target = sessions.find(item => item.id === currentSessionId); setDeleteError(''); setDeleteTarget({ id: currentSessionId, title: target?.title ? titleFor(target) : historyTitle(currentSessionTitle || titles[currentSessionId]) }); setOpen(false); }}><SvgIcon sx={{ fontSize: 19 }} viewBox="0 0 24 24"><path d="M6 7h12l-1 14H7L6 7Zm3-4h6l1 2h4v2H4V5h4l1-2Zm1 6v9h2V9h-2Zm4 0v9h2V9h-2Z" /></SvgIcon><span>현재 대화 삭제</span></button>
      <button type="button" role="menuitem" disabled={currentSessionBusy} onClick={() => { setOpen(false); setConfirm(true); }}><SvgIcon sx={{ fontSize: 19 }} viewBox="0 0 24 24"><path d="M3 5a2 2 0 0 1 2-2h10v2H5v14h14v-9h2v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5Zm14.7-2.7 4 4-9.8 9.8-4.5.5.5-4.5 9.8-9.8Z" /></SvgIcon><span>새 대화 시작</span></button>
      {mode === 'merchant' && <>
        <ReportFileMenu floating key={currentSessionId} sessionId={currentSessionId} storeId={storeId} menuOpen={open} />
      </>}
      {mode === 'customer' && <button type="button" role="menuitem" aria-expanded={historyOpen} onClick={() => { refreshHistory(); setHistoryOpen(value => !value); }}><SvgIcon sx={{ fontSize: 19 }} viewBox="0 0 24 24"><path d="M12 4a8 8 0 1 1-7.75 10H2.2A10 10 0 1 0 4.1 6.1L2 4v6h6L5.5 7.5A8 8 0 0 1 12 4Zm-1 3h2v5l3.5 2.1-1 1.7-4.5-2.7V7Z" /></SvgIcon><span>대화 기록</span><small>{sessions.length}건</small></button>}
      {mode === 'customer' && historyOpen && <div className="eatlog-ai-menu-history" tabIndex={0} role="group" aria-label="대화 기록">{historyError ? <span>기록을 불러오지 못했어요.</span> : sessions.length ? sessions.map((item, index) => {
        const day = historyDay(item.created_at);
        return <React.Fragment key={item.id}>{(index === 0 || historyDay(sessions[index - 1].created_at) !== day) && <span className="eatlog-ai-history-day">{day === today ? '오늘' : day === yesterday ? '어제' : day}</span>}
          <button type="button" className="eatlog-ai-history-entry" aria-current={currentSessionId === item.id ? 'true' : undefined} onClick={() => { onLoad?.(item.id); setOpen(false); setHistoryOpen(false); }}><strong>{titleFor(item)}</strong><small>{historyDate(item.created_at)}</small></button></React.Fragment>;
      }) : <span>저장된 대화가 없습니다.</span>}</div>}
    </div>}
    {confirm && (mode === 'merchant' ? createPortal(dialog, document.body) : dialog)}
    {deleteTarget && <div className="eatlog-ai-dialog-backdrop" role="presentation"><div className="eatlog-ai-dialog eatlog-ai-delete-dialog" role="dialog" aria-modal="true" aria-labelledby="eatlog-ai-delete-title"><h2 id="eatlog-ai-delete-title">현재 대화를 삭제할까요?</h2><p className="eatlog-ai-delete-target">{deleteTarget.title}</p><p>삭제한 대화는 복원할 수 없습니다.</p>{deleteError && <p role="alert" className="eatlog-ai-delete-error">{deleteError}</p>}<div><button type="button" disabled={deleteBusy} onClick={() => { setDeleteTarget(null); setDeleteError(''); }}>취소</button><button type="button" disabled={deleteBusy || currentSessionBusy || currentSessionId !== deleteTarget.id} onClick={() => void deleteCurrent()}>{deleteBusy ? '삭제 중…' : '삭제'}</button></div></div></div>}
  </div>;
}

export const previewActions: Record<string, { label: string; mode: AiMode; category: string }> = {
  read_notification: { label: '알림 읽음 처리', mode: 'customer', category: '알림' },
  submit_inquiry: { label: '매장 문의 등록', mode: 'customer', category: '문의' },
  edit_review: { label: '리뷰 수정', mode: 'customer', category: '리뷰' },
  delete_review: { label: '리뷰 삭제', mode: 'customer', category: '리뷰' },
  create_review: { label:'리뷰 등록',mode:'customer',category:'리뷰' },
  create_phone_reservation: { label:'전화 예약 등록',mode:'merchant',category:'예약' },
  create_reservation: { label: '예약 생성', mode: 'customer', category: '예약' },
  change_reservation: { label: '예약 변경', mode: 'customer', category: '예약' },
  cancel_reservation: { label: '예약 취소', mode: 'customer', category: '예약' },
  submit_waitlist: { label: '웨이팅 신청', mode: 'customer', category: '웨이팅' },
  cancel_waitlist: { label: '웨이팅 취소', mode: 'customer', category: '웨이팅' },
  add_store_message: {label:'문의 답변·내부 메모',mode:'merchant',category:'문의'},
  resolve_complaint: {label:'문의 처리 완료',mode:'merchant',category:'문의'},
  create_reply: {label:'리뷰 답변 등록',mode:'merchant',category:'리뷰'},
  edit_reply: {label:'리뷰 답변 수정',mode:'merchant',category:'리뷰'},
  delete_reply: {label:'리뷰 답변 삭제',mode:'merchant',category:'리뷰'},
  create_note: {label:'고객 메모 등록',mode:'merchant',category:'고객 관리'},
  update_note: {label:'고객 메모 수정',mode:'merchant',category:'고객 관리'},
  seat_walk_in: {label:'현장 고객 입장',mode:'merchant',category:'방문 관리'},
  create_order: {label:'주문 등록',mode:'merchant',category:'주문 관리'},
  update_order: {label:'주문 변경',mode:'merchant',category:'주문 관리'},
  append_order_items: {label:'주문 추가',mode:'merchant',category:'주문 관리'},
  cancel_order: {label:'주문 취소',mode:'merchant',category:'주문 관리'},
  depart_visit: {label:'방문 완료',mode:'merchant',category:'방문 관리'},
  create_walk_in_waitlist: {label:'현장 웨이팅 등록',mode:'merchant',category:'웨이팅'},
  edit_waitlist_entry: {label:'웨이팅 정보 변경',mode:'merchant',category:'웨이팅'},
  change_unpaid_line: {label:'미결제 주문 항목 변경',mode:'merchant',category:'주문'},
  register_pos_arrival: {label:'현장 접수 등록',mode:'merchant',category:'매장 업무'},
  call_reservation: {label:'예약 고객 호출',mode:'merchant',category:'예약'},
  call_pos_arrival: {label:'현장 접수 호출',mode:'merchant',category:'매장 업무'},
  expire_pos_arrival: {label:'현장 호출 만료',mode:'merchant',category:'매장 업무'},
  admit_pos_arrival: {label:'현장 접수 입장',mode:'merchant',category:'매장 업무'},
  create_campaign: {label:'캠페인 생성',mode:'merchant',category:'매장 업무'},
  create_folder: {label:'폴더 생성',mode:'merchant',category:'매장 업무'},
  rename_folder: {label:'폴더 이름 변경',mode:'merchant',category:'매장 업무'},
  delete_folder: {label:'폴더 삭제',mode:'merchant',category:'매장 업무'},
  rename_record: {label:'대화 제목 변경',mode:'merchant',category:'매장 업무'},
  put_category: {label:'대화 폴더 지정',mode:'merchant',category:'매장 업무'},
  remove_category: {label:'대화 분류 해제',mode:'merchant',category:'매장 업무'},
  revoke_staff_invitation: {label:'직원 초대 철회',mode:'merchant',category:'직원 관리'},
  mark_review_read: {label:'리뷰 읽음 처리',mode:'merchant',category:'리뷰'},
  mark_complaint_read: {label:'문의 읽음 처리',mode:'merchant',category:'문의'},
  expire_waitlist_call: {label:'호출 유예 만료',mode:'merchant',category:'웨이팅'},
  expire_reservation_grace: {label:'예약 유예 만료',mode:'merchant',category:'예약'},
  update_settings: {label:'매장 기본 정보 변경',mode:'merchant',category:'매장 설정'},
  create_menu_item: {label:'메뉴 등록',mode:'merchant',category:'매장 설정'},
  delete_menu_item: {label:'메뉴 삭제',mode:'merchant',category:'매장 설정'},
  update_menu_item: {label:'메뉴 수정',mode:'merchant',category:'매장 설정'},
  create_table: {label:'테이블 등록',mode:'merchant',category:'매장 설정'},
  update_table: {label:'테이블 변경',mode:'merchant',category:'매장 설정'},
  publish_policy: {label:'운영 정책 변경',mode:'merchant',category:'매장 설정'},
  replace_weekly_hours: {label:'주간 영업시간 변경',mode:'merchant',category:'매장 설정'},
  put_exception: {label:'예외 영업일 설정',mode:'merchant',category:'매장 설정'},
  delete_exception: {label:'예외 영업일 삭제',mode:'merchant',category:'매장 설정'},
  staff_cancel_reservation: {label:'예약 취소', mode:'merchant', category:'예약'},
  staff_cancel_waitlist: {label:'웨이팅 취소', mode:'merchant', category:'웨이팅'},
  call_waitlist: { label: '웨이팅 호출', mode: 'merchant', category: '웨이팅' },
  recall_waitlist: { label: '웨이팅 재호출', mode: 'merchant', category: '웨이팅' },
  admit_waitlist: { label: '웨이팅 입장', mode: 'merchant', category: '방문 관리' },
  admit_reservation: { label: '예약 입장', mode: 'merchant', category: '방문 관리' },
};
const previewFields: Record<string, string> = {
  folder_label:'폴더',folder_modified:'폴더 수정일',receipt_number:'접수 번호',table_ref:'테이블 번호 끝자리',called_until:'호출 유효 시각',
  role_label:'직원 역할', created_at:'등록 시각', invitation_expires_at:'초대 만료', target_ref:'대상 번호 끝자리', state_label:'처리 상태',
  effective_from:'정책 적용 시작',change_value:'주문 금액',contact_label:'신청자',visibility_label:'공개 범위',target_name:'변경 대상', name:'이름', address:'주소', timezone:'시간대', description:'설명', current_price:'가격', currency:'통화', label:'테이블명', min_capacity:'최소 인원', max_capacity:'최대 인원', is_active:'사용 여부',
  reservation_enabled:'예약 사용', waitlist_enabled:'웨이팅 사용', slot_minutes:'예약 간격(분)', occupancy_minutes:'이용 시간(분)', no_show_grace_minutes:'예약 유예(분)', waitlist_call_grace_minutes:'호출 유예(분)', periods:'영업 구간', is_closed:'휴무 여부', starts_at:'시작 시각', ends_at:'종료 시각', note:'안내',
  coupon_name:'쿠폰명',discount_amount:'할인 금액',minimum_payment_amount:'최소 결제액',
  evidence_label:'증빙 사진', reason: '사유', rating: '평점', subject: '제목', body: '내용', store_name: '매장', customer_name: '예약·신청자', party_size: '인원', scheduled_start: '예약 시각',
  scheduled_end: '종료 예정', service_date: '이용일', queue_number: '대기 번호', table_label: '테이블',
  status: '상태', registered_at: '신청 시각', called_at: '호출 시각', call_expires_at: '호출 만료 시각', call_grace_minutes: '호출 유예시간',
};
const statusLabels = waitlistStatuses;
function previewValue(key: string, value: unknown, timeZone?: string) {
  if (value == null) return key === 'table_label' ? '미배정' : '미정';
  if (typeof value === 'boolean') return value ? '예' : '아니요';
  if (['scheduled_start','scheduled_end','starts_at','ends_at'].includes(key) && String(value).includes('T') && Number.isFinite(Date.parse(String(value)))) {
    const zone = timeZone || 'Asia/Seoul';
    return visitDate(String(value),zone)+' '+visitTime(String(value),zone).replace(' ','\u00a0');
  }
  if (['discount_amount','minimum_payment_amount'].includes(key)) return Number(value).toLocaleString('ko-KR')+'원';
  if ((key === 'starts_at' || key === 'ends_at') && !String(value).includes('T')) return String(value).slice(0,5);
  if (key === 'status') return statusLabels[String(value)] ?? '확인 필요';
  if (key === 'party_size') return `${value}명`;
  if (key === 'call_grace_minutes') return `${value}분`;
  if (key === 'effective_from' || key.endsWith('_at') || key.startsWith('scheduled_')) return displayDate(value, timeZone);
  return typeof value === 'string' || typeof value === 'number' ? String(value) : '확인 불가';
}
export function WritePreviewView({ preview: initial, blocked=false, mode, sessionId, storeId, onDecision, onEdit, onCampaigns, submitDecision = decideAiConfirmation }: { blocked?: boolean; onCampaigns?:()=>void; onEdit?: () => void; submitDecision?: typeof decideAiConfirmation; preview: AiWritePreview; mode: AiMode; sessionId?: string; storeId?: string | null; onDecision?: (card: AiWritePreview) => void }) {
  const [decision, setDecision] = React.useState<AiWritePreview | null>(null);
  const [working, setWorking] = React.useState(false);
  const [message, setMessage] = React.useState('');
  const [expired, setExpired] = React.useState(false);
  const preview = initial.state === 'pending' && decision?.confirmation_id === initial.confirmation_id ? decision ?? initial : initial;
  React.useEffect(() => {
    if (!preview.expires_at || preview.state !== 'pending') return;
    const delay = Date.parse(preview.expires_at) - Date.now();
    setExpired(delay <= 0);
    const timer = window.setTimeout(() => setExpired(true), Math.max(0, delay));
    return () => window.clearTimeout(timer);
  }, [preview.confirmation_id, preview.expires_at, preview.state]);
  const interactive = (mode === 'customer' || !!storeId) && !!sessionId && !!preview.confirmation_id;
  async function choose(value: 'cancel' | 'confirm') {
    if (blocked || !sessionId || !preview.confirmation_id || working) return;
    setWorking(true); setMessage('');
    try {
      const result = await submitDecision(sessionId, preview.confirmation_id, value, storeId);
      setDecision(result);
      await onDecision?.(result);
    }
    catch { setMessage('처리 결과를 확인하지 못했어요. 대화 기록을 다시 열어 결과를 확인해 주세요.'); }
    finally { setWorking(false); }
  }
  const action = previewActions[preview.action];
  if (!action || action.mode !== mode || (!interactive && (preview.execution_available || preview.confirmation_id !== null)) || !preview.after || typeof preview.after !== 'object' || Array.isArray(preview.after)) return null;
  const keys = Object.keys(previewFields).filter(key => (mode === 'customer' || key !== 'customer_name') && (Object.prototype.hasOwnProperty.call(preview.after, key) || Object.prototype.hasOwnProperty.call(preview.before ?? {}, key)));
  return <section className="eatlog-ai-read-card eatlog-ai-write-preview" aria-label={`${action.label} 확인 내용`}>
    <strong className="eatlog-ai-card-title"><SuggestionIcon category={action.category} />{action.label} 확인</strong>
    <small>{interactive ? '최종 확인' : '요청 검토용 · 아직 실행되지 않았어요.'}</small>
    <div className="eatlog-ai-preview-details">{keys.map(key => {
      const previous = preview.before?.[key];
      const next = preview.after?.[key];
      const changed = Boolean(preview.before && Object.prototype.hasOwnProperty.call(preview.before, key) && previous !== next);
      return <div className="eatlog-ai-preview-field" key={key}><span>{previewFields[key]}</span><div>{changed && <small>현재: {previewValue(key, previous, preview.timezone)}</small>}<strong>{changed ? '예정: ' : ''}{previewValue(key, next, preview.timezone)}</strong></div></div>;
    })}</div>
    {interactive ? <div aria-live="polite">
      {preview.state === 'pending' && ['call_waitlist', 'recall_waitlist'].includes(preview.action)
        ? <strong>웨이팅은 자동으로 호출됩니다. 현재 상태는 웨이팅 관리에서 확인해 주세요.</strong>
        : preview.state === 'pending' && !expired && !message ? <div className="eatlog-ai-decision-buttons">
        {onEdit && preview.action==='create_reservation' && <Button variant="outlined" disabled={working || blocked} onClick={onEdit}>정보 수정</Button>}
        <Button variant="outlined" disabled={working || blocked} onClick={() => void choose('cancel')}>요청 철회</Button>
        <Button variant="contained" disabled={working || blocked} onClick={() => void choose('confirm')}>{working ? '처리 중' : preview.action === 'create_reservation' ? '예약 확정' : preview.action === 'create_phone_reservation' ? '예약 등록' : preview.action === 'create_review' ? '리뷰 등록' : action.label + ' 확정'}</Button>
      </div> : <strong>{message || (preview.state === 'completed' ? action.label + ' 완료' : preview.state === 'cancelled' ? '요청을 철회했어요.' : preview.state === 'failed' ? '업무 처리 실패' : preview.state === 'changed' ? '조건이 달라졌어요. 다시 확인해 주세요.' : '승인 시간이 지났어요.')}</strong>}
      {preview.state==='completed' && preview.action==='create_campaign' && onCampaigns && <Button onClick={onCampaigns}>캠페인 관리 열기</Button>}
      {preview.state === 'completed' && typeof preview.receipt?.position === 'number' && <p>대기 순서 {preview.receipt.position}번째</p>}
    </div> : <><p>확인 당시의 정보이며 좌석·상태는 달라질 수 있어요. 실제 처리는 기존 {mode === 'customer' ? '예약·웨이팅' : '매장 관리'} 화면에서 진행해 주세요.</p>
    <button type="button" disabled className="eatlog-ai-preview-disabled">AI 실행 준비 중</button></>}
  </section>;
}
