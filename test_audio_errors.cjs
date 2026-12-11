const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
const source=fs.readFileSync('web/app.js','utf8');
let health;
const context=vm.createContext({AbortSignal,fetch:async()=>{
 if(health instanceof Error)throw health;
 return new Response(JSON.stringify(health),{status:200,headers:{'Content-Type':'application/json'}});
}});
vm.runInContext(source.slice(source.indexOf('function microphoneError('),source.indexOf('function stopAudio(')),context);
(async()=>{
 const html=()=>new Response('<!DOCTYPE html><title>Bad Gateway</title>',{status:502});
 health={audio_allowed:true,audio_error:'RuntimeError: Error 0x80070490'};
 assert.match(await context.audioFailure(html()),/No microphone is available on the host PC/);
 health={audio_allowed:false};
 assert.match(await context.audioFailure(html()),/disabled on the host tray/);
 health=new Error('unreachable');
 assert.match(await context.audioFailure(html()),/HTTP 502/);
 const json=new Response(JSON.stringify({error:'No default Windows microphone is available'}),{status:422});
 assert.match(await context.audioFailure(json),/Connect or enable a microphone/);
 console.log('HTML gateway errors, missing microphone, disabled sharing, and offline diagnostics passed.');
})().catch(error=>{console.error(error);process.exitCode=1;});
