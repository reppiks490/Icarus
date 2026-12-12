import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {renderObservation} from '../popup.mjs';
import {projectSnapshot} from '../src/telemetry.mjs';
const html=readFileSync(new URL('../popup.html',import.meta.url),'utf8');
const script=readFileSync(new URL('../popup.mjs',import.meta.url),'utf8');
const css=readFileSync(new URL('../popup.css',import.meta.url),'utf8');
class Element {
  constructor(){this.textContent='';this.children=[];this.hidden=false;}
  append(...children){this.children.push(...children);}
  replaceChildren(...children){this.children=[...children];}
}
function doc() {
  const m=new Map();
  return {getElementById:(id)=>{if(!m.has(id))m.set(id,new Element());return m.get(id)},createElement:()=>new Element()};
}
test('popup offers explicit connect, disconnect, refresh and unmistakably synthetic demo',()=>{
  for(const id of ['gateway-origin','pairing-secret','connect','disconnect','refresh','demo','status-line','asset-rows','mode-pill','asset-count','warm-count','issue-count','source-label']) {
    assert.match(html,new RegExp(`id="${id}"`),id);
  }
  assert.match(html,/DEMO/);
  assert.match(html,/READ.ONLY/i);
  assert.match(html,/popup\.mjs/);
  assert.match(css,/prefers-reduced-motion/);
});
test('popup runs as a local module with no unsafe HTML execution sinks',()=>{
  assert.doesNotMatch(script,/\.innerHTML\s*=/);
  assert.doesNotMatch(script,/\beval\s*\(/);
  assert.doesNotMatch(script,/new\s+Function\s*\(/);
  assert.doesNotMatch(script,/chrome\.tabs|scripting\.executeScript|localStorage|storage\.local/);
  assert.doesNotMatch(html,/<script\b(?![^>]*\bsrc="popup\.mjs")/i);
  assert.doesNotMatch(html,/<link[^>]+https?:/i);
});
test('renderObservation uses text-only DOM nodes for hostile market symbols',()=>{
  const d=doc();
  const view=projectSnapshot({cursor:'safe',generated_at:1000,status:{assets:[{symbol:'<img src=x onerror=alert(1)>',warm:true,last_error:'raw'}]},audit:{status:'OK'}},1000000);
  renderObservation(view,d);
  const tr=d.getElementById('asset-rows').children[0];
  assert.equal(tr.children[0].textContent,'<img src=x onerror=alert(1)>');
  assert.equal(tr.children[2].textContent,'Reported issue');
  assert.equal(d.getElementById('asset-count').textContent,'01');
  renderObservation({ok:false,reason:'Stale',metrics:{assets:null},assets:[],source:null},d);
  assert.equal(d.getElementById('asset-rows').children.length,0);
  assert.equal(d.getElementById('asset-count').textContent,'—');
});
