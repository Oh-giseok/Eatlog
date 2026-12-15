import { useRef, useState } from 'react';
import { Button, Stack, TextField } from '@mui/material';
import { CustomerReviewWriteDialog } from './customer-review-write';
import { ReservationFloorPlan, type Plan } from './reservation-floor-plan';
import type { AiForm, PhoneLookup, SlotList } from './ai-chat-client';

export type FormProps = {onPrepareForm?:(form:AiForm)=>void};
type Visit = {visit_id:string;store_name:string;visited_at:string};

export function ReviewVisits({visits,onPrepareForm,upload,original=""}:FormProps & {
  original?:string;
  visits:Visit[]; upload?:(visitId:string,file:File)=>Promise<string>
}) {
  // Only unambiguous, explicit review fields. Do not turn the whole chat into public review text.
  const stars=[...original.matchAll(/(?:별점|평점|별)\s*([1-5])\s*(?:점|개)?(?![.\d])/g)];
  const quotes=[...original.matchAll(/(?:본문|리뷰|내용)\s*[:：]?\s*["“]([^"”]{1,4000})["”]/g)];
  const [chosen,choose]=useState<Visit|null>(null);
  return <section className="eatlog-ai-read-card"><strong>리뷰를 작성할 수 있는 방문</strong>
    {visits.length===0 && <p>리뷰를 작성할 수 있는 방문이 없습니다.</p>}
    {visits.map(v=><div className="eatlog-ai-read-entry" key={v.visit_id}>
      <strong>{v.store_name}</strong><span>{new Date(v.visited_at).toLocaleString('ko-KR')}</span>
      <Button disabled={!onPrepareForm} onClick={()=>choose(v)}>리뷰 작성</Button></div>)}
    {chosen && onPrepareForm && <CustomerReviewWriteDialog initialRating={stars.length===1?Number(stars[0][1]):0}
      initialBody={quotes.length===1?quotes[0][1]:undefined} visit={{...chosen,id:chosen.visit_id}} upload={upload}
      onClose={()=>choose(null)} onPrepare={evidence=>{
        onPrepareForm({action:'create_review',visit_id:chosen.visit_id,...evidence});choose(null);
      }}/>}
  </section>;
}

export function PhoneBookingForm({storeId,name,lookup,onPrepareForm,fields={},original=''}:FormProps & {fields?:Record<string,unknown>;original?:string;storeId:string;name:string;lookup?:PhoneLookup}) {
  // Keep possible contact information inside the existing private form. Never send it as tool arguments.
  const names = [...original.matchAll(/(?:^|\s)([가-힣]{2,5})\s*(?:고객님?|님)(?=\s|$)/g)];
  const [caller,setCaller]=useState(names.length===1?names[0][1]:'');
  const [phone,setPhone]=useState(''),[date,setDate]=useState(String(fields.service_date??'')),[party,setParty]=useState(String(fields.party_size??'2'));
  const [editing,edit]=useState(false);
  const [preferred,prefer]=useState(String(fields.requested_time??''));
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
        if(preferred){
          const exact=result.slots.filter(s=>s.available_table_count>0 && new Date(s.scheduled_start)
            .toLocaleTimeString('en-GB',{timeZone:result.timezone,hour:'2-digit',minute:'2-digit'})===preferred);
          if(exact.length===1){await load(exact[0].scheduled_start);return;}
          prefer('');setNotice('요청하신 시간은 예약할 수 없어요. 다른 시간을 선택해 주세요.');
        }
        if(!result.slots.some(s=>s.available_table_count>0))setNotice('예약 가능한 시간이 없습니다.');
      } else setNotice('예약 가능한 좌석이 없습니다.');
    } catch {if(id===request.current)setNotice('예약 가능 여부를 확인하지 못했습니다. 다시 조회해 주세요.');}
    finally {if(id===request.current)setBusy(false);}
  }
  return <section className="eatlog-ai-read-card"><strong>전화 예약 접수 · {name}</strong>
    <Stack gap={1} sx={{mt:1}}>
      {!editing && Boolean(caller||fields.service_date||fields.party_size||preferred) && <div>
        {[caller,fields.service_date && date,fields.party_size && party+'명',preferred].filter(Boolean).join(' · ')}
        <Button onClick={()=>{reset();edit(true);prefer('')}}>정보 수정</Button></div>}
      {(editing || names.length!==1) && <TextField size="small" label="신청자 이름" value={caller} onChange={e=>setCaller(e.target.value)} inputProps={{maxLength:120}}/>}
      <TextField size="small" label="확인한 연락처" type="tel" value={phone} onChange={e=>setPhone(e.target.value)} inputProps={{maxLength:40}}/>
      {(editing || !fields.service_date) && <TextField size="small" label="방문 날짜" type="date" InputLabelProps={{shrink:true}} value={date} onChange={e=>{reset();setDate(e.target.value)}}/>}
      {(editing || !fields.party_size) && <TextField size="small" label="방문 인원" type="number" value={party} onChange={e=>{reset();setParty(e.target.value)}}/>}
      <Button variant="outlined" disabled={!lookup||busy||!date||!Number.isSafeInteger(Number(party))||Number(party)<1} onClick={()=>void load()}>예약 가능 시간 조회</Button>
      {slots && (!preferred || !plan) && <label>방문 시간 <select aria-label="방문 시간" value={start} onChange={e=>void load(e.target.value)}><option value="" disabled>시간 선택</option>
        {slots.slots.filter(s=>s.available_table_count>0).map(s=><option key={s.scheduled_start} value={s.scheduled_start}>
          {new Date(s.scheduled_start).toLocaleString('ko-KR',{timeZone:slots.timezone,month:'numeric',day:'numeric',hour:'numeric',minute:'2-digit'})} · {s.available_table_count}개 테이블</option>)}</select></label>}
      {plan && <ReservationFloorPlan plan={plan} tableId={table} setTableId={setTable}/>}
      {notice && <small role="status">{notice}</small>}
      <Button variant="contained" disabled={!onPrepareForm||busy||!table||!caller.trim()||phone.trim().length<5}
        onClick={()=>onPrepareForm?.({action:'create_phone_reservation',store_id:storeId,contact_name:caller.trim(),
          contact_phone:phone.trim(),party_size:Number(party),scheduled_start:start,table_id:table})}>예약 내용 확인</Button>
    </Stack></section>;
}

