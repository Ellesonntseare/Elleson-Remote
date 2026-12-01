'use strict';
const $=id=>document.getElementById(id);
let devices=[], groups=[], selected=new Set(), streams=new Map(), disposed=false;
let layoutOrder=[];
try{layoutOrder=JSON.parse(localStorage.getItem('elleson_fleet_order')||'[]');if(!Array.isArray(layoutOrder))layoutOrder=[];}catch{layoutOrder=[];}
const initialGroup=new URLSearchParams(location.search).get('group')||'';
let activeGroup=initialGroup;
let controlEnabled=false, activeHost=null, heldButton=null, lastMove=0;
const heldKeys=new Set(), controlQueues=new Map(), inputDepth=new Map();
function remoteInput(id, packet){
 if(!controlEnabled||!id)return;
 if(packet.type==='move'&&(inputDepth.get(id)||0)>2)return;
 inputDepth.set(id,(inputDepth.get(id)||0)+1);
 const prev=controlQueues.get(id)||Promise.resolve();
 const queued=prev.catch(()=>{}).then(async()=>{
   const r=await fetch('/view/'+encodeURIComponent(id)+'/control',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(packet)});
   if(!r.ok){$('flow-active').textContent='Input unavailable for selected host';}
 }).catch(()=>{$('flow-active').textContent='Remote input reconnecting…';}).finally(()=>inputDepth.set(id,Math.max(0,(inputDepth.get(id)||1)-1)));
 controlQueues.set(id,queued);
}
function releaseKeys(){
 for(const code of heldKeys)remoteInput(activeHost,{type:'key',code,down:false});
 heldKeys.clear();
}
function switchHost(id){
 if(id===activeHost)return;
 releaseKeys();activeHost=id;
 const d=devices.find(x=>x.id===id);
 $('flow-active').textContent=controlEnabled&&d?'Controlling: '+d.name:'Move across previews to switch PCs';
 document.querySelectorAll('.preview').forEach(v=>v.classList.toggle('input-active',v.dataset.id===id));
}
function coords(view,e){
 const r=view.getBoundingClientRect();
 return {x:Math.max(0,Math.min(1,(e.clientX-r.left)/r.width)),
         y:Math.max(0,Math.min(1,(e.clientY-r.top)/r.height))};
}
function wireControl(view,id){
 view.dataset.id=id;view.tabIndex=0;view.setAttribute('aria-label','Mouse control for '+(devices.find(d=>d.id===id)?.name||'host'));
 view.addEventListener('pointerenter',()=>{if(controlEnabled)switchHost(id);});
 view.addEventListener('click',()=>switchHost(id));
 view.addEventListener('pointermove',e=>{
  if(!controlEnabled)return;
  switchHost(id);
  if(performance.now()-lastMove>85){lastMove=performance.now();remoteInput(id,{type:'move',...coords(view,e)});}
 });
 view.addEventListener('pointerdown',e=>{
  if(!controlEnabled||heldButton)return;
  e.preventDefault();view.focus();switchHost(id);
  heldButton={id,button:e.button===2?'right':e.button===1?'middle':'left'};
  remoteInput(id,{type:'button',...coords(view,e),button:heldButton.button,down:true});
 });
 view.addEventListener('pointerup',e=>{
  if(!heldButton)return;
  remoteInput(heldButton.id,{type:'button',...coords(view,e),button:heldButton.button,down:false});heldButton=null;
 });
 view.addEventListener('pointerleave',e=>{
  if(heldButton){remoteInput(heldButton.id,{type:'button',...coords(view,e),button:heldButton.button,down:false});heldButton=null;}
 });
 view.addEventListener('contextmenu',e=>{if(controlEnabled)e.preventDefault();});
 view.addEventListener('wheel',e=>{if(!controlEnabled)return;e.preventDefault();switchHost(id);remoteInput(id,{type:'wheel',delta:e.deltaY>0?-1:1});},{passive:false});
}

