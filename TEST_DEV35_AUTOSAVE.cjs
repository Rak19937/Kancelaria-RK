'use strict';
const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
const path=require('node:path');
const source=fs.readFileSync(process.argv[2]||path.join(__dirname,'assets','rk_app.js'),'utf8').split('// DEV8')[0];
function fixture(){
  const listeners={},docListeners={},requests=[],navigations=[],timers=new Map();let seq=0;
  const form={action:'/case/1/update',value:'A',valid:true,addEventListener(n,f){listeners[n]=f;},checkValidity(){return this.valid;},matches(){return true;}};
  const window={addEventListener(){},location:{assign(x){navigations.push(x);}}};
  const document={getElementById(){return null;},querySelectorAll(){return [form];},addEventListener(n,f){docListeners[n]=f;},body:{dataset:{}}};
  const ctx={window,document,URLSearchParams,File:class File{},FormData:class FormData{constructor(f){this.f=f;}forEach(cb){cb(this.f.value,'notes');}},navigator:{sendBeacon(){throw Error('No beacon for confirmed close');}},Blob,setTimeout(f){timers.set(++seq,f);return seq;},clearTimeout(i){timers.delete(i);},fetch(url,options){return new Promise(resolve=>requests.push({options,resolve}));}};
  vm.runInNewContext(source,ctx);
  return {window,form,requests,navigations,change(x){form.value=x;listeners.input({target:{type:'text'}});},submit(){let e={target:form,preventDefault(){this.defaultPrevented=true;}};listeners.submit(e);docListeners.submit(e);assert.equal(e.defaultPrevented,true);},nativeSubmit(){docListeners.submit({target:{matches(){return false;}}});},fire(){for(const [i,f] of [...timers]){timers.delete(i);f();}}};
}
const advance=()=>new Promise(r=>setImmediate(r));
const ack=(status=204,value='1',location='/case/1')=>({status,headers:{get(k){return k==='X-RK-Autosave-Ack'?value:k==='X-RK-Autosave-Location'?location:null;}}});
(async()=>{
 let f=fixture();f.change('manual');f.submit();await advance();assert.equal(f.requests.length,1);assert.equal(f.window.rkPrepareClose(),'pending');await advance();assert.equal(f.window.rkCloseStatus(),'pending');f.requests[0].resolve(ack());await advance();assert.equal(f.window.rkCloseStatus(),'saved');assert.equal(f.navigations.length,0);
 f=fixture();f.change('first');f.fire();await advance();f.change('latest');f.submit();await advance();assert.equal(f.requests.length,1);f.requests[0].resolve(ack());await advance();assert.equal(f.requests.length,2);assert.match(f.requests[1].options.body,/notes=latest/);f.requests[1].resolve(ack());await advance();assert.deepEqual(f.navigations,['/case/1']);
 f=fixture();f.change('failed');f.submit();await advance();f.requests[0].resolve(ack(403,null));await advance();assert.equal(f.navigations.length,0);f.window.rkPrepareClose();await advance();assert.equal(f.requests.length,2);f.requests[1].resolve(ack(409,null));await advance();assert.equal(f.window.rkCloseStatus(),'failed');
 f=fixture();f.nativeSubmit();assert.equal(f.window.rkPrepareClose(),'failed');
 f=fixture();f.change('external');f.submit();await advance();f.requests[0].resolve(ack(204,'1','//external.invalid'));await advance();assert.equal(f.navigations.length,0);
 console.log('PASS manual ACK, latest revision, failed POST, native pending, local navigation');
})().catch(err=>{console.error(err);process.exitCode=1;});
