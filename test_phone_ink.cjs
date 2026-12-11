const assert=require('node:assert/strict');
const fs=require('node:fs');
const {JSDOM}=require('jsdom');
(async()=>{
 const dom=new JSDOM(fs.readFileSync('web/index.html','utf8'),{url:'https://elleson.teamtrader.co.za/mobile/view/'+'a'.repeat(32)+'/',runScripts:'outside-only'});
 const w=dom.window;
 let now=0, resolveInk;
 Object.defineProperty(w.performance,'now',{value:()=>now});
 w.ResizeObserver=class{observe(){}};
 w.HTMLCanvasElement.prototype.getContext=()=>new Proxy({}, {get:()=>()=>{}});
 w.HTMLCanvasElement.prototype.setPointerCapture=()=>{};
 w.HTMLCanvasElement.prototype.releasePointerCapture=()=>{};
 w.requestAnimationFrame=()=>1;w.setTimeout=()=>1;w.setInterval=()=>1;
 const listen=w.addEventListener.bind(w);
 w.addEventListener=(name,...args)=>{if(name!=='DOMContentLoaded')listen(name,...args);};
 w.fetch=async url=>url==='ink'?await new Promise(resolve=>resolveInk=resolve):{ok:true,json:async()=>({devices:[]})};
 w.eval(fs.readFileSync('web/app.js','utf8')+'\nwindow.testInk={packet:inkPacket,sync:syncInk,render,enable(){connected=true;drawing=true;},count(){return strokes.length;}};');
 const test=w.testInk;test.enable();
 const canvas=w.document.getElementById('ink');
 canvas.getBoundingClientRect=()=>({left:0,top:0,width:100,height:100});
 const touch=(type,x,y)=>{
  const e=new w.Event(type,{cancelable:true});
  Object.assign(e,{pointerId:1,pointerType:'touch',clientX:x,clientY:y});canvas.dispatchEvent(e);
 };
 // The first empty request stalls while a whole phone gesture fades locally.
 const pending=test.sync();
 touch('pointerdown',10,10);touch('pointermove',90,90);touch('pointerup',90,90);
 now=5000;test.render(now);
 assert.equal(test.count(),1,'unsent touch stroke must survive local fade');
 resolveInk({ok:true});await pending;
 const packet=test.packet();assert.equal(packet.strokes.length,1);assert.equal(packet.retain,true);
 const sent=test.sync();resolveInk({ok:true});await sent;
 test.render(now);assert.equal(test.count(),0,'delivered faded stroke can be retired');
 w.document.getElementById('clear').click();assert.equal(test.packet().clear,true);
 dom.window.close();console.log('Delayed phone touch delivery and explicit Clear passed.');
})().catch(e=>{console.error(e);process.exitCode=1;});