const list=async()=>{
 try{
  const r=await fetch('/api/devices',{cache:'no-store'});
  if(!r.ok)throw Error('Admin sign-in required. Go back to the dashboard.');
  devices=(await r.json()).devices||[];
  const g=await fetch('/api/groups',{cache:'no-store'});
  groups=g.ok?(await g.json()).groups||[]:[];
  if(activeGroup&&!groups.some(x=>x.id===activeGroup))activeGroup='';
  const groupSelect=$('group-filter');groupSelect.replaceChildren();
  const all=document.createElement('option');all.value='';all.textContent='All approved online PCs';groupSelect.append(all);
  for(const group of groups){const o=document.createElement('option');o.value=group.id;o.textContent=group.name;groupSelect.append(o);}
  groupSelect.value=activeGroup;
  const members=activeGroup?new Set(groups.find(x=>x.id===activeGroup)?.devices||[]):null;
  const valid=new Set(devices.filter(x=>x.online&&x.approved&&(!members||members.has(x.id))).map(x=>x.id));
  selected=new Set([...selected].filter(x=>valid.has(x)));
  if(!selected.size)selected=new Set([...valid].slice(0,4));
  const known=new Set(devices.map(d=>d.id));
  layoutOrder=layoutOrder.filter(x=>known.has(x));
  for(const x of known)if(!layoutOrder.includes(x))layoutOrder.push(x);
  draw();
 }catch(err){$('message').textContent=err.message;}
};
function draw(){
 const picker=$('picker');picker.replaceChildren();
 const online=devices.filter(x=>x.online&&x.approved);
 $('message').textContent=online.length?`${online.length} approved computers online · ${selected.size} of 4 previewed`:'No approved online computers available.';
 for(const d of devices.filter(x=>!activeGroup||(groups.find(g=>g.id===activeGroup)?.devices||[]).includes(x.id))){
  const l=document.createElement('label');l.className='choice';
  const box=document.createElement('input');box.type='checkbox';box.checked=selected.has(d.id);
  box.disabled=!(d.online&&d.approved)||(!box.checked&&selected.size>=4);
  box.addEventListener('change',()=>{if(box.checked)selected.add(d.id);else selected.delete(d.id);draw();});
  l.append(box,document.createTextNode(`${d.name} · ${d.approved?(d.online?'● Online':'○ Offline'):'Awaiting approval'}`));picker.append(l);
 }
 const grid=$('grid');grid.replaceChildren();
 for(const [id,item] of streams){if(!selected.has(id)){item.closed=true;item.controller?.abort();if(item.url)URL.revokeObjectURL(item.url);streams.delete(id);}}
 for(const id of layoutOrder.filter(x=>selected.has(x))){
  const d=devices.find(x=>x.id===id);if(!d)continue;
  const card=document.createElement('article');card.className='card';card.draggable=true;card.dataset.hostId=id;
  card.title='Drag to rearrange the workspace';
  card.addEventListener('dragstart',e=>{e.dataTransfer?.setData('text/plain',id);if(e.dataTransfer)e.dataTransfer.effectAllowed='move';});
  card.addEventListener('dragover',e=>{e.preventDefault();if(e.dataTransfer)e.dataTransfer.dropEffect='move';});
  card.addEventListener('drop',e=>{e.preventDefault();const from=e.dataTransfer?.getData('text/plain');if(!from||from===id||!selected.has(from))return;
    layoutOrder=layoutOrder.filter(x=>x!==from);layoutOrder.splice(layoutOrder.indexOf(id),0,from);localStorage.setItem('elleson_fleet_order',JSON.stringify(layoutOrder));draw();});
  const head=document.createElement('div');head.className='card-header';
  const title=document.createElement('div');const strong=document.createElement('strong');strong.textContent=d.name;
  const small=document.createElement('small');small.textContent='LAN neighbors: '+(d.lan_peers?.length||0);title.append(strong,small);
  const open=document.createElement('button');open.textContent='Open control';open.onclick=()=>location.assign('/view/'+encodeURIComponent(id)+'/');head.append(title,open);
  const view=document.createElement('div');view.className='preview';view.classList.toggle('flow-ready',controlEnabled);view.classList.toggle('input-active',activeHost===id);const img=document.createElement('img');img.alt='Live desktop preview for '+d.name;
  const status=document.createElement('span');status.textContent='Connecting…';view.append(img,status);card.append(head,view);grid.append(card);wireControl(view,id);
  let item=streams.get(id);if(!item){item={seq:-1,url:null,closed:false,controller:null};streams.set(id,item);poll(id,item);}
  item.img=img;item.status=status;
  if(item.url)img.src=item.url;
 }
 if(!selected.size){const empty=document.createElement('div');empty.className='empty';empty.textContent='Select one or more online PCs to see live previews.';grid.append(empty);}
}
async function poll(id,item){
 while(!disposed&&!item.closed){
  let delay=700;
  const poor=typeof navigator.connection?.effectiveType==='string'&&['slow-2g','2g','3g'].includes(navigator.connection.effectiveType);
  if(document.hidden)delay=4000;
  else if(controlEnabled&&activeHost===id)delay=320;
  else if(selected.size>=3||poor)delay=1400;
  try{
   const c=new AbortController();item.controller=c;
   const timeout=setTimeout(()=>c.abort(),6000);
   let r;try{r=await fetch('/view/'+encodeURIComponent(id)+'/thumb?after='+item.seq,{signal:c.signal,cache:'no-store'});}finally{clearTimeout(timeout);}
   if(item.closed||disposed)break;
   if(r.status===204){item.status.textContent='Live preview';}
   else if(r.ok){const seq=Number(r.headers.get('X-Frame-Seq'));if(Number.isFinite(seq))item.seq=seq;const url=URL.createObjectURL(await r.blob());const prev=item.url;item.url=url;if(item.img)item.img.src=url;if(prev)URL.revokeObjectURL(prev);item.status.textContent='Live preview';}
   else{item.status.textContent=r.status===401?'Sign in required':'Host offline';item.failures=(item.failures||0)+1;delay=Math.min(10000,1200*2**Math.min(item.failures,4));}
   if(r.ok || r.status===204)item.failures=0;
  }catch(err){if(!item.closed){item.status&&(item.status.textContent='Reconnecting…');item.failures=(item.failures||0)+1;delay=Math.min(10000,1200*2**Math.min(item.failures,4));}}
  await new Promise(resolve=>setTimeout(resolve,delay));
 }
}
$('refresh').onclick=list;
$('group-filter').onchange=e=>{activeGroup=e.target.value;selected.clear();activeHost=null;history.replaceState(null,'',activeGroup?'/fleet/?group='+encodeURIComponent(activeGroup):'/fleet/');list();};
$('reorder').onclick=()=>{layoutOrder=devices.map(d=>d.id);localStorage.setItem('elleson_fleet_order',JSON.stringify(layoutOrder));draw();};
window.addEventListener('pagehide',()=>{disposed=true;for(const x of streams.values()){x.closed=true;x.controller?.abort();if(x.url)URL.revokeObjectURL(x.url);}});
list();setInterval(()=>{if(!disposed)list();},10000);

