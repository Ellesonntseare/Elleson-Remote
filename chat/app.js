
'use strict';
const el=id=>document.getElementById(id);
const editor=el('text');
const drafts=new Map();
let room=new URLSearchParams(location.search).get('room');
if(!room){try{room=sessionStorage.getItem('elleson_chat_room');}catch{}}
room=room||'all';
let lastId=0,loading=false,sending=false,roomVersion=0,devices=[];
let contactsLoaded=false;
function roomAvailable(){return room==='all'||devices.some(d=>d.id===room);}
function updateComposer(){
 const person=devices.find(d=>d.id===room);
 const name=room==='all'?'Everyone':person?.name||(contactsLoaded?'Recipient unavailable':'Checking recipient…');
 el('roomName').textContent=name;
 el('composerLabel').textContent=roomAvailable()?'Message to '+name:name;
 el('send').disabled=sending||!roomAvailable();
 editor.disabled=!roomAvailable();
}
const seen=new Set();
function timeText(unix){return new Date(unix*1000).toLocaleTimeString([], {hour:'2-digit',minute:'2-digit'});}
function showEmpty(message){const e=document.createElement('div');e.className='empty';e.textContent=message;el('messages').replaceChildren(e);}
function displayMessage(m){
 if(!m||!Number.isInteger(m.id)||seen.has(m.id))return;seen.add(m.id);
 el('messages').querySelector('.empty')?.remove();
 const line=document.createElement('div');line.className='message'+(m.role==='admin'?' admin':'');
 const meta=document.createElement('div');meta.className='metadata';
 const who=document.createElement('span');who.className='who';who.textContent=m.role==='admin'?'Elleson':(m.sender||'Host');
 const when=document.createElement('span');when.textContent=timeText(m.time);
 const bubble=document.createElement('div');bubble.className='bubble';bubble.textContent=m.text;
 meta.append(who,when);line.append(meta,bubble);el('messages').append(line);
 while(el('messages').children.length>120)el('messages').firstChild.remove();
 el('messages').scrollTop=el('messages').scrollHeight;
}
function renderContacts(){
 const contacts=el('contacts');contacts.replaceChildren();
 el('everyone').classList.toggle('selected',room==='all');
 for(const d of devices){
  const b=document.createElement('button');b.type='button';b.className='contact'+(room===d.id?' selected':'');
  b.dataset.room=d.id;b.textContent=d.name;
  const dot=document.createElement('span');dot.className='contact-status';dot.textContent=d.online?'●':'○';b.prepend(dot);
  b.title=d.online?'Online':'Offline';b.onclick=()=>switchRoom(d.id);contacts.append(b);
 }
}
function switchRoom(next){
 if(next!=='all'&&!devices.some(d=>d.id===next))return;
 if(room===next)return;
 drafts.set(room,editor.value);
 room=next;roomVersion++;lastId=0;seen.clear();
 editor.value=drafts.get(room)||'';
 el('counter').textContent=editor.value.length+'/600';
 updateComposer();
 showEmpty('No messages in this conversation.');el('error').textContent='';
 renderContacts();
 try{sessionStorage.setItem('elleson_chat_room',room);}catch{}
 const url=new URL(location.href);url.searchParams.set('room',room);history.replaceState(null,'',url);
 editor.focus({preventScroll:true});loadMessages();
}
async function loadMessages(){
 if(loading||!roomAvailable())return;loading=true;const requestedRoom=room,version=roomVersion,after=lastId;
 try{const res=await fetch('/api/chat?room='+encodeURIComponent(requestedRoom)+'&after='+after,{cache:'no-store',credentials:'same-origin'});
  if(!res.ok){const err=await res.json().catch(()=>({}));throw Error(err.error||'Chat connection unavailable');}
  const data=await res.json();
  if(version!==roomVersion)return;
  for(const m of data.messages||[])displayMessage(m);
  lastId=Math.max(lastId,data.last_id||0);el('status').textContent='Connected';el('error').textContent='';
 }catch(err){if(version===roomVersion){el('status').textContent='Reconnecting…';el('error').textContent=err.message;}}
 finally{loading=false;if(version!==roomVersion)loadMessages();}
}
async function refreshContacts(){
 try{const res=await fetch('/api/devices',{cache:'no-store',credentials:'same-origin'});
  if(!res.ok)throw Error('Could not load conversations');const data=await res.json();
  const wasAvailable=roomAvailable();
  contactsLoaded=true;
  devices=(data.devices||[]).filter(d=>d.approved).sort((a,b)=>a.name.localeCompare(b.name));
  el('people').textContent=devices.filter(d=>d.online).length+' online';
  if(!roomAvailable()){
   if(wasAvailable){roomVersion++;lastId=0;seen.clear();}
   showEmpty('This recipient is unavailable. Choose a conversation to continue.');
   el('status').textContent='Recipient unavailable';
  }else if(!wasAvailable){loadMessages();}
  updateComposer();
  renderContacts();
 }catch{el('people').textContent='Contacts unavailable';}
}
editor.addEventListener('input',()=>el('counter').textContent=editor.value.length+'/600');
editor.addEventListener('keydown',event=>{if(event.key==='Enter'&&!event.shiftKey&&!event.isComposing){event.preventDefault();el('form').requestSubmit();}});
el('form').addEventListener('submit',async event=>{
 event.preventDefault();if(sending||!roomAvailable())return;const original=editor.value,value=original.trim();if(!value)return;
 const destination=room;sending=true;el('send').disabled=true;el('error').textContent='';
 try{const res=await fetch('/api/chat',{method:'POST',headers:{'Content-Type':'application/json'},
    credentials:'same-origin',body:JSON.stringify({text:value,to:destination})});
  const data=await res.json();if(!res.ok)throw Error(data.error||'Could not send message');
  if(room===destination){
   if(editor.value===original){editor.value='';el('counter').textContent='0/600';}
   await loadMessages();
  }else if(drafts.get(destination)===original){drafts.delete(destination);}
 }catch(err){if(room===destination)el('error').textContent=err.message;}
 finally{sending=false;updateComposer();}
});
el('everyone').onclick=()=>switchRoom('all');
updateComposer();
refreshContacts().then(loadMessages);
setInterval(loadMessages,1800);setInterval(refreshContacts,8000);
