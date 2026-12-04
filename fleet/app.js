'use strict';
const $=id=>document.getElementById(id);
let devices=[], groups=[], selected=new Set(), streams=new Map(), disposed=false;
let layoutOrder=[];
try{layoutOrder=JSON.parse(localStorage.getItem('elleson_fleet_order')||'[]');if(!Array.isArray(layoutOrder))layoutOrder=[];}catch{layoutOrder=[];}
const initialGroup=new URLSearchParams(location.search).get('group')||'';
let activeGroup=initialGroup;
let requestedGroup=initialGroup;
const groupSelections=new Map();
const choices=new Map();
let listRequest=0;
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
 const request=++listRequest;
 try{
  const [deviceResponse,groupResponse]=await Promise.all([
   fetch('/api/devices',{cache:'no-store'}),fetch('/api/groups',{cache:'no-store'})
  ]);
  if(!deviceResponse.ok||!groupResponse.ok)throw Error('Unable to refresh the screen wall.');
  const [deviceData,groupData]=await Promise.all([deviceResponse.json(),groupResponse.json()]);
  if(disposed||request!==listRequest)return;
  devices=deviceData.devices||[];
  groups=groupData.groups||[];
  activeGroup=groups.some(g=>g.id===requestedGroup)?requestedGroup:'';
  requestedGroup=activeGroup;
  const groupSelect=$('group-filter');
  const options=[{id:'',name:'All approved online PCs'},...groups];
  if(options.length!==groupSelect.length||options.some((g,i)=>g.id!==groupSelect.options[i].value||g.name!==groupSelect.options[i].text)){
   groupSelect.replaceChildren(...options.map(g=>new Option(g.name,g.id)));
  }
  groupSelect.value=activeGroup;
  const members=activeGroup?new Set(groups.find(g=>g.id===activeGroup).devices):null;
  const eligible=devices.filter(d=>d.approved&&(!members||members.has(d.id)));
  if(!groupSelections.has(activeGroup)){
   groupSelections.set(activeGroup,new Set(eligible.filter(d=>d.online).slice(0,4).map(d=>d.id)));
  }
  const desired=groupSelections.get(activeGroup);
  const eligibleIds=new Set(eligible.map(d=>d.id));
  for(const id of desired)if(!eligibleIds.has(id))desired.delete(id);
  selected=new Set(eligible.filter(d=>d.online&&desired.has(d.id)).map(d=>d.id));
  const known=new Set(devices.map(d=>d.id));
  layoutOrder=layoutOrder.filter(x=>known.has(x));
  for(const x of known)if(!layoutOrder.includes(x))layoutOrder.push(x);
  draw();
 }catch(err){if(request===listRequest)$('message').textContent=err.message;}
};
function draw(){
 const picker=$('picker');
 const desired=groupSelections.get(activeGroup);
 if(!desired)return;
 const online=devices.filter(x=>x.online&&x.approved);
 $('message').textContent=online.length?online.length+' approved computers online · '+selected.size+' of 4 previewed':'No approved online computers available.';
 const group=groups.find(g=>g.id===activeGroup);
 const visible=devices.filter(d=>!group||group.devices.includes(d.id));
 const visibleIds=new Set(visible.map(d=>d.id));
 for(const [id,label] of choices)if(!visibleIds.has(id)){label.remove();choices.delete(id);}
 let next=picker.firstElementChild;
 for(const d of visible){
  let label=choices.get(d.id);
  if(!label){
   label=document.createElement('label');label.className='choice';
   const box=document.createElement('input');box.type='checkbox';
   box.addEventListener('change',()=>{
    const selection=groupSelections.get(activeGroup);
    if(box.checked){selection.add(d.id);selected.add(d.id);}
    else{selection.delete(d.id);selected.delete(d.id);}
    draw();
   });
   label.append(box,document.createTextNode(''));choices.set(d.id,label);
  }
  const box=label.firstElementChild;
  box.checked=desired.has(d.id);
  box.disabled=!box.checked&&(!(d.online&&d.approved)||desired.size>=4);
  const text=d.name+' · '+(d.approved?(d.online?'● Online':'○ Offline'):'Awaiting approval');
  if(label.lastChild.data!==text)label.lastChild.data=text;
  if(label!==next)picker.insertBefore(label,next);
  next=label.nextElementSibling;
 }
 const grid=$('grid');
 if(activeHost&&!selected.has(activeHost))switchHost(null);
 for(const [id,item] of streams){if(!selected.has(id)){item.card.remove();item.closed=true;item.controller?.abort();if(item.url)URL.revokeObjectURL(item.url);streams.delete(id);}}
 if(selected.size)grid.querySelector('.empty')?.remove();
 let nextCard=grid.firstElementChild;
 for(const id of layoutOrder.filter(x=>selected.has(x))){
  const d=devices.find(x=>x.id===id);if(!d)continue;
  let item=streams.get(id);
  if(!item){
   const card=document.createElement('article');card.className='card';card.draggable=true;card.dataset.hostId=id;
   card.title='Drag to rearrange the workspace';
   card.addEventListener('dragstart',e=>{e.dataTransfer?.setData('text/plain',id);if(e.dataTransfer)e.dataTransfer.effectAllowed='move';});
   card.addEventListener('dragover',e=>{e.preventDefault();if(e.dataTransfer)e.dataTransfer.dropEffect='move';});
   card.addEventListener('drop',e=>{e.preventDefault();const from=e.dataTransfer?.getData('text/plain');if(!from||from===id||!selected.has(from))return;
     layoutOrder=layoutOrder.filter(x=>x!==from);layoutOrder.splice(layoutOrder.indexOf(id),0,from);localStorage.setItem('elleson_fleet_order',JSON.stringify(layoutOrder));draw();});
   const head=document.createElement('div');head.className='card-header';
   const title=document.createElement('div');const strong=document.createElement('strong');
   const small=document.createElement('small');title.append(strong,small);
   const open=document.createElement('button');open.textContent='Open control';open.onclick=()=>location.assign('/view/'+encodeURIComponent(id)+'/');head.append(title,open);
   const view=document.createElement('div');view.className='preview';view.classList.toggle('flow-ready',controlEnabled);view.classList.toggle('input-active',activeHost===id);const img=document.createElement('img');img.alt='Live desktop preview for '+d.name;
   const status=document.createElement('span');status.textContent='Connecting…';view.append(img,status);card.append(head,view);wireControl(view,id);
   item={seq:-1,url:null,closed:false,controller:null,card,img,status,strong,small,view};
   streams.set(id,item);poll(id,item);
  }
  if(item.strong.textContent!==d.name){
   item.strong.textContent=d.name;
   item.img.alt='Live desktop preview for '+d.name;
   item.view.setAttribute('aria-label','Mouse control for '+d.name);
  }
  const neighbors='LAN neighbors: '+(d.lan_peers?.length||0);
  if(item.small.textContent!==neighbors)item.small.textContent=neighbors;
  if(item.card!==nextCard)grid.insertBefore(item.card,nextCard);
  nextCard=item.card.nextElementSibling;
 }
 if(!selected.size&&!grid.firstElementChild){const empty=document.createElement('div');empty.className='empty';empty.textContent='Select one or more online PCs to see live previews.';grid.append(empty);}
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
   if(r.status===204){item.status.textContent=item.url?'Live preview':'Waiting for first frame…';}
   else if(r.ok){const seq=Number(r.headers.get('X-Frame-Seq'));if(Number.isFinite(seq))item.seq=seq;const blob=await r.blob();if(item.closed||disposed)break;const url=URL.createObjectURL(blob);const prev=item.url;item.url=url;if(item.img)item.img.src=url;if(prev)URL.revokeObjectURL(prev);item.status.textContent='Live preview';}
   else{item.status.textContent=r.status===401?'Sign in required':'Host offline';item.failures=(item.failures||0)+1;delay=Math.min(10000,1200*2**Math.min(item.failures,4));}
   if(r.ok || r.status===204)item.failures=0;
  }catch(err){if(!item.closed){item.status&&(item.status.textContent='Reconnecting…');item.failures=(item.failures||0)+1;delay=Math.min(10000,1200*2**Math.min(item.failures,4));}}
  await new Promise(resolve=>setTimeout(resolve,delay));
 }
}
$('refresh').onclick=list;
$('group-filter').onchange=e=>{switchHost(null);requestedGroup=e.target.value;history.replaceState(null,'',requestedGroup?'/fleet/?group='+encodeURIComponent(requestedGroup):'/fleet/');list();};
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
