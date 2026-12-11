'use strict';
const $ = id => document.getElementById(id);
const canvas=$('ink'), ctx=canvas.getContext('2d');
let connected=false, drawing=false, controlling=false, ctrl=false, active=null, strokes=[], pointer=null;
let lastFrameSeq=-1, lastMoveSent=0, controlHeld=null;
let generation=0, controller=null, imageURL=null;
function status(message){$('state').textContent=message;}
let paintFrame=null,fadeTimer=null,strokeSequence=0;
function requestInkPaint(){
  if(fadeTimer!==null){clearTimeout(fadeTimer);fadeTimer=null;}
  if(paintFrame===null)paintFrame=requestAnimationFrame(render);
}
function resize(){const r=canvas.getBoundingClientRect();const d=Math.min(devicePixelRatio||1,2);canvas.width=Math.round(r.width*d);canvas.height=Math.round(r.height*d);ctx.setTransform(d,0,0,d,0,0);if(strokes.length)requestInkPaint();}
new ResizeObserver(resize).observe($('stage'));
function mode(){canvas.classList.toggle('drawing',drawing||ctrl);canvas.classList.toggle('controlling',controlling&&!drawing&&!ctrl);$('pen').setAttribute('aria-pressed',String(drawing));$('control').setAttribute('aria-pressed',String(controlling));$('hint').textContent=drawing?'Draw mode on · Swipe to draw':controlling?'Control mode on · Click or drag to operate remote desktop · Focus screen to type':'Computer: hold Ctrl and move to draw · Phone: tap Draw, then swipe';}
function finish(){if(active){active.ended=performance.now();active=null;requestInkPaint();}if(pointer!==null){try{canvas.releasePointerCapture(pointer);}catch{}pointer=null;}}
function point(e){const r=canvas.getBoundingClientRect();return {x:Math.max(0,Math.min(1,(e.clientX-r.left)/r.width)),y:Math.max(0,Math.min(1,(e.clientY-r.top)/r.height))};}
function begin(e){finish();active={id:++strokeSequence,shared:false,points:[point(e)],color:$('color').value,delay:Number($('fade').value),ended:null};strokes.push(active);if(strokes.length>200)strokes.shift();requestInkPaint();}
canvas.addEventListener('pointerdown',e=>{if(!connected||!(drawing||e.ctrlKey)||(e.pointerType==='mouse'&&e.button!==0))return;e.preventDefault();begin(e);pointer=e.pointerId;canvas.setPointerCapture(pointer);});
canvas.addEventListener('pointermove',e=>{if(!connected||!(drawing||e.ctrlKey)){finish();return;}if(e.pointerType!=='mouse'&&e.pointerId!==pointer)return;if(!active){if(e.pointerType!=='mouse'||(!e.ctrlKey&&e.buttons!==1))return;e.preventDefault();begin(e);return;}if(pointer!==null&&pointer!==e.pointerId)return;e.preventDefault();const samples=e.getCoalescedEvents?.();for(const sample of samples?.length?samples:[e]){if(active.points.length<20000)active.points.push(point(sample));}requestInkPaint();});
canvas.addEventListener('pointerup',finish);canvas.addEventListener('pointercancel',finish);canvas.addEventListener('lostpointercapture',finish);canvas.addEventListener('pointerleave',()=>{if(pointer===null)finish();});
window.addEventListener('keydown',e=>{if(e.key==='Control'&&connected&&!controlling){ctrl=true;mode();}if(e.key==='Escape'){finish();drawing=false;controlling=false;mode();}});
window.addEventListener('keyup',e=>{if(e.key==='Control'){ctrl=false;finish();mode();}});
window.addEventListener('blur',()=>{ctrl=false;finish();mode();});
document.addEventListener('visibilitychange',()=>{if(document.hidden){ctrl=false;finish();mode();}});
$('pen').onclick=()=>{finish();drawing=!drawing;if(drawing)controlling=false;mode();};$('control').onclick=()=>{finish();controlling=!controlling;if(controlling)drawing=false;mode();if(controlling)$('stage').focus();};$('clear').onclick=()=>{finish();strokes=[];inkClearVersion++;requestInkPaint();};
function render(now){
  paintFrame=null;
  ctx.clearRect(0,0,canvas.width,canvas.height);
  const fadeDuration=600;
  strokes=strokes.filter(s=>!s.shared||s.ended===null||now<s.ended+s.delay+fadeDuration);
  if(!strokes.length)return;
  const rect=canvas.getBoundingClientRect();
  let nextFade=Infinity;
  for(const stroke of strokes){
    if(stroke.ended!==null&&now>=stroke.ended+stroke.delay+fadeDuration)continue;
    let alpha=1;
    if(stroke.ended!==null){
      const untilFade=stroke.ended+stroke.delay-now;
      nextFade=Math.min(nextFade,untilFade);
      alpha=1+Math.min(0,untilFade)/fadeDuration;
    }
    ctx.globalAlpha=alpha;
    ctx.strokeStyle=ctx.fillStyle=stroke.color;
    ctx.lineWidth=3.5;
    ctx.lineCap=ctx.lineJoin='round';
    const points=stroke.points;
    ctx.beginPath();
    if(points.length===1){
      ctx.arc(points[0].x*rect.width,points[0].y*rect.height,1.75,0,Math.PI*2);
      ctx.fill();
    }else{
      ctx.moveTo(points[0].x*rect.width,points[0].y*rect.height);
      for(let i=1;i<points.length;i++)ctx.lineTo(points[i].x*rect.width,points[i].y*rect.height);
      ctx.stroke();
    }
  }
  ctx.globalAlpha=1;
  if(nextFade<=0)requestInkPaint();
  else if(Number.isFinite(nextFade))fadeTimer=setTimeout(requestInkPaint,nextFade);
}
async function fetchFrames(run){
  while(connected&&run===generation){
    const start=performance.now();
    let delay=33, next=null;
    const current=new AbortController();
    controller=current;
    const timeout=setTimeout(()=>current.abort(),7000);
    try{
      const response=await fetch('frame?after='+lastFrameSeq,{cache:'no-store',signal:current.signal});
      if(run!==generation)return;
      if(response.status===401||response.status===403){disconnect('Connection denied. Check host approval, then press Reconnect.');return;}
      if(response.status!==204){
        if(!response.ok){const info=await response.json();throw new Error(info.error||'Screen request failed ('+response.status+')');}
        const seq=Number(response.headers.get('X-Frame-Seq'));
        const blob=await response.blob();
        if(run!==generation)return;
        next=URL.createObjectURL(blob);
        await new Promise((resolve,reject)=>{const image=new Image();image.onload=resolve;image.onerror=()=>reject(new Error('Could not decode the host screen'));image.src=next;});
        if(run!==generation)return;
        $('screen').src=next;
        if(imageURL)URL.revokeObjectURL(imageURL);
        imageURL=next;next=null;
        if(Number.isFinite(seq))lastFrameSeq=seq;
        $('waiting').hidden=true;
        status('Connected · Live');
      }
    }catch(e){
      if(run!==generation)return;
      status('Reconnecting…');
      $('waiting').hidden=false;
      $('waiting').textContent=e.name==='AbortError'?'Screen request timed out. Reconnecting…':e.message==='Failed to fetch'?'Connection lost. Reconnecting…':e.message;
      delay=1200;
    }finally{
      clearTimeout(timeout);
      if(next)URL.revokeObjectURL(next);
      if(controller===current)controller=null;
    }
    await new Promise(resolve=>setTimeout(resolve,Math.max(0,delay-(performance.now()-start))));
  }
}
function disconnect(message='Disconnected. Press Reconnect to connect again.'){stopAudio();connected=false;generation++;controller?.abort();finish();strokes=[];requestInkPaint();ctrl=false;drawing=false;controlling=false;mode();$('inkstate').textContent='Host ink disconnected';$('screen').removeAttribute('src');if(imageURL)URL.revokeObjectURL(imageURL);imageURL=null;lastFrameSeq=-1;$('waiting').textContent=message;$('waiting').hidden=false;status('Disconnected');}
async function connect(){
  connected=true;
  $('waiting').textContent='Waiting for the host screen…';
  resize();
  fetchFrames(++generation);
}
$('leave').onclick=async()=>{
  const packet=inkPacket(true);
  disconnect('Disconnected. Press Reconnect to connect again.');
  try{await fetch('ink',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(packet),signal:AbortSignal.timeout(3000)});}catch{}
};
// Start only after all drawing state, including the viewer ID, is initialized.
window.addEventListener('DOMContentLoaded',connect,{once:true});
$('reconnect').onclick = () => {
  $('reconnect').disabled = true;
  status('Reconnecting…');
  stopAudio();
  location.reload();
};
$('full').onclick=async()=>{try{if(document.fullscreenElement)await document.exitFullscreen();else if($('viewer').requestFullscreen)await $('viewer').requestFullscreen();else $('hint').textContent='Rotate your phone sideways for a larger screen.';}catch{$('hint').textContent='Full screen is unavailable. Rotate your phone sideways.';}};

