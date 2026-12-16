const $=id=>document.getElementById(id), screen=$('screen');let active=false,mutating=false,frameBusy=false,frameURL='',startPoint=null;
async function req(route,data){
 const r=await fetch('/api/'+route,data===undefined?{}:{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify(data)});
 if(!r.ok){const d=await r.json().catch(()=>({}));throw Object.assign(new Error(d.error||'Request failed.'),{status:r.status});}return route==='frame'?r.blob():r.json();
}
function state(next){active=next;for(const id of ['stop','launch','send','text'])$(id).disabled=!next||mutating;$('start').disabled=next||mutating;$('save').disabled=!next||!frameURL;screen.hidden=!(next&&frameURL);$('empty').hidden=!screen.hidden;if(!next&&frameURL){URL.revokeObjectURL(frameURL);frameURL='';screen.removeAttribute('src');}$('state').textContent=next?'Device connected':'No session';}
async function mutate(route,data={}){if(mutating)return;mutating=true;while(frameBusy)await new Promise(r=>setTimeout(r,25));state(active);$('notice').textContent='';try{const d=await req(route,data);if('connected'in d)state(d.connected);}catch(e){$('notice').textContent=e.message;if(e.status===409&&e.message.includes('session'))state(false);}finally{mutating=false;state(active);}}
async function refresh(){if(!active||mutating||document.hidden||frameBusy)return;frameBusy=true;try{const shot=await req('frame');const newURL=URL.createObjectURL(shot);const old=frameURL;frameURL=newURL;screen.src=frameURL;if(old)URL.revokeObjectURL(old);state(active);}catch(e){if(e.status===409)state(false);if(e.status!==429)$('notice').textContent=e.message;}finally{frameBusy=false;}}
function pos(e){const b=screen.getBoundingClientRect();const clip=x=>Math.max(0,Math.min(1,x));return [clip((e.clientX-b.left)/b.width),clip((e.clientY-b.top)/b.height)];}
screen.onpointerdown=e=>{if(!e.isPrimary||e.button!==0)return;startPoint={at:performance.now(),pos:pos(e),id:e.pointerId};screen.setPointerCapture(e.pointerId);};
screen.onpointercancel=()=>{startPoint=null;};
screen.onpointerup=e=>{if(!startPoint||e.pointerId!==startPoint.id)return;const [x,y]=startPoint.pos;let [x2,y2]=pos(e);if(Math.hypot(x2-x,y2-y)<0.025){x2=x;y2=y;}const hold=Math.max(40,Math.min(1500,Math.round(performance.now()-startPoint.at)));startPoint=null;void mutate('gesture',{x,y,x2,y2,hold});};
$('start').onclick=()=>void mutate('start');$('stop').onclick=()=>void mutate('stop');$('launch').onclick=()=>void mutate('activate');$('save').onclick=()=>{if(!frameURL)return;const a=document.createElement('a');a.href=frameURL;a.download='apula-frame.png';a.click();};
$('typing').onsubmit=e=>{e.preventDefault();const field=$('text');if(field.value)void mutate('type',{text:field.value});};
req('status').then(d=>state(d.connected)).catch(e=>{$('notice').textContent=e.message;});setInterval(()=>void refresh(),900);
