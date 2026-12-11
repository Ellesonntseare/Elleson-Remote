'use strict';
const $=id=>document.getElementById(id);
const api=async(path,opt={})=>{const r=await fetch(path,{cache:'no-store',credentials:'same-origin',...opt});let d={};try{d=await r.json();}catch{}if(!r.ok)throw Error(d.error||'Request failed');return d;};
const post=(path,data)=>api(path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)});
const visible=(id,on)=>{$(id).hidden=!on;};
let devices=[],activeId=null,filter='all',updating=false,previewRequest=0,previewPending=false;
function setActiveHost(id){
 if(activeId===id)return;
 deviceRows.get(activeId)?.button.classList.remove('selected');
 activeId=id;
 deviceRows.get(id)?.button.classList.add('selected');
 resetPreview('Waiting for live screen');
}
function connectionStatus(id,state,message){
 const label=$(id);
 if(label.textContent!==message)label.textContent=message;
 label.parentElement.dataset.status=state;
}
let routeKey='',routeController=null,routeCheckedAt=0;
function cancelRoute(){
 routeController?.abort();
 routeController=null;
 routeKey='';
}
async function checkPublicRoute(url,instance){
 if(!url||!instance){
  cancelRoute();
  connectionStatus('routeStatus','checking','Public route · Not configured');
  return;
 }
 const key=url+' '+instance;
 if(routeKey===key&&(routeController||Date.now()-routeCheckedAt<30000))return;
 cancelRoute();
 routeKey=key;
 const controller=new AbortController();
 routeController=controller;
 const timer=setTimeout(()=>controller.abort(),4500);
 try{
  const response=await fetch(new URL('/api/agent/reachability',url),{
   credentials:'omit',redirect:'error',cache:'no-store',referrerPolicy:'no-referrer',signal:controller.signal
  });
  if(!response.ok)throw Error();
  const data=await response.json();
  if(routeController!==controller)return;
  const matches=data.instance===instance;
  connectionStatus('routeStatus',matches?'online':'offline',matches?'Public route · Connected':'Public route · Different hub');
 }catch{
  if(routeController===controller)connectionStatus('routeStatus','offline','Public route · Unreachable from this PC');
 }finally{
  clearTimeout(timer);
  if(routeController===controller){routeController=null;routeCheckedAt=Date.now();}
 }
}
function statusFor(d){return !d.approved?'Pending':d.online?'Online':'Offline';}
function selectDevice(id){
 if(!devices.some(d=>d.id===id))return;
 setActiveHost(id);
 try{sessionStorage.setItem('elleson_selected_host',id);}catch{}
 renderSelected();loadPreview();
}
function cycleHost(offset){
 const candidates=devices.filter(d=>d.approved&&d.online);
 if(!candidates.length)return;
 const current=candidates.findIndex(d=>d.id===activeId);
 const next=current<0?(offset<0?candidates.length-1:0):(current+offset+candidates.length)%candidates.length;
 selectDevice(candidates[next].id);
}
$('previousHost').onclick=()=>cycleHost(-1);
$('nextHost').onclick=()=>cycleHost(1);
const deviceRows=new Map();
const emptyList=document.createElement('div');
emptyList.className='preview-empty';
emptyList.style.minHeight='150px';

