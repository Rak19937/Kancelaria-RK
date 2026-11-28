'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');
const source = fs.readFileSync(process.argv[2] || path.join(__dirname,'assets','rk_app.js'),'utf8').split('// DEV8')[0];
function fixture() {
  const listeners = {}, window = {addEventListener(){}}, requests=[], timers=new Map();
  let tick=0;
  const form={action:'http://127.0.0.1/case/1/update',value:'A',valid:true,
    addEventListener(name,fn){listeners[name]=fn;},checkValidity(){return this.valid;},requestSubmit(){this.submitted=true;}};
  const document={getElementById(){return null;},querySelectorAll(){return [form];},addEventListener(){},body:{dataset:{}}};
  const ctx={window,document,URLSearchParams,File:class File{},FormData:class FormData{constructor(f){this.f=f;}forEach(cb){cb(this.f.value,'notes');}},
    navigator:{sendBeacon(){throw new Error('beacon must not be used by confirmed close');}},Blob,
    setTimeout(fn){const id=++tick;timers.set(id,fn);return id;},clearTimeout(id){timers.delete(id);},
    fetch(url,options){return new Promise(resolve=>requests.push({url,options,resolve}));}};
  vm.runInNewContext(source,ctx);
  return {window,form,requests,change(value){form.value=value;listeners.input({target:{type:'text'}});},fire(){for(const [id,fn] of [...timers]){timers.delete(id);fn();}}};
}
const advance=()=>new Promise(resolve=>setImmediate(resolve));
const response=(status=204,ack='1')=>({status,headers:{get(name){return name==='X-RK-Autosave-Ack'?ack:null;}}});
(async()=>{
  let f=fixture();f.change('A');f.fire();await advance();assert.equal(f.requests.length,1);
  f.change('B');assert.equal(f.window.rkPrepareClose(),'pending');await advance();assert.equal(f.requests.length,1);
  f.requests[0].resolve(response());await advance();assert.equal(f.requests.length,2);
  assert.match(f.requests[1].options.body,/notes=B/);assert.equal(f.window.rkCloseStatus(),'pending');
  f.requests[1].resolve(response());await advance();assert.equal(f.window.rkCloseStatus(),'saved');
  console.log('PASS revision A/B and ordered close confirmation');
  for(const [status,ack] of [[200,'1'],[204,null],[403,null],[409,null]]){
    f=fixture();f.change('C');f.window.rkPrepareClose();await advance();f.requests[0].resolve(response(status,ack));await advance();assert.equal(f.window.rkCloseStatus(),'failed');
  }
  console.log('PASS rejects misleading HTTP success, missing acknowledgement, CSRF and conflict');
  f=fixture();f.form.valid=false;f.change('');f.window.rkPrepareClose();await advance();assert.equal(f.requests.length,0);assert.equal(f.window.rkCloseStatus(),'failed');
  console.log('PASS invalid form is not treated as saved');
  f=fixture();f.change('D');f.window.rkPrepareClose();await advance();f.window.rkCancelClose();f.change('E');f.requests[0].resolve(response());await advance();assert.notEqual(f.window.rkCloseStatus(),'saved');f.window.rkPrepareClose();await advance();assert.equal(f.requests.length,2);f.requests[1].resolve(response());await advance();assert.equal(f.window.rkCloseStatus(),'saved');
  console.log('PASS cancel and retry; stale callback cannot approve new revision');
})().catch(err=>{console.error(err);process.exitCode=1;});
