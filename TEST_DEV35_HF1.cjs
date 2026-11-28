'use strict';
const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
const path=require('node:path');
const source=fs.readFileSync(process.argv[2]||path.join(__dirname,'assets','rk_app.js'),'utf8').split('// DEV8')[0];
function fixture(){
  const dl={},wl={},al={},requests=[],nav=[],timers=new Map();let seq=0;
  const auto={method:'post',action:'/case/1/update',value:'A',matches(){return true;},checkValidity(){return true;},addEventListener(n,f){al[n]=f;}};
  const native={method:'post',matches(){return false;}};
  const second={method:'post',matches(){return false;}};
  const search={method:'get',matches(){return false;}};
  const doc={getElementById(){return null;},querySelectorAll(){return [auto];},addEventListener(n,f){dl[n]=f;},body:{dataset:{}}};
  const window={addEventListener(n,f){wl[n]=f;},location:{assign(x){nav.push(x);}}};
  const ctx={window,document:doc,URLSearchParams,File:class File{},FormData:class FormData{constructor(f){this.f=f;}forEach(cb){cb(this.f.value,'notes');}},navigator:{sendBeacon(){throw Error('No beacon for native forms');}},Blob,setTimeout(f){timers.set(++seq,f);return seq;},clearTimeout(i){timers.delete(i);},fetch(url,options){return new Promise(resolve=>requests.push({options,resolve}));}};
  vm.runInNewContext(source,ctx);
  return {window,auto,native,second,search,requests,nav,
    edit(form,type='text',name='input',disabled=false){const e={target:{form,type,disabled}};if(form===auto)al[name](e);dl[name](e);},
    submit(form,canceled=false){const e={target:form,defaultPrevented:canceled,preventDefault(){this.defaultPrevented=true;}};if(form===auto)al.submit(e);dl.submit(e);return e;},
    unload(){let blocked=false;wl.beforeunload({preventDefault(){blocked=true;}});return blocked;},
    tick(){for(const [id,f] of [...timers]){timers.delete(id);f();}}};
}
const advance=()=>new Promise(r=>setImmediate(r));
const ack={status:204,headers:{get(k){return k==='X-RK-Autosave-Ack'?'1':'/case/1';}}};
(async()=>{
  let f=fixture();f.edit(f.native,'textarea');assert.equal(f.window.rkPrepareClose(),'failed');assert.equal(f.window.rkCloseStatus(),'failed');assert.equal(f.unload(),true);assert.equal(f.requests.length,0);
  f.window.rkCancelClose();assert.equal(f.window.rkPrepareClose(),'failed');assert.equal(f.requests.length,0);
  f=fixture();f.edit(f.native,'file','change');assert.equal(f.window.rkPrepareClose(),'failed');assert.equal(f.unload(),true);assert.equal(f.requests.length,0);
  f=fixture();f.edit(f.search);f.edit(f.native,'hidden');f.edit(f.native,'text','input',true);f.submit(f.search);assert.equal(f.window.rkPrepareClose(),'pending');await advance();assert.equal(f.window.rkCloseStatus(),'saved');assert.equal(f.unload(),false);
  f=fixture();f.edit(f.native);f.submit(f.native);assert.equal(f.window.rkPrepareClose(),'failed');assert.equal(f.unload(),false);assert.equal(f.unload(),true);assert.equal(f.requests.length,0);
  f=fixture();f.edit(f.native);f.edit(f.second);f.submit(f.native);assert.equal(f.unload(),true);assert.equal(f.window.rkPrepareClose(),'failed');
  f=fixture();f.edit(f.native);const canceled=f.submit(f.native);canceled.preventDefault();assert.equal(f.unload(),true);
  f=fixture();f.edit(f.native);f.submit(f.native);f.tick();assert.equal(f.unload(),true);
  f=fixture();f.edit(f.auto);f.submit(f.auto);await advance();assert.equal(f.requests.length,1);f.edit(f.native);f.requests[0].resolve(ack);await advance();assert.equal(f.nav.length,0);assert.equal(f.window.rkPrepareClose(),'failed');
  f=fixture();f.edit(f.auto);assert.equal(f.window.rkPrepareClose(),'pending');await advance();f.edit(f.native);f.requests[0].resolve(ack);await advance();assert.equal(f.window.rkCloseStatus(),'failed');
  f=fixture();f.window.rkPrepareClose();await advance();assert.equal(f.window.rkCloseStatus(),'saved');f.edit(f.native);assert.equal(f.window.rkCloseStatus(),'failed');
  console.log('PASS HF1: 10 scenarios; native text/file, cancel, GET, submit navigation, other form, late cancellation, expiration, mixed edits and close race');
})().catch(err=>{console.error(err);process.exitCode=1;});
