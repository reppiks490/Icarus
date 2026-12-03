"""Presentation-only invariants for full-dashboard ICARUS immersion."""
from pathlib import Path
import os
import re
import shutil

import pytest


ROOT = Path(__file__).parents[1]
IMMERSION = ROOT / "icarus_engine" / "world-immersion.js"
DASHBOARD = ROOT / "icarus_engine" / "dashboard.html"
CSS = ROOT / "icarus_engine" / "experience-ui.css"


def test_topology_rebuild_retains_scroll_highlight_in_real_browser():
    """Real-SVG coverage: a rebuild inside the scroll throttle keeps focus.

    The previous browser case omitted ``data-world-topology-node`` from its
    fixture, so the runtime never measured panels and never had a highlight to
    retain. Keep the real Chromium path, with the fixture the runtime expects.
    """
    try:
        from playwright import sync_api as playwright
    except ImportError:
        if os.environ.get("ICARUS_REQUIRE_WORKSPACE_BROWSER") == "1":
            raise
        pytest.skip("optional Playwright unavailable")
    with playwright.sync_playwright() as runtime:
        try:
            browser = runtime.chromium.launch(
                headless=True, executable_path=os.environ.get("ICARUS_BROWSER_BINARY") or shutil.which("chromium"),
            )
        except playwright.Error as error:
            if os.environ.get("ICARUS_REQUIRE_WORKSPACE_BROWSER") == "1":
                raise
            pytest.skip("optional Chromium unavailable: " + str(error).splitlines()[0])
        try:
            page = browser.new_page(viewport={"width": 1440, "height": 800}, reduced_motion="no-preference")
            page.set_content('<div id="tabs"></div><main id="view">' + ''.join(
                f'<section class="asset" id="instrument-{i}" data-world-topology-node="{i}" style="height:180px"><h2>Instrument {i}</h2></section>'
                for i in range(12)
            ) + '</main>')
            page.add_style_tag(path=str(CSS))
            page.evaluate("""() => Object.assign(document.documentElement.dataset, {
                world:'divine', experience:'cinematic', motion:'live', visualResolved:'rich'
            })""")
            page.add_script_tag(path=str(IMMERSION))
            page.wait_for_function("()=>document.querySelector('.world-topology circle')")
            page.evaluate("""async()=>{
                const fixed=performance.now()+10000;
                Object.defineProperty(performance,'now',{configurable:true,value:()=>fixed});
                window.dispatchEvent(new Event('scroll'));
                await new Promise(requestAnimationFrame);
                await new Promise(requestAnimationFrame);
            }""")
            page.wait_for_function("()=>document.querySelector('.world-topology .scroll-active')")
            page.evaluate("""()=>{
                const focused=document.querySelector('#view .world-scroll-focus');
                window.previousViewBox=document.querySelector('.world-topology').getAttribute('viewBox');
                const replacement=focused.cloneNode(true);
                replacement.classList.remove('world-scroll-focus');
                focused.replaceWith(replacement);
                window.replacementPanel=replacement;
                document.querySelectorAll('.world-topology .scroll-active').forEach(el=>el.classList.remove('scroll-active'));
                replacement.style.height='260px';
                IcarusWorldImmersion.refresh();
            }""")
            page.wait_for_function(
                "()=>document.querySelector('.world-topology').getAttribute('viewBox')!==previousViewBox"
            )
            # The focused panel was replaced and every highlight cleared. Only the
            # rebuild's forced updateScrollFocus(true) can restore them, so this
            # fails if that reconciliation is removed.
            page.wait_for_function(
                "()=>document.querySelector('#view .world-scroll-focus')===replacementPanel"
            )
            assert page.locator('.world-topology .scroll-active').count() > 0
            assert page.locator('#view .world-scroll-focus').count() > 0
        finally:
            browser.close()


def test_immersion_runtime_has_no_market_or_control_io():
    source = IMMERSION.read_text(encoding="utf-8")
    forbidden = (
        "fetch(",
        "XMLHttpRequest",
        "WebSocket",
        "sendBeacon",
        "/api/",
        "/admin/",
        "localStorage",
        "sessionStorage",
    )
    for token in forbidden:
        assert token not in source, f"presentation runtime must not perform I/O: {token}"


