'use strict';
const $=id=>document.getElementById(id);
let hosts=[],groups=[],editing=null;
async function api(path,opt={}){const res=await fetch(path,{cache:'no-store',credentials:'same-origin',...opt});const json=await res.json();if(!res.ok)throw Error(json.error||'Request failed');return json;}
const post=(path,body)=>api(path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
function status(msg){$('status').textContent=msg;}
function reset(){editing=null;$('name').value='';document.querySelectorAll('#devices input').forEach(x=>x.checked=false);$('save').textContent='Save group';}
function render(){
 $('devices').replaceChildren();
 for(const h of hosts){const label=document.createElement('label');label.className='choice';const input=document.createElement('input');input.type='checkbox';input.value=h.id;label.append(input,document.createTextNode(' '+h.name));$('devices').append(label);}
 const area=$('groups');area.replaceChildren();
 if(!groups.length){const p=document.createElement('p');p.textContent='No groups yet. Create one above.';area.append(p);}
 for(const g of groups){const article=document.createElement('article');article.className='group';const title=document.createElement('h3');title.textContent=g.name;
 const desc=document.createElement('p');desc.textContent=g.devices.length+' computer(s)';
 const row=document.createElement('div');row.className='actions';
 const launch=document.createElement('a');launch.href='/fleet/?group='+encodeURIComponent(g.id);launch.className='action-link';launch.textContent='Open screen wall';
 const edit=document.createElement('button');edit.textContent='Edit';edit.onclick=()=>{editing=g.id;$('name').value=g.name;document.querySelectorAll('#devices input').forEach(x=>x.checked=g.devices.includes(x.value));$('save').textContent='Update group';window.scrollTo({top:0,behavior:'smooth'});};
 const del=document.createElement('button');del.textContent='Delete';del.onclick=async()=>{if(!confirm('Delete group '+g.name+'?'))return;try{await api('/api/groups/'+encodeURIComponent(g.id),{method:'DELETE'});await load();status('Group deleted.');}catch(e){status(e.message);}};
 row.append(launch,edit,del);article.append(title,desc,row);area.append(article);}
}
async function load(){try{const [h,g]=await Promise.all([api('/api/devices'),api('/api/groups')]);hosts=h.devices||[];groups=g.groups||[];render();status(groups.length+' group(s) saved.');}catch(e){status(e.message);}}
$('form').onsubmit=async e=>{e.preventDefault();const checked=[...document.querySelectorAll('#devices input:checked')].map(x=>x.value);try{await post('/api/groups',{id:editing||undefined,name:$('name').value,devices:checked});reset();await load();status('Group saved.');}catch(e){status(e.message);}};
$('cancel').onclick=reset;
load();
