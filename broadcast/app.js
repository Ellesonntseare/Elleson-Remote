'use strict';
const $=id=>document.getElementById(id);
const modes=['message','screen','clipboard','drawing','voice'];
const allowed={message:'message_allowed',screen:'broadcast_allowed',clipboard:'clipboard_allowed',drawing:'annotation_allowed',voice:'voice_allowed'};
let devices=[],groups=[],selected=new Set(),mode='message';
let stream=null,timer=null,sending=false,active=false,paused=false,frozenFrame=null,lastKeepAlive=0;
const surface=document.createElement('canvas'),ctx=surface.getContext('2d');
const board=$('inkboard'),ink=board.getContext('2d');
let drawing=false,currentStroke=null,strokes=[],inkSeq=Date.now();
function status(s){$('status').textContent=s;}
async function api(url,opts={}){
 const r=await fetch(url,{cache:'no-store',...opts});
 if(!r.ok){let message='HTTP '+r.status;try{message=(await r.json()).error||message;}catch{}throw Error(message);}
 if(r.status===204)return {};
 return r.json();
}
const post=(path,obj)=>api(path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(obj)});
function ready(d){return d.online&&d.approved&&d.health?.[allowed[mode]]&&(mode!=='drawing'||d.health?.ink_ready);}
function renderSelection(){
 const picker=$('picker');picker.replaceChildren();
 const valid=new Set(devices.filter(ready).map(d=>d.id));
 if(!active)selected=new Set([...selected].filter(id=>valid.has(id)));
 for(const d of devices){
  const on=ready(d), lab=document.createElement('label');lab.className='choice';
  const input=document.createElement('input');input.type='checkbox';input.checked=selected.has(d.id);input.disabled=!on||active;
  input.onchange=()=>{if(input.checked)selected.add(d.id);else selected.delete(d.id);$('recipient-count').textContent=selected.size+' selected';};
  const name=document.createElement('span');name.style.minWidth='0';name.style.flex='1';
  const strong=document.createElement('strong');strong.textContent=d.name||'Unnamed host';
  name.append(strong);
  const flag=document.createElement('span');flag.className=on?'online':'disabled';flag.textContent=on?'● Ready':(!d.approved?'Pending approval':(!d.online?'Offline':mode==='drawing'&&!d.health?.ink_ready?'Ink unavailable':'Disabled on host'));
  lab.append(input,name,flag);picker.append(lab);
 }
 if(!devices.length){const p=document.createElement('p');p.textContent='No enrolled computers.';picker.append(p);}
 $('recipient-count').textContent=selected.size+' selected · '+valid.size+' ready';
 $('selectall').disabled=active;$('selectnone').disabled=active;$('group').disabled=active;
}
function renderGroups(){
 const e=$('group'),value=e.value;e.replaceChildren();
 const opt=document.createElement('option');opt.value='';opt.textContent='Select a group…';e.append(opt);
 for(const g of groups){const o=document.createElement('option');o.value=g.id;o.textContent=g.name+' ('+g.devices.length+')';e.append(o);}
 if(groups.some(g=>g.id===value))e.value=value;
}
async function refresh(){
 try{const [a,b]=await Promise.all([api('/api/devices'),api('/api/groups')]);devices=a.devices||[];groups=b.groups||[];renderGroups();renderSelection();}
 catch(e){status('Cannot load computers: '+e.message);}
}
function setMode(next){
 if(!modes.includes(next))return;
 if(active&&next!=='screen'){status('Stop the live screen broadcast before changing broadcast types.');return;}
 mode=next;selected=new Set();
 for(const m of modes){$('mode-'+m).hidden=m!==mode;const tab=$('tab-'+m);tab.classList.toggle('active',m===mode);tab.setAttribute('aria-selected',String(m===mode));}
 renderSelection();status('Select receiving computers for '+next+' broadcast.');
}
document.querySelectorAll('[data-mode]').forEach(b=>b.onclick=()=>setMode(b.dataset.mode));
$('refresh').onclick=refresh;
$('selectall').onclick=()=>{if(active)return;selected=new Set(devices.filter(ready).map(d=>d.id));renderSelection();};
$('selectnone').onclick=()=>{if(active)return;selected.clear();renderSelection();};
$('group').onchange=()=>{if(active)return;const g=groups.find(g=>g.id===$('group').value);if(!g)return;selected=new Set(g.devices.filter(id=>devices.some(d=>d.id===id&&ready(d))));renderSelection();};
$('message').oninput=()=>$('message-length').textContent=$('message').value.length+' / 1200 characters';
$('cliptext').oninput=()=>$('clip-length').textContent=$('cliptext').value.length+' / 16384 characters';
async function sendAction(kind,packet){
 if(!selected.size){status('Select at least one online computer with this permission enabled.');return;}
 try{
  const r=await post('/api/broadcast/action',{mode:kind,targets:[...selected],packet});
  const skipped=(r.skipped||[]).length;
  status('Queued for '+r.queued+' computer(s)'+(skipped?' · '+skipped+' skipped (offline, unapproved or permission disabled)':'')+'.');
 }catch(e){status('Broadcast failed: '+e.message);}
}
$('send-message').onclick=()=>sendAction('message',{text:$('message').value});
$('send-clipboard').onclick=()=>sendAction('clipboard',{text:$('cliptext').value});
function renderInk(){
 ink.clearRect(0,0,board.width,board.height);
 for(const s of strokes){
  ink.strokeStyle=s.color;ink.lineWidth=4;ink.lineCap='round';ink.lineJoin='round';
  ink.beginPath();for(let i=0;i<s.points.length;i++){const [x,y]=s.points[i];if(!i)ink.moveTo(x*board.width,y*board.height);else ink.lineTo(x*board.width,y*board.height);}ink.stroke();
 }
}
function point(e){const r=board.getBoundingClientRect();return [Math.min(1,Math.max(0,(e.clientX-r.left)/r.width)),Math.min(1,Math.max(0,(e.clientY-r.top)/r.height))];}
function recentStrokes(){const now=Date.now();strokes=strokes.filter(s=>now-s.created<Math.max(Number($('ink-fade').value),s.delay)+600);return strokes.slice(-40).map(s=>({points:s.points,color:s.color,delay:s.delay,age:Math.min(10000,now-s.created)}));}
async function sendInk(){await sendAction('drawing',{seq:++inkSeq,strokes:recentStrokes()});}
board.addEventListener('pointerdown',e=>{if(mode!=='drawing'||!selected.size||e.button!==0)return;e.preventDefault();board.setPointerCapture(e.pointerId);drawing=true;currentStroke={points:[point(e)],color:$('ink-color').value,delay:Number($('ink-fade').value),created:Date.now()};strokes.push(currentStroke);renderInk();});
board.addEventListener('pointermove',e=>{if(!drawing||!currentStroke||!board.hasPointerCapture(e.pointerId))return;e.preventDefault();if(currentStroke.points.length<500)currentStroke.points.push(point(e));renderInk();});
async function endInk(e){if(!drawing||!currentStroke)return;drawing=false;currentStroke=null;try{board.releasePointerCapture(e.pointerId);}catch{}await sendInk();}
board.addEventListener('pointerup',endInk);board.addEventListener('pointercancel',endInk);
$('clear-drawing').onclick=async()=>{strokes=[];renderInk();await sendAction('drawing',{seq:++inkSeq,strokes:[]});};

