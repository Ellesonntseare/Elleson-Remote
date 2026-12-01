'use strict';
const $=id=>document.getElementById(id);
const api=async(path,opt={})=>{const r=await fetch(path,{cache:'no-store',credentials:'same-origin',...opt});let d={};try{d=await r.json();}catch{}if(!r.ok)throw Error(d.error||'Request failed');return d;};
const post=(path,data)=>api(path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)});
const visible=(id,on)=>{$(id).hidden=!on;};
let devices=[],activeId=null,filter='all',updating=false,previewRequest=0,previewPending=false;
function setActiveHost(id){
 if(activeId===id)return;
 activeId=id;
 resetPreview('Waiting for live screen','The selected host has not sent an image yet');
}
function hubStatus(state,message){
 $('hubStatus').textContent=message;
 $('hubStatus').parentElement.dataset.status=state;
}
function statusFor(d){return !d.approved?'Pending':d.online?'Online':'Offline';}
function selectDevice(id){
 if(!devices.some(d=>d.id===id))return;
 setActiveHost(id);
 try{sessionStorage.setItem('elleson_selected_host',id);}catch{}
 renderDevices();renderSelected();loadPreview();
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
function renderDevices(){
 const list=$('devices');list.replaceChildren();const term=$('deviceFilter').value.trim().toLowerCase();
 const rows=devices.filter(d=>(filter==='all'||(filter==='online'&&d.online&&d.approved)||(filter==='pending'&&!d.approved))&&d.name.toLowerCase().includes(term));
 if(!rows.length){const e=document.createElement('div');e.className='preview-empty';e.style.minHeight='150px';e.textContent=devices.length?'No matching computers.':'No computers registered. Use Host Setup below to enroll authorized devices.';list.append(e);}
 for(const d of rows){
   const b=document.createElement('button');b.type='button';b.className='device'+(activeId===d.id?' selected':'');b.setAttribute('aria-label','Select '+d.name);
   const ico=document.createElement('span');ico.className='device-icon';ico.textContent='▣';
   const owner=document.createElement('span');owner.className='device-owner';const title=document.createElement('strong');title.textContent=d.name;const hint=document.createElement('small');hint.textContent=d.approved?(d.online?'Connected through secure hub':'Not currently connected'):'Needs your approval';owner.append(title,hint);
   const badge=document.createElement('span');badge.className='status-pill '+(d.approved?(d.online?'online':''):'pending');badge.textContent=statusFor(d);
   b.append(ico,owner,badge);b.addEventListener('click',()=>selectDevice(d.id));list.append(b);
 }
}
function renderSelected(){
 const d=devices.find(x=>x.id===activeId);
 const online=devices.filter(x=>x.approved&&x.online);
 const canCycle=online.length>(online.some(x=>x.id===activeId)?1:0);
 $('previousHost').disabled=$('nextHost').disabled=!canCycle;
 $('removeSelected').disabled=!d;
 $('openChat').textContent=d?.approved?'✉ Chat with '+d.name:'✉ Group chat';
 if(!d){$('selectedName').textContent='Select a host';$('selectedSubtitle').textContent='Choose a connected computer from the list';$('selectedBadge').textContent='No selection';$('selectedBadge').className='status-pill';$('detailConnection').textContent='—';$('detailHeartbeat').textContent='—';$('detailCapture').textContent='—';$('detailSharing').textContent='—';$('connectSelected').disabled=true;visible('approvalRow',false);$('diagnosticsText').replaceChildren();resetPreview('No computer selected','Choose a computer to see its live preview');return;}
 $('selectedName').textContent=d.name;$('selectedSubtitle').textContent='Registered host · '+(d.approved?'Approved':'Awaiting approval');$('selectedBadge').textContent=statusFor(d);$('selectedBadge').className='status-pill '+(d.approved?(d.online?'online':''):'pending');
 $('connectSelected').disabled=!(d.online&&d.approved);visible('approvalRow',!d.approved);$('detailConnection').textContent=d.online?'Secure hub':'Not connected';$('detailHeartbeat').textContent=d.last_seen_seconds==null?'Not available':d.last_seen_seconds+'s ago';$('detailCapture').textContent=d.health?.capture_error?'Check diagnostics':d.health?.screen?'Available':'Not available';$('detailSharing').textContent=(d.health?.audio_allowed?'Audio on':'Audio off')+' / '+(d.health?.clipboard_allowed?'Clipboard on':'Clipboard off');
 const extra=['Owner: '+d.name,'Machine: '+(d.machine||'Unknown'),'Device ID: '+d.id,'LAN peers: '+(d.lan_peers?.length||0),'Stream FPS: '+(d.health?.capture_fps??'Unknown'),'Capture error: '+(d.health?.capture_error||'None reported'),'Agent error: '+(d.health?.agent_error||'None reported')];$('diagnosticsText').replaceChildren(...extra.map(s=>{let x=document.createElement('div');x.textContent=s;return x;}));
 if(!d.online||!d.approved)resetPreview(d.approved?'Computer is offline':'Waiting for approval',d.approved?'The host will reappear when connected':'Approve this host to view its desktop');
}
function resetPreview(title,sub){++previewRequest;previewPending=false;$('previewImage').hidden=true;$('previewImage').removeAttribute('src');visible('previewEmpty',true);$('previewTitle').textContent=title;$('previewSubtitle').textContent=sub;$('previewStatus').textContent=title;}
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
   if(activeId===id&&request===previewRequest)resetPreview('Preview unavailable','Waiting for a new frame from this computer');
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
$('approveSelected').onclick=async()=>{if(!activeId)return;try{await post('/api/devices/'+encodeURIComponent(activeId)+'/approve',{});await update();}catch(e){alert(e.message);}};
$('removeSelected').onclick=async()=>{const d=devices.find(x=>x.id===activeId);if(!d||!confirm('Remove '+d.name+'? This revokes its access and requires new enrollment.'))return;try{await api('/api/devices/'+encodeURIComponent(d.id),{method:'DELETE'});activeId=null;await update();}catch(e){alert(e.message);}};
$('downloadHost').onclick=async()=>{try{const r=await fetch('/api/host-package',{method:'POST',headers:{'Content-Type':'application/json'},body:'{}',credentials:'same-origin'});if(!r.ok){const e=await r.json();throw Error(e.error||'Cannot create host package');}const blob=await r.blob();const url=URL.createObjectURL(blob);const link=document.createElement('a');link.href=url;link.download='Elleson-Host-Setup.zip';link.click();setTimeout(()=>URL.revokeObjectURL(url),60000);$('hostMessage').textContent='Private setup package generated. Build the Windows installer and approve each new PC.';}catch(e){$('hostMessage').textContent=e.message;}};
$('disablePackages').onclick=async()=>{if(!confirm('Disable all unused host setup packages?'))return;try{await post('/api/deployments/disable',{});$('hostMessage').textContent='Unused enrollment packages have been revoked.';}catch(e){$('hostMessage').textContent=e.message;}};
$('urlForm').onsubmit=async e=>{e.preventDefault();try{await post('/api/config',{public_url:$('publicUrl').value});$('urlMessage').textContent='Address saved. The named tunnel and DNS route must also be configured.';}catch(e){$('urlMessage').textContent=e.message;}};
async function update(){if(updating||$('dashboard').hidden)return;updating=true;try{const r=await api('/api/devices');devices=r.devices||[];$('total').textContent=devices.length;$('online').textContent=devices.filter(x=>x.online&&x.approved).length;$('viewing').textContent=devices.filter(x=>x.viewing).length;$('pending').textContent=devices.filter(x=>!x.approved).length;
 if(document.activeElement!==$('publicUrl'))$('publicUrl').value=r.public_url||'';
 if(!activeId||!devices.some(d=>d.id===activeId)){
  let remembered=null;try{remembered=sessionStorage.getItem('elleson_selected_host');}catch{}
  setActiveHost(devices.find(x=>x.id===remembered)?.id||devices.find(x=>x.online&&x.approved)?.id||devices[0]?.id||null);
 }
 $('lastUpdate').textContent='Updated '+new Date().toLocaleTimeString();hubStatus('online','Hub connected');renderDevices();renderSelected();
 }catch(e){hubStatus('offline','Hub unavailable');resetPreview('Hub unavailable','Reconnect to see a current preview');$('lastUpdate').textContent=e.message;}finally{updating=false;}}
setInterval(update,3000);setInterval(loadPreview,1700);update();
