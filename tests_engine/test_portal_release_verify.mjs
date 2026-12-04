import test from "node:test";
import assert from "node:assert/strict";
import { loadPortal,validatePortal } from "../tools/portal_release_verify.mjs";

function cases(f, validate) {
  const results=[];const expect=(name,mutate,shouldPass=false)=>{let pass=false;try{validate(mutate({...f}));pass=true}catch{}if(pass!==shouldPass)throw Error("case failed: "+name);results.push(name)};
  expect("exact current release",x=>x,true);
  expect("unexpected artifact",x=>({...x,"secret.txt":"private"}));
  expect("missing health",x=>{delete x["healthz.json"];return x});
  expect("active authority",x=>{x["release.json"]=x["release.json"].replace('"execution_authorized": false','"execution_authorized": true');return x});
  expect("runtime health claim",x=>{x["healthz.json"]=x["healthz.json"].replace("not_observed","healthy");return x});
  expect("cloud relay",x=>{x["release.json"]=x["release.json"].replace('"cloud_relay_enabled": false','"cloud_relay_enabled": true');return x});
  expect("unknown manifest data",x=>{x["release.json"]=JSON.stringify({...JSON.parse(x["release.json"]),token:"synthetic"});return x});
  expect("external script",x=>{x["index.html"]+="<script src=\"https://example.com/a.js\"></script>";return x});
  expect("private host",x=>{x["index.html"]+="<p>node.example.ts.net</p>";return x});
  expect("unsafe link",x=>{x["index.html"]=x["index.html"].replace("./release.json","https://example.com");return x});
  expect("missing CSP",x=>{x["index.html"]=x["index.html"].replace("Content-Security-Policy","x-disabled");return x});
  expect("missing boundary",x=>{x["index.html"]=x["index.html"].replace("This website is not a live trading dashboard.","Live trading");return x});
  expect("oversize",x=>{x["index.html"]+="a".repeat(65537);return x});
  expect("malformed JSON",x=>{x["release.json"]+="x";return x});
  return results;
}

test("portal release regression matrix", async()=>{const files=await loadPortal("portal");assert.equal(cases(files,validatePortal).length,14);});