// Synchronize normalized strokes to the host. One request at a time prevents
// stale packets from overtaking newer strokes, clears, or finger-lift events.
const inkClient=Date.now().toString(36)+Math.random().toString(36).slice(2);
let inkSequence=0, inkLastShared=null, inkStatusAt=0, inkRetryAt=0;
let inkClearVersion=0,inkClearSent=0;
function inkPacket(empty=false){
  const now=performance.now();
  const clear=empty||inkClearVersion>inkClearSent;
  const visible=clear?[]:strokes.filter(s=>!s.shared||s.ended===null||now-s.ended<s.delay+600).slice(-60);
  const total=visible.reduce((n,s)=>n+s.points.length,0);
  return {client:inkClient,seq:++inkSequence,retain:true,clear,strokes:visible.map(s=>{
    // Keep the whole JSON packet below the hub's 64 KiB request limit.
    const n=Math.min(s.points.length,2000,Math.max(1,Math.floor(2000*s.points.length/Math.max(1,total))));
    const points=Array.from({length:n},(_,i)=>{
      const p=s.points[n===1?0:Math.round(i*(s.points.length-1)/(n-1))];
      return [Math.round(p.x*100000)/100000,Math.round(p.y*100000)/100000];
    });
    return {id:s.id,points,color:s.color,delay:s.delay,age:s.ended===null?null:Math.min(10000,Math.max(0,Math.round(now-s.ended)))};
  })};
}
async function syncInk(){
  try{
    if(connected&&performance.now()>=inkRetryAt){
      if(strokes.length||inkLastShared!==false||inkClearVersion>inkClearSent){
        const clearVersion=inkClearVersion;
        const versions=new Map(strokes.map(s=>[s.id,{ended:s.ended,points:s.points.length}]));
        const packet=inkPacket();
        const response=await fetch('ink',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(packet),signal:AbortSignal.timeout(3000)});
        if(!response.ok){const info=await response.json().catch(()=>({}));throw new Error(info.error||'Drawing connection failed ('+response.status+')');}
        if(packet.clear)inkClearSent=clearVersion;
        const sent=new Set(packet.strokes.map(s=>s.id));
        for(const stroke of strokes){
          const version=versions.get(stroke.id);
          if(sent.has(stroke.id)&&version.ended!==null&&version.ended===stroke.ended&&version.points===stroke.points.length)stroke.shared=true;
        }
        requestInkPaint();
        inkLastShared=packet.strokes.length>0;
        $('inkstate').textContent=packet.strokes.length?'Drawing sent to host':'Host ready for drawing';
      }else if(performance.now()>=inkStatusAt){
        inkStatusAt=performance.now()+2500;
        const response=await fetch('ink-status',{signal:AbortSignal.timeout(3000)});
        const info=await response.json();
        if(!response.ok||!info.ready)throw new Error(info.message||'Host ink unavailable');
        $('inkstate').textContent='Host ready for drawing';
      }
    }
  }catch(error){
    if(connected){$('inkstate').textContent='Host ink unavailable: '+error.message;inkRetryAt=performance.now()+2000;inkLastShared=null;}
  }finally{setTimeout(syncInk,80);}
}
setTimeout(syncInk,80);
window.addEventListener('pagehide',()=>{
  if(connected&&navigator.sendBeacon)navigator.sendBeacon('ink',JSON.stringify(inkPacket(true)));
});

