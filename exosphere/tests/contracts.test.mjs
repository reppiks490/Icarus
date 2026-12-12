import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {validateOrigin, validateHealth, normalizeSession} from '../src/contracts.mjs';

const validHealth = {ok:true, gateway:'icarus-mobile', api_version:1, execution_mutations:false, capabilities:['pairing','rotating_sessions']};
test('accepts only loopback HTTP and HTTPS root origins', () => {
  assert.equal(validateOrigin('http://127.0.0.1:8792/'),'http://127.0.0.1:8792');
  assert.equal(validateOrigin('http://localhost:8792'),'http://localhost:8792');
  assert.equal(validateOrigin('https://gateway.example.com:8443/'),'https://gateway.example.com:8443');
});
test('refuses remote insecure, ambiguous or credential-bearing URLs before permissions', () => {
  for (const url of ['http://example.com:8792','http://192.168.1.8:8792','https://u:p@gateway.example.com',
    'https://gateway.example.com/observe','https://gateway.example.com/?x=1','https://gateway.example.com/#frag',
    'ftp://gateway.example.com','//gateway.example.com', 'javascript:alert(1)','https://gateway.example.com%2f.evil.com', '',
    'https://gateway.example.com:0']) assert.throws(()=>validateOrigin(url),undefined,url);
});
test('gateway identity is strict, safe and mutation-disabled',()=>{
  assert.equal(validateHealth(validHealth),true);
  assert.equal(validateHealth({...validHealth,execution_mutations:true}),false);
  assert.equal(validateHealth({...validHealth,gateway:'other'}),false);
  assert.equal(validateHealth({...validHealth,api_version:2}),false);
  assert.equal(validateHealth({...validHealth,capabilities:[]}),false);
  assert.equal(validateHealth({...validHealth,ok:false}),false);
});
test('tokens are verified and only observer session fields are retained',()=>{
  const s=normalizeSession({device_id:'dev',refresh_token:'refresh',session_token:'jwt',session_expires_at:1900,ignored:'secret'},1000);
  assert.deepEqual(Object.keys(s).sort(),['device_id','refresh_token','session_expires_at','session_token'].sort());
  for(const x of [{device_id:'dev',refresh_token:'r',session_token:'s',session_expires_at:1000},
    {device_id:'',refresh_token:'r',session_token:'s',session_expires_at:1900},
    {device_id:'d',refresh_token:'r',session_token:'s',session_expires_at:'1900'},null]) assert.throws(()=>normalizeSession(x,1000));
});
test('MV3 cannot scrape tabs and only asks for optional host permission',()=>{
  const m=JSON.parse(readFileSync(new URL('../manifest.json',import.meta.url),'utf8'));
  assert.equal(m.manifest_version,3);
  assert.deepEqual(m.permissions,['storage']);
  assert.deepEqual(m.optional_host_permissions,['http://127.0.0.1/*','http://localhost/*','https://*/*']);
  assert.equal(m.host_permissions,undefined);
  assert.equal(m.content_scripts,undefined);
  assert.equal(m.background,undefined);
  assert.equal(m.action.default_popup,'popup.html');
});
