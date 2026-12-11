import { ReportFileMenu } from '../ai-report-menu';
import React, { useState } from 'react';
import { createRoot } from 'react-dom/client';
import { ThemeProvider } from '@mui/material';
import { customerTheme, crmTheme } from '../theme';
import { ChatMessage, ChatProgress, CustomerReadView, MerchantReadView, StoreResults, WritePreviewView, customerCardTitles, previewActions } from '../ai-chat-parts';
import type { AiReadView, AiWritePreview, StoreCard } from '../ai-chat-client';
import { merchantTitles } from './merchant-card-titles';
import '../ai-chat.css';
import './gallery.css';

type Card = {kind:string; label:string; mode:'customer'|'merchant'; group:string; write:boolean; approval:boolean};
const group = (kind:string) => /wait/.test(kind) ? '웨이팅' : /reserv|booking/.test(kind) ? '예약' : /menu|order|pos|payment|refund/.test(kind) ? '주문·메뉴' : /visit|customer|membership/.test(kind) ? '고객·방문' : /review|complaint/.test(kind) ? '리뷰·문의' : '매장 운영';
export const cards: Card[] = [
  ...Object.entries({...customerCardTitles,reservation_completed:'예약 완료'}).map(([kind,label])=>({kind,label,mode:'customer' as const})),
  ...Object.entries({...merchantTitles,external_references:'참고한 외부 자료',store_phone_booking_form:'전화 예약 접수'}).map(([kind,label])=>({kind,label,mode:'merchant' as const})),
].map(item=>({...item,group:group(item.kind),write:item.kind==="reservation_completed",approval:false}));
cards.push(...Object.entries(previewActions).map(([kind,action])=>({kind,label:action.label,mode:action.mode,group:action.category,write:true,approval:true})));

