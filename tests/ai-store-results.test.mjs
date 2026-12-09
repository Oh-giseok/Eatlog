import {createRequire} from 'node:module';
import {pathToFileURL} from 'node:url';
import {resolve} from 'node:path';
import assert from 'node:assert/strict';
const require = createRequire(resolve('apps/web/package.json'));
const {createServer} = await import(pathToFileURL(require.resolve('vite')).href);
const React = require('react');
const {renderToStaticMarkup} = require('react-dom/server');
const vite = await createServer({root:resolve('apps/web'),server:{middlewareMode:true,hmr:false},appType:'custom'});
try {
  const {StoreResults,StoreCardView,PlaceDetailContent,CustomerReadView}=await vite.ssrLoadModule('/src/ai-chat-parts.tsx');
  const card={name:'합성 매장',address:'합성 주소',id:'1',menu:[],image_url:null,source:'eatlog',booking_supported:true};
  const external={...card,id:'2',source:'kakao',name:'지도 결과',category:'한식',place_url:'http://place.map.kakao.com/2'};
  const render=(component,props)=>renderToStaticMarkup(React.createElement(component,props));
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
    if(count)assert.ok(html.includes('조회된 '+count+'건 중 '+Math.min(5,count)+'건 표시'));
    assert.equal(html.includes('더 보기'),count>5);
  }
  console.log('React server render: shared cards, menu cap, disabled action, exact duplicate, counts 0/1/5/6/10/21 PASS');
}finally{await vite.close();}
