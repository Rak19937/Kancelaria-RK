'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');
const source = fs.readFileSync(process.argv[2] || path.join(__dirname, 'assets', 'rk_app.js'), 'utf8').split('// DEV8')[0];
const origin = 'http://127.0.0.1:8765';
const advance = () => new Promise(resolve => setImmediate(resolve));
function fixture() {
  const dl = {}, wl = {}, timers = new Map(), requests = [], nav = [];
  let seq = 0;
  const form = (action, method = 'post', target = '') => ({action, method, target, matches(){return false;}});
  const native = form(origin + '/draft/1/save');
  const encrypted = form(origin + '/backup/encrypted');
  const snapshot = form(origin + '/backup/snapshot/download');
  const al = {};
  const auto = {...form(origin + '/case/1/update'), matches(){return true;}, checkValidity(){return true;}, addEventListener(n,f){al[n]=f;}};
  const window = {location:{origin,href:origin+'/security',assign(x){nav.push(x);}},addEventListener(n,f){wl[n]=f;}};
  const document = {getElementById(){return null;},querySelectorAll(){return [auto];},addEventListener(n,f){dl[n]=f;},body:{dataset:{}}};
  vm.runInNewContext(source,{window,document,URL,URLSearchParams,File:class File{},FormData:class FormData{forEach(cb){cb('test','notes');}},Blob,
    navigator:{sendBeacon(){throw Error('Unexpected beacon');}},setTimeout(f){timers.set(++seq,f);return seq;},clearTimeout(i){timers.delete(i);},
    fetch(url,options){return new Promise(resolve=>requests.push({url,options,resolve}));}});
  return {form,native,encrypted,snapshot,auto,window,requests,nav,
    edit(f,type='text',name='notes',event='input'){const e={target:{form:f,type,name}};if(f===auto)al[event](e);dl[event](e);},
    submit(f,attrs=[],canceled=false){const e={target:f,defaultPrevented:canceled,submitter:{hasAttribute(k){return attrs.includes(k);}},preventDefault(){this.defaultPrevented=true;}};if(f===auto)al.submit(e);dl.submit(e);return e;},
    tick(){for(const [id,f] of [...timers]){timers.delete(id);f();}},
    unload(){let blocked=false;wl.beforeunload({preventDefault(){blocked=true;}});return blocked;},
    async clean(){assert.equal(window.rkPrepareClose(),'pending');await advance();assert.equal(window.rkCloseStatus(),'saved');},
    failed(){assert.equal(window.rkPrepareClose(),'failed');assert.equal(window.rkCloseStatus(),'failed');}};
}
const ack={status:204,headers:{get(k){return k==='X-RK-Autosave-Ack'?'1':'/case/1';}}};
(async()=>{
  let n=0,f;
  f=fixture();f.submit(f.encrypted);f.tick();await f.clean();assert.equal(f.requests.length,0);assert.equal(f.unload(),false);n++;
  f=fixture();f.edit(f.snapshot,'password','passphrase');f.edit(f.snapshot,'password','passphrase_confirm','change');f.submit(f.snapshot);await f.clean();assert.equal(f.requests.length,0);n++;
  f=fixture();f.edit(f.snapshot,'password','passphrase');await f.clean();assert.equal(f.unload(),false);n++;
  f=fixture();f.submit(f.encrypted,[],true);f.submit(f.encrypted);f.submit(f.encrypted);await f.clean();f.window.rkCancelClose();await f.clean();n++;
  f=fixture();f.edit(f.native);f.submit(f.encrypted);assert.equal(f.unload(),true);f.failed();n++;
  f=fixture();f.edit(f.native,'file','file','change');f.edit(f.snapshot,'password','passphrase');f.submit(f.snapshot);f.failed();assert.equal(f.unload(),true);n++;
  f=fixture();f.submit(f.native);f.submit(f.encrypted);f.failed();n++;
  f=fixture();f.edit(f.auto);f.submit(f.encrypted);assert.equal(f.window.rkPrepareClose(),'pending');await advance();assert.equal(f.requests.length,1);f.requests[0].resolve(ack);await advance();assert.equal(f.window.rkCloseStatus(),'saved');n++;
  f=fixture();f.submit(f.encrypted);f.edit(f.auto);f.submit(f.auto);await advance();f.requests[0].resolve(ack);await advance();assert.equal(f.nav.length,1);n++;
  for(const url of ['https://elsewhere.invalid/backup/encrypted',origin+'/backup/encrypted/extra',origin+'/backup/encrypted?x=1',origin+'/backup/encrypted#x',origin+'/case/1/update']){
    f=fixture();f.submit(f.form(url));f.failed();n++;
  }
  for(const attr of ['formaction','formmethod','formtarget']){f=fixture();f.submit(f.encrypted,[attr]);f.failed();n++;}
  f=fixture();f.submit(f.form(origin+'/backup/encrypted','post','other'));f.failed();n++;
  f=fixture();f.submit(f.form(origin+'/backup/encrypted','post',{}));f.failed();n++;
  f=fixture();f.edit(f.snapshot,'text','unexpected');f.submit(f.snapshot);f.failed();n++;
  f=fixture();f.edit(f.native);f.submit(f.native);f.submit(f.encrypted);assert.equal(f.unload(),true);n++;
  f=fixture();f.submit(f.form(origin+'/backup/encrypted','get'));await f.clean();n++;
  console.log(`PASS HF2: ${n} scenarios (download-only, ephemeral password, other dirty state, autosave, strict allowlist, overrides)`);
})().catch(err=>{console.error(err);process.exitCode=1;});