// Voice broadcasts are deliberately short, opt-in, and never record automatically.
let recording=null,micStream=null,voiceChunks=[],voiceBytes=null,voiceURL=null,voiceTimeout=null;
function wavEncode(samples, rate=16000){
 const buffer=new ArrayBuffer(44+samples.length*2),v=new DataView(buffer);
 const word=(o,s)=>{for(let i=0;i<s.length;i++)v.setUint8(o+i,s.charCodeAt(i));};
 word(0,'RIFF');v.setUint32(4,36+samples.length*2,true);word(8,'WAVE');
 word(12,'fmt ');v.setUint32(16,16,true);v.setUint16(20,1,true);v.setUint16(22,1,true);
 v.setUint32(24,rate,true);v.setUint32(28,rate*2,true);v.setUint16(32,2,true);v.setUint16(34,16,true);
 word(36,'data');v.setUint32(40,samples.length*2,true);
 for(let i=0;i<samples.length;i++){const a=Math.max(-1,Math.min(1,samples[i]));v.setInt16(44+i*2,a<0?a*32768:a*32767,true);}
 return new Blob([buffer],{type:'audio/wav'});
}
async function recordedToWav(blob){
 const AudioCtx=window.AudioContext||window.webkitAudioContext;
 if(!AudioCtx)throw Error('Audio recording is unsupported in this browser');
 const context=new AudioCtx();
 try{
  const decoded=await context.decodeAudioData(await blob.arrayBuffer());
  const length=Math.min(160000,Math.ceil(decoded.duration*16000));
  const offline=new OfflineAudioContext(1,length,16000);
  const src=offline.createBufferSource();src.buffer=decoded;src.connect(offline.destination);src.start();
  const result=await offline.startRendering();
  return wavEncode(result.getChannelData(0));
 }finally{await context.close();}
}
function finishMic(){clearTimeout(voiceTimeout);voiceTimeout=null;if(micStream){micStream.getTracks().forEach(t=>t.stop());micStream=null;}}
$('record').onclick=async()=>{
 if(!window.MediaRecorder||!navigator.mediaDevices?.getUserMedia){status('Microphone recording needs a supported secure browser.');return;}
 try{
  voiceBytes=null;voiceChunks=[];if(voiceURL)URL.revokeObjectURL(voiceURL);voiceURL=null;
  $('recording-preview').hidden=true;$('send-voice').disabled=true;
  micStream=await navigator.mediaDevices.getUserMedia({audio:true,video:false});
  recording=new MediaRecorder(micStream);voiceChunks=[];
  recording.ondataavailable=e=>{if(e.data.size)voiceChunks.push(e.data);};
  recording.onstop=async()=>{
   finishMic();$('record').disabled=false;$('stop-record').disabled=true;
   try{
    const wav=await recordedToWav(new Blob(voiceChunks,{type:recording.mimeType}));
    if(wav.size>330000)throw Error('Recording too large; record a shorter clip');
    voiceBytes=wav;voiceURL=URL.createObjectURL(wav);
    $('recording-preview').src=voiceURL;$('recording-preview').hidden=false;
    $('send-voice').disabled=false;$('voice-length').textContent='Recorded · '+Math.round((wav.size-44)/32000*10)/10+' sec · Preview before sending';
    status('Voice recording is ready. Choose hosts with voice announcements enabled, then Send.');
   }catch(e){status('Cannot prepare voice clip: '+e.message);}
  };
  recording.start();$('record').disabled=true;$('stop-record').disabled=false;
  $('voice-length').textContent='Recording… maximum 8 seconds';
  voiceTimeout=setTimeout(()=>{if(recording?.state==='recording')recording.stop();},8000);
 }catch(e){finishMic();status('Microphone unavailable: '+e.message);$('record').disabled=false;}
};
$('stop-record').onclick=()=>{if(recording?.state==='recording')recording.stop();};
$('send-voice').onclick=async()=>{
 if(!voiceBytes){status('Record your voice first.');return;}
 if(!selected.size){status('Select one or more online hosts with voice announcements enabled.');return;}
 try{
  const r=await fetch('/api/broadcast/voice',{method:'POST',headers:{'Content-Type':'audio/wav','X-Elleson-Targets':[...selected].join(',')},body:voiceBytes});
  if(!r.ok){let msg='HTTP '+r.status;try{msg=(await r.json()).error||msg;}catch{}throw Error(msg);}
  const result=await r.json();status('Voice queued for '+result.queued+' host(s), '+result.skipped.length+' skipped.');
 }catch(e){status('Voice broadcast failed: '+e.message);}
};