def test_immersion_runtime_is_loaded_before_dashboard_world_motion():
    html = DASHBOARD.read_text(encoding="utf-8")
    immersion = html.index('<script src="/world-immersion.js"></script>')
    motion = html.index('<script src="/world-motion.js"></script>')
    experience = html.index('<script src="/experience-ui.js"></script>')
    assert immersion < motion < experience


def test_immersion_runtime_keeps_motion_and_visibility_gates():
    source = IMMERSION.read_text(encoding="utf-8")
    for guard in (
        "prefers-reduced-motion: reduce",
        "root.dataset.motion==='live'",
        "root.dataset.experience==='cinematic'",
        "!document.hidden",
        "root.dataset.introActive!=='true'",
    ):
        assert guard in source


def test_adaptive_brain_visuals_follow_world_tokens():
    source = (ROOT / "icarus_engine" / "brain-ui.js").read_text(encoding="utf-8")
    for fixed in (
        "rgba(86,225,255,.16)",
        "rgba(145,92,255,.12)",
        "rgba(95,232,255,.35)",
        "background:#67e8f9",
    ):
        assert fixed not in source
    assert "var(--view-accent" in source



def test_visual_keyframe_names_are_unique():
    source = CSS.read_text(encoding="utf-8")
    names = re.findall(r"@keyframes\s+([\w-]+)", source)
    duplicates = sorted({name for name in names if names.count(name) > 1})
    assert duplicates == [], f"duplicate animation names can silently override choreography: {duplicates}"


def test_immersion_runtime_keeps_hard_visual_budgets():
    source = IMMERSION.read_text(encoding="utf-8")
    for budget in (
        "slice(0,18)",
        "edges.length>=24",
        "slice(0,80)",
        "'<i></i>'.repeat(12)",
    ):
        assert budget in source
    assert "setInterval(" not in source


def test_visual_layers_keep_accessibility_fallbacks():
    source = CSS.read_text(encoding="utf-8")
    assert "@media (prefers-reduced-motion:reduce)" in source
    assert "@media (forced-colors:active)" in source
    assert 'data-visual-resolved="light"' in source
    assert ".world-inspection-field" in source
    assert ".world-handoff" in source


def test_immersion_idle_cards_do_not_reschedule_refresh_and_external_changes_coalesce():
    try:
        from playwright.sync_api import Error as PlaywrightError, sync_playwright
    except ImportError:
        if os.environ.get("ICARUS_REQUIRE_WORKSPACE_BROWSER") == "1":
            raise
        pytest.skip("optional Playwright unavailable")

    with sync_playwright() as runtime:
        try:
            browser = runtime.chromium.launch(
                headless=True,
                executable_path=os.environ.get("ICARUS_BROWSER_BINARY") or shutil.which("chromium"),
            )
        except PlaywrightError as error:
            if os.environ.get("ICARUS_REQUIRE_WORKSPACE_BROWSER") == "1":
                raise
            pytest.skip("optional Chromium unavailable: " + str(error).splitlines()[0])
        try:
            page = browser.new_page(reduced_motion="reduce")
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.set_content('<div id="tabs"></div><main id="view">' + ''.join(
                f'<section class="asset"><h2>Instrument {index}</h2><span class="px tnum">100</span></section>'
                for index in range(35)
            ) + '</main>')
            page.evaluate("""() => {
              const schedule=window.requestAnimationFrame.bind(window);
              window.immersionRefreshes=0;
              window.requestAnimationFrame=callback=>schedule(time=>{
                if(callback.name==='refresh')immersionRefreshes++;
                callback(time);
              });
            }""")
            page.add_script_tag(path=str(IMMERSION))
            result = page.evaluate("""async () => {
              const frames=async count=>{
                for(let i=0;i<count;i++)await new Promise(resolve=>requestAnimationFrame(resolve));
              };
              await frames(5);
              const view=document.querySelector('#view'),cards=[...view.querySelectorAll('.asset')];
              let indexChanges=0;
              const observer=new MutationObserver(records=>{
                indexChanges+=records.filter(record=>record.target.matches?.('.world-panel-index')).length;
              });
              observer.observe(view,{childList:true,subtree:true});
              const idleStart=immersionRefreshes;
              await frames(5);
              const idleRefreshes=immersionRefreshes-idleStart,idleIndexChanges=indexChanges;
              const externalStart=immersionRefreshes;
              cards[0].querySelector('.px').textContent='101';
              await Promise.resolve();
              cards[1].querySelector('.px').textContent='102';
              await Promise.resolve();
              await frames(5);
              observer.disconnect();
              return {idleRefreshes,idleIndexChanges,externalRefreshes:immersionRefreshes-externalStart,
                retained:cards.every((card,index)=>card===view.querySelectorAll('.asset')[index]),
                prices:cards.slice(0,2).map(card=>card.querySelector('.px').textContent),
                firstIndex:cards[0].querySelector('.world-panel-index').textContent};
            }""")
            print("35-card immersion refresh activity:", result)
            assert result["idleRefreshes"] == result["idleIndexChanges"] == 0, result
            assert result["externalRefreshes"] == 1, result
            assert result["retained"] and result["prices"] == ["101", "102"], result
            assert result["firstIndex"] == "P01 / 35 · INSTRUMENT", result
            assert errors == []
        finally:
            browser.close()


