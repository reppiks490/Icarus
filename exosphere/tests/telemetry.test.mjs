import test from 'node:test';
import assert from 'node:assert/strict';
import {projectSnapshot,demoSnapshot} from '../src/telemetry.mjs';
import {createAdapterRegistry} from '../src/sdk.mjs';

const snapshot={cursor:'cursor-42',generated_at:1000,status:{assets:[{symbol:'MNQ',warm:true,last_error:null},{symbol:'ETHUSD',warm:false,last_error:'connection stalled'}]},audit:{status:'ok'}};
test('projects a fresh gateway snapshot with explicit source and feed states',()=>{
 const v=projectSnapshot(snapshot,1001000);
 assert.equal(v.ok,true);
 assert.deepEqual(v.metrics,{assets:2,warm:1,issues:1});
 assert.equal(v.assets[0].symbol,'MNQ');
 assert.equal(v.assets[1].feed,'Reported issue');
 assert.equal(v.source.kind,'gateway');
 assert.equal(v.source.cursor,'cursor-42');
 assert.equal(v.source.ageSeconds,1);
 assert.equal(v.audit,'ok');
});
test('rejects stale, future, warming, errored and incomplete gateway data without retaining stale values',()=>{
 for (const [input,now] of [[snapshot,1100000],[snapshot,900000],
  [{...snapshot,cursor:'starting'},1001000],[{...snapshot,error:'engine unavailable'},1001000],
  [{...snapshot,status:{}},1001000],[{...snapshot,generated_at:'1000'},1001000],
  [{...snapshot,status:{assets:[null]}},1001000]]) {
   const view=projectSnapshot(input,now);
   assert.equal(view.ok,false);
   assert.equal(view.metrics.assets,null);
   assert.deepEqual(view.assets,[]);
 }
});
test('truncates untrusted asset and audit labels and never yields raw error contents',()=>{
 const value=projectSnapshot({...snapshot,status:{assets:[{symbol:'<img onerror=alert(1)>'.repeat(20),warm:true,last_error:'leaked details'}]},audit:{status:'<script>'.repeat(40)}},1000000);
 assert.equal(value.ok,true);
 assert.ok(value.assets[0].symbol.length<=32);
 assert.equal(value.assets[0].feed,'Reported issue');
 assert.equal(JSON.stringify(value).includes('leaked details'),false);
 assert.ok(value.audit.length<=80);
});
test('synthetic demo is unmistakably identified and does not reuse live snapshot identity',()=>{
 const raw=demoSnapshot(1010000);
 const v=projectSnapshot(raw,1010000,{kind:'synthetic'});
 assert.equal(v.ok,true);assert.equal(v.source.kind,'synthetic');assert.equal(v.metrics.assets>0,true);
 assert.equal(v.source.cursor.startsWith('synthetic-'),true);
});
test('adapter registry only sees frozen sanitized projections, never gateway tokens',()=>{
 const registry=createAdapterRegistry();
 registry.register('warmup',(v)=>({fraction:v.metrics.warm/v.metrics.assets}));
 assert.deepEqual(registry.list(),['warmup']);
 const projection=projectSnapshot(snapshot,1001000);
 assert.deepEqual(registry.read('warmup',projection),{fraction:.5});
 assert.throws(()=>registry.register('warmup',()=>0),/already registered/);
 assert.throws(()=>registry.register('unsafe path',()=>0),/Invalid adapter/);
 registry.register('locked',(v)=>{v.metrics.assets=999;return v.metrics.assets});
 assert.throws(()=>registry.read('locked',projection));
 assert.equal(projection.metrics.assets,2);
 assert.throws(()=>registry.read('warmup',{ok:false,metrics:{assets:99}}),/verified snapshot/);
});