const campaignLabels = {
  title:'캠페인명', start_date:'시작일', end_date:'종료일 (포함)', name:'쿠폰명',
  minimum_payment_amount:'최소 결제액', discount_amount:'할인 금액'
};
type CampaignKey = keyof typeof campaignLabels;
export function CampaignForm({store,coupon,fields,onPrepareForm}:FormProps & {
  store:string;coupon:boolean;fields:Record<string,unknown>
}) {
  const keys=(Object.keys(campaignLabels) as CampaignKey[]).filter(k=>coupon || ['title','start_date','end_date'].includes(k));
  const [editing,edit]=useState(false);
  const [values,set]=useState<Record<string,unknown>>(fields);
  const value=(k:string)=>String(values[k]??'').trim();
  const valid=keys.every(k=>k.endsWith('_amount') ? /^[1-9]\d*$/.test(value(k)) && Number(value(k))<=2147483647 : !!value(k));
  const error=value('end_date') && value('start_date')>value('end_date') ? '종료일을 확인해 주세요.' :
    coupon && Number(value('discount_amount'))>Number(value('minimum_payment_amount')) ? '할인액을 최소 결제액 이하로 설정하세요.' : '';
  const input=(k:string,label:string,type='text')=><TextField key={k} fullWidth size="small" label={label}
    type={type} InputLabelProps={{shrink:true}} required={k!=='description'} disabled={!onPrepareForm}
    inputProps={{maxLength:k==='description'?2000:120,min:1}} value={String(values[k]??'')}
    onChange={e=>set({...values,[k]:e.target.value})}/>;
  return <section className="eatlog-ai-read-card eatlog-ai-campaign">
    <strong>{coupon?'쿠폰':'캠페인'} 생성 · {store}</strong>
    <Stack spacing={2} sx={{pt:1}}>
      {!editing && keys.some(k=>fields[k]!=null) && <>
        <div>{keys.map(k=>fields[k]!=null && <div key={k} className="eatlog-ai-preview-field">
          <span>{campaignLabels[k]}</span><div><strong>{k.endsWith('_amount')?Number(fields[k]).toLocaleString('ko-KR')+'원':value(k)}</strong></div>
        </div>)}</div>
        <Button variant="outlined" disabled={!onPrepareForm} onClick={()=>edit(true)}>정보 수정</Button>
      </>}
      {keys.map(k=>(editing || fields[k]==null) && input(k,campaignLabels[k]+(k.endsWith('_amount')?' (원)':''),k.endsWith('_date')?'date':k.endsWith('_amount')?'number':'text'))}
      <details><summary>선택 정보</summary><div style={{paddingTop:12}}>{input('description','캠페인 설명')}</div></details>
      {coupon && <small>발급 후 캠페인 기간 안에 사용 가능합니다. 고객 발급과 앱 공개는 별도입니다.</small>}
      {error && <small role="alert">{error}</small>}
      <Button variant="contained" disabled={!valid || !!error || !onPrepareForm} onClick={()=>onPrepareForm?.({
        action:'create_campaign',title:value('title'),description:value('description'),start_date:value('start_date'),end_date:value('end_date'),
        coupon:coupon?{name:value('name'),minimum_payment_amount:Number(value('minimum_payment_amount')),discount_amount:Number(value('discount_amount'))}:undefined
      })}>{coupon?'쿠폰':'캠페인'} 내용 확인</Button>
    </Stack>
  </section>;
}

export function MissingConditions({inputs,fill}:{inputs:unknown;fill:(text:string)=>void}) {
  const [values,set]=useState<Record<number,string>>({});
  if(!Array.isArray(inputs)) return null;
  return <section className="eatlog-ai-read-card"><strong>추가 정보 입력</strong>
    {inputs.map(({label,type},i)=><TextField key={i} fullWidth size="small" type={type} label={label}
      InputLabelProps={{shrink:true}} value={values[i]??''} sx={{mt:1}}
      onChange={e=>set({...values,[i]:e.target.value})}/>)}
    <Button disabled={!inputs.some((_,i)=>values[i]?.trim())} onClick={()=>fill(inputs.flatMap(({label},i)=>
      values[i]?.trim()?[label+' '+values[i].trim()]:[]).join(', '))}>대화 입력창에 넣기</Button>
  </section>;
}