def test_scroll_focus_bounds_layout_reads_without_disabling_scroll_feedback():
    try:
        from playwright.sync_api import Error as PlaywrightError, sync_playwright
    except ImportError:
        if os.environ.get("ICARUS_REQUIRE_WORKSPACE_BROWSER") == "1":
            raise
        pytest.skip("optional Playwright unavailable")

    with sync_playwright() as runtime:
        try:
            browser = runtime.chromium.launch(
                headless=True,
                executable_path=os.environ.get("ICARUS_BROWSER_BINARY") or shutil.which("chromium"),
            )
        except PlaywrightError as error:
            if os.environ.get("ICARUS_REQUIRE_WORKSPACE_BROWSER") == "1":
                raise
            pytest.skip("optional Chromium unavailable: " + str(error).splitlines()[0])
        try:
            page = browser.new_page(viewport={"width": 1440, "height": 800}, reduced_motion="no-preference")
            page.set_content('<div id="tabs"></div><main id="view">' + "".join(
                f'<section class="asset" style="height:180px"><h2>Instrument {index}</h2><button>Focus {index}</button><span class="px tnum">100</span></section>'
                for index in range(35)
            ) + "</main>")
            page.add_style_tag(path=str(CSS))
            page.evaluate("""() => Object.assign(document.documentElement.dataset, {
              world:'divine', experience:'cinematic', motion:'live', visualResolved:'rich'
            })""")
            page.add_script_tag(path=str(IMMERSION))
            page.wait_for_function("() => document.querySelectorAll('.world-topology circle').length >= 2")
            page.wait_for_timeout(250)
            reads = page.evaluate("""async () => {
              document.querySelector('#view .asset button').focus();
              await new Promise(resolve=>setTimeout(resolve,80));
              const maxScroll=document.documentElement.scrollHeight;
              const descriptor=Object.getOwnPropertyDescriptor(Element.prototype,'scrollHeight');
              window.__documentScrollHeightReads=0;
              Object.defineProperty(Element.prototype,'scrollHeight',{configurable:true,get(){
                if(this===document.documentElement)window.__documentScrollHeightReads++;
                return descriptor.get.call(this);
              }});
              const original=Element.prototype.getBoundingClientRect;
              window.__panelGeometryReads=0;
              Element.prototype.getBoundingClientRect=function(){
                window.__panelGeometryReads++;
                return original.call(this);
              };
              const end=performance.now()+700;
              let step=0,focusFeedback=false;
              while(performance.now()<end){
                scrollTo(0,step++%5*500);
                await new Promise(resolve=>requestAnimationFrame(resolve));
                focusFeedback=focusFeedback||!!document.querySelector('.world-scroll-focus');
              }
              scrollTo({top:maxScroll,behavior:'instant'});
              await new Promise(resolve=>setTimeout(resolve,300));
              const bottomPhase=document.documentElement.dataset.scrollPhase;
              const readsBeforeGrowth=window.__documentScrollHeightReads;
              const geometryReadsBeforeGrowth=window.__panelGeometryReads;
              const added=document.createElement('div');added.style.height='12000px';
              document.getElementById('view').append(added);
              await new Promise(resolve=>setTimeout(resolve,120));
              const grownMax=document.documentElement.scrollHeight-window.innerHeight;
              scrollTo({top:grownMax*.5,behavior:'instant'});
              const phaseDeadline=performance.now()+2000;
              while(document.documentElement.dataset.scrollPhase!=='depth'&&performance.now()<phaseDeadline)
                await new Promise(resolve=>requestAnimationFrame(resolve));
              return {reads:geometryReadsBeforeGrowth,focusFeedback,scrollHeightReads:window.__documentScrollHeightReads,
                readsBeforeGrowth,bottomPhase,growthPhase:document.documentElement.dataset.scrollPhase,
                maxScroll:grownMax};
            }""")
            assert reads["reads"] == 0, reads
            assert reads["focusFeedback"], reads
            assert reads["readsBeforeGrowth"] <= 2, reads
            assert reads["scrollHeightReads"] - reads["readsBeforeGrowth"] <= 3, reads
            assert reads["bottomPhase"] == "abyss", reads
            assert reads["growthPhase"] == "depth", reads
        finally:
            browser.close()

