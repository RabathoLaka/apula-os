import { createServer } from 'node:http';
import { readFile } from 'node:fs/promises';
import { isAbsolute } from 'node:path';
const PNG = Buffer.from('89504e470d0a1a0a','hex');
const MAX_PNG = 20 * 1024 * 1024;
const err = (status,message) => Object.assign(new Error(message),{status});
export function config(e=process.env) {
 const endpoint=new URL(e.APPIUM_URL||'http://127.0.0.1:4723');
 if (!['http:','https:'].includes(endpoint.protocol)||endpoint.username||endpoint.password||endpoint.search||endpoint.hash) throw Error('Invalid APPIUM_URL.');
 const mode=e.APULA_MODE||'simulator'; if(!['simulator','device'].includes(mode)) throw Error('APULA_MODE must be simulator or device.');
 const app=e.APULA_APP||''; if(app&&(!isAbsolute(app)||!app.endsWith('.app')||mode!=='simulator')) throw Error('APULA_APP must be an absolute simulator .app path.');
 const bundle=e.APULA_BUNDLE_ID||''; if(!app&&!/^[a-zA-Z0-9]+(?:[.][a-zA-Z0-9_-]+)+$/.test(bundle)) throw Error('Set APULA_BUNDLE_ID to an installed app or APULA_APP to your simulator build.');
 if(mode==='device'&&!e.APULA_UDID) throw Error('Set APULA_UDID for a real device.');
 const caps={platformName:'iOS','appium:automationName':'XCUITest','appium:noReset':true,'appium:newCommandTimeout':180,
   ...(e.APULA_UDID?{'appium:udid':e.APULA_UDID}:{}),
   ...(e.APULA_IOS_VERSION?{'appium:platformVersion':e.APULA_IOS_VERSION}:{}),
   ...(mode==='simulator'&&!e.APULA_UDID?{'appium:deviceName':e.APULA_DEVICE_NAME||'iPhone 17'}:{}),
   ...(e.APULA_WDA_BUNDLE_ID?{'appium:updatedWDABundleId':e.APULA_WDA_BUNDLE_ID}:{}),
   ...(e.APULA_TEAM_ID?{'appium:xcodeOrgId':e.APULA_TEAM_ID,'appium:xcodeSigningId':'Apple Development'}:{}),
   ...(app?{'appium:app':app}:{'appium:bundleId':bundle})};
 return {endpoint:endpoint.href.replace(/\/$/,''),mode,caps};
}
async function body(req) {
 if(req.headers['content-type']?.split(';')[0]!=='application/json') throw err(415,'Expected application/json.');
 let len=0;const chunks=[];
 for await(const ch of req){len+=ch.length;if(len>4096)throw err(413,'Request too large.');chunks.push(ch);}
 try {const v=JSON.parse(Buffer.concat(chunks).toString());if(v===null||Array.isArray(v)||typeof v!=='object')throw Error();return v;}catch{throw err(400,'Invalid JSON object.');}
}
export function gesture(v,rect){
 const {x,y,x2=x,y2=y,hold=50}=v;if(![x,y,x2,y2].every(n=>typeof n==='number'&&n>=0&&n<=1)||!Number.isInteger(hold)||hold<40||hold>1500)throw err(400,'Invalid gesture.');
 function pos(a,b){return {x:Math.round(a*(rect.width-1)),y:Math.round(b*(rect.height-1))};}
 const actions=[{type:'pointerMove',duration:0,origin:'viewport',...pos(x,y)},{type:'pointerDown',button:0}];
 if(x===x2&&y===y2)actions.push({type:'pause',duration:hold});else actions.push({type:'pointerMove',duration:hold,origin:'viewport',...pos(x2,y2)});
 actions.push({type:'pointerUp',button:0});return {actions:[{type:'pointer',id:'finger',parameters:{pointerType:'touch'},actions}]};
}
export function makeServer(cfg,{wire=fetch}={}){
 let session=null, busy=false, rect=null, lastShot=0;
 async function appium(path,method='GET',data){
   let res,reply;
   try{res=await wire(cfg.endpoint+path,{method,headers:{'content-type':'application/json'},body:data===undefined?undefined:JSON.stringify(data),signal:AbortSignal.timeout(method==='POST'&&path==='/session'?125000:25000)});reply=await res.json();}
   catch{throw err(502,'Unable to reach Appium. Check the host and server log.');}
   if(!res.ok||reply.value?.error){
     if(reply.value?.error==='invalid session id'){session=null;rect=null;throw err(409,'Device session expired. Start a new session.');}
     throw err(502,'Appium rejected the request. Check the host log for device, app or signing details.');
   }return reply.value;
 }
 const path = (p='')=>'/session/'+encodeURIComponent(session)+p;
 async function handle(req,res){
   const headers={'x-content-type-options':'nosniff','referrer-policy':'no-referrer','cache-control':'no-store','content-security-policy':"default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' blob:; frame-ancestors 'none'; object-src 'none'; base-uri 'none'"};
   function send(code,val,mime='application/json'){res.writeHead(code,{...headers,'content-type':mime});res.end(mime==='application/json'?JSON.stringify(val):val);}
   try{
     if(!/^(?:127\.0\.0\.1|localhost)(?::[0-9]{1,5})?$/.test(req.headers.host||''))throw err(403,'Loopback host required.');
     if(req.headers['sec-fetch-site']==='cross-site')throw err(403,'Cross-site request refused.');
     const {pathname}=new URL(req.url,'http://localhost');
     const assets={'/':['index.html','text/html; charset=utf-8'],'/app.mjs':['app.mjs','text/javascript; charset=utf-8'],'/style.css':['style.css','text/css; charset=utf-8']};
     if(req.method==='GET'&&Object.hasOwn(assets,pathname)){const [file,mime]=assets[pathname];return send(200,await readFile(new URL('./'+file,import.meta.url)),mime);}
     if(pathname==='/api/status'&&req.method==='GET')return send(200,{connected:!!session,busy,mode:cfg.mode});
     const routes={'/api/start':'POST','/api/stop':'POST','/api/frame':'GET','/api/gesture':'POST','/api/type':'POST','/api/activate':'POST'};
     if(!Object.hasOwn(routes,pathname))throw err(404,'Unknown route.');
     if(req.method!==routes[pathname])throw err(405,'Method not allowed.');
     if(req.method==='POST'&&req.headers.origin!=='http://'+req.headers.host)throw err(403,'Same-origin request required.');
     if(busy)throw err(429,'Device busy. Retry shortly.');
     busy=true;
     try{
       const data=req.method==='POST'?await body(req):null;
       if(pathname==='/api/start'){
         if(!session){const info=await appium('/session','POST',{capabilities:{alwaysMatch:cfg.caps,firstMatch:[{}]}});if(typeof info?.sessionId!=='string')throw err(502,'Appium returned no session.');session=info.sessionId;rect=null;lastShot=0;}
         return send(200,{connected:true,mode:cfg.mode});
       }
       if(!session)throw err(409,'Start the device session first.');
       if(pathname==='/api/stop'){await appium(path(),'DELETE');session=null;rect=null;return send(200,{connected:false});}
       if(pathname==='/api/frame'){
         if(Date.now()-lastShot<350)throw err(429,'Frame requested too soon.');lastShot=Date.now();
         const payload=await appium(path('/screenshot'));
         if(typeof payload!=='string'||payload.length>MAX_PNG*1.37)throw err(502,'Invalid screenshot.');
         const buf=Buffer.from(payload,'base64');if(buf.length>MAX_PNG||!buf.subarray(0,8).equals(PNG))throw err(502,'Invalid screenshot.');
         return send(200,buf,'image/png');
       }
       if(pathname==='/api/activate'){
         const bundleId=cfg.caps['appium:bundleId'];if(!bundleId)throw err(409,'Restart the simulator session to relaunch a file-based app.');
         await appium(path('/execute/sync'),'POST',{script:'mobile: activateApp',args:[{bundleId}]});
       }
       if(pathname==='/api/gesture'){
         rect=await appium(path('/window/rect'));
         if(!Number.isFinite(rect?.width)||!Number.isFinite(rect?.height)||rect.width<2||rect.height<2)throw err(502,'Invalid device viewport.');
         await appium(path('/actions'),'POST',gesture(data,rect));
       }
       if(pathname==='/api/type'){
         if(typeof data.text!=='string'||[...data.text].length>350||!data.text||/[\u0000-\u0008\u000b-\u001f]/.test(data.text))throw err(400,'Enter 1 to 350 characters of normal text.');
         const el=await appium(path('/element/active'));const key=el?.['element-6066-11e4-a52e-4f735466cecf'];
         if(typeof key!=='string')throw err(409,'Tap a text field first.');
         await appium(path('/element/'+encodeURIComponent(key)+'/value'),'POST',{text:data.text});
       }
       return send(200,{ok:true});
     }finally{busy=false;}
   }catch(e){return send(e.status||500,{error:e.status?e.message:'Unexpected server error.'});}
 }
 const server=createServer(handle);
 return {server,async shutdown(){if(session){try{await appium(path(),'DELETE');}catch{}session=null;}server.close();}};
}
