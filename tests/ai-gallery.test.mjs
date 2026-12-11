import {createRequire} from 'node:module';
import {resolve} from 'node:path';
import {pathToFileURL} from 'node:url';
import assert from 'node:assert/strict';
const require=createRequire(resolve('apps/web/package.json'));
const {createServer}=await import(pathToFileURL(require.resolve('vite')));
const React=require('react'),{renderToStaticMarkup}=require('react-dom/server');
const vite=await createServer({root:resolve('apps/web'),optimizeDeps:{noDiscovery:true,include:[]},server:{middlewareMode:true,hmr:false},appType:'custom'});
const original=globalThis.fetch;
let requests=0, renders=0;
try {
 const {cards,fixture}=await vite.ssrLoadModule('/src/dev/card-gallery.tsx');
 const {CustomerReadView,MerchantReadView,WritePreviewView,StoreResults}=await vite.ssrLoadModule('/src/ai-chat-parts.tsx');
 globalThis.fetch=()=>{requests++;throw Error('Gallery requested a network resource')};
 for (const card of cards){
  const variants=card.approval?['pending','completed','cancelled','expired','failed','changed']:[0,3,9];
  for(const variant of variants){
   const count=typeof variant==='number'?variant:1;
   let component,props;
   if(card.approval){
    component=WritePreviewView;
    props={mode:card.mode,sessionId:'fixture',storeId:'fixture',preview:{action:card.kind,confirmation_id:'fixture',state:variant,execution_available:variant==='pending',after:{store_name:'검수 식당'}}};
   }else if(card.kind==='search_external_places'){
    component=StoreResults;props={local:[{id:'sample',name:'검수 식당',address:'검수 주소',menu:[]}],legacy:[],limited:false};
   }else{
    component=card.mode==='customer'?CustomerReadView:MerchantReadView;
    props={view:fixture(card.kind,count,false)};
   }
   const markup=renderToStaticMarkup(React.createElement(component,props));
   if(card.kind==='external_references' && count===0) assert.equal(markup,'');
   else assert.ok(markup.includes('<section'),card.kind);
   assert.doesNotMatch(markup.replace(/<[^>]+>/g,''),/(?:undefined|NaN|Invalid Date)/,card.kind);
   renders++;
  }
 }
 assert.equal(requests,0);
 console.log({renders,requests,customer:cards.filter(c=>c.mode==='customer').length,merchant:cards.filter(c=>c.mode==='merchant').length,write:cards.filter(c=>c.write).length});
}finally{globalThis.fetch=original;await vite.close()}


const productionMode = await createServer({root:resolve('apps/web'),mode:'production',
 optimizeDeps:{noDiscovery:true,include:[]},server:{host:'127.0.0.1',port:18440,strictPort:false,hmr:false}});
try {
 await productionMode.listen();
 const origin='http://127.0.0.1:'+productionMode.httpServer.address().port;
 for (const path of ['/dev/ai-card-gallery','/src/dev/card-gallery.tsx']) {
  assert.equal((await fetch(origin+path)).status,404,path);
 }
 console.log('Production-mode gallery and source entry return 404');
}finally{await productionMode.close()}
