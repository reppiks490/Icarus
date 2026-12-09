// Run only against a feed-free preview. No write requests are allowed.
const {chromium}=require('playwright');
const assert=require('node:assert/strict');
const {mkdirSync}=require('node:fs');
const output=process.env.ICARUS_BROWSER_OUTPUT||'/tmp/icarus-depth-previews';mkdirSync(output,{recursive:true});
(async()=>{
const browser=await chromium.launch({headless:true,args:['--enable-unsafe-swiftshader'],...(process.env.ICARUS_BROWSER_BINARY?{executablePath:process.env.ICARUS_BROWSER_BINARY}:{})});
const context=await browser.newContext({viewport:{width:1440,height:1000},reducedMotion:'no-preference'}),errors=[],writes=[];
context.on('page',p=>p.on('pageerror',e=>errors.push(e.message)));
context.on('request',r=>{if(r.method()!=='GET')writes.push(r.url());});
const page=await context.newPage();
await page.addInitScript(()=>{
 sessionStorage.setItem('icarus-intro-seen','1');window.auraDraws=0;window.cpuDraws=0;
 const draw=WebGLRenderingContext.prototype.drawArrays;
 WebGLRenderingContext.prototype.drawArrays=function(...args){window.auraDraws++;return draw.apply(this,args);};
 const clear=CanvasRenderingContext2D.prototype.clearRect;
 CanvasRenderingContext2D.prototype.clearRect=function(...args){if(this.canvas.classList.contains('world-atmosphere'))window.cpuDraws++;return clear.apply(this,args);};
});
await page.goto(process.env.ICARUS_PREVIEW_URL||'http://127.0.0.1:8879');
await page.locator('.reference-nebula').waitFor({state:'attached'});
await page.locator('.experience-settings summary').click();await page.locator('#experienceVisualDetail').selectOption('rich');
await page.waitForTimeout(300);
const aura=page.locator('.reference-nebula'),state=await aura.getAttribute('data-state');
if(process.env.ICARUS_REQUIRE_WEBGL==='1')assert.equal(state,'ready','Actual shader compilation must pass');
let restored=false;
if(state==='ready'){
 assert.ok(await page.evaluate(()=>window.auraDraws)>0);
 assert.equal(await aura.evaluate(c=>c.getContext('webgl').getError()),0);
 assert.ok(await aura.evaluate(c=>c.width<=960&&c.height<=560),'Reference renderer must stay within its 960×560 GPU budget');
 await page.locator('#experienceVisualDetail').selectOption('light');await page.waitForTimeout(150);
 const calls=await page.evaluate(()=>window.auraDraws);await page.waitForTimeout(200);
 assert.equal(await page.evaluate(()=>window.auraDraws),calls,'Light mode must stop GPU rendering');
 assert.equal(await aura.evaluate(c=>c.style.opacity),'0');
 await page.locator('#experienceVisualDetail').selectOption('rich');await page.waitForTimeout(200);
 const ext=await aura.evaluate(c=>{window.lossExtension=c.getContext('webgl').getExtension('WEBGL_lose_context');if(window.lossExtension)window.lossExtension.loseContext();return !!window.lossExtension;});
 if(ext){
  await page.waitForFunction(()=>document.querySelector('.reference-nebula').dataset.state==='lost');
  await page.waitForFunction(()=>document.querySelector('.world-aura:not(.reference-nebula)')?.dataset.state==='ready');
  const before=await page.evaluate(()=>window.cpuDraws);
  await page.waitForFunction(value=>window.cpuDraws>value,before,{timeout:2500});
  await page.evaluate(()=>window.lossExtension.restoreContext());
  await page.waitForFunction(()=>document.querySelector('.reference-nebula').dataset.state==='ready');await page.waitForTimeout(200);
  assert.equal(await aura.evaluate(c=>c.getContext('webgl').getError()),0);restored=true;
 }
}
await page.locator('#experienceVisualDetail').selectOption('light');
await page.waitForFunction(()=>document.documentElement.dataset.visualResolved==='light');
await page.locator('.experience-settings summary').click();
for(const theme of ['void','astral','divine']){
 await page.locator(`[data-world-choice="${theme}"]`).click();
 await page.waitForFunction(t=>document.documentElement.dataset.world===t,theme);
 await page.waitForFunction(()=>document.querySelectorAll('.world-veil').length===0,null,{timeout:10000});
 const title=page.locator('#worldTitle');
 assert.ok((await title.getAttribute('aria-label')||await title.textContent()||'').trim().length>0);
 if(await page.locator('html').getAttribute('data-motion')==='live') assert.ok(await title.locator('.world-word').count()>0);
 await page.screenshot({path:`${output}/depth-${theme}.png`});
}
// Rapid switching must not leave transparent overlays or stale accessible names.
await page.evaluate(()=>{for(const id of ['void','astral','void','divine'])document.querySelector(`[data-world-choice="${id}"]`).click();});
await page.waitForFunction(()=>document.querySelectorAll('.world-veil').length===0,null,{timeout:10000});
await page.locator('.experience-settings summary').click();
await page.locator('#experienceVisualDetail').selectOption('rich');
await page.waitForFunction(()=>document.documentElement.dataset.visualResolved==='rich');
await page.locator('.experience-settings summary').click();
const card=page.locator('#view > .card:visible').first();
await card.waitFor({state:'visible'});
await page.waitForFunction(()=>[...document.querySelectorAll('#view > .card')].some(el=>{const r=el.getBoundingClientRect();return r.width>40&&r.height>28;}));
const cardTarget=await page.evaluate(()=>{const el=[...document.querySelectorAll('#view > .card')].find(node=>{const r=node.getBoundingClientRect();return r.width>40&&r.height>28});if(!el)return null;
 // Power controls can push the panel below the viewport. Center its heading,
 // rather than the tall card, so the sticky navigation cannot cover the point.
 // Scroll and measure the same connected generation before real pointer input.
 const heading=el.querySelector('h2')||el;
 heading.scrollIntoView({block:'center',inline:'nearest',behavior:'instant'});
 const r=heading.getBoundingClientRect();return {key:el.dataset.worldPanelKey,x:r.left+r.width*.38,y:r.top+r.height*.5}});
assert.ok(cardTarget);
await page.mouse.move(cardTarget.x,cardTarget.y);
await page.waitForFunction(key=>[...document.querySelectorAll('#view > .card')].some(el=>el.dataset.worldPanelKey===key&&el.style.getPropertyValue('--panel-x')!==''),cardTarget.key);
await page.waitForFunction(()=>document.querySelector('#view > .card > .world-surface-sigil'));
assert.equal(await card.locator(':scope > .world-surface-sigil').count(),1);
await page.waitForFunction(()=>[...document.querySelectorAll('#view > .card > .world-surface-sigil')].some(el=>el.isConnected&&getComputedStyle(el).position==='absolute'));
assert.equal(await card.locator(':scope > .world-panel-index').count(),1);
assert.equal(await card.locator(':scope > .world-panel-frame').count(),1);
assert.equal(await card.locator(':scope > .world-panel-frame > i').count(),4);
await page.waitForFunction(()=>[...document.querySelectorAll('#view > .card > .world-panel-frame')].some(el=>el.isConnected&&getComputedStyle(el).position==='absolute'));
if(await page.locator('#log').count()) assert.equal(await page.locator('#log').evaluate(el=>getComputedStyle(el).position),'relative');
const fillArrival=await page.evaluate(()=>{
 const tbody=document.querySelector('#fills tbody');if(!tbody)return null;
 const row=document.createElement('tr');row.className='new';row.innerHTML='<td>fixture</td>';tbody.appendChild(row);
 const animation=getComputedStyle(row).animationName;row.remove();return animation;
});
if(fillArrival!==null) assert.match(fillArrival,/world-authentic-fill-arrival/);
assert.match((await card.locator(':scope > .world-panel-index').textContent()).trim(),/^P\d{2} \/ \d{2} · [A-Z]+$/);
await page.waitForFunction(()=>[...document.querySelectorAll('#view > .card > .world-panel-index')].some(el=>el.isConnected&&getComputedStyle(el).position==='absolute'));
const familyFixture=await page.evaluate(async()=>{
 const el=document.createElement('section');el.className='card c12';el.innerHTML='<h2>Research Evidence Fixture</h2><div class="empty">loading fixture…</div>';document.querySelector('#view').appendChild(el);
 window.IcarusWorldImmersion.refresh();
 await new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)));
 const kind=el.dataset.worldPanelKind;
 const sigil=el.querySelector(':scope > .world-surface-sigil');
 const animation=sigil?getComputedStyle(sigil).animationName:'';
 el.remove();return {kind,animation};
});
assert.equal(familyFixture.kind,'research');
assert.match(familyFixture.animation,/world-family-research-enter|world-surface-sigil-breathe/);
const valueMotion=await page.evaluate(async()=>{
 const el=document.createElement('section');el.className='card c3';el.id='worldValueFixture';
 el.innerHTML='<h2>Value Motion Fixture</h2>'+Array.from({length:8},(_,i)=>`<div class="tile"><div class="k">Observed metric ${i}</div><div class="v tnum">${10+i}</div></div>`).join('');
 document.querySelector('#view').appendChild(el);window.IcarusWorldImmersion.refresh();
 const deadline=performance.now()+2200;
 while(performance.now()<deadline){
  const id=el.dataset.worldTopologyNode;
  if(id!=null&&document.querySelector(`.world-topology circle[data-node="${id}"]`)&&document.querySelector(`.world-section-radar [data-radar-node="${id}"]`))break;
  await new Promise(r=>setTimeout(r,24));
 }
 const nodeId=el.dataset.worldTopologyNode;
 const values=[...el.querySelectorAll('.v')];
 const layoutProto=(()=>{let proto=HTMLElement.prototype;while(proto&&!Object.getOwnPropertyDescriptor(proto,'offsetWidth'))proto=Object.getPrototypeOf(proto);return proto;})();
 const offsetWidth=Object.getOwnPropertyDescriptor(layoutProto,'offsetWidth'),getRect=Element.prototype.getBoundingClientRect;
 let panelLayoutReads=0,topologyLayoutReads=0,rootLayoutReads=0;
 Object.defineProperty(layoutProto,'offsetWidth',{...offsetWidth,get(){if(this===el)panelLayoutReads++;if(this===document.documentElement)rootLayoutReads++;return offsetWidth.get.call(this);}});
 Element.prototype.getBoundingClientRect=function(...args){if(this.classList?.contains('world-topology'))topologyLayoutReads++;return getRect.apply(this,args);};
 values.forEach((value,index)=>value.textContent=String(12+index));window.IcarusWorldImmersion.refresh();
 const synchronousLayoutReads={panel:panelLayoutReads,topology:topologyLayoutReads,root:rootLayoutReads};
 Object.defineProperty(layoutProto,'offsetWidth',offsetWidth);Element.prototype.getBoundingClientRect=getRect;
 // Latch transient readout and panel pulses while the independently rebuilt
 // graph/radar nodes become observable on busy CI runners.
 const nextFrame=()=>new Promise(resolve=>requestAnimationFrame(resolve));
 await nextFrame();await nextFrame();
 const activityDeadline=performance.now()+1500;
 const observed={rise:false,active:false,graphActivity:false,radarActivity:false};
 while(performance.now()<activityDeadline){
  observed.rise ||= values[0].classList.contains('world-value-increase');
  observed.active ||= el.classList.contains('world-data-activity');
  observed.graphActivity ||= nodeId!=null&&!!document.querySelector(`.world-topology :is(path,circle).data-activity[data-node="${nodeId}"],.world-topology path.data-activity[data-from="${nodeId}"],.world-topology path.data-activity[data-to="${nodeId}"]`);
  observed.radarActivity ||= nodeId!=null&&!!document.querySelector(`.world-section-radar [data-radar-node="${nodeId}"].data-activity`);
  if(observed.rise&&observed.active&&observed.graphActivity&&observed.radarActivity)break;
  await new Promise(resolve=>setTimeout(resolve,24));
 }
 let riseExpired=false;const expiryDeadline=performance.now()+3000;
 while(performance.now()<expiryDeadline&&!riseExpired){
  riseExpired=!values[0].classList.contains('world-value-change');
  if(!riseExpired)await new Promise(resolve=>setTimeout(resolve,24));
 }
 values[0].textContent='8';window.IcarusWorldImmersion.refresh();
 let fall=false;const fallDeadline=performance.now()+3000;
 while(performance.now()<fallDeadline&&!fall){fall=values[0].classList.contains('world-value-decrease');await new Promise(resolve=>setTimeout(resolve,16));}
 el.remove();return {rise:observed.rise,riseExpired,fall,active:observed.active,graphActivity:observed.graphActivity,radarActivity:observed.radarActivity,synchronousLayoutReads};
});
assert.deepEqual(valueMotion,{rise:true,riseExpired:true,fall:true,active:true,graphActivity:true,radarActivity:true,synchronousLayoutReads:{panel:0,topology:0,root:0}});
if(process.env.ICARUS_READOUT_LAYOUT_ONLY==='1'){
 await context.close();await browser.close();console.log('readout layout browser contract passed');return;
}
// Dashboard polling may replace a live panel, so drive the real pointer onto a
// keyed panel and read its current replacement after the event settles.
// A previous readout fixture can leave the page scrolled. Establish a
// physically hit-testable current card before checking the optical variables.
let panelTarget=null;
for(let attempt=0;attempt<5;attempt++){
 const point=await page.evaluate(()=>{
  const el=[...document.querySelectorAll('#view > .card')].find(node=>{const r=node.getBoundingClientRect();return r.width>40&&r.height>28;});
  if(!el)return null;
  const heading=el.querySelector('h2')||el;
  heading.scrollIntoView({block:'center',inline:'nearest',behavior:'instant'});
  const r=heading.getBoundingClientRect();
  return {key:el.dataset.worldPanelKey,x:r.left+r.width*.38,y:r.top+r.height*.5};
 });
 if(!point)continue;
 await page.mouse.move(4,4);
 await page.mouse.move(point.x,point.y);
 const physical=await page.evaluate(p=>document.elementFromPoint(p.x,p.y)?.closest('#view > .card')?.dataset.worldPanelKey===p.key,point);
 if(physical){panelTarget=point;break;}
}
assert.ok(panelTarget,'Optics fixture needs a physical pointer on a current card');
const panelOpticsHandle=await page.waitForFunction(key=>{
 const el=[...document.querySelectorAll('#view > .card')].find(node=>node.dataset.worldPanelKey===key);if(!el)return null;
 const field=document.querySelector('.world-inspection-field');
 const optics={
  x:el.style.getPropertyValue('--panel-x'),
  tiltY:el.style.getPropertyValue('--panel-tilt-y'),
  dx:el.style.getPropertyValue('--panel-dx'),
  depthX:el.style.getPropertyValue('--panel-depth-x'),
  inspected:el.classList.contains('world-inspected'),
  fieldActive:!!field?.classList.contains('active'),
  fieldPosition:field?getComputedStyle(field).position:''
 };
 // Read all optical variables from the same live element in one browser task:
 // the dashboard replaces cards during polling, so separate wait/read calls
 // can otherwise observe two generations of the same keyed panel.
 return optics.x&&optics.tiltY&&optics.dx&&optics.depthX?optics:false;
},panelTarget.key);
const panelOptics=await panelOpticsHandle.jsonValue();
assert.ok(panelOptics.x&&panelOptics.tiltY&&panelOptics.dx&&panelOptics.depthX);
await page.waitForFunction(()=>{const field=document.querySelector('.world-inspection-field');return !!field?.classList.contains('active')&&getComputedStyle(field).position==='absolute'});
assert.equal(await page.locator('.world-inspection-field').count(),1);
await page.mouse.move(520,360);await page.waitForTimeout(80);
assert.equal(await page.locator('.world-pointer-lens').count(),1);
assert.equal(await page.locator('.world-pointer-lens').evaluate(el=>el.classList.contains('active')),true);
assert.equal(await page.locator('html').getAttribute('data-world-immersion'),'ready');
assert.equal(await page.locator('.world-depth-frame').count(),1);
assert.equal(await page.locator('.world-depth-atmosphere').count(),1);
assert.equal(await page.locator('.world-depth-atmosphere > i').count(),3);
assert.equal(await page.locator('.world-depth-atmosphere > b').count(),1);
// Pointer fixtures scroll real panels; restore the top-of-page chapter setup.
await page.evaluate(()=>scrollTo({top:0,behavior:'instant'}));
await page.waitForFunction(()=>document.documentElement.dataset.scrollPhase==='crown');
assert.equal((await page.locator('[data-world-chapter-title]').textContent()).trim(),'CROWN');
assert.equal((await page.locator('[data-world-chapter-lore]').textContent()).trim(),'ASCENSION');
assert.equal(await page.locator('.world-view-ambient').count(),1);
assert.equal(await page.locator('.world-view-ambient i').count(),12);
assert.equal(await page.locator('.world-view-ambient').evaluate(el=>getComputedStyle(el).position),'absolute');
assert.ok((await page.locator('#view [data-world-panel-kind="control"]').count())>0);
assert.ok((await page.locator('#view [data-world-panel-kind="capital"]').count())>0);
await page.waitForFunction(()=>document.querySelectorAll('.world-topology path').length>0);
assert.equal(await page.locator('.world-topology').count(),1);
assert.ok((await page.locator('.world-topology path').count())<=24);
assert.ok((await page.locator('.world-topology circle').count())<=18);
// Topology IDs are assigned during the first bounded graph rebuild. Move the
// actual pointer onto a visible heading: a synthetic event on the first card
// can name coordinates below the viewport and contradict elementFromPoint.
const topologyPointer=await page.evaluate(()=>{
 const heading=document.querySelector('#view > .card[data-world-topology-node] h2');
 if(!heading)return null;
 // Polling can replace the heading between locator operations. Scroll and read
 // its coordinates atomically from the same connected DOM generation.
 heading.scrollIntoView({block:'center',inline:'nearest',behavior:'instant'});
 const r=heading.getBoundingClientRect();
 return r.width>0&&r.height>0?{x:r.left+r.width*.38,y:r.top+r.height*.5}:null;
});
assert.ok(topologyPointer);
await page.mouse.move(4,4);
await page.mouse.move(topologyPointer.x,topologyPointer.y);
await page.waitForFunction(point=>{
 const panel=document.elementFromPoint(point.x,point.y)?.closest('[data-world-topology-node]');
 return !!panel&&document.querySelectorAll('.world-topology path.active').length>0;
},topologyPointer);
// Removing decorative children can emit a null-relatedTarget pointerout while
// the cursor remains inside the card. Wait past the reconciliation frame so a
// delayed callback cannot make this assertion pass before it actually runs.
// Dashboard polling can replace/reflow panels after the initial topology
// setup. Reacquire current panel geometry immediately before the churn event
// so this test measures pointer reconciliation, not stale coordinates.
// A poll can move the actual card between mouse movement, pointerout, and
// the next animation frame. Distinguish loss of that physical precondition
// from a broken reconciliation: only retry when the pointer is no longer
// physically over a panel, never when a present panel loses its resonance.
async function moveToCurrentTopology(){
 for(let attempt=0;attempt<5;attempt++){
  const point=await page.evaluate(()=>{
   const panel=document.querySelector('#view > .card[data-world-topology-node]');
   if(!panel)return null;
   const heading=panel.querySelector('h2')||panel;
   heading.scrollIntoView({block:'center',inline:'nearest',behavior:'instant'});
   const r=heading.getBoundingClientRect();
   return r.width>0&&r.height>0&&r.bottom>0&&r.top<window.innerHeight
    ?{x:r.left+r.width*.38,y:r.top+r.height*.5}:null;
  });
  if(!point)continue;
  await page.mouse.move(4,4);
  await page.mouse.move(point.x,point.y);
  const settled=await page.waitForFunction(p=>{
   const panel=document.elementFromPoint(p.x,p.y)?.closest('[data-world-topology-node]');
   if(!panel)return 'moved';
   return document.querySelectorAll('.world-topology path.active').length>0?'active':false;
  },point,{timeout:3000});
  if(await settled.jsonValue()==='active')return point;
 }
 throw new Error('No stable physical topology target after five attempts');
}
let reconciledPhysicalPanel=false;
for(let attempt=0;attempt<5;attempt++){
 const churnPointer=await moveToCurrentTopology();
 const result=await page.evaluate(async point=>{
  const panel=document.elementFromPoint(point.x,point.y)?.closest('[data-world-topology-node]');
  if(!panel)return {dispatched:false,physicalPanel:false,active:false};
  panel.dispatchEvent(new PointerEvent('pointerout',{bubbles:true,pointerType:'mouse',relatedTarget:null}));
  await new Promise(resolve=>requestAnimationFrame(resolve));
  return {dispatched:true,physicalPanel:!!document.elementFromPoint(point.x,point.y)?.closest('[data-world-topology-node]'),active:document.querySelectorAll('.world-topology path.active').length>0};
 },churnPointer);
 if(!result.dispatched)continue;
 // In either case, the active state must agree with the real hit test.
 assert.equal(result.active,result.physicalPanel,'DOM-churn pointerout must reconcile to the physical pointer target');
 if(result.physicalPanel){reconciledPhysicalPanel=true;break;}
}
assert.equal(reconciledPhysicalPanel,true,'DOM-churn fixture must exercise a real pointer remaining over a topology panel');
// Conversely, actually leaving every panel must clear the previous resonance.
await page.mouse.move(4,4);
await page.waitForFunction(()=>document.querySelectorAll('.world-topology path.active').length===0);
await moveToCurrentTopology();
// A layout/DOM refresh may rebuild decorative SVG geometry, but must not erase
// the pointer/focus resonance attached to the instrument the user is inspecting.
const topologyResonance=await page.evaluate(()=>{
 const panel=document.querySelector('#view .world-inspected[data-world-topology-node]')||document.querySelector('#view [data-world-topology-node]');
 if(!panel)return null;
 window.__icarusTopologyResonancePanel=panel;
 panel.dispatchEvent(new PointerEvent('pointerover',{bubbles:true,pointerType:'mouse'}));
 window.IcarusWorldImmersion.refresh();
 return {node:panel.dataset.worldTopologyNode,key:panel.dataset.worldPanelKey};
});
assert.notEqual(topologyResonance,null);
await page.waitForFunction(key=>[...document.querySelectorAll('#view [data-world-panel-key]')].some(el=>el.dataset.worldPanelKey===key),topologyResonance.key);
await page.waitForFunction(()=>document.querySelectorAll('.world-topology path.active').length>0);
assert.ok((await page.locator('.world-topology path.active').count())>0,'Topology rebuild must preserve active instrument resonance across panel replacement');
assert.equal(await page.locator('.world-topology').evaluate(el=>getComputedStyle(el).position),'absolute');
assert.equal(await page.locator('.world-section-radar').count(),1);
assert.ok((await page.locator('.world-section-radar [data-radar-node]').count())<=12);
await page.waitForFunction(()=>document.querySelectorAll('.world-section-radar [data-radar-node].active').length>0);
assert.match((await page.locator('[data-world-radar-count]').textContent()).trim(),/^\d{2}$/);
assert.equal(await page.locator('.world-section-radar').getAttribute('aria-label'),'Section map');
assert.equal(await page.locator('.world-radar-tether').count(),1);
if(await page.locator('.world-section-radar').isVisible()){
 await page.waitForFunction(()=>document.querySelector('.world-radar-tether')?.classList.contains('active'));
 assert.ok(parseFloat(await page.locator('.world-radar-tether').evaluate(el=>getComputedStyle(el).width))>20);

 const radar=page.locator('.world-section-radar');
 await page.evaluate(()=>document.activeElement?.blur?.());
 await page.mouse.move(4,4);await page.waitForTimeout(340);
 const collapsed=(await radar.boundingBox()).width;
 assert.ok(collapsed<100,'Section map must return to its compact resting rail');
 await radar.hover();await page.waitForFunction(()=>document.querySelector('.world-section-radar')?.getBoundingClientRect().width>120);
 const expanded=(await radar.boundingBox()).width;
 assert.ok(expanded>collapsed+80,'Section map must expand from its resting rail');
}
if((await page.locator('.world-section-radar [data-radar-node]').count())>1){
 const arrival=await page.evaluate(()=>{
  const item=document.querySelectorAll('.world-section-radar [data-radar-node]')[1],key=item?.dataset.worldPanelKey;
  const panel=[...document.querySelectorAll('#view [data-world-panel-key]')].find(el=>el.dataset.worldPanelKey===key);
  if(!item||!panel)return {key,item:!!item,panel:!!panel,arrived:false};
  item.click();return {key,item:item.isConnected,panel:panel.isConnected,arrived:panel.classList.contains('world-radar-arrival')};
 });
 assert.equal(arrival.arrived,true,`Radar click should mark its destination synchronously: ${JSON.stringify(arrival)}`);
}
const interactionImpact=await page.evaluate(()=>{
 const el=document.querySelector('#view [data-world-topology-node]');if(!el)return {panel:false,impacts:0};
 const r=el.getBoundingClientRect();el.dispatchEvent(new PointerEvent('pointerdown',{bubbles:true,pointerType:'mouse',clientX:r.left+r.width*.45,clientY:r.top+24}));
 return {panel:true,node:el.dataset.worldTopologyNode,impacts:document.querySelectorAll('.world-topology .impact').length};
});
assert.ok(interactionImpact.impacts>0,`Panel interaction should animate linked topology: ${JSON.stringify(interactionImpact)}`);
await page.waitForTimeout(820);
// The linked impact has a 720ms cleanup timer. Hosted Chromium can defer that
// timer while subsequent browser work is queued, so wait for the contract
// instead of assuming a wall-clock delay means the timer was scheduled.
await page.waitForFunction(()=>document.querySelectorAll('.world-topology .impact').length===0,{timeout:3000});
// Radar navigation scrolls smoothly; let the view observer finish its one
// position-driven graph rebuild before checking for an ongoing mutation loop.
await page.waitForTimeout(1000);
const topologyRedraws=await page.evaluate(async()=>{
 const seen=new Set(),deadline=performance.now()+500;
 while(performance.now()<deadline){const path=document.querySelector('.world-topology path');if(path)seen.add(path);await new Promise(resolve=>setTimeout(resolve,50));}
 return seen.size;
});
assert.ok(topologyRedraws<=2,`decorative topology must settle instead of entering a redraw loop (observed ${topologyRedraws} identities)`);
assert.equal(await page.locator('html').getAttribute('data-world-view'),'overview');
assert.equal(await page.locator('#experienceRenderStatus').count(),1);
assert.match((await page.locator('[data-render-world]').textContent()).trim(),/^WORLD DIVINE ASCENSION$/);
assert.match((await page.locator('[data-render-view]').textContent()).trim(),/^VIEW OVERVIEW$/);
assert.match((await page.locator('[data-render-tier]').textContent()).trim(),/^RENDER (RICH|LIGHT)$/);
assert.equal((await page.locator('[data-render-motion]').textContent()).trim(),'MOTION LIVE');
const overviewIndex=(await page.locator('[data-world-view-index]').textContent()).trim();
assert.match(overviewIndex,/^\d{2} \/ \d{2}$/);
if(await page.locator('#view .tile').count()) assert.equal(await page.locator('#view .tile').first().getAttribute('data-world-depth-observed'),'1');
const brainTarget=await page.evaluate(()=>{const el=document.querySelector('[data-v="brain"]');if(!el)return null;const r=el.getBoundingClientRect();return {x:r.left+r.width/2,y:r.top+r.height/2}});
assert.ok(brainTarget);
await page.mouse.move(brainTarget.x,brainTarget.y);
await page.waitForFunction(()=>document.querySelector('.world-nav-preview')?.classList.contains('active'));
assert.equal((await page.locator('[data-world-nav-preview-group]').textContent()).trim(),'INTELLIGENCE');
assert.equal(await page.locator('.world-nav-preview').getAttribute('data-group'),'intelligence');
assert.equal((await page.locator('[data-world-nav-preview-label]').textContent()).trim(),'ADAPTIVE BRAIN');
assert.equal((await page.locator('[data-world-nav-preview-glyph]').textContent()).trim(),'◉');
await page.mouse.move(4,4);await page.waitForTimeout(80);
assert.equal(await page.locator('.world-nav-preview').evaluate(el=>el.classList.contains('active')),false);
// Rapid deliberate navigation must clean its transient gate/impact DOM rather than accumulate effects.
await page.evaluate(()=>document.querySelector('[data-v="system"]')?.click());
await page.waitForFunction(()=>document.documentElement.dataset.worldView==='system');
await page.waitForFunction(()=>document.querySelector('[data-render-view]')?.textContent==='VIEW SYSTEM');
await page.waitForFunction(()=>parseFloat(document.querySelector('#tabs')?.style.getPropertyValue('--nav-w')||'0')>0);
assert.ok(parseFloat(await page.locator('#tabs').evaluate(el=>el.style.getPropertyValue('--nav-w')))>0);
assert.ok(parseFloat(await page.locator('#tabs').evaluate(el=>el.style.getPropertyValue('--nav-x')))>=0);
assert.equal((await page.locator('[data-world-gate-label]').textContent()).trim(),'SYSTEM');
assert.equal((await page.locator('.world-view-insignia span').textContent()).trim(),'CORE DECK / ACTIVE');
assert.equal((await page.locator('.world-view-insignia b').textContent()).trim(),'SYSTEM');
assert.equal((await page.locator('.world-view-insignia i').textContent()).trim(),'⌬');
await page.waitForTimeout(820);
assert.equal(await page.locator('.world-view-insignia').evaluate(el=>el.classList.contains('world-view-insignia-shift')),false);
await page.evaluate(()=>window.IcarusExperience.update({uptime_sec:999999,assets:[]},'system'));
await page.waitForTimeout(60);
assert.equal(await page.locator('.world-view-insignia').evaluate(el=>el.classList.contains('world-view-insignia-shift')),false,'same-view polling must not replay subsystem insignia animation');
assert.notEqual((await page.locator('[data-world-view-index]').textContent()).trim(),overviewIndex);
await page.evaluate(()=>document.querySelector('[data-v="overview"]')?.click());
await page.waitForFunction(()=>document.documentElement.dataset.worldView==='overview');
await page.waitForFunction(()=>document.querySelector('.world-view-insignia b')?.textContent==='OVERVIEW');
await page.waitForTimeout(1100);
assert.equal(await page.locator('.world-impact').count(),0);
assert.equal(await page.locator('.world-depth-frame').evaluate(el=>el.classList.contains('world-view-gate-active')),false);
assert.equal(await page.locator('html').getAttribute('data-world-view'),'overview');
assert.ok((await page.locator('.world-nav-trail span').count())>=2);
assert.equal((await page.locator('.world-nav-trail span[data-current="true"] b').textContent()).trim(),'OVERVIEW');
assert.equal(await page.locator('[data-v="system"]').evaluate(el=>el.classList.contains('world-visited')),true);
await page.locator('#btnPal').focus();
await page.waitForFunction(()=>document.querySelector('.world-focus-orbit')?.classList.contains('active'));
assert.equal(await page.locator('.world-focus-orbit').evaluate(el=>el.classList.contains('active')),true);
assert.equal(await page.locator('.top').evaluate(el=>getComputedStyle(el).position),'sticky');
const longEnough=await page.evaluate(()=>document.documentElement.scrollHeight>innerHeight*1.25);
if(longEnough){
 await page.evaluate(()=>window.scrollTo({top:document.documentElement.scrollHeight,left:0,behavior:'instant'}));
 await page.waitForFunction(()=>window.scrollY>=(document.documentElement.scrollHeight-window.innerHeight)*.75);
 await page.waitForFunction(()=>document.documentElement.dataset.scrollPhase==='abyss');
 const stickyTop=await page.locator('.top').evaluate(el=>el.getBoundingClientRect().top);
 assert.ok(Math.abs(stickyTop)<2,'Sticky header must remain pinned on long scroll');
 assert.equal(await page.locator('html').getAttribute('data-scroll-phase'),'abyss');
 assert.equal(await page.locator('[data-world-depth-label]').textContent(),'ABYSS');
 assert.equal((await page.locator('[data-world-chapter-title]').textContent()).trim(),'ABYSS');
 assert.equal((await page.locator('[data-world-chapter-lore]').textContent()).trim(),'DOMINION');
 assert.equal(await page.locator('.world-depth-frame').getAttribute('data-chapter'),'abyss');
 if(await page.locator('.world-section-radar').isVisible()) assert.ok(parseFloat(await page.locator('.world-section-radar').evaluate(el=>el.style.getPropertyValue('--radar-scroll')))>75);
 await page.waitForFunction(()=>document.querySelectorAll('#view .world-scroll-focus').length>0);
 await page.waitForFunction(()=>document.querySelectorAll('.world-topology .scroll-active').length>0);
 assert.ok((await page.locator('.world-topology .scroll-active').count())>0);
 await page.screenshot({path:`${output}/depth-lower-page.png`});
 await page.evaluate(()=>window.scrollTo({top:0,left:0,behavior:'instant'}));
 await page.waitForFunction(()=>window.scrollY===0);
}
await page.locator('.experience-settings summary').click();await page.locator('#experienceMotion').selectOption('off');
await page.waitForTimeout(50);assert.equal(await page.locator('.world-lit').count(),0);
assert.equal(await page.locator('.world-focus-orbit').evaluate(el=>el.classList.contains('active')),false);
await page.locator('#experienceTheme').selectOption('void');
assert.equal(await page.locator('#worldTitle').getAttribute('aria-label'),'Market Destroyer.');
assert.equal(await page.locator('.world-veil').count(),0);
await page.locator('#experienceMotion').selectOption('system');await page.locator('#experienceVisualDetail').selectOption('adaptive');
await page.locator('.experience-settings summary').click();
await page.setViewportSize({width:390,height:844});await page.waitForTimeout(250);
assert.equal(await page.locator('html').getAttribute('data-visual-resolved'),'light');
assert.equal(await page.locator('.world-mobile-hud').isVisible(),true);
assert.equal(await page.locator('.world-section-radar').isVisible(),false);
assert.equal(await page.locator('.world-pointer-lens').isVisible(),false);
assert.ok(Number(await page.locator('.world-depth-frame').evaluate(el=>getComputedStyle(el).opacity))>0);
assert.equal((await page.locator('[data-world-mobile-view]').textContent()).trim(),'OVERVIEW');
assert.match((await page.locator('[data-world-mobile-index]').textContent()).trim(),/^\d{2}\/\d{2}$/);
const mobileShiftObserved=await page.evaluate(()=>new Promise(resolve=>{
 const frame=document.querySelector('.world-depth-frame');
 const tab=document.querySelector('[data-v="system"]');
 const finish=observed=>{clearTimeout(deadline);observer.disconnect();resolve(observed);};
 const observer=new MutationObserver(records=>{
  if(document.documentElement.dataset.worldView==='system' &&
     (frame.classList.contains('world-view-shift') ||
      records.some(record=>record.oldValue?.split(/\s+/).includes('world-view-shift')))) finish(true);
 });
 const deadline=setTimeout(()=>finish(false),3000);
 observer.observe(frame,{attributes:true,attributeFilter:['class'],attributeOldValue:true});
 tab.click();
}));
assert.equal(mobileShiftObserved,true,'The mobile system view must start its transition');
await page.waitForFunction(()=>document.documentElement.dataset.worldView==='system');
assert.equal((await page.locator('[data-world-mobile-view]').textContent()).trim(),'SYSTEM');
await page.evaluate(()=>document.querySelector('[data-v="overview"]')?.click());await page.waitForFunction(()=>document.documentElement.dataset.worldView==='overview');
assert.equal(await page.locator('.world-depth-rail').first().isVisible(),false);
assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);
await page.screenshot({path:`${output}/depth-mobile.png`,fullPage:true});
await page.setViewportSize({width:1280,height:900});
await page.emulateMedia({forcedColors:'active'});
// Polling can replace either decorative node after a locator resolves it.
// Test the real, connected elements and active media query in one browser task.
await page.waitForFunction(()=>{
 const ambient=document.querySelector('.world-view-ambient');
 const topology=document.querySelector('.world-topology');
 return matchMedia('(forced-colors: active)').matches&&ambient?.isConnected&&topology?.isConnected
  &&getComputedStyle(ambient).display==='none'&&getComputedStyle(topology).display==='none';
},null,{timeout:3000});
await page.emulateMedia({forcedColors:'none'});
await page.locator('.experience-settings summary').click();
await page.evaluate(()=>document.querySelector('#experienceReplay')?.click());await page.keyboard.press('Escape');assert.equal(await page.locator('#view').evaluate(e=>e.inert),false);
await page.emulateMedia({reducedMotion:'reduce'});await page.evaluate(()=>document.querySelector('#experienceReplay')?.click());assert.equal(await page.locator('.world-intro').count(),0);
// Missing WebGL is a supported rendering path, independently of available canvas2D.
const fallback=await context.newPage();
await fallback.addInitScript(()=>{sessionStorage.setItem('icarus-intro-seen','1');const original=HTMLCanvasElement.prototype.getContext;HTMLCanvasElement.prototype.getContext=function(type,...args){return type==='webgl'?null:original.call(this,type,...args);};});
await fallback.goto(process.env.ICARUS_PREVIEW_URL||'http://127.0.0.1:8879');
assert.equal(await fallback.locator('.world-aura:not(.reference-nebula)').getAttribute('data-state'),'fallback');
assert.equal(await fallback.locator('.world-scene').getAttribute('data-renderer'),'canvas');
await fallback.locator('[data-world-choice="astral"]').click();await fallback.locator('[data-v="system"]').click();
await fallback.waitForFunction(()=>document.documentElement.dataset.worldView==='system');
assert.equal(await fallback.locator('html').getAttribute('data-world-view'),'system');
assert.equal((await fallback.locator('[data-world-gate-label]').textContent()).trim(),'SYSTEM');
assert.equal((await fallback.locator('[data-world-view-glyph]').textContent()).trim(),'⌬');
await fallback.close();
// Simulated sustained slow frames must trigger Adaptive's one-way quality reduction.
const slow=await context.newPage();
await slow.addInitScript(()=>{
 sessionStorage.setItem('icarus-intro-seen','1');
 let next=1;const timers=new Map();
 window.requestAnimationFrame=callback=>{const id=next++;timers.set(id,setTimeout(()=>{timers.delete(id);callback(performance.now());},95));return id;};
 window.cancelAnimationFrame=id=>{clearTimeout(timers.get(id));timers.delete(id);};
});
await slow.goto(process.env.ICARUS_PREVIEW_URL||'http://127.0.0.1:8879');
await slow.waitForFunction(()=>document.documentElement.dataset.visualResolved==='light');
assert.equal(await slow.locator('html').getAttribute('data-visual-detail'),'adaptive');
assert.equal(await slow.locator('.reference-nebula').evaluate(c=>c.style.opacity),'0');
await slow.close();
console.log(JSON.stringify({adaptiveSlowFrames:'light',shader:state,contextRestored:restored,errors,writes,mobile:'light',rapidTransitions:'clean'}));
await browser.close();assert.deepEqual(errors,[]);assert.deepEqual(writes,[]);
})().catch(e=>{console.error(e);process.exit(1);});