// Remote-control mode never captures input unless the viewer explicitly enables it.
let controlChain=Promise.resolve(),controlDepth=0;
function sendControl(packet){
  if(!connected||!controlling)return Promise.resolve();
  if(packet.type==='move'&&controlDepth>3)return Promise.resolve();
  controlDepth++;
  controlChain=controlChain.then(async()=>{
    try{const r=await fetch('control',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(packet),signal:AbortSignal.timeout(3000)});if(!r.ok)status('Control temporarily unavailable');}
    catch{status('Control reconnecting…');}
    finally{controlDepth--;}
  });
  return controlChain;
}
function controlPoint(e){const p=point(e);return {x:p.x,y:p.y};}
function releaseControl(e){if(controlHeld===null)return;const button=controlHeld;controlHeld=null;sendControl({type:'button',...controlPoint(e),button,down:false});}
canvas.addEventListener('pointerdown',e=>{
  if(!connected||!controlling||drawing||e.ctrlKey||controlHeld!==null)return;
  e.preventDefault();$('stage').focus();const button=e.button===2?'right':e.button===1?'middle':'left';controlHeld=button;
  try{canvas.setPointerCapture(e.pointerId);}catch{}
  sendControl({type:'button',...controlPoint(e),button,down:true});
});
canvas.addEventListener('pointermove',e=>{
  if(!connected||!controlling||drawing||e.ctrlKey)return;
  const now=performance.now();if(now-lastMoveSent<65)return;lastMoveSent=now;
  sendControl({type:'move',...controlPoint(e)});
});
canvas.addEventListener('pointerup',releaseControl);
canvas.addEventListener('pointercancel',releaseControl);
canvas.addEventListener('contextmenu',e=>{if(controlling)e.preventDefault();});
canvas.addEventListener('wheel',e=>{
  if(!connected||!controlling||drawing)return;e.preventDefault();
  sendControl({type:'wheel',delta:e.deltaY>0?-1:1});
},{passive:false});
const heldKeys=new Set();
window.addEventListener('keydown',e=>{
  if(!connected||!controlling||document.activeElement!==$('stage')||e.code==='Escape')return;
  if(heldKeys.has(e.code))return;
  heldKeys.add(e.code);e.preventDefault();sendControl({type:'key',code:e.code,down:true});
});
window.addEventListener('keyup',e=>{
  if(!heldKeys.has(e.code))return;heldKeys.delete(e.code);e.preventDefault();sendControl({type:'key',code:e.code,down:false});
});
window.addEventListener('blur',()=>{for(const code of heldKeys)sendControl({type:'key',code,down:false});heldKeys.clear();});