// Existing browser-permission-based admin screen broadcast, retained without change in trust model.
async function stop(){
 active=false;paused=false;frozenFrame=null;clearInterval(timer);timer=null;
 const old=stream;stream=null;if(old)old.getTracks().forEach(t=>t.stop());
 $('preview').srcObject=null;$('preview').classList.remove('active');$('placeholder').hidden=false;
 $('stop').disabled=true;$('pause').disabled=true;$('pause').textContent='Pause';$('fullscreen').disabled=true;$('start').disabled=false;
 try{await post('/api/broadcast/stop',{});}catch(e){status('Stop request failed: '+e.message);return;}
 status('Screen broadcast stopped.');refresh();
}
async function frame(){
 if(!active||sending||!stream||!$('preview').videoWidth)return;
 sending=true;
 try{
  let blob;
  if(paused){if(!frozenFrame||Date.now()-lastKeepAlive<6000)return;blob=frozenFrame;}
  else{
   const v=$('preview'),scale=Math.min(1,960/v.videoWidth,540/v.videoHeight);
   surface.width=Math.max(1,Math.floor(v.videoWidth*scale));surface.height=Math.max(1,Math.floor(v.videoHeight*scale));
   ctx.drawImage(v,0,0,surface.width,surface.height);
   blob=await new Promise(r=>surface.toBlob(r,'image/jpeg',.55));frozenFrame=blob;
  }
  if(!blob||blob.size>450000)throw Error('Screen frame too large');
  const r=await fetch('/api/broadcast/frame',{method:'POST',headers:{'Content-Type':'image/jpeg'},body:blob});
  if(!r.ok){const e=await r.json();throw Error(e.error||'Broadcast failed');}
  lastKeepAlive=Date.now();status((paused?'Screen frozen':'Broadcasting screen')+' to '+selected.size+' host(s) · '+Math.round(blob.size/1024)+' KB/frame');
 }catch(e){status('Screen broadcast interrupted: '+e.message);await stop();}
 finally{sending=false;}
}
$('start').onclick=async()=>{
 if(!selected.size){status('Select at least one host that enabled screen broadcasts.');return;}
 try{
  const capture=await navigator.mediaDevices.getDisplayMedia({video:{frameRate:2},audio:false});
  try{await post('/api/broadcast/start',{targets:[...selected]});}
  catch(e){capture.getTracks().forEach(t=>t.stop());throw e;}
  stream=capture;active=true;paused=false;frozenFrame=null;lastKeepAlive=0;
  const video=$('preview');video.srcObject=capture;video.classList.add('active');$('placeholder').hidden=true;
  capture.getVideoTracks()[0].addEventListener('ended',()=>{if(active)stop();},{once:true});
  await video.play();$('start').disabled=true;$('stop').disabled=false;$('pause').disabled=false;$('fullscreen').disabled=false;renderSelection();
  await frame();timer=setInterval(frame,1200);
 }catch(e){status('Cannot start screen broadcast: '+e.message);}
};
$('stop').onclick=stop;
$('pause').onclick=async()=>{if(!active)return;paused=!paused;$('pause').textContent=paused?'Resume':'Pause';status(paused?'Paused — receiving computers see the last image':'Resuming screen');if(!paused)await frame();};
$('fullscreen').onclick=async()=>{try{if(!document.fullscreenElement)await document.querySelector('.visual').requestFullscreen();else await document.exitFullscreen();}catch(e){status('Fullscreen unavailable: '+e.message);}};
window.addEventListener('pagehide',()=>{finishMic();if(voiceURL)URL.revokeObjectURL(voiceURL);if(stream)stream.getTracks().forEach(t=>t.stop());if(active)fetch('/api/broadcast/stop',{method:'POST',headers:{'Content-Type':'application/json'},body:'{}',keepalive:true});});
refresh();
