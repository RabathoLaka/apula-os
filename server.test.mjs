import test from 'node:test';import assert from 'node:assert/strict';import {once} from 'node:events';
import {config,gesture,makeServer} from './server.mjs';
const b='com.example.App';const sig=Buffer.from('89504e470d0a1a0a','hex');
test('configure simulator or hardware; reject retail IPA and missing UDID',()=>{
 assert.equal(config({APULA_BUNDLE_ID:b}).caps['appium:bundleId'],b);
 assert.equal(config({APULA_MODE:'device',APULA_BUNDLE_ID:b,APULA_UDID:'paired-device'}).caps['appium:udid'],'paired-device');
 assert.equal(config({APULA_APP:'/tmp/Demo.app'}).caps['appium:app'],'/tmp/Demo.app');
 assert.throws(()=>config({APULA_APP:'/tmp/Retail.ipa'}));assert.throws(()=>config({APULA_MODE:'device',APULA_BUNDLE_ID:b}));
 assert.throws(()=>config({APPIUM_URL:'file:///tmp/endpoint',APULA_BUNDLE_ID:b}));
});
test('tap and swipe positions use real viewport dimensions',()=>{
 const r={width:391,height:845};assert.deepEqual(gesture({x:1,y:1},r).actions[0].actions[0],{type:'pointerMove',duration:0,origin:'viewport',x:390,y:844});
 assert.equal(gesture({x:0,y:1,x2:0,y2:0},r).actions[0].actions[2].y,0);assert.throws(()=>gesture({x:-1,y:0},r));
});
test('browser/API session, screenshot, controls and local access',async t=>{
 const calls=[];let expire=false;const {server,shutdown}=makeServer(config({APULA_BUNDLE_ID:b}),{wire:async(url,request)=>{
   const path=new URL(url).pathname;calls.push([path,request.method,request.body?JSON.parse(request.body):null]);
   if(path==='/session')return Response.json({value:{sessionId:'ios-1'}});
   if(path.endsWith('/screenshot'))return expire?Response.json({value:{error:'invalid session id'}},{status:404}):Response.json({value:sig.toString('base64')});
   if(path.endsWith('/rect'))return Response.json({value:{width:391,height:844}});
   if(path.endsWith('/element/active'))return Response.json({value:{'element-6066-11e4-a52e-4f735466cecf':'focus'}});
   return Response.json({value:null});
 }});
 server.listen(0,'127.0.0.1');await once(server,'listening');t.after(shutdown); const base='http://127.0.0.1:'+server.address().port;
 const get=path=>fetch(base+path);const post=(path,params={},origin=base)=>fetch(base+'/api/'+path,{method:'POST',headers:{origin,'content-type':'application/json'},body:JSON.stringify(params)});
 assert.match(await (await get('/')).text(),/Apula OS/);
 assert.equal((await post('start',{},'https://other.invalid')).status,403);
 assert.equal((await get('/api/frame')).status,409);
 assert.equal((await post('start')).status,200);
 assert.equal((await post('start')).status,200);
 assert.equal(calls.filter(c=>c[0]==='/session').length,1);
 const shot=await get('/api/frame');assert.equal(shot.headers.get('content-type'),'image/png');assert.deepEqual(Buffer.from(await shot.arrayBuffer()),sig);
 assert.equal((await post('gesture',{x:.3,y:.4,x2:.5,y2:.6,hold:400})).status,200);
 assert.equal((await post('gesture',{x:1.2,y:1})).status,400);
 assert.equal((await post('type',{text:'hello'})).status,200);
 assert.equal((await post('activate')).status,200);
 assert.equal((await post('stop')).status,200);
 assert.equal((await post('start')).status,200);
 expire=true;assert.equal((await get('/api/frame')).status,409);
 assert.equal((await (await get('/api/status')).json()).connected,false);
 assert.ok(calls.some(x=>x[0]==='/session/ios-1/element/focus/value'&&x[2].text==='hello'));
});