// v0.3 — text-only, on-demand clipboard exchange; never continuously reads either clipboard.
async function clipboardTransfer(mode){
  const status=$('clipstatus');status.textContent='Transferring…';
  try{
    if(!connected)throw Error('Open a remote desktop first');
    const text=mode==='set'?$('cliptext').value:'';
    if(text.length>16384)throw Error('Text is too long');
    const start=await fetch('clipboard',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({mode,text})});
    const item=await start.json();if(!start.ok)throw Error(item.error||'Clipboard request refused');
    let response=null;
    for(let n=0;n<24;n++){
      await new Promise(resolve=>setTimeout(resolve,250));
      const r=await fetch('clipboard?request='+encodeURIComponent(item.request_id),{cache:'no-store'});
      response=await r.json();if(!r.ok)throw Error(response.error||'Clipboard status error');
      if(response.status==='done')break;
      if(response.status==='expired')throw Error('Clipboard request expired');
    }
    if(response?.status!=='done')throw Error('Host clipboard did not respond');
    if(!response.ok)throw Error(response.error||'Clipboard transfer failed');
    if(mode==='get')$('cliptext').value=response.text;
    status.textContent=mode==='get'?'Host text received. Use Copy text locally to put it on your clipboard.':'Text copied to host clipboard.';
  }catch(err){status.textContent=err.message;}
}
$('sendclip').onclick=()=>clipboardTransfer('set');
$('getclip').onclick=()=>clipboardTransfer('get');
$('copyclip').onclick=async()=>{try{await navigator.clipboard.writeText($('cliptext').value);$('clipstatus').textContent='Copied to local clipboard.';}catch{$('clipstatus').textContent='Clipboard permission blocked. Select the text and copy manually.';}};

