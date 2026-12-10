import {createRequire} from 'node:module';
import {pathToFileURL} from 'node:url';
import {resolve} from 'node:path';
import assert from 'node:assert/strict';
const require = createRequire(resolve('apps/web/package.json'));
const {createServer} = await import(pathToFileURL(require.resolve('vite')).href);
const React = require('react');
const {renderToStaticMarkup} = require('react-dom/server');
const vite = await createServer({root:resolve('apps/web'),optimizeDeps:{noDiscovery:true,include:[]},server:{middlewareMode:true,hmr:false},appType:'custom'});
try {
  const {StoreResults,StoreCardView,PlaceDetailContent,CustomerReadView,MerchantReadView,AnswerAuthor,WritePreviewView}=await vite.ssrLoadModule('/src/ai-chat-parts.tsx');
  const card={name:'합성 매장',address:'합성 주소',id:'1',menu:[],image_url:null,source:'eatlog',booking_supported:true};
  const external={...card,id:'2',source:'kakao',name:'지도 결과',category:'한식',place_url:'http://place.map.kakao.com/2'};
  const render=(component,props)=>renderToStaticMarkup(React.createElement(component,props));
  const floor = render(CustomerReadView,{view:{kind:'reservation_floor_plan',status:'ok',timezone:'UTC',scheduled_start:'2030-12-11T00:15:00Z',party_size:2,tables:[]}});
  assert.match(floor,/12:15/);
  assert.doesNotMatch(floor,/09:15/);
  const booking = {kind:'reservation_available_times',status:'ok',timezone:'UTC',store_name:'시험 매장',party_size:2,
    store_id:'1',service_date:'2030-12-11',requested_time:'12:00',requested_available_table_count:1,
    slots:[{scheduled_start:'2030-12-11T12:00:00Z',available_table_count:1},{scheduled_start:'2030-12-11T13:00:00Z',available_table_count:0}]};
  const conditions = render(CustomerReadView,{view:booking});
  assert.match(conditions,/예약 조건 확인/);
  assert.match(conditions,/좌석 선택하기/);
  assert.doesNotMatch(conditions,/시간 선택/);
  const alternatives = render(CustomerReadView,{view:{...booking,requested_time:'11:30',requested_available_table_count:0}});
  assert.match(alternatives,/예약 불가/);
  assert.match(alternatives,/시간 선택/);
  assert.doesNotMatch(alternatives,/13:00/);
  const map = render(CustomerReadView,{view:{...booking,kind:'reservation_floor_plan',canvas_width:100,canvas_height:90,
    scheduled_start:booking.slots[0].scheduled_start,tables:[{table_id:'available',label:'0',max_capacity:4,is_available:true,x:20,y:10,width:12,height:12,shape_code:'round',rotation:30},
    {table_id:'blocked',label:'창가석',max_capacity:2,is_available:false,x:42,y:10,width:10,height:12,shape_code:'rectangle',rotation:0}]}});
  assert.match(map,/0 테이블, 최대 4명, 예약 가능/);
  assert.match(map,/disabled[^>]+aria-label="창가석 테이블, 최대 2명, 예약 불가"|aria-label="창가석 테이블, 최대 2명, 예약 불가"[^>]+disabled/);
  assert.match(map,/배치도에서 원하는 테이블을 선택해 주세요/);
  assert.match(map,/이 테이블로 예약하기/);
  assert.doesNotMatch(map,/>선택<\/button>/);
  const receipt = render(CustomerReadView,{view:{kind:'reservation_completed',store_name:'시험 매장',table_label:'0',
    party_size:3,scheduled_start:booking.slots[0].scheduled_start,timezone:'UTC'}});
  assert.match(receipt,/내 예약 확인하기/);
  assert.match(receipt,/예약 완료/);
  assert.doesNotMatch(receipt,/예약자명|종료 예정/);
  const confirmation = {action:'create_reservation', confirmation_id:'private-test-turn', execution_available:true, state:'pending',
    timezone:'UTC', after:{store_name:'시연 식당',customer_name:'시험 고객',table_label:'T1',party_size:2,scheduled_start:'2030-12-11T12:00:00Z'}};
  const pending = render(WritePreviewView,{preview:confirmation,mode:'customer',sessionId:'test-session'});
  assert.match(pending,/예약 확정/);
  assert.match(pending,/요청 철회/);
  assert.doesNotMatch(pending,/private-test-turn/);
  const done = render(WritePreviewView,{preview:{...confirmation,state:'completed',execution_available:false},mode:'customer',sessionId:'test-session'});
  assert.match(done,/예약 생성 완료/);
  assert.doesNotMatch(done,/예약 확정/);
  assert.equal(render(WritePreviewView,{preview:confirmation,mode:'merchant',sessionId:'test-session'}),'');
  for (const [mode, label] of Object.entries({data:'데이터',analysis:'분석',strategy:'전략',creative:'창의'}))
    assert.ok(render(AnswerAuthor,{mode}).includes(label+' 모드'));
  for (const mode of [undefined, null, 'auto', 'unknown']) assert.doesNotMatch(render(AnswerAuthor,{mode}), /모드/);
  const compare=render(MerchantReadView,{view:{kind:'store_visit_comparison',period_days:7,
    previous:{start:'2024-12-25',end_exclusive:'2025-01-01',guest_count:0,visit_count:0},
    current:{start:'2025-01-01',end_exclusive:'2025-01-08',guest_count:4,visit_count:2},guest_difference:4}});
  assert.match(compare,/12월 31일/);assert.match(compare,/width:0%/);assert.match(compare,/4명 증가/);
  assert.doesNotMatch(compare,/변화율|undefined/);
  assert.doesNotMatch(render(MerchantReadView,{view:{kind:'store_current_waiting',waiting_teams:0,called_teams:0,date:'2025-01-01',timezone:'Asia/seoul'}}),/예상 대기시간|한국 시간/);
  const weekday = new Intl.DateTimeFormat('ko-KR',{timeZone:'Asia/Seoul',weekday:'long'}).format(new Date());
  const hours = Array.from({length:7},(_,weekday)=>({weekday,kind:'open',starts_at:'10:00',ends_at:'21:00'}));
  const storeInfo = render(CustomerReadView,{view:{kind:'get_public_store_detail',status:'ok',timezone:'Asia/Seoul',
    menu:[{name:'순대국',price:150000,currency:'KRW',description:'ww'}],
    weekly_hours:[...hours,{weekday:2,kind:'break',starts_at:'14:00',ends_at:'15:00'}]}});
  assert.ok(storeInfo.includes('<strong>'+weekday+' · 오늘</strong>'));
  assert.equal((storeInfo.match(/class="eatlog-ai-hours-periods"/g)||[]).length,7);
  assert.match(storeInfo,/브레이크 14:00–15:00/);
  assert.match(storeInfo,/<span>ww<\/span>/);
  const noDescription = render(CustomerReadView,{view:{kind:'get_public_store_detail',status:'ok',
    menu:[{name:'국밥',price:10000,currency:'KRW',description:'   '}]}});
  assert.match(noDescription,/국밥/);
  assert.doesNotMatch(noDescription,/<span>\s*<\/span>/);
  assert.equal(render(CustomerReadView,{view:{kind:'public_waitlist_policy',status:'ok',waitlist_enabled:true}}),'');
  const place=render(StoreCardView,{card:external});
  assert.match(place,/매장 사진 없음/);assert.match(place,/상세보기/);assert.match(place,/<button[^>]*disabled[^>]*>예약하기/);assert.doesNotMatch(place,/AI에게 예약/);
  assert.doesNotMatch(place,/href=/);
  const detail=render(PlaceDetailContent,{place:{...external,category:'음식점 > 한식 > 갈비',phone:'031-000-0000',latitude:37.2,longitude:127.1}});
  assert.match(detail,/갈비/);assert.doesNotMatch(detail,/음식점 &gt;/);
  assert.match(detail,/031-000-0000/);assert.match(detail,/37.2/);
  assert.match(detail,/href="https:\/\/place.map.kakao.com\/2"/);
  assert.equal((detail.match(/<button[^>]*disabled/g)||[]).length,2);
  assert.doesNotMatch(render(PlaceDetailContent,{place:{...external,place_url:'https://example.org'}}),/href=/);
  const local=render(StoreCardView,{card:{...card,menu:['가','나','숨김항목'].map(name=>({name,price:'10000',currency:'KRW'}))}});
  assert.match(local,/10,000원/);assert.doesNotMatch(local,/숨김항목/);assert.match(local,/AI에게 예약 요청하기/);
  for(const count of [0,1,5,6,10,21]){
    const list=Array.from({length:count},(_,i)=>({...external,id:String(i+2),name:'지도 '+i}));
    const html=render(StoreResults,{local:count?[card]:[],legacy:count?[{...external,name:card.name},...list.slice(1)]:[],limited:false});
    assert.equal((html.match(/<article/g)||[]).length,Math.min(5,count));
    assert.equal(html.includes('조회된 '+count+'건 중 '+Math.min(5,count)+'건 표시'),count>5);
    assert.equal(html.includes('더 보기'),count>5);
  }
  console.log('React server render: shared cards, menu cap, disabled action, exact duplicate, counts 0/1/5/6/10/21 PASS');
}finally{await vite.close();}