function createDeviceRow(id){
 const button=document.createElement('button');
 button.type='button';
 button.className='device';
 const icon=document.createElement('span');
 icon.className='device-icon';
 icon.textContent='▣';
 const owner=document.createElement('span');
 owner.className='device-owner';
 const title=document.createElement('strong');
 const badge=document.createElement('span');
 owner.append(title);
 button.append(icon,owner,badge);
 button.addEventListener('click',()=>selectDevice(id));
 return {button,title,badge};
}
function renderDevices(){
 const list=$('devices');
 const term=$('deviceFilter').value.trim().toLowerCase();
 const rows=devices.filter(d=>(filter==='all'||(filter==='online'&&d.online&&d.approved)||(filter==='pending'&&!d.approved))&&d.name.toLowerCase().includes(term));
 const visibleIds=new Set(rows.map(d=>d.id));
 for(const [id,row] of deviceRows){
   if(!visibleIds.has(id)){row.button.remove();deviceRows.delete(id);}
 }
 if(!rows.length){
   const message=devices.length?'No matching computers.':'No computers registered.';
   if(emptyList.textContent!==message)emptyList.textContent=message;
   if(!emptyList.parentNode)list.append(emptyList);
   return;
 }
 emptyList.remove();
 let next=list.firstElementChild;
 for(const d of rows){
   let row=deviceRows.get(d.id);
   if(!row){row=createDeviceRow(d.id);deviceRows.set(d.id,row);}
   if(row.title.textContent!==d.name){
     row.title.textContent=d.name;
     row.button.setAttribute('aria-label','Select '+d.name);
   }
   const status=statusFor(d);
   if(row.badge.textContent!==status){
     row.badge.textContent=status;
     row.badge.className='status-pill '+(d.approved?(d.online?'online':''):'pending');
   }
   row.button.classList.toggle('selected',activeId===d.id);
   if(row.button!==next)list.insertBefore(row.button,next);
   next=row.button.nextElementSibling;
 }
}
function renderSelected(){
 const d=devices.find(x=>x.id===activeId);
 const hostState=d?(d.online?'Online':'Offline'):'None';
 connectionStatus('hostStatus',d?.online?'online':d?'offline':'checking','Selected PC · '+hostState);
 const online=devices.filter(x=>x.approved&&x.online);
 const canCycle=online.length>(online.some(x=>x.id===activeId)?1:0);
 $('previousHost').disabled=$('nextHost').disabled=!canCycle;
 $('removeSelected').disabled=!d;
 $('wakeSelected').disabled=!d?.approved||!!d?.online||!d?.wake?.available;
 $('wakeStatus').textContent=d?.online?'':d?.wake?.message||'';
 $('openChat').textContent=d?.approved?'✉ Chat with '+d.name:'✉ Group chat';
 if(!d){$('selectedName').textContent='Select a host';$('selectedBadge').textContent='No selection';$('selectedBadge').className='status-pill';$('detailConnection').textContent='—';$('detailHeartbeat').textContent='—';$('detailCapture').textContent='—';$('detailSharing').textContent='—';$('connectSelected').disabled=true;visible('approvalRow',false);$('diagnosticsText').replaceChildren();resetPreview('No computer selected');return;}
 $('selectedName').textContent=d.name;$('selectedBadge').textContent=statusFor(d);$('selectedBadge').className='status-pill '+(d.approved?(d.online?'online':''):'pending');
 $('connectSelected').disabled=!(d.online&&d.approved);visible('approvalRow',!d.approved);$('detailConnection').textContent=d.online?'Secure hub':'Not connected';$('detailHeartbeat').textContent=d.last_seen_seconds==null?'Not available':d.last_seen_seconds+'s ago';$('detailCapture').textContent=d.health?.capture_error?'Check diagnostics':d.health?.screen?'Available':'Not available';$('detailSharing').textContent=(d.health?.audio_allowed?'Audio on':'Audio off')+' / '+(d.health?.clipboard_allowed?'Clipboard on':'Clipboard off');
 const extra=['Owner: '+d.name,'Machine: '+(d.machine||'Unknown'),'Device ID: '+d.id,'LAN peers: '+(d.lan_peers?.length||0),'Stream FPS: '+(d.health?.capture_fps??'Unknown'),'Capture error: '+(d.health?.capture_error||'None reported'),'Agent error: '+(d.health?.agent_error||'None reported')];$('diagnosticsText').replaceChildren(...extra.map(s=>{let x=document.createElement('div');x.textContent=s;return x;}));
 if(!d.online||!d.approved)resetPreview(d.approved?'Computer is offline':'Waiting for approval');
}
function resetPreview(title){++previewRequest;previewPending=false;$('previewImage').hidden=true;$('previewImage').removeAttribute('src');visible('previewEmpty',true);$('previewTitle').textContent=title;$('previewStatus').textContent=title;}
async function loadPreview(){
 const d=devices.find(x=>x.id===activeId);if(previewPending||!d||!d.online||!d.approved||$('dashboard').hidden||document.hidden)return;
 const id=d.id, request=++previewRequest;
 previewPending=true;
 const img=new Image();
 img.onload=()=>{
   if(activeId!==id||request!==previewRequest)return;
   previewPending=false;
   $('previewImage').src=img.src;$('previewImage').hidden=false;visible('previewEmpty',false);
   $('previewStatus').textContent='Live screen received';
 };
 img.onerror=()=>{
   if(activeId===id&&request===previewRequest)resetPreview('Preview unavailable');
 };
 img.src='/view/'+encodeURIComponent(id)+'/thumb?ts='+Date.now();
}
$('deviceFilter').oninput=renderDevices;
document.querySelectorAll('[data-filter]').forEach(b=>b.addEventListener('click',()=>{filter=b.dataset.filter;document.querySelectorAll('[data-filter]').forEach(x=>x.classList.toggle('selected',x===b));renderDevices();}));
$('refresh').onclick=()=>update();
$('connectSelected').onclick=()=>{const d=devices.find(x=>x.id===activeId);if(d&&d.online&&d.approved)location.assign('/view/'+encodeURIComponent(d.id)+'/');};
$('openChat').onclick=()=>{
 const selected=devices.find(d=>d.id===activeId&&d.approved);
 location.assign('/chat/?room='+encodeURIComponent(selected?.id||'all'));
};
$('openBroadcast').onclick=()=>location.assign('/broadcast/');
$('wakeSelected').onclick=async()=>{
 const id=activeId;if(!id)return;
 $('wakeSelected').disabled=true;
 try{const result=await post('/api/devices/'+encodeURIComponent(id)+'/wake',{});if(activeId===id)$('wakeStatus').textContent=result.message;await update();}
 catch(e){if(activeId===id)$('wakeStatus').textContent=e.message;}
};
$('approveSelected').onclick=async()=>{if(!activeId)return;try{await post('/api/devices/'+encodeURIComponent(activeId)+'/approve',{});await update();}catch(e){alert(e.message);}};
$('removeSelected').onclick=async()=>{const d=devices.find(x=>x.id===activeId);if(!d||!confirm('Remove '+d.name+'? This revokes its access and requires new enrollment.'))return;try{await api('/api/devices/'+encodeURIComponent(d.id),{method:'DELETE'});activeId=null;await update();}catch(e){alert(e.message);}};
$('downloadHost').onclick=async()=>{try{const r=await fetch('/api/host-package',{method:'POST',headers:{'Content-Type':'application/json'},body:'{}',credentials:'same-origin'});if(!r.ok){const e=await r.json();throw Error(e.error||'Cannot create host package');}const blob=await r.blob();const url=URL.createObjectURL(blob);const link=document.createElement('a');link.href=url;link.download='Elleson-Host-Setup.zip';link.click();setTimeout(()=>URL.revokeObjectURL(url),60000);$('hostMessage').textContent='Host setup downloaded.';}catch(e){$('hostMessage').textContent=e.message;}};
$('disablePackages').onclick=async()=>{if(!confirm('Disable all unused host setup packages?'))return;try{await post('/api/deployments/disable',{});$('hostMessage').textContent='Unused enrollment packages have been revoked.';}catch(e){$('hostMessage').textContent=e.message;}};
$('urlForm').onsubmit=async e=>{e.preventDefault();try{await post('/api/config',{public_url:$('publicUrl').value});location.reload();}catch(e){$('urlMessage').textContent=e.message;}};
async function update(){if(updating||$('dashboard').hidden)return;updating=true;try{const r=await api('/api/devices');devices=r.devices||[];$('total').textContent=devices.length;$('online').textContent=devices.filter(x=>x.online&&x.approved).length;$('viewing').textContent=devices.filter(x=>x.viewing).length;$('pending').textContent=devices.filter(x=>!x.approved).length;
 if(document.activeElement!==$('publicUrl'))$('publicUrl').value=r.public_url||'';
 if(!activeId||!devices.some(d=>d.id===activeId)){
  let remembered=null;try{remembered=sessionStorage.getItem('elleson_selected_host');}catch{}
  setActiveHost(devices.find(x=>x.id===remembered)?.id||devices.find(x=>x.online&&x.approved)?.id||devices[0]?.id||null);
 }
 $('lastUpdate').textContent='Updated '+new Date().toLocaleTimeString();connectionStatus('hubStatus','online','Local hub · Connected');checkPublicRoute(r.public_url,r.instance);renderDevices();renderSelected();
 }catch(e){cancelRoute();connectionStatus('hubStatus','offline','Local hub · Unavailable');connectionStatus('routeStatus','checking','Public route · Unknown');connectionStatus('hostStatus','checking','Selected PC · Unknown');resetPreview('Hub unavailable');$('lastUpdate').textContent=e.message;}finally{updating=false;}}
let listTimer,previewTimer;
function scheduleRefresh(){
 clearInterval(listTimer);
 clearInterval(previewTimer);
 if(document.hidden)return;
 update();
 loadPreview();
 listTimer=setInterval(update,3000);
 previewTimer=setInterval(loadPreview,1700);
}
document.addEventListener('visibilitychange',scheduleRefresh);
scheduleRefresh();

$('mobileForm').onsubmit=async event=>{event.preventDefault();try{await post('/api/mobile-settings',{enabled:true,password:$('mobilePassword').value});$('mobilePassword').value='';$('mobileStatus').textContent='Mobile access enabled';}catch(e){$('mobileStatus').textContent=e.message;}};
$('disableMobile').onclick=async()=>{try{await post('/api/mobile-settings',{enabled:false});$('mobileStatus').textContent='Mobile access disabled';}catch(e){$('mobileStatus').textContent=e.message;}};
api('/api/mobile-settings').then(r=>{$('mobileStatus').textContent=r.enabled?'Mobile access enabled':'Mobile access disabled';}).catch(e=>{$('mobileStatus').textContent=e.message;});