def test_topology_rebuild_restores_scroll_highlight_inside_throttle_window():
    """Deterministically reproduce the lost SVG class without a browser timing race."""
    import json
    import subprocess

    node = shutil.which("node")
    if not node:
        pytest.skip("optional Node runtime unavailable")
    source = IMMERSION.read_text(encoding="utf-8")
    focus = re.search(
        r"  function updateScrollFocus\([^)]*\)\{[\s\S]*?(?=  function topologyActivityElements)",
        source,
    )
    rebuild = re.search(
        r"    restoreTopologyActivities\(\);\n    if\(scrollFocusPanel&&!elements\.includes\(scrollFocusPanel\)\)\{[\s\S]*?    updateScrollFocus\([^)]*\);",
        source,
    )
    assert focus and rebuild, "topology focus source contract changed"
    setup = """
let highlighted=false,marked=true,radar=null,now=150,motion=true;
const el={isConnected:true,dataset:{worldTopologyNode:'0'},classList:{add(){marked=true},remove(){marked=false}}};
const node={classList:{add(){highlighted=true},remove(){highlighted=false}}};
let scrollFocusPanel=el,scrollFocusId='0',lastScrollFocusAt=100;
const topology={querySelector(){return highlighted?node:null},querySelectorAll(){return [node]}};
const view={scrollLeft:0,scrollTop:0};
const document={getElementById(){return view}};
const window={innerWidth:1440,innerHeight:800,scrollX:0,scrollY:0};
const performance={now:()=>now};
const topologyPanelGeometry=new Map([['0',{el,docLeft:0,docTop:200,width:300,height:180}]]);
const sectionRadar=null,topologyRadarRect=null,elements=[el];
const motionAllowed=()=>motion;
function updateSectionRadar(id){radar=id;}
function restoreTopologyActivities(){}
"""
    checks = """
if(!highlighted)throw Error('rebuild left missing scroll-active within throttle window');
highlighted=false;now=160;updateScrollFocus();
if(highlighted)throw Error('ordinary scroll bypassed throttle');
now=400;updateScrollFocus();
if(!highlighted)throw Error('ordinary scroll did not recover after throttle');
motion=false;now=410;
"""
    final = """
if(highlighted||marked||radar!==null)throw Error('motion-disabled rebuild retained active state');
"""
    script = "\n".join((setup, focus[0], rebuild[0], checks, rebuild[0], final))
    result = subprocess.run(
        [node, "-e", "require('node:vm').runInNewContext(" + json.dumps(script) +
         ", {}, {timeout:1000})"],
        capture_output=True, text=True, timeout=10, check=False,
    )
    assert result.returncode == 0, result.stderr

def test_topology_reconciles_existing_graph_without_redraw_churn():
    """Run deterministic keyed-graph reconciliation against the real source."""
    import subprocess

    node = shutil.which("node")
    if not node:
        pytest.skip("optional Node runtime unavailable")
    result = subprocess.run(
        [node, str(ROOT / "tests_engine" / "topology_reconcile.cjs"), str(IMMERSION)],
        capture_output=True, text=True, timeout=10, check=False,
    )
    assert result.returncode == 0, result.stderr
