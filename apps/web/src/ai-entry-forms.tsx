import { useRef, useState } from 'react';
import { Button, Stack, TextField } from '@mui/material';
import { CustomerReviewWriteDialog } from './customer-review-write';
import { ReservationFloorPlan, type Plan } from './reservation-floor-plan';
import type { AiForm, PhoneLookup, SlotList } from './ai-chat-client';

export type FormProps = {onPrepareForm?:(form:AiForm)=>void};
type Visit = {visit_id:string;store_name:string;visited_at:string};

export function ReviewVisits({visits,onPrepareForm,upload}:FormProps & {
  visits:Visit[]; upload?:(visitId:string,file:File)=>Promise<string>
}) {
  const [chosen,choose]=useState<Visit|null>(null);
  return <section className="eatlog-ai-read-card"><strong>리뷰를 작성할 수 있는 방문</strong>
    {visits.length===0 && <p>리뷰를 작성할 수 있는 방문이 없습니다.</p>}
    {visits.map(v=><div className="eatlog-ai-read-entry" key={v.visit_id}>
      <strong>{v.store_name}</strong><span>{new Date(v.visited_at).toLocaleString('ko-KR')}</span>
      <Button disabled={!onPrepareForm} onClick={()=>choose(v)}>리뷰 작성</Button></div>)}
    {chosen && onPrepareForm && <CustomerReviewWriteDialog visit={{...chosen,id:chosen.visit_id}} upload={upload}
      onClose={()=>choose(null)} onPrepare={evidence=>{
        onPrepareForm({action:'create_review',visit_id:chosen.visit_id,...evidence});choose(null);
      }}/>}
  </section>;
}

export function PhoneBookingForm({storeId,name,lookup,onPrepareForm}:FormProps & {storeId:string;name:string;lookup?:PhoneLookup}) {
  const [caller,setCaller]=useState(''),[phone,setPhone]=useState(''),[date,setDate]=useState(''),[party,setParty]=useState('2');
  const [slots,setSlots]=useState<SlotList|null>(null),[start,setStart]=useState(''),[plan,setPlan]=useState<Plan|null>(null),[table,setTable]=useState('');
  const [notice,setNotice]=useState(''),[busy,setBusy]=useState(false);
  const request=useRef(0);
  function reset() {
    request.current++;setBusy(false);setSlots(null);setStart('');setPlan(null);setTable('');setNotice('');
  }
  async function load(time?:string) {
    if(!lookup)return;
    const id=++request.current;
    setBusy(true);setTable('');setPlan(null);setStart(time||'');setNotice('');
    if(!time)setSlots(null);
    try {
      const result=await lookup(date,Number(party),time);
      if(id!==request.current)return;
      if(time && result && 'tables' in result)setPlan(result);
      else if(!time && result && 'slots' in result){
        setSlots(result);
        if(!result.slots.some(s=>s.available_table_count>0))setNotice('예약 가능한 시간이 없습니다.');
      } else setNotice('예약 가능한 좌석이 없습니다.');
    } catch {if(id===request.current)setNotice('예약 가능 여부를 확인하지 못했습니다. 다시 조회해 주세요.');}
    finally {if(id===request.current)setBusy(false);}
  }
  return <section className="eatlog-ai-read-card"><strong>전화 예약 접수 · {name}</strong>
    <Stack gap={1} sx={{mt:1}}>
      <TextField size="small" label="신청자 이름" value={caller} onChange={e=>setCaller(e.target.value)} inputProps={{maxLength:120}}/>
      <TextField size="small" label="확인한 연락처" type="tel" value={phone} onChange={e=>setPhone(e.target.value)} inputProps={{maxLength:40}}/>
      <TextField size="small" label="방문 날짜" type="date" InputLabelProps={{shrink:true}} value={date} onChange={e=>{reset();setDate(e.target.value)}}/>
      <TextField size="small" label="방문 인원" type="number" value={party} onChange={e=>{reset();setParty(e.target.value)}}/>
      <Button variant="outlined" disabled={!lookup||busy||!date||!Number.isSafeInteger(Number(party))||Number(party)<1} onClick={()=>void load()}>예약 가능 시간 조회</Button>
      {slots && <label>방문 시간 <select aria-label="방문 시간" value={start} onChange={e=>void load(e.target.value)}><option value="" disabled>시간 선택</option>
        {slots.slots.filter(s=>s.available_table_count>0).map(s=><option key={s.scheduled_start} value={s.scheduled_start}>
          {new Date(s.scheduled_start).toLocaleString('ko-KR',{timeZone:slots.timezone,month:'numeric',day:'numeric',hour:'numeric',minute:'2-digit'})} · {s.available_table_count}개 테이블</option>)}</select></label>}
      {plan && <ReservationFloorPlan plan={plan} tableId={table} setTableId={setTable}/>}
      {notice && <small role="status">{notice}</small>}
      <Button variant="contained" disabled={!onPrepareForm||busy||!table||!caller.trim()||phone.trim().length<5}
        onClick={()=>onPrepareForm?.({action:'create_phone_reservation',store_id:storeId,contact_name:caller.trim(),
          contact_phone:phone.trim(),party_size:Number(party),scheduled_start:start,table_id:table})}>예약 내용 확인</Button>
    </Stack></section>;
}
