'use strict';
const $=id=>document.getElementById(id);
let devices=[], loggedIn=false, updating=false;
async function request(path, body){
 const response=await fetch('/mobile/'+path,{cache:'no-store',credentials:'same-origin',...(body?{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}:{})});
 const value=await response.json();
 if(!response.ok){if(response.status===401)showLogin();throw Error(value.error||'Request failed');}
 return value;
}
function showLogin(){loggedIn=false;$('login').hidden=false;$('computers').hidden=true;$('logout').hidden=true;}
function render(){
 const query=$('search').value.toLowerCase();$('devices').replaceChildren();
 for(const pc of devices.filter(d=>d.approved&&(d.name+' '+d.machine).toLowerCase().includes(query))){
  const row=document.createElement('article');row.className='device';
  const name=document.createElement('h2');name.textContent=pc.machine||pc.name;
  const owner=document.createElement('p');owner.textContent=pc.name;
  const state=document.createElement('span');state.className=pc.online?'online':'offline';state.textContent=pc.online?'Online':'Offline';
  const actions=document.createElement('div');actions.className='actions';
  if(pc.online){const open=document.createElement('a');open.className='action';open.textContent='Open PC';open.href='/mobile/view/'+encodeURIComponent(pc.id)+'/';actions.append(open);}
  else {const wake=document.createElement('button');wake.textContent='Wake PC';wake.disabled=!pc.wake?.available;wake.onclick=async()=>{wake.disabled=true;try{const r=await request('api/devices/'+encodeURIComponent(pc.id)+'/wake',{});$('status').textContent=r.message;await update();}catch(e){$('status').textContent=e.message;}};actions.append(wake);}
  row.append(name,owner,state,actions);
  if(!pc.online&&pc.wake?.message){const message=document.createElement('p');message.textContent=pc.wake.message;row.append(message);}
  $('devices').append(row);
 }
}
async function update(){if(!loggedIn||updating||document.hidden)return;updating=true;try{const r=await request('api/devices');devices=r.devices||[];render();$('status').textContent=devices.some(d=>d.approved)?'':'No approved computers';}catch(e){$('status').textContent=e.message;}finally{updating=false;}}
$('search').oninput=render;$('refresh').onclick=update;
$('loginForm').onsubmit=async event=>{event.preventDefault();$('signIn').disabled=true;try{await request('login',{password:$('password').value});$('password').value='';await start();}catch(e){$('status').textContent=e.message;}finally{$('signIn').disabled=false;}};
$('logout').onclick=async()=>{try{await request('logout',{});showLogin();$('status').textContent='Signed out';}catch(e){$('status').textContent=e.message;}};
async function start(){try{const session=await request('session');if(session.logged_in){loggedIn=true;$('login').hidden=true;$('computers').hidden=false;$('logout').hidden=false;await update();}else{showLogin();$('status').textContent=session.enabled?'':'Set a mobile password in Windows Admin → Mobile access';}}catch(e){showLogin();$('status').textContent=e.message;}}
setInterval(update,4000);document.addEventListener('visibilitychange',update);start();