$('flow-toggle').onchange=e=>{
 if(!e.target.checked){releaseKeys();if(heldButton){remoteInput(heldButton.id,{type:'button',button:heldButton.button,x:0.5,y:0.5,down:false});heldButton=null;}activeHost=null;}
 controlEnabled=e.target.checked;
 $('flow-active').textContent=controlEnabled?'Move your cursor across the previews to switch host control. Click a tile to type.':'Control off';
 document.querySelectorAll('.preview').forEach(v=>v.classList.toggle('flow-ready',controlEnabled));
};
window.addEventListener('keydown',e=>{
 if(!controlEnabled||!activeHost||e.code==='Escape'||e.target instanceof HTMLInputElement||heldKeys.has(e.code))return;
 if(e.ctrlKey&&(e.code==='KeyL'||e.code==='KeyR'||e.code==='KeyW'||e.code==='KeyT'))return;
 heldKeys.add(e.code);e.preventDefault();remoteInput(activeHost,{type:'key',code:e.code,down:true});
});
window.addEventListener('keyup',e=>{
 if(!heldKeys.has(e.code))return;
 heldKeys.delete(e.code);e.preventDefault();remoteInput(activeHost,{type:'key',code:e.code,down:false});
});
window.addEventListener('blur',()=>{if(heldButton){remoteInput(heldButton.id,{type:'button',button:heldButton.button,x:0.5,y:0.5,down:false});heldButton=null;}releaseKeys();});
