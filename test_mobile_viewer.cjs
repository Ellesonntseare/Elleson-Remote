const assert=require('node:assert/strict');
const fs=require('node:fs');
const {JSDOM}=require('jsdom');
(async()=>{
 const dom=new JSDOM('<!doctype html><html><body></body></html>',{url:'https://elleson.teamtrader.co.za/mobile/view/'+'a'.repeat(32)+'/',runScripts:'outside-only'});
 const w=dom.window,calls=[],saved=[];
 w.fetch=async(url,options)=>{calls.push({url,options});return {status:200};};
 w.EllesonFiles={open(id,name){saved.push(name);queueMicrotask(()=>w.ellesonSaveResult(id,{token:'selected-document'}));},write(token,data){assert.equal(token,'selected-document');saved.push(Buffer.from(data,'base64').toString());return '';},close(token){saved.push('closed');return '';},abort(token){saved.push('aborted');}};
 w.eval(fs.readFileSync('mobile/shell.js','utf8'));
 await w.fetch('/api/devices');
 await w.fetch('frame?after=12');
 assert.equal(calls[0].url,'https://elleson.teamtrader.co.za/mobile/api/devices');
 assert.equal(calls[1].url,'https://elleson.teamtrader.co.za/mobile/view/'+'a'.repeat(32)+'/frame?after=12');
 await assert.rejects(()=>w.fetch('https://external.example/'),/External/);
 const handle=await w.showSaveFilePicker({suggestedName:'report.txt'});const writer=await handle.createWritable();
 await writer.write(new Uint8Array(Buffer.from('file bytes')));await writer.close();
 assert.deepEqual(saved,['report.txt','file bytes','closed']);
 dom.window.close();console.log('Mobile request routing and native file-save bridge passed.');
})().catch(e=>{console.error(e);process.exitCode=1;});