const date = '2030-12-10', start = date+'T03:00:00Z';
export function fixture(kind:string, count:number, long:boolean):AiReadView {
  if (kind === 'my_review_receipts') return {kind,receipts:Array.from({length:count},(_,i)=>({asset_id:String(i),store_name:'검수 식당',visited_at:start}))} as AiReadView;
  if (kind === 'my_reviewable_visits') return {kind,visits:Array.from({length:count},(_,i)=>({visit_id:String(i),store_name:'검수 식당',visited_at:start}))} as AiReadView;
  if (kind === 'store_phone_booking_form') return {kind,store_id:'fixture-store',store_name:'검수 식당'} as AiReadView;
  if (kind === 'external_references') return {kind,data:Array.from({length:Math.min(count,5)},(_,i)=>({
    url:'https://example.org/articles/'+(i+1),title:(long?'제철 식재료를 활용한 지역 카페 행사 사례 '.repeat(5):'지역 카페 행사 사례 ')+(i+1),
    excerpt:'동네 카페가 제철 메뉴 시식 행사를 열었습니다. '.repeat(long?9:1),...(i%2===0?{published_date:date}:{})}))};
  const name = long ? '겨울 정원에서 준비한 따뜻한 제철 한상 차림' : '정원 한상';
  const rows = Array.from({length:count},(_,i)=>({id:String(i),name:name+' '+(i+1),store_name:name,table_id:String(i),label:String(i),max_capacity:4,min_capacity:1,
    shape_code:'rectangle',rotation:0,x:5+i%4*24,y:5+Math.floor(i/4)*25,width:18,height:18,is_available:i!==1,
    table_label:String(i),party_size:2,queue_number:i+1,service_date:date,registered_at:start,scheduled_start:start,status:'confirmed',price:'12000',currency:'KRW',is_active:true,description:'제철 식재료 한상',available_table_count:2}));
  for (const [index,row] of rows.entries()) {
    Object.assign(row,{entry_id:row.id,reservation_id:row.id,visit_id:row.id,record_id:row.id,customer_ref:row.id,
      customer_label:"검수 고객 "+(index+1),display_name:"검수 고객 "+(index+1),subject:"이용 문의",body:"검수용 본문",
      arrived_at:start,created_at:start,entry_channel:'walk_in',rating:4,review_id:row.id,status_label:'확인됨',
      ordered_at:start,table_ref:row.id,order_item_id:row.id,line_amount:12000,item_id:row.id,
      scheduled_start:new Date(Date.parse(start)+index*900000).toISOString(),
      status:/waiting|waitlist/.test(kind)?"waiting":"confirmed",quantity:index+1,current_price:12000});
  }
  const comparison={start:date,end_exclusive:'2030-12-17',guest_count:count,visit_count:count};
  const result:Record<string,unknown>={kind,status:count?'ok':'no_results',store_id:'fixture-store',store_name:name,timezone:'Asia/Seoul',scheduled_start:start,service_date:date,
    party_size:2,table_label:'0',canvas_width:100,canvas_height:100,date,as_of:start,period_days:7,current:comparison,previous:{...comparison,guest_count:0,visit_count:0},
    guest_difference:count,guest_count:count,visit_count:count,customer_count:count,reservation_count:count,waiting_teams:count,called_teams:0,counts:{},policy:{},
    store:{name,address:'가상 매장 주소'},menus:rows,menu:rows,tables:rows,placements:[],data:rows,reservation_duration_minutes:60,reservation_interval_minutes:15,reservation_grace_minutes:10};
  const lists:Record<string,string>={my_reservations:'reservations',my_visits:'visits',my_waitlist:'entries',my_notifications:'notifications',my_reviews:'reviews',public_store_reviews:'reviews',my_complaint_list:'complaints'};
  if(kind==='reservation_available_times')result.slots=rows;
  if(kind==='search_public_menus_by_price')Object.assign(result,{max_price:15000,currency:'KRW',stores:rows.map(r=>({...r,address:'검수용 주소',menu:[{name,price:12000,currency:'KRW'}]}))});
  if(kind.startsWith('store_')){
    Object.assign(result,{entries:rows,customers:rows,visits:rows,reservations:rows,items:rows,orders:rows,
      candidates:rows,reviews:rows,complaints:rows,menu_items:rows,total_active:count,total:count,registered_count:count,active_count:count,inactive_count:0,
      paid_totals_by_currency:[],refund_totals_by_currency:[],net_totals_by_currency:[],visit_count:count,visitor_count:count,visits_last_30_days:count,
      reservation_total:count,waitlist_total:count,waitlist_count:count,call_sample:0,admitted_sample:0,cancelled_count:0,grace_expired_count:0,no_show_count:0,
      unsettled_count:count,identified_customers:count,returning_customers:0,review_count:count,replied_count:0,unanswered_count:count,
      order:{items:rows,status:'placed',currency:'KRW',net_amount:12000*count},plan_status:'published',plan_version:1,max_capacity_without_parent_duplicates:count*4,
      start_date:date,end_date:date,period_start:start,period_end:'2030-12-17T03:00:00Z',interval_sample:Math.max(0,count-1),
      daily:[{date,visit_count:count,visitor_count:count*2,net_totals_by_currency:[]}],
      display_labels:Object.fromEntries(rows.map(row=>[row.id,row.name]))});
  }
  if(kind==='store_customer')result.data={status:'active',visit_count:count,visits:rows};
  if(lists[kind]) result[lists[kind]]=rows;
  return result as AiReadView;
}
function Gallery(){
 const [mode,M]=useState('전체'),[type,T]=useState('전체'),[query,Q]=useState(''),[category,G]=useState('전체');
 const [kind,K]=useState('reservation_floor_plan'),[width,W]=useState(390),[variant,V]=useState('정상'),[epoch,E]=useState(0),[event,S]=useState('');
 const [reportFailure,setReportFailure]=useState(false);
 const [conversation,setConversation]=useState('현재 카드');
 const matching=cards.filter(c=>(mode==='전체'||c.mode===mode)&&(type==='전체'||c.write===(type==='WRITE'))&&(category==='전체'||category===c.group)&&(c.label+' '+c.kind).toLowerCase().includes(query.toLowerCase()));
 const card=matching.find(c=>c.kind===kind)||matching[0];
 const reset=()=>{V('정상');S('');E(n=>n+1)};
 const states=card?.kind==='external_references'?['자료 1개','자료 3개','자료 5개','발행일 없음','긴 텍스트','중복 URL','유효하지 않은 URL','빈 목록','매장 자료와 함께']:card?.approval?['승인 대기','승인 완료','승인 철회','승인 만료','업무 실패','재승인 필요']:card?.kind==='reservation_completed'?['정상','긴 텍스트']:card?.kind==='reservation_available_times'?['정상','요청 시간 가능','요청 시간 불가','빈 목록','다건']:['정상','빈 목록','다건','긴 텍스트'];
 const value=states.includes(variant)?variant:states[0];
 const choose=(label:string,current:string,items:string[],change:(x:string)=>void)=><label>{label}<select value={current} onChange={e=>{change(e.target.value);reset()}}>{items.map(s=><option key={s} value={s}>{s==='customer'?'고객용':s==='merchant'?'매장용':s}</option>)}</select></label>;
 const data=fixture(card?.kind||'',value==='빈 목록'?0:value==='다건'?9:3,value==='긴 텍스트');
 if(card?.kind==='external_references'){
   data.data=fixture(card.kind,value==='자료 1개'?1:value==='자료 5개'?5:value==='빈 목록'?0:3,value==='긴 텍스트').data;
   if(Array.isArray(data.data)){
     if(value==='발행일 없음') data.data.forEach(row=>delete row.published_date);
     if(value==='중복 URL') data.data.push({...data.data[0]});
     if(value==='유효하지 않은 URL') data.data[0].url='javascript:void(0)';
   }
 }
 if(card?.kind==='reservation_available_times'&&value.startsWith('요청 시간')){
   Object.assign(data,{requested_time:value==='요청 시간 가능'?'12:00':'11:45',requested_available_table_count:value==='요청 시간 가능'?2:0,
     display_variant:value==='요청 시간 가능'?'exact':'alternatives'});
 }
 const field:Record<string,unknown>={store_name:'정원 식당',scheduled_start:start,party_size:2,table_label:'0',queue_number:1,status:'confirmed'};
 let changes:Record<string,unknown>={subject:'검수용 문의',body:'검수용 본문'};
 if(card?.group==='매장 설정'){
   const values:Record<string,[string,unknown,unknown]>={
     update_settings:['address','정원길 1','정원길 2'],publish_policy:['occupancy_minutes',60,90],
     replace_weekly_hours:['periods','월 09:00~20:00','월 10:00~21:00'],put_exception:['is_closed',false,true],
     delete_exception:['is_closed',true,null],create_table:['label',null,'창가'],update_table:['max_capacity',4,6],
     create_menu_item:['name',null,'제철 한상'],update_menu_item:['current_price',10000,12000],delete_menu_item:['name','제철 한상',null]};
   const setting=values[card.kind];
   if(setting){for(const key of Object.keys(field))if(key!=='store_name')delete field[key];
     field[setting[0]]=setting[1];changes={[setting[0]]:setting[2]};}
 }
 if(card?.kind==='create_review') changes={rating:5,body:'잘 먹었습니다.',evidence_label:'영수증 1장 · 현장 사진 1장'};
 if(card?.kind==='create_phone_reservation') changes={contact_label:'테* · 끝 0000'};
 const state=({'승인 완료':'completed','승인 철회':'cancelled','승인 만료':'expired','업무 실패':'failed','재승인 필요':'changed'} as Record<string,AiWritePreview['state']>)[value]||'pending';
 const preview:AiWritePreview={action:card?.kind||'',state,confirmation_id:'fixture-turn',execution_available:state==='pending',before:field,after:{...field,...changes},timezone:'Asia/Seoul'};
 const stores:StoreCard[]=Array.from({length:value==='다건'?9:value==='빈 목록'?0:2},(_,i)=>({id:String(i),name:'정원 식당 '+(i+1),address:'검수용 주소',image_url:null,source:i%2?'kakao':'eatlog',booking_supported:i%2===0,menu:[]}));
 return <ThemeProvider theme={card?.mode==='merchant'?crmTheme:customerTheme}><main className="gallery"><header><h1>AI 카드 갤러리</h1><p>개발 검수 전용 · 합성 데이터</p></header>
 <details><summary>매장 대화 · 보고서 파일 저장</summary>
 <label><input type="checkbox" checked={reportFailure} onChange={e=>setReportFailure(e.target.checked)}/>생성 실패 예시</label>
 <ReportFileMenu sessionId="gallery" storeId="gallery" preview={async format=>{
   await new Promise(resolve=>setTimeout(resolve,650));
   if(reportFailure) throw new Error('fixture');
   const files=import.meta.glob('./report-fixtures/*',{eager:true,query:'?url',import:'default'}) as Record<string,string>;
   const link=document.createElement('a'); link.href=files['./report-fixtures/sample.'+format];
   link.download='EatLog_검수용_방문분석.'+format; link.click();
 }}/></details>
 <div className="filters">{choose('대화',conversation,['현재 카드','복수 카드와 긴 답변','응답 대기'],setConversation)}{choose('대상',mode,['전체','customer','merchant'],M)}{choose('기능',type,['전체','READ','WRITE'],T)}{choose('업무',category,['전체',...new Set(cards.map(c=>c.group))],G)}
 <label>카드 검색<input value={query} onChange={e=>{Q(e.target.value);reset()}}/></label></div>
 <div className="gallery-grid"><nav aria-label="카드 목록">{matching.map(c=><button key={c.kind} aria-current={card===c} onClick={()=>{K(c.kind);reset()}}>{c.label}</button>)}</nav>
 <article>{card?<><div className="filters">{choose('미리보기 너비',String(width),['320','375','390','768','1024','1440'],x=>W(Number(x)))}<label>상태<select value={value} onChange={e=>{V(e.target.value);S('');E(n=>n+1)}}>{states.map(s=><option key={s}>{s}</option>)}</select></label><button onClick={reset}>초기화</button></div>
 <div className="gallery-scroll"><div style={{width}} className="eatlog-ai-chat" data-ai-mode={card.mode}><div className="eatlog-ai-messages"><ChatMessage role="user" content={card.label+' 확인해 주세요.'}/>
 {conversation==='응답 대기'?<ChatProgress progress={[{stage:'started',tool:'',message:'요청을 확인하고 있어요.'}]}/>:<ChatMessage role="assistant" appliedMode={card.mode==='merchant'?'data':undefined} content={conversation==='복수 카드와 긴 답변'?'방문 날짜와 인원을 확인한 뒤 이용할 테이블을 선택해 주세요. 다른 조건을 확인하려면 대화에서 날짜나 인원을 변경할 수 있어요.':card.approval?'처리할 내용을 확인해 주세요.':'조회 결과입니다.'}>
 {card.kind==='external_references'&&value==='매장 자료와 함께'&&<MerchantReadView view={fixture('store_visit_comparison',3,false)}/>}
 <React.Fragment key={card.kind+epoch}>{card.approval?<WritePreviewView preview={preview} mode={card.mode} sessionId="fixture-session" storeId="fixture-store" submitDecision={async(_s,_t,d)=>({...preview,state:d==='confirm'?'completed':'cancelled',execution_available:false})} onDecision={p=>S(p.state==='completed'?'승인 완료':'승인 철회')}/>:
 card.kind==='search_external_places'?<StoreResults local={stores.filter(s=>s.source==='eatlog')} legacy={stores.filter(s=>s.source==='kakao')} limited={false} onNavigate={()=>S('상세보기')} onAsk={()=>S('예약 조건 입력')}/>:
 card.mode==='customer'?<CustomerReadView view={data} receiptPreview="/images/eatlog-ai-avatar.png" upload={async()=>crypto.randomUUID()} onPrepareForm={()=>S('작성 내용 확인')} onSelection={m=>S(m)} onCustomerNavigate={()=>S('화면 이동')} onStoreNavigate={()=>S('매장 상세')}/>:<MerchantReadView view={data} onPrepareForm={()=>S('예약 내용 확인')} lookup={async(_date,_party,time)=>time?
 {canvas_width:100,canvas_height:60,tables:[{table_id:'fixture-table',label:'창가',max_capacity:4,is_available:true,x:10,y:10,width:32,height:24,rotation:0,shape_code:'rectangle'}]}:
 {timezone:'Asia/Seoul',slots:[{scheduled_start:_date+'T03:00:00Z',available_table_count:1}]}} onSelectCustomer={()=>S('고객 선택')} onSelectBooking={()=>S('업무 대상 선택')}/>}</React.Fragment>
 {conversation==='복수 카드와 긴 답변'&&(card.mode==='customer'?<CustomerReadView view={fixture('reservation_available_times',4,false)} onSelection={m=>S(m)}/>:<MerchantReadView view={fixture('store_visit_comparison',3,false)}/>)}
 </ChatMessage>}</div></div></div><output>{event}</output></>:<p>일치하는 카드가 없습니다.</p>}</article></div></main></ThemeProvider>;
}
if (typeof document !== 'undefined') createRoot(document.getElementById('root')!).render(<Gallery/>);