// Host microphone audio. Browser playback starts only after pressing Listen.
let listening=false, audioContext=null, audioGeneration=0, lastAudio=-1, audioClock=0;
function microphoneError(message){
  if(/0x80070490|no default Windows microphone/i.test(message||''))return 'No microphone is available on the host PC. Connect or enable a microphone in Windows.';
  return message||'Host microphone is unavailable';
}
async function audioFailure(response){
  const data=await response.json().catch(()=>null);
  if(data?.error)return microphoneError(data.error);
  // A proxy may replace an upstream error with HTML. Read host diagnostics
  // separately rather than exposing an HTML/JSON parser error to the viewer.
  try{
    const healthResponse=await fetch('health',{cache:'no-store',signal:AbortSignal.timeout(3000)});
    const health=await healthResponse.json().catch(()=>null);
    if(healthResponse.ok&&health){
      if(health.audio_error)return microphoneError(health.audio_error);
      if(health.audio_allowed===false)return 'Microphone sharing is disabled on the host tray';
    }
  }catch{}
  return 'Could not reach host audio (HTTP '+response.status+'). Try Listen again.';
}
function stopAudio(){listening=false;audioGeneration++;$('listen').textContent='▶ Listen to host microphone';$('listen').setAttribute('aria-pressed','false');$('audiostatus').textContent='Not listening';lastAudio=-1;audioClock=0;}
async function audioLoop(gen){
  while(listening&&connected&&gen===audioGeneration){
    try{
      if(document.hidden){await new Promise(r=>setTimeout(r,350));continue;}
      const response=await fetch('audio?source=microphone&after='+lastAudio,{cache:'no-store',signal:AbortSignal.timeout(6000)});
      if(!response.ok&&response.status!==204)throw Error(await audioFailure(response));
      if(response.status===204){await new Promise(r=>setTimeout(r,125));continue;}
      const seq=Number(response.headers.get('X-Audio-Seq'));if(Number.isFinite(seq))lastAudio=seq;
      const buffer=await audioContext.decodeAudioData(await response.arrayBuffer());
      if(!listening||gen!==audioGeneration)break;
      const source=audioContext.createBufferSource();source.buffer=buffer;source.connect(audioContext.destination);
      const now=audioContext.currentTime;
      if(audioClock<now||audioClock>now+1)audioClock=now+.10;
      source.start(audioClock);audioClock+=buffer.duration;
      $('audiostatus').textContent='Playing host microphone audio';
    }catch(err){if(listening){$('audiostatus').textContent=err.message;await new Promise(r=>setTimeout(r,1000));}}
  }
}
$('listen').onclick=async()=>{
 if(listening){stopAudio();return;}
 if(!connected){$('audiostatus').textContent='Host disconnected';return;}
 try{
   audioContext ||= new (window.AudioContext||window.webkitAudioContext)();
   await audioContext.resume();
   listening=true;const gen=++audioGeneration;
   $('listen').textContent='■ Stop listening';$('listen').setAttribute('aria-pressed','true');
   $('audiostatus').textContent='Connecting to host microphone…';audioLoop(gen);
 }catch(err){$('audiostatus').textContent='Cannot play audio: '+err.message;}
};
window.addEventListener('pagehide',()=>{stopAudio();audioContext?.close();});

// Host switching stays inside the Elleson desktop app (never opens Chrome).
const thisHost = decodeURIComponent(location.pathname.split('/')[2] || '');
let hostOptions=[];
function switchViewerHost(id){
 if(id && id!==thisHost && hostOptions.some(d=>d.id===id)) location.assign('/view/'+encodeURIComponent(id)+'/');
}
async function refreshHostPicker(){
 try{
  const response=await fetch('/api/devices',{cache:'no-store',credentials:'same-origin'});
  if(!response.ok)return;
  const next=(await response.json()).devices.filter(d=>d.approved&&d.online);
  const signature=next.map(d=>d.id+'|'+d.name).join('\n');
  if(signature===hostOptions.map(d=>d.id+'|'+d.name).join('\n'))return;
  hostOptions=next;
  const picker=$('hostPicker');picker.replaceChildren();
  if(!next.length){const o=document.createElement('option');o.textContent='No online hosts';o.value='';picker.append(o);return;}
  for(const d of next){const o=document.createElement('option');o.value=d.id;o.textContent=d.name;picker.append(o);}
  picker.value=next.some(d=>d.id===thisHost)?thisHost:next[0].id;
 }catch{}
}
$('hostPicker').addEventListener('change',event=>switchViewerHost(event.target.value));
function cycleViewerHost(step){
 const ix=hostOptions.findIndex(d=>d.id===thisHost);if(!hostOptions.length)return;
 switchViewerHost(hostOptions[(ix+step+hostOptions.length)%hostOptions.length].id);
}
$('previousHost').onclick=()=>cycleViewerHost(-1);
$('nextHost').onclick=()=>cycleViewerHost(1);
refreshHostPicker();setInterval(refreshHostPicker,8000);
