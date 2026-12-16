import assert from 'node:assert/strict';
import {execFile} from 'node:child_process';
import {promisify} from 'node:util';
import {mkdtemp,rm,readFile} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {resolve,join} from 'node:path';
import {createRequire} from 'node:module';
import {pathToFileURL} from 'node:url';

// Ephemeral localhost server with no API proxy. Test the real Vite gallery entry in Chromium.
const root=resolve('apps/web');
const require=createRequire(join(root,'package.json'));
const {createServer}=await import(pathToFileURL(require.resolve('vite')));
let apiRequests=0,decisions=0,historyLoads=0,renames=0,deletes=0;
let appScenario=false, customerScenario=false;
const session={id:'test-session',mode:'merchant',store_id:'fixture-store',created_at:'2030-12-10T00:00:00Z',title:'정책 검수'};
const approval={action:'publish_policy',confirmation_id:'fixture-approval',execution_available:true,state:'pending',
 before:{store_name:'검수 식당',occupancy_minutes:60},after:{store_name:'검수 식당',occupancy_minutes:90}};
const store={store_id:'fixture-store',name:'검수 식당',role_code:'owner'};
function appFixture(path,method) {
 if(customerScenario){
   if(path==='/api/ai/sessions')return [{id:'customer-session',mode:'customer',store_id:null,created_at:'2030-12-10T00:05:00Z'}];
   if(path==='/api/auth/me')return {account:{id:'customer',display_name:'검수 고객',preferred_mode:'customer',status:'active'},available_stores:[]};
   if(path.endsWith('/messages'))return {session:{id:'customer-session',mode:'customer',store_id:null},messages:[
     {id:'u',role:'user',sequence:1,content:'검색',display_at:'2030-12-10T00:05:00Z'},
     {id:'a',role:'assistant',sequence:2,content:'현재 2인 기준 웨이팅 없이 바로 입장하실 수 있어요.',display_at:'2030-12-10T06:42:00Z',
      read_views:[{kind:'public_waitlist_policy',detail_code:'WALK_IN',party_size:2,store_name:'검증 매장',store_id:'fixture-store'},
        {kind:'my_visits',visits:[[],[{amount:25000,currency:'KRW'}]].map((personal_payments,i)=>({visit_id:'v'+i,store_name:'검증 식당',visited_at:'2030-12-10T00:05:00Z',personal_payments}))},
        {kind:'my_reservations',reservations:[{reservation_id:'r1',store_name:'검증 식당',scheduled_start:'2030-12-10T00:05:00Z',party_size:2,status:'confirmed'}]},
        {kind:'my_waitlist',entries:[{entry_id:'q1',store_name:'검증 식당',status:'waiting',position:3,teams_ahead:2}]}]},
     {id:'legacy',role:'assistant',sequence:3,content:'이전 답변',
      store_cards:Array.from({length:20},(_,i)=>({id:'local-'+i,name:'검수 식당 '+(i+1),
        address:'검수로 '+i+' (테스트 주소)',source:'eatlog',booking_supported:true,menu:[]}))}]};
   return [];
 }
 if(path==='/api/auth/me')return {account:{id:'staff',display_name:'검수 직원',preferred_mode:'store',status:'active'},available_stores:[store]};
 if(path.endsWith('/ai-conversations/records'))return [{...session,conversation_available:true,has_messages:true},
   {...session,id:'expired',title:'만료 기록',created_at:'2030-11-01T00:00:00Z',conversation_available:false,has_messages:true}];
 if(path.endsWith('/records/expired/artifacts'))return ['pdf','docx','json'].map(format=>({
   report_id:'fixture-report',format,filename:'장기운영분석보고서'.repeat(12)+'.'+format,created_at:session.created_at}));
 if(path.endsWith('/records/test-session/title') && method==='PATCH'){renames++;session.title=session.custom_title='검수 제목';return {id:session.id,title:session.custom_title}}
 if(path==='/api/ai/sessions/test-session' && method==='DELETE'){deletes++;return {}}
 if(path.includes('/access'))return store;
 if(path==='/api/ai/sessions')return [session];
 if(path.endsWith('/messages')){
   historyLoads++;
   return {session,messages:[{id:'test-msg',role:'assistant',sequence:1,content:'적용할 설정을 확인해 주세요.',applied_answer_mode:'data',confirmations:[approval]},
     ...(decisions?[{id:'test-result',role:'assistant',sequence:2,content:'운영 정책이 변경되었습니다.'}]:[])]};
 }
 if(path.endsWith('/confirmations/fixture-approval')&&method==='POST'){
   decisions++;approval.state='completed';approval.execution_available=false;return approval;
 }
 return [];
}
const probe=async()=>{
 const frame=document.querySelector('iframe');
 const doc=frame.contentDocument;
 const delay=()=>new Promise(r=>setTimeout(r,80));
 const check=(ok,label)=>{if(!ok)throw Error(label)};
 for(let i=0;i<120&&!doc.querySelector('.gallery');i++)await delay();
 const select=(label)=>[...doc.querySelectorAll('label')].find(l=>l.textContent.startsWith(label))?.querySelector('select');
 async function change(label,value){const s=select(label); check(s,"missing "+label+" for "+value+" "+doc.body.innerText.slice(-200)); s.value=value;s.dispatchEvent(new Event('change',{bubbles:true}));await delay()}
 for(const width of [320,375,390,768,1024,1440]){
   await change('미리보기 너비',String(width));
   check(Math.round(doc.querySelector('.eatlog-ai-chat').getBoundingClientRect().width)===width,'preview width '+width);
 }
 const navButtons=[...doc.querySelectorAll('nav button')];
 for(const b of navButtons){
   b.click();await delay();
   check(doc.querySelector('.eatlog-ai-response section'),'render '+b.textContent);
 }
 navButtons.find(b=>b.textContent==='참고한 외부 자료').click();await delay();
 await change('상태','자료 5개');
 const references=()=>doc.querySelector('.eatlog-ai-references');
 const links=()=>[...references().querySelectorAll('a')];
 const panel=references().querySelector('details');
 check(panel&&!panel.open&&references().getBoundingClientRect().height>=40&&references().getBoundingClientRect().height<=48,'compact closed references '+references().getBoundingClientRect().height);
 check(links().every(a=>!a.getClientRects().length),'links hidden before expand');
 panel.querySelector('summary').click();await delay();
 check(panel.open&&links().every(a=>a.getClientRects().length),'links visible after expand');
 check(links().length===3,'collapsed references');
 references().querySelector('button').click();await delay();
 check(links().length===5&&links().every(a=>a.target==='_blank'&&a.rel==='noopener noreferrer'&&a.href.startsWith('https://example.org/articles/')),'original links');
 references().querySelector('button').click();await delay();check(links().length===3,'collapse');
 await change('상태','중복 URL');check(links().length===3,'deduplicated');
 await change('상태','유효하지 않은 URL');check(links().length===2,'blocked scheme');
 await change('상태','발행일 없음');check(!references().querySelector('time'),'missing dates');
 await change('상태','빈 목록');check(!references(),'empty references');
 await change('상태','매장 자료와 함께');check(doc.querySelectorAll('.eatlog-ai-response section').length>=2,'mixed cards');
 await change('상태','긴 텍스트');
 for(const width of [320,375,390,768,1024,1440]){
   await change('미리보기 너비',String(width));await change('상태','긴 텍스트');
   check(references().scrollWidth<=references().clientWidth+1,'reference width '+width);
 }
 navButtons.find(b=>b.textContent==='예약 가능 좌석').click();await delay();
 const seat=doc.querySelector('button[aria-label^="0 테이블"]');
 check(seat,'floor plan');
 seat.click();await delay();
 check(seat.getAttribute('aria-pressed')==='true','seat selection');
 check(doc.querySelector('button[aria-label^="1 테이블"]').disabled,'unavailable seat');
 await change('기능','WRITE');
 [...doc.querySelectorAll('nav button')].find(b=>b.textContent==='예약 생성').click();await delay();
 const buttons=()=>[...doc.querySelectorAll('article .eatlog-ai-response button')].filter(b=>!b.disabled);
 check(buttons().length===2,'approval buttons');
 buttons().at(-1).click();await delay();
 check(doc.querySelector('output').textContent==='승인 완료','mock approval');
 let blocked=false;
 try{await frame.contentWindow.fetch('/api/gallery-probe')}catch{blocked=true}
 check(blocked,'CSP network restriction');
 document.querySelector('output').textContent='GALLERY_BROWSER_PASS '+navButtons.length;
};
const appProbe=async()=>{
 const frame=document.querySelector('iframe');
 let doc=frame.contentDocument;
 const delay=()=>new Promise(r=>setTimeout(r,100));
 async function wait(fn,label){for(let i=0;i<140;i++){const item=fn();if(item)return item;await delay()}throw Error(label+': '+doc.body.innerText.slice(-200))}
 const findCard=()=>doc.querySelector('.eatlog-ai-write-preview');
 const button=(text)=>[...doc.querySelectorAll('button')].find(b=>b.textContent.trim()===text);
 await wait(()=>doc.body.innerText.includes('AI 분석 인사이트'),'integrated report history');
 if(doc.querySelector('.eatlog-ai-send'))throw Error('duplicate main composer');
 (await wait(()=>doc.querySelector('li button[aria-pressed]'),'stored conversation')).click();
 await wait(()=>doc.body.textContent.includes('이 대화에 저장된 산출물이 없습니다'),'empty active card');
 doc.getElementById('history-actions-expired').closest('li').querySelector('button[aria-pressed]').click();
 const artifacts=await wait(()=>doc.querySelector('[aria-label="저장된 분석 산출물"] a[href$="/docx"]'),'expired files');
 const fileList=artifacts.closest('[aria-label="저장된 분석 산출물"]');
 if(fileList.scrollWidth>fileList.clientWidth+1)throw Error('long filename overflow');
 if(!doc.querySelector('article[aria-label="분석 산출물"]').textContent.includes('대화 내용 열람 불가'))throw Error('expired card');
 for(const format of ['pdf','docx','json']){
   const link=artifacts.closest('[aria-label="저장된 분석 산출물"]').querySelector('a[href$="/'+format+'"]');
   link.parentElement.querySelector('button').click();
   const dialog=await wait(()=>doc.querySelector('[role="dialog"][aria-label$="미리보기"]'),'report preview dialog');
   if(format==='pdf')await wait(()=>dialog.querySelector('iframe[src^="blob:"]'),'actual PDF bytes');
   if(format==='json')await wait(()=>dialog.querySelector('pre')?.textContent.includes('  "report_title"'),'formatted JSON');
   if(format==='docx')await wait(()=>dialog.textContent.includes('Word 미리보기') && dialog.querySelector('article h2')?.textContent,'document preview');
   if(dialog.querySelector('a[download]').href!==link.href)throw Error('original download link');
   [...dialog.querySelectorAll('button')].find(b=>b.textContent==='닫기').click();
   await wait(()=>!doc.querySelector('[role="dialog"][aria-label$="미리보기"]'),'closed preview');
 }
 doc.getElementById('history-actions-test-session').closest('li').querySelector('button[aria-pressed]').click();
 (await wait(()=>button('불러오기'),'load into floating chat')).click();
 const card=await wait(()=>[...doc.querySelectorAll('.eatlog-ai-write-preview')].find(c=>c.querySelector('button:not(:disabled)')),'floating confirmation');
 const confirm=card.querySelectorAll('button');
 if(confirm.length!==2)throw Error('pending controls');
 confirm[confirm.length-1].click();
 await wait(()=>doc.body.textContent.includes('운영 정책이 변경되었습니다.'),'mock receipt');
 await wait(()=>!card.querySelector('button:not(:disabled)'),'completed floating approval');
 if(doc.querySelectorAll('.eatlog-ai-send').length!==1)throw Error('expected one floating composer');
 const win=frame.contentWindow, originalFetch=win.fetch.bind(win);
 const answer='공개 사례와 매장 데이터를 확인했습니다.';
 let stream, sentMode, finished=false, detailRequest;
 const crmRows=[{customer_ref:'first',status:'active',visit_count:2},{customer_ref:'second',status:'active',visit_count:5}];
 win.fetch=async (input,options)=>{
   if(String(input).endsWith('/messages/stream')){
     sentMode=JSON.parse(options.body).answer_mode;
     if(finished)detailRequest=JSON.parse(options.body);
     return new win.Response(new win.ReadableStream({start(controller){stream=controller}}),
       {headers:{'Content-Type':'text/event-stream'}});
   }
   if(finished && String(input).endsWith('/messages')){
     if(detailRequest)return win.Response.json({session:{id:'test-session',mode:'merchant',store_id:'fixture-store'},messages:[
       {id:'detail',role:'assistant',sequence:6,content:'가상둘 고객의 상세 정보와 방문 이력입니다.',
         read_views:[{kind:'store_customer',data:crmRows[1],selected:true,visits:['reservation','waitlist','walk_in'].map((entry_channel,i)=>({visit_id:i,entry_channel,status:'completed',arrived_at:'2030-12-10T06:42:00Z'})),display_labels:{second:'가상둘'}}]}]});
     return win.Response.json({session:{id:'test-session',mode:'merchant',store_id:'fixture-store'},messages:[
       {id:'question',role:'user',sequence:3,content:'최신 사례',display_at:'2030-12-10T00:05:00Z'},
       {id:'research',role:'assistant',sequence:4,content:answer,applied_answer_mode:sentMode,display_at:'2030-12-10T06:42:00Z',
        read_views:[{kind:'get_own_store_operations',store:{name:'검수 매장',address:'검수 주소'},weekly_hours:[
        {weekday:0,kind:'open',starts_at:'09:00',ends_at:'18:00'},{weekday:0,kind:'break',starts_at:'12:00',ends_at:'13:00'}],
        hours_exceptions:[{service_date:'2030-12-25',is_closed:true}]},
        {kind:'store_customers',data:crmRows,display_labels:{first:'가상하나',second:'가상둘'}},
        {kind:'external_references',data:[{url:'https://example.org/article',title:'공개 사례',excerpt:'테스트 행사'}]}]}]});
   }
   return originalFetch(input,options);
 };
 for(const name of ['분석','창의','자동','전략']){
   (await wait(()=>doc.querySelector('.eatlog-ai-mode-button:not(:disabled)'),'mode button')).click();
   const choices=await wait(()=>doc.querySelector('[role=menuitemradio]')&&[...doc.querySelectorAll('[role=menuitemradio] strong')],'mode choices');
   if(choices.map(b=>b.textContent).join(',')!=='자동 모드,분석 모드,전략 모드,창의 모드')throw Error('incorrect choices');
   (await wait(()=>[...doc.querySelectorAll('[role=menuitemradio]')].find(b=>b.textContent.includes(name+' 모드')),'choose '+name)).click();
   await wait(()=>doc.querySelector('.eatlog-ai-mode-button').textContent.includes(name+' 모드')&&!doc.querySelector('[role=menuitemradio]'),'selected '+name);
 }
 const textarea=doc.querySelector('.eatlog-ai-composer textarea');
 Object.getOwnPropertyDescriptor(win.HTMLTextAreaElement.prototype,'value').set.call(textarea,'최근 외식 트렌드와 우리 매장 현황을 알려줘.');
 textarea.dispatchEvent(new win.Event('input',{bubbles:true}));
 (await wait(()=>doc.querySelector('.eatlog-ai-send:not(:disabled)'),'research send')).click();
 await wait(()=>stream,'research SSE');
 if(sentMode!=='strategy')throw Error('incorrect mode on stream '+sentMode);
 const send=(event,data)=>stream.enqueue(new TextEncoder().encode('event: '+event+'\ndata: '+JSON.stringify(data)+'\n\n'));
 for(const [tool,message] of [['external_public_search','최신 외부 정보를 확인하고 있습니다.'],['research_store_data','매장 데이터를 분석하고 있습니다.']]){
   send('progress',{stage:'started',tool,message});
   await wait(()=>doc.querySelector('[role=status]') && doc.body.innerText.includes(message),'research progress '+tool);
 }
 finished=true;
 send('result',{answer,session_id:'test-session',tools_used:[],read_views:[]});
 stream.close();
 await wait(()=>doc.querySelector('.eatlog-ai-bubble') && doc.body.innerText.includes(answer),'research answer');
 if(!doc.querySelector('.eatlog-ai-answer-mode')?.textContent.includes('전략 모드'))throw Error('restored mode');
 for(const width of [375,768,1440]){
   frame.style.width=width+'px';await delay();
   const card=doc.querySelector('.eatlog-ai-store-hours');
   if(!card || card.scrollWidth>card.clientWidth+1 || !card.textContent.includes('브레이크') || !card.textContent.includes('임시 휴무'))throw Error('hours card '+width);
 }
 const reference=doc.querySelector('.eatlog-ai-response .eatlog-ai-references');
 const response=reference?.closest('.eatlog-ai-response');
 const clock=response?.querySelector('.eatlog-ai-message-time');
 const hours=response?.querySelector('.eatlog-ai-store-hours');
 if(!clock||!hours||!(reference.compareDocumentPosition(clock)&4)||!(hours.compareDocumentPosition(reference)&4))
   throw Error('source card order in chat');
 const times=[...doc.querySelectorAll('time.eatlog-ai-message-time')].map(t=>t.textContent);
 if(!times.includes('오전 9:05') || !times.includes('오후 3:42'))throw Error('KST chat timestamps '+times);
 const header = ()=>doc.querySelector('section[aria-label="EatLog 매장 챗봇"] [title]')?.title;
 const panel=doc.querySelector('section[aria-label="EatLog 매장 챗봇"]');
 const toggle=panel.querySelector('[role="button"][aria-expanded]');
 const composer=panel.querySelector('textarea');
 const log=panel.querySelector('[role="log"]');
 const draftBefore='전송 전 작성 중';
 Object.getOwnPropertyDescriptor(win.HTMLTextAreaElement.prototype,'value').set.call(composer,draftBefore);
 composer.dispatchEvent(new win.Event('input',{bubbles:true}));await delay();
 log.scrollTo({top:Math.floor((log.scrollHeight-log.clientHeight)/2),behavior:'instant'});
 const scrollBefore=log.scrollTop;
 if(scrollBefore<=0)throw Error('expected scrollable conversation');
 toggle.click();await delay();
 if(toggle.getAttribute('aria-expanded')!=='false'||composer.getClientRects().length)throw Error('minimize chat');
 panel.querySelector('[aria-label="AI 대화 메뉴"]').click();await delay();
 if(toggle.getAttribute('aria-expanded')!=='false'||!panel.querySelector('[role="menu"]'))throw Error('menu toggled collapsed chat');
 panel.querySelector('[aria-label="AI 대화 메뉴"]').click();await delay();
 panel.querySelector('[aria-label="기본 크기와 위치로 복원"]').click();await delay();
 if(toggle.getAttribute('aria-expanded')!=='true'||panel.querySelector('textarea')!==composer||!composer.getClientRects().length)throw Error('restore minimized chat');
 if(composer.value!==draftBefore||Math.abs(log.scrollTop-scrollBefore)>1)throw Error('draft preserved='+String(composer.value===draftBefore)+'; scroll before='+scrollBefore+' after='+log.scrollTop+' max='+(log.scrollHeight-log.clientHeight));
 if(header()!=='EatLog 매장 AI')throw Error('automatic title in header');
 const menuButton = doc.querySelector('[aria-label="AI 대화 메뉴"]');
 menuButton.click();
 const menu = await wait(()=>doc.querySelector('.eatlog-ai-menu-popover'), 'merchant menu');
 const labels = ()=>[...menu.querySelectorAll('button')].map(b=>b.textContent.trim());
 if(labels().join('|')!=='현재 대화 삭제|새 대화 시작|보고서 저장')throw Error('menu order');
 if(win.getComputedStyle(menu.querySelector('button')).color!=='rgb(180, 35, 24)')throw Error('delete color');
 button('보고서 저장').click();await delay();
 const formats = [...menu.querySelectorAll('button')].slice(3);
 const rows=[...menu.querySelectorAll('button')];
 const columns=rows.map(row=>{
   const label=[...row.childNodes].find(n=>n.nodeType===3 && n.textContent.trim()) || row.querySelector('span');
   const range=doc.createRange();range.selectNodeContents(label);
   const bounds=row.getBoundingClientRect(), icon=row.querySelector('svg').getBoundingClientRect();
   return [bounds.height,icon.left,Math.round(range.getBoundingClientRect().left),win.getComputedStyle(row).fontSize];
 });
 if(columns.some(row=>JSON.stringify(row)!==JSON.stringify(columns[0])))throw Error('file menu alignment '+JSON.stringify(columns));
 if(rows.some(row=>win.getComputedStyle(row).backgroundColor!=='rgb(255, 255, 255)'))throw Error('file menu idle background');
 const trailing=rows.slice(2).map(row=>row.querySelectorAll('svg')[1]?.getBoundingClientRect().left);
 if(trailing.some(x=>x===undefined||x!==trailing[0]))throw Error('file menu download icon column');
 const colors = formats.map(b=>win.getComputedStyle(b.querySelector('svg')).color);
 if(colors.join('|')!=='rgb(180, 35, 24)|rgb(23, 94, 166)|rgb(38, 115, 72)')throw Error('file icons');
 button('보고서 저장').click();await delay();
 if(labels().length!==3)throw Error('collapse formats');
 const isOpen=()=>menuButton.getAttribute('aria-expanded')==='true';
 button('보고서 저장').click();await delay();
 doc.body.click();await delay();
 if(isOpen())throw Error('outside click');
 menuButton.click();await delay();
 if(labels().length!==3)throw Error('submenu stayed open');
 doc.dispatchEvent(new win.KeyboardEvent('keydown',{key:'Escape',bubbles:true}));await delay();
 if(isOpen() || doc.activeElement!==menuButton)throw Error('Escape focus');
 menuButton.click();await delay();menuButton.click();await delay();
 if(isOpen())throw Error('toggle');
 menuButton.click();await delay();
 doc.querySelector('section[aria-label="EatLog 매장 챗봇"] [title]').dispatchEvent(new win.PointerEvent('pointerdown',{bubbles:true}));
 await delay();if(isOpen())throw Error('header pointer down');
 // Rename through the analysis report history; the chat header is independent.
 doc.getElementById('history-actions-test-session').click();await delay();
 const renameItem=await wait(()=>[...doc.querySelectorAll('#history-actions-menu [role=menuitem]')].find(item=>item.textContent.trim()==='대화 제목 변경'),'history rename menu');
 renameItem.click();await delay();
 const titleInput=doc.querySelector('[role="dialog"] input');
 Object.getOwnPropertyDescriptor(win.HTMLInputElement.prototype,'value').set.call(titleInput,'검수 제목');
 titleInput.dispatchEvent(new win.Event('input',{bubbles:true}));await delay();
 doc.querySelector('[role="dialog"] button[type="submit"]').click();
 await wait(()=>!doc.querySelector('[role="dialog"]') && doc.querySelector('li')?.textContent.includes('검수 제목'),'history title saved');
 if(header()!=='EatLog 매장 AI')throw Error('history rename changed header');
 const crmButtons=doc.querySelectorAll('.eatlog-ai-person-result .eatlog-ai-select-button');
 if(crmButtons.length!==2)throw Error('missing CRM selection');
 stream=null;
 crmButtons[1].click();
 await wait(()=>stream,'CRM detail stream');
 if(detailRequest.screen_context.selected_customer_ref!=='second'||JSON.stringify(detailRequest).includes('가상둘'))throw Error('CRM selection scope');
 send('result',{answer:'상세 정보',session_id:'test-session',tools_used:['store_customer'],read_views:[]});
 stream.close();
 await wait(()=>doc.body.innerText.includes('가상둘 고객의 상세')&&doc.body.innerText.includes('매장 고객 방문 이력'),'CRM detail');
 const crmCard=doc.querySelector('.eatlog-ai-results .eatlog-ai-read-card');
 if(!['예약','웨이팅','현장 입장'].every(label=>crmCard.innerText.includes(label))||/reservation|waitlist|walk_in|선택한 고객 참조|고객 선택 해제/.test(panel.innerText))throw Error('CRM translation');
 for(const width of [375,1280]){
   frame.style.width=width+'px';await delay();
   const column=crmCard.closest('.eatlog-ai-response');
   for(const node of [crmCard,column.querySelector('.eatlog-ai-open-screen'),column.querySelector('.eatlog-ai-bubble')]){
     if(!node||Math.abs(node.getBoundingClientRect().width-column.getBoundingClientRect().width)>1)throw Error('CRM card width '+width);
   }
 }
 win.fetch=originalFetch;
 doc.querySelector('section[aria-label="EatLog 매장 챗봇"] [aria-label="챗봇 닫기"]').click();await delay();
 button('AI 대화 열기').click();await wait(()=>header()==='EatLog 매장 AI','reopened title');
 const trigger=()=>doc.querySelector('[aria-label="AI 대화 메뉴"]');
 trigger().click();await delay();button('새 대화 시작').click();await delay();
 doc.querySelector('[role="dialog"] button:last-child').click();
 await wait(()=>header()==='EatLog 매장 AI','new conversation default');
 button('불러오기').click();await wait(()=>header()==='EatLog 매장 AI','restored manual title');
 // Reload the actual app frame without launching a second copy of this probe.
 frame.onload=null;
 const loaded=new Promise(resolve=>frame.addEventListener('load',resolve,{once:true}));
 win.location.reload();
 await loaded;
 doc=frame.contentDocument;
 (await wait(()=>button('AI 대화 열기'),'report after reload')).click();
 await wait(()=>header()==='EatLog 매장 AI','persisted title after reload');
 trigger().click();await delay();
 button('현재 대화 삭제').click();await delay();
 const dialog = doc.querySelector('.eatlog-ai-delete-dialog');
 if(!dialog)throw Error('delete confirmation');
 dialog.querySelector('button').click();await delay();
 if(doc.querySelector('.eatlog-ai-delete-dialog'))throw Error('cancel deletion');
 trigger().click();await delay();button('현재 대화 삭제').click();await delay();
 doc.querySelector('.eatlog-ai-delete-dialog button:last-child').click();
 await wait(()=>!doc.querySelector('.eatlog-ai-delete-dialog'),'delete current fixture');
 document.querySelector('output').textContent='APP_BROWSER_PASS';
};
const customerProbe=async()=>{
 const frame=document.querySelector('iframe'), doc=frame.contentDocument;
 const pause=()=>new Promise(r=>setTimeout(r,80));
 for(let i=0;i<160 && !doc.querySelector('.eatlog-ai-message-time');i++)await pause();
 for(const width of [320,375,768,1440]){
   frame.style.width=width+'px';await pause();
   for(const selector of ['[aria-label="AI 대화 메뉴"]','.eatlog-ai-plus']){
     const button=doc.querySelector(selector);
     button.click();await pause();
     if(button.getAttribute('aria-expanded')!=='true')throw Error('open '+selector);
     doc.querySelector('.eatlog-ai-message-time').click();await pause();
     if(button.getAttribute('aria-expanded')!=='false')throw Error('close '+selector);
   }
   const records=[...doc.querySelectorAll('.eatlog-ai-read-card')];
   const visits=records.find(c=>c.innerText.includes('내 방문')).querySelectorAll('.eatlog-ai-compact-entry');
   if(visits.length!==2||visits[0].offsetHeight!==visits[1].offsetHeight)throw Error('visit height '+width);
   if(!doc.body.innerText.includes('대기 3번째')||!doc.body.innerText.includes('내 앞 2팀'))throw Error('position');
   for(const card of records){
     const link=card.querySelector('.eatlog-ai-read-link');
     if(!link||link.offsetWidth<card.clientWidth-36||link.innerText.includes('화면 열기'))throw Error('action '+width+' '+card.innerText);
   }
   const results=doc.querySelector('.eatlog-ai-store-results');
   for(const count of [5,10,15,20]){
     const cards=results.querySelectorAll('article');
     const more=[...results.querySelectorAll('button')].find(b=>b.textContent==='더 보기');
     if(cards.length!==count || !!more!==(count<20) || results.textContent.includes('테스트 주소')
        || !cards[count-1].textContent.includes('검수 식당 '+count)
        || !cards[count-1].querySelector('.eatlog-ai-store-ask'))throw Error('catalog '+width+' '+count);
     if(more){more.click();await pause()}
   }
   results.querySelector('.eatlog-ai-collapse').click();await pause();
   if(results.querySelectorAll('article').length!==5)throw Error('collapse '+width);
   const times=[...doc.querySelectorAll('.eatlog-ai-message-time')];
   const waiting=doc.querySelector('.eatlog-ai-read-card');
   if(!waiting?.innerText.includes('2인')||!waiting.innerText.includes('매장 상세보기')||waiting.innerText.includes('웨이팅 신청')||!doc.body.innerText.includes('바로 입장하실'))throw Error('walk-in card '+width);
   if(times.length!==2 || times[0].textContent!=='오전 9:05' || times[1].textContent!=='오후 3:42')throw Error('customer time '+width+' '+doc.body.innerText.slice(-100));
 }
 const win=frame.contentWindow;
 let fail;
 const originalFetch=win.fetch.bind(win);
 win.fetch=(url,options)=>String(url).endsWith('/messages/stream')
   ? new Promise(resolve=>{fail=()=>resolve(new win.Response('{}',{status:500}))})
   : originalFetch(url,options);
 const input=doc.querySelector('.eatlog-ai-composer textarea');
 Object.getOwnPropertyDescriptor(win.HTMLTextAreaElement.prototype,'value').set.call(input,'전송 시각 확인');
 input.dispatchEvent(new win.Event('input',{bubbles:true}));await pause();
 doc.querySelector('.eatlog-ai-send').click();await pause();
 const clock=()=>[...doc.querySelectorAll('.eatlog-ai-row-user')].find(row=>row.textContent.includes('전송 시각 확인'))?.querySelector('time');
 if(!fail||!clock()||!clock().getBoundingClientRect().height)throw Error('pending customer send time');
 const sent=clock().dateTime;
 if(Math.abs(Date.now()-Date.parse(sent))>60000)throw Error('incorrect send time');
 fail();await pause();
 if(clock()?.dateTime!==sent)throw Error('send time lost on failure');
 document.querySelector('output').textContent='CUSTOMER_TIME_PASS';
};
const resultPage='<!doctype html><meta charset="utf-8"><output></output><iframe style="width:1600px;height:900px" src="/dev/ai-card-gallery"></iframe><script>document.querySelector("iframe").onload=()=>('+probe.toString()+')().catch(e=>document.querySelector("output").textContent="ERROR "+e.message)</script>';
const vite=await createServer({root,server:{port:18420,strictPort:false,host:'127.0.0.1',hmr:false},plugins:[{name:'gallery-test-harness',configureServer(server){server.middlewares.use((req,res,next)=>{
 if(req.url==='/__customer_test'){
   appScenario=true;customerScenario=true;res.setHeader('Content-Type','text/html');
   res.end(resultPage.replace('<iframe','<script>sessionStorage.setItem("eatlog-ai:customer:customer:customer","customer-session")</script><iframe')
     .replace('/dev/ai-card-gallery','/?page=ai').replace(probe.toString(),()=>customerProbe.toString()));return;
 }
 if(req.url==='/__app_test'){appScenario=true;res.setHeader('Content-Type','text/html');res.end(resultPage.replace('/dev/ai-card-gallery','/?mode=crm&amp;store_id=fixture-store&amp;crm_menu=reports').replace(probe.toString(),()=>appProbe.toString()));return}
 if(appScenario && /\/crm\/(daily-report|no-show-report)/.test(req.url)){res.statusCode=503;res.end();return}
 const preview=/\/artifacts\/fixture-report\/(pdf|docx|json)\?preview=true$/.exec(req.url||'');
 if(appScenario && preview){
   const ext=preview[1]==='pdf'?'pdf':'json';
   res.setHeader('Content-Type',ext==='pdf'?'application/pdf':'application/json');
   readFile(join(root,'src/dev/report-fixtures/sample.'+ext)).then(data=>res.end(data),next);return;
 }
 if(appScenario && req.url?.startsWith('/api/')){res.setHeader('Content-Type','application/json');res.end(JSON.stringify(appFixture(req.url.split('?')[0],req.method)));return}
 if(req.url==='/__test'){res.setHeader('Content-Type','text/html');res.end(resultPage);return}
 if(req.url?.startsWith('/api/')){apiRequests++;res.statusCode=503;res.end();return}
 next();
})}}]});
const profile=await mkdtemp(join(tmpdir(),'eatlog-gallery-'));
try{
 await vite.listen();
 const url='http://127.0.0.1:'+vite.httpServer.address().port+'/__test';
 const executable=process.env.CHROME_BIN||(process.platform==='win32'?'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe':'chromium');
 const {stdout}=await promisify(execFile)(executable,['--headless','--disable-gpu','--disable-background-networking','--no-first-run','--user-data-dir='+profile,'--virtual-time-budget=20000','--dump-dom',url],{timeout:90000,maxBuffer:1024*1024,windowsHide:true});
 assert.match(stdout,/<output>GALLERY_BROWSER_PASS \d+<\/output>/,stdout.slice(0,400));
 assert.equal(apiRequests,0);
 console.log(stdout.match(/GALLERY_BROWSER_PASS (\d+)</)[1]+' gallery entries; '+'Chromium gallery PASS: six widths, available and disabled seats, mock approval, blocked network, zero API requests');
 const {stdout:app}=await promisify(execFile)(executable,['--headless','--disable-gpu','--disable-background-networking','--no-first-run','--user-data-dir='+profile,'--virtual-time-budget=30000','--dump-dom',url.replace('/__test','/__app_test')],{timeout:90000,maxBuffer:1024*1024,windowsHide:true});
 assert.match(app,/<output>APP_BROWSER_PASS<\/output>/,app.match(/<output>([\s\S]*?)<\/output>/)?.[1] ?? app.slice(0,500));
 assert.equal(renames,1);assert.equal(deletes,1);assert.equal(decisions,1);assert.ok(historyLoads>=2);
 console.log('Merchant app with isolated HTTP fixtures PASS: restored approval, integrated history to floating, one confirmation, receipt, research SSE progress and response');
 const {stdout:customer}=await promisify(execFile)(executable,['--headless','--disable-gpu','--disable-background-networking','--no-first-run','--user-data-dir='+profile,'--virtual-time-budget=30000','--dump-dom',url.replace('/__test','/__customer_test')],{timeout:90000,maxBuffer:1024*1024,windowsHide:true});
 assert.match(customer,/<output>CUSTOMER_TIME_PASS<\/output>/,customer.match(/<output>([\s\S]*?)<\/output>/)?.[1] ?? customer.slice(0,500));
 console.log('Customer app: restored KST timestamps at four widths, legacy timestamp omitted');
}finally{await vite.close();await rm(profile,{recursive:true,force:true,maxRetries:4,retryDelay:150})}
