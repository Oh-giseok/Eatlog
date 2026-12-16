import assert from 'node:assert/strict';
import {execFile} from 'node:child_process';
import {promisify} from 'node:util';
import {mkdtemp,rm} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {resolve,join} from 'node:path';
import {createRequire} from 'node:module';
import {pathToFileURL} from 'node:url';
const root=resolve('apps/web');
const require=createRequire(join(root,'package.json'));
const {createServer}=await import(pathToFileURL(require.resolve('vite')));
async function probe(){
 const wait=ms=>new Promise(r=>setTimeout(r,ms));
 const {h,createRoot}=await import('/@id/virtual:picker-react');
 const {ChatMessage,MerchantResults,CustomerReadView,MerchantReadView,WritePreviewView}=await import('/src/ai-chat-parts.tsx');
 await import('/src/ai-chat.css');
 const el=document.querySelector('main'), root=createRoot(el);
 const day=new Date(Date.now()+86400000).toISOString().slice(0,10);
 const slots=d=>[8,9,10,11,12,13,14,15,16,17,18,19,20,21,22].map(hour=>({scheduled_start:d+'T'+String(hour).padStart(2,'0')+':00:00Z',available_table_count:hour===10?0:1}));
 const submitted=[], calls=[];
 const ok=(v,m)=>{if(!v)throw Error(m)};
 const one=s=>el.querySelector(s),btn=t=>[...el.querySelectorAll('button')].find(b=>b.textContent.includes(t));
 const radio='[aria-label="오전 예약 시간"] button';
 const orig=window.fetch;
 window.fetch=async(url,opts)=>{
   if(!String(url).startsWith('/api/'))return orig(url,opts);
   const u=new URL(url,location.href);
   ok(u.pathname==='/api/customer/stores/test/reservation-slots','route');
   const date=u.searchParams.get('service_date'); calls.push(u.search);
   await wait(calls.length===1?600:40);
   return new Response(JSON.stringify({service_date:date,store_id:'test',timezone:'UTC',slots:slots(date)}));
 };
 root.render(h(CustomerReadView,{view:{kind:'reservation_available_times',status:'ok',timezone:'UTC',store_name:'검수 식당',store_id:'test',service_date:day,party_size:9,slots:slots(day)},onSelection:(m,s)=>submitted.push(s)}));
 await wait(250);
 for(const width of [320,360,390,430,768,1200]){
   window.frameElement.width=String(width);
   ok(window.innerWidth===width,'viewport '+width);
   el.style.width=Math.min(window.innerWidth-64,420)+'px';
   await wait(50);
   ok(one(radio),'slots');
   ok(el.scrollWidth<=el.clientWidth+1,'overflow '+width+' '+el.scrollWidth);
   ok(one('[aria-label="방문 날짜"]').scrollWidth>el.clientWidth,'dates');
   ok(el.querySelectorAll('[aria-label$="예약 시간"] button').length===15,'complete');
   ok(el.querySelectorAll(radio)[2].disabled,'disabled');
 }
 window.frameElement.width='390';el.style.width='326px';
 one(radio).focus();ok(document.activeElement===one(radio),'focus');one(radio).click();await wait(30);
 ok(one(radio).getAttribute('aria-checked')==='true','selected');
 btn('다른 날짜').click();await wait(30);ok(one('input[type=date]'),'calendar');
 btn('닫기').click();one('[aria-label="인원 늘리기"]').click();await wait(240);
 one('[aria-label="인원 줄이기"]').click();await wait(660);
 ok(!one('[aria-label$="예약 시간"] [aria-checked=true]'),'stale');
 const dates=el.querySelectorAll('[aria-label="방문 날짜"] button');dates[3].click();await wait(350);
 one(radio).click();await wait(50);
 const go=btn('좌석 선택하기');go.click();go.click();await wait(220);
 ok(submitted.length===1&&submitted[0].party_size===9&&submitted[0].reservation_step==='choose_seat','submit');
 ok(calls.length===4&&calls[2]===calls[3]&&calls[0].includes('party_size=10'),'refresh '+calls.length);
 const labels=['service_date','party_size','requested_time'];
 const card=async mask=>{
   const fields=labels.filter((_,i)=>mask&(1<<i));
   root.render(h(CustomerReadView,{key:'mask'+mask,view:{kind:'reservation_available_times',status:'ok',timezone:'UTC',
     store_name:'검수 식당',store_id:'test',service_date:day,party_size:2,slots:slots(day),confirmed_fields:fields,
     requested_time:mask&4?'09:00':undefined},onSelection:(m,s)=>submitted.push(s)}));
   await wait(120);
   ok(Boolean(one('[aria-label="방문 날짜"]'))===!(mask&1),'date '+mask);
   ok(Boolean(one('[aria-label="인원 늘리기"]'))===!(mask&2),'party '+mask);
   ok(Boolean(one(radio))===!(mask&4),'time '+mask);
   ok(el.scrollWidth<=el.clientWidth+1,'slot overflow '+mask);
 };
 for(const mask of [0,1,2,3,4,5,6,7]){
   await card(mask);
   if(mask===3){one(radio).click();await wait(170);ok(submitted.length===2&&submitted[1].party_size===2,'direct');}
   if(mask===7){btn('정보 수정').click();await wait(80);ok(one(radio)&&one('[aria-label="인원 늘리기"]')&&one('[aria-label="방문 날짜"]'),'edit');}
 }
 const approvals=[],edits=[];
 const preview={action:'create_reservation',state:'pending',confirmation_id:'preview',execution_available:true,timezone:'UTC',
   after:{store_name:'검수 식당',scheduled_start:slots(day)[0].scheduled_start,party_size:2,table_label:'B4'}};
 const renderApproval=async blocked=>{
   root.render(h(WritePreviewView,{mode:'customer',sessionId:'session',blocked,preview,onEdit:()=>edits.push(1),
     submitDecision:async(s,id,action)=>{approvals.push(action);return {...preview,state:'completed'}}}));
   await wait(80);
 };
 await renderApproval(false);
 for(const width of [320,360,390,430,768]){
   window.frameElement.width=String(width); el.style.width=Math.min(width-64,420)+'px';
   const rect=btn('예약 확정').getBoundingClientRect();
   ok(Math.abs(rect.width-one('.eatlog-ai-decision-buttons').clientWidth)<1 && rect.height>=44 && el.scrollWidth<=el.clientWidth+1,'confirm grid '+width);
   ok(Math.abs(btn('정보 수정').offsetWidth-btn('철회').offsetWidth)<=1,'equal buttons');
 }
 window.frameElement.width='390'; el.style.width='326px';
 ok(el.textContent.includes('검수 식당')&&el.textContent.includes('2명')&&el.textContent.includes('B4')&&el.textContent.includes('오전'),'preview fields');
 btn('정보 수정').click();await wait(40);
 ok(edits.length===1&&approvals.length===0,'edit must not approve');
 await renderApproval(true);ok(btn('예약 확정').disabled,'block stale');
 await renderApproval(false);btn('예약 확정').click();await wait(100);
 ok(approvals.length===1&&approvals[0]==='confirm','explicit confirm');
 const lookups=[];
 root.render(h(MerchantReadView,{view:{kind:'store_phone_booking_form',store_id:'test',store_name:'검수 식당',
   booking_fields:{service_date:day,party_size:4,requested_time:'15:00'}},formMessage:'내일 오후 3시 가상명 고객 4명 전화예약',
   lookup:async(d,p,t)=>{lookups.push([d,p,t]);return t?null:{timezone:'UTC',slots:slots(d)};}}));
 await wait(160);
 ok(one('input[type=tel]')&&!one('input[type=number]')&&!one('input[type=date]')&&el.textContent.includes('가상명'),'private form');
 btn('예약 가능 시간 조회').click();await wait(100);
 ok(lookups.length===2&&lookups[1][1]===4&&lookups[1][2].includes('15:00'),'preferred time');
 btn('정보 수정').click();await wait(80);
 ok(one('input[type=number]')&&one('input[type=date]'),'phone edit');
 const forms=[];
 const coupon=async key=>{
   root.render(h(MerchantReadView,{key,view:{kind:'campaign_input',store_name:'검수 식당',coupon:true,
     fields:{start_date:day,end_date:day,minimum_payment_amount:30000,discount_amount:5000}},onPrepareForm:f=>forms.push(f)}));
   await wait(140);
 };
 await coupon('new');
 ok(!one('input[type=number]')&&!one('input[type=date]')&&btn('쿠폰 내용 확인').disabled,'confirmed campaign fields');
 for(const input of el.querySelectorAll('input[required]')){
   Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set.call(input,'검수 전용');
   input.dispatchEvent(new Event('input',{bubbles:true})); await wait(50);
 }
 btn('쿠폰 내용 확인').click();await wait(60);
 ok(forms.length===1 && forms[0].coupon.discount_amount===5000 && forms[0].start_date===day,'campaign preview');
 btn('정보 수정').click(); await wait(60);ok(one('input[type=number]')&&one('input[type=date]'),'coupon edit');
 const payment={kind:'store_recorded_payments',comparison_label:'지난달 전체',current:[{currency:'KRW',paid_amount:'30000',refund_amount:'5000',net_amount:'25000'}]};
 const compare=async()=>{
   const views=[payment,payment,{...payment,comparison_label:'이번 달 누적',current:[]},{kind:'store_pos_segments',dimension:'hour',comparison_label:'이번 달 누적',segments:[]}];
   root.render(h(MerchantResults,{views,render:view=>h(MerchantReadView,{view})}));await wait(100);
   ok(el.querySelectorAll('.eatlog-ai-read-card').length===3&&el.textContent.includes('25,000')&&el.textContent.includes('기록 없음'),'group '+el.textContent);
 };
 await compare();
 const decision=async()=>{
   root.render(h(MerchantReadView,{view:{kind:'decision_options',menu:'검수 메뉴',price_change:{effective_price:'200000.00',price_change_pct:'33.33'},
     period:{start_date:'2026-11-15',end_date:'2026-12-14'},basis:'등록가 기준 가정 · 수요 예측 아님',
     scenario:{required_units:'9',scenarios:[12,10,9,8,6].map(n=>({units:String(n),revenue:String(n*200000),revenue_delta:String(n*200000-1800000),revenue_change_pct:String(Number(((n-9)*100/9).toFixed(2))),contribution:null}))},
     options:[{action:'현행 유지',benefit_hypothesis:'전환 부담 완화',cost_or_risk:'원가 상승',measure:'판매량',stop_condition:'매출 감소'},
     {action:'한정 판매',benefit_hypothesis:'지불 의사 확인',cost_or_risk:'수요 감소',measure:'판매량',stop_condition:'기준 매출 미달'}],
     reason:'일부 구간에서 고객 반응과 비용을 먼저 확인하세요.',recommendation:'한정 판매'}}));
   await wait(120);
   ok(one('tr.floor')?.textContent.includes('1,800,000원')&&el.textContent.includes('1,600,000원'),'scenario values');
   ok(!el.textContent.includes('undefined')&&!el.textContent.includes('NaN'),'missing amounts');
   one('details:nth-of-type(2) summary').click(); await wait(60);
   ok(el.scrollWidth<=el.clientWidth+1,'scenario overflow');
 };
 await decision();
 for(const width of [320,360,390,430,768,1200]){
   window.frameElement.width=String(width);el.style.width=Math.min(width-64,780)+'px';
   await coupon('w'+width);
   ok(el.scrollWidth<=el.clientWidth+1,'coupon width '+width);
 }
 window.frameElement.width='390'; el.style.width='326px';
 await card(2);
 const variant=parent.location.search.slice(1);
 if(variant==='approval') await renderApproval(false);
 if(variant==='summary') await card(7);
 if(variant==='decision') await decision();
 if(variant==='coupon') await coupon('final');
 if(variant==='compare') {window.frameElement.width='768';el.style.width='690px';await compare();}
 el.className='eatlog-ai-chat';
 el.dataset.aiMode='merchant';
 const views=[{kind:'decision_options',menu:'촬영권',registered_price:'25000.00',
   item_scope:{orders:5,units:'7.000'},selected_index:3,
   catalog_reference:{match:'similar_name',stores:4,test_stores:4,product:'촬영',mean:10200,median:10000,low:9500,high:12000,own_to_median:2.5},
   options:['유지','시간 변경','기본 촬영과 보정 상품 분리'].map(action=>({action,benefit_hypothesis:'선택 확대',cost_or_risk:'작업 시간',measure:'재주문',stop_condition:'비용 증가'}))},
   {kind:'store_customer_overview',customer_count:1},
   {kind:'store_pos_segments',dimension:'hour',segments:[]}];
 root.render(h(ChatMessage,{role:'assistant',decision:true,content:'**가격을 재검토하세요.**\n\n구성 차이가 중요합니다.'},
   h(MerchantResults,{views,render:view=>h(MerchantReadView,{view})})));
 await wait(120);
 ok(one('.eatlog-ai-advice strong')&&one('.eatlog-ai-summary').textContent.includes('2.5배'),'owner facts');
 ok(one('.eatlog-ai-option').open&&one('.eatlog-ai-option summary').textContent.includes('1안기본 촬영과 보정 상품 분리 · 추천'),'chosen first');
 ok([...el.querySelectorAll('.eatlog-ai-option summary b')].map(b=>b.textContent).join(',')==='1안,2안,3안','display order');
 ok(!one('.eatlog-ai-more-result').open,'collapsed POS');
 one('.eatlog-ai-more-result summary').click();
 one('.eatlog-ai-summary summary').click();
 for(const width of [320,390,768,1280]){
   window.frameElement.width=String(width);
   el.style.width=(width-32)+'px';
   await wait(80);
   ok(el.scrollWidth<=el.clientWidth+1,'decision overflow '+width);
   const cards=[...el.querySelectorAll('.eatlog-ai-read-card')];
   const column=one('.eatlog-ai-response').getBoundingClientRect();
   ok(cards.length>=4 && column.width>=el.clientWidth-45,'merchant column '+width);
   for(const card of [...cards,one('.eatlog-ai-bubble')]){
     const rect=card.getBoundingClientRect();
     ok(Math.abs(rect.width-column.width)<1 && Math.abs(rect.left-column.left)<1,'merchant card width '+width+' '+rect.width);
   }
 }
 ok(one('.eatlog-ai-more-result').open&&one('.eatlog-ai-summary details').open,'expand evidence');
 parent.document.querySelector('output').textContent='PICKER_PASS';
}
const html='<!doctype html><meta charset=utf-8><main></main><output></output><script type=module>('+probe.toString()+')().catch(e=>parent.document.querySelector("output").textContent=e.message)</script>';
const vite=await createServer({root,server:{port:18442,host:'127.0.0.1',hmr:false},plugins:[{name:'reservation-test',resolveId(id){if(id==='virtual:picker-react')return id},load(id){if(id==='virtual:picker-react')return "export {createElement as h} from 'react';export {createRoot} from 'react-dom/client';"},configureServer(s){s.middlewares.use((req,res,next)=>{
 if(req.url?.startsWith('/__picker')){res.setHeader('Content-Type','text/html');res.end('<!doctype html><style>output{display:none}iframe{border:0}</style><output></output><iframe height="1130" src="/__card"></iframe>');return}
 if(req.url==='/__card'){res.setHeader('Content-Type','text/html');res.end(html);return}
 if(req.url?.startsWith('/api/')){res.statusCode=503;res.end();return}
 next()
})}}]});
const profile=await mkdtemp(join(tmpdir(),'eatlog-picker-'));
try{
 await vite.listen();
 const executable=process.env.CHROME_BIN||(process.platform==='win32'?'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe':'chromium');
 const {stdout}=await promisify(execFile)(executable,['--headless','--disable-gpu','--disable-background-networking','--no-first-run','--user-data-dir='+profile,'--virtual-time-budget=25000','--dump-dom',...(process.env.PICKER_SCREEN?['--window-size='+(process.env.CARD_VARIANT==='compare'?805:413)+',1170','--screenshot='+resolve(process.env.PICKER_SCREEN)]:[]),'http://127.0.0.1:'+vite.httpServer.address().port+'/__picker?'+(process.env.CARD_VARIANT||'')],{timeout:90000,maxBuffer:2000000,windowsHide:true});
 assert.equal(stdout.match(/<output>(.*?)<\/output>/)?.[1],'PICKER_PASS');
 console.log('PICKER_PASS');
} finally {await vite.close();await rm(profile,{recursive:true,force:true,maxRetries:4,retryDelay:150})}
