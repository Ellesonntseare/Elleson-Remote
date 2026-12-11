'use strict';
(() => {
 const original=window.fetch.bind(window);
 window.fetch=async(input,options)=>{
  const url=new URL(typeof input==='string'?input:input.url,location.href);
  if(url.origin!==location.origin)throw Error('External requests are disabled');
  if(!url.pathname.startsWith('/mobile/'))url.pathname='/mobile'+url.pathname;
  const response=await original(url.href,options);
  if(response.status===401)location.replace('/mobile/');
  return response;
 };
 if(!window.EllesonFiles)return;
 let next=0;const pending=new Map();
 window.ellesonSaveResult=(id,value)=>{const p=pending.get(id);if(!p)return;pending.delete(id);value.error?p.reject(new DOMException(value.error,'AbortError')):p.resolve(value.token);};
 window.showSaveFilePicker=({suggestedName})=>new Promise((resolve,reject)=>{
  const id=++next;pending.set(id,{reject,resolve:token=>resolve({createWritable:async()=>({
   write:async bytes=>{let raw='';for(const byte of bytes)raw+=String.fromCharCode(byte);const error=EllesonFiles.write(token,btoa(raw));if(error)throw Error(error);},
   close:async()=>{const error=EllesonFiles.close(token);if(error)throw Error(error);},
   abort:async()=>{EllesonFiles.abort(token);}
  })})});
  EllesonFiles.open(id,String(suggestedName||'download'));
 });
})();
