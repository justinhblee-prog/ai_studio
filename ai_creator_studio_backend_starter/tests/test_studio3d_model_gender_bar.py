"""PR #306: the 3D studio (site/ko|en/studio-3d.html) model panel gets the shared gender tabs the other workrooms have.

The 3D studio keeps its own fan picker (``fz-pnl``) instead of the shared ``AISLIB.picker``; it inserted only ``scopeBar()`` and
listed every model regardless of gender. This adds the shared gender bar (``pk-gb``: 여성 / 남성 / 전체, same markup, CSS and
shared ``AISLIB.gender`` state as the other workrooms), filters ``lib('model')`` by ``attrs.g`` and keeps the 3D mannequin
(``FIG``), the model-decorate buttons (``#fgf`` #fgm``) and the tab in one state — without overwriting a loaded GLB (``_lastGlb``).
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SITE = ROOT / "site"
LIB_JS = SITE / "assets" / "lib.js"

BAR_CSS = (".pk-gb{display:flex;align-items:center;gap:6px;padding:8px 12px;border-bottom:1px solid rgba(0,0,0,.08)}"
           ".pk-gb b{font:700 12px system-ui;margin-right:2px}"
           ".pk-gb button{border:0;border-radius:999px;padding:5px 12px;background:#efedf7;color:#3b3560;font:700 12px system-ui;cursor:pointer}"
           ".pk-gb button.on{background:#5b3df5;color:#fff}"
           ".pk-gb small{margin-left:auto;font:11px system-ui;opacity:.65}")

MARKERS = [
    # shared bar drawn for the model panel, right after the header (.fz-ph) and before the scope bar
    "if(k==='model')pnl.insertBefore(genderBar(),pnl.children[1])",
    "d.className='pk-gb'",
    "d.setAttribute('role','group')",
    "[['f',T('여성','Female')],['m',T('남성','Male')],['all',T('전체','All')]]",
    "data-gender=\"'+x[0]+'\"'+(gTab===x[0]?' class=\"on\"':'')",
    "+(g?'':'<small>'+T('먼저 골라 주세요','Choose first')+'</small>')",
    # list filter by attrs.g (models without a gender attribute stay visible, like genderOk in lib.js)
    "if(k==='model')return A.filter(function(x){return x.kind==='model'&&(gTab==='all'||!x.attrs||!x.attrs.g||x.attrs.g===gTab)});",
    # tab click (own attribute; data-g stays the grid card index)
    "if(t.hasAttribute('data-gender')){pickGender(t.getAttribute('data-gender'));return}",
    "function pickGender(v){if(v==='all'){gTab='all';drawPanel();return}if(v!=='f'&&v!=='m')return;try{if(window.AISLIB&&AISLIB.gender&&AISLIB.gender.set)AISLIB.gender.set(v)}catch(e){}applyGender(v);if(!_lastGlb)msg('')}",
    # shared gender event -> panel rerender + mannequin, but never over a loaded GLB
    "function applyGender(g){var ng=(g==='f'||g==='m')?g:'all',ch=(gTab!==ng)||((g==='f'||g==='m')&&FIG.state().g!==g);gTab=ng;if(g==='f'||g==='m'){if(FIG.state().g!==g){FIG.set({g:g});if(_lastGlb)syncFig();else mannequin()}}if(ch&&curK)drawPanel()}",
    "window.__s3dApplyGender=applyGender;window.__s3dSetFigGender=setFigGender;window.addEventListener('ais-gender',function(e){applyGender(e.detail&&e.detail.g)});",
    # fgf / fgm (model decorate panel) go through the same state; picking a model updates the shared gender too
    "$('fgf').onclick=function(){if(window.__s3dSetFigGender)window.__s3dSetFigGender('f');else{FIG.set({g:'f'});mannequin();msg('')}};$('fgm').onclick=function(){if(window.__s3dSetFigGender)window.__s3dSetFigGender('m');else{FIG.set({g:'m'});mannequin();msg('')}};",
    "var pt=patch(k,it,col);FIG.set(pt);mannequin();if(k==='model'){if(typeof refCard==='function')refCard(it.id);if((pt.g==='f'||pt.g==='m')&&window.AISLIB&&AISLIB.gender&&AISLIB.gender.get()!==pt.g){try{AISLIB.gender.set(pt.g)}catch(e){}}}push(before)}",
    # last script: the first-choice dialog and the fgf/fgm click still set the shared gender; ais-gender goes through the hook
    "if(window.__s3dApplyGender){window.__s3dApplyGender(g);return}",
    "window.addEventListener('ais-gender',function(e){apply(e.detail&&e.detail.g)});",
    "if(g)apply(g);else AISLIB.gender.ask(apply,{couple:false})",
]


@pytest.mark.parametrize("lang", ["ko", "en"])
def test_studio3d_model_panel_has_the_shared_gender_bar(lang):
    html = (SITE / lang / "studio-3d.html").read_text(encoding="utf-8")
    for marker in MARKERS:
        assert marker in html, f"{lang}/studio-3d.html is missing the gender bar marker: {marker[:90]}"


@pytest.mark.parametrize("lang", ["ko", "en"])
def test_studio3d_gender_bar_uses_the_shared_pk_gb_style(lang):
    html = (SITE / lang / "studio-3d.html").read_text(encoding="utf-8")
    lib = LIB_JS.read_text(encoding="utf-8")
    assert BAR_CSS in lib, "lib.js picker genderBar style changed; update the studio-3d bar to match"
    assert BAR_CSS in html, f"{lang}/studio-3d.html must inject the same .pk-gb style as the shared picker"
    assert "cs.id='pk-gb-css'" in html, "same style id as lib.js, so the CSS is injected once"
    assert "document.getElementById('pk-gb-css')" in html


@pytest.mark.parametrize("lang", ["ko", "en"])
def test_studio3d_gender_bar_does_not_clash_with_the_grid_data_g_attribute(lang):
    """The model grid cards use data-g for their group index; the gender buttons must use data-gender."""
    html = (SITE / lang / "studio-3d.html").read_text(encoding="utf-8")
    bar = re.search(r"function genderBar\(\).*?return d\}", html, re.S)
    assert bar, "genderBar() not found"
    assert "data-gender=" in bar.group(0)
    assert "data-g=" not in bar.group(0), "the gender buttons must not reuse data-g (grid card index)"
    # the panel click handler switches gender before the generic data-g branch
    click = html.index("if(t.hasAttribute('data-gender'))")
    grid = html.index("if(t.hasAttribute('data-g')){")
    assert click < grid, "gender button handled before the card branch"


@pytest.mark.parametrize("lang", ["ko", "en"])
def test_studio3d_gender_tab_drives_fig_and_redraws_the_open_panel(lang):
    html = (SITE / lang / "studio-3d.html").read_text(encoding="utf-8")
    # all on: list all models; f/m: only that gender plus models with no attrs.g (user uploads, like lib.js genderOk)
    assert "gTab==='all'||!x.attrs||!x.attrs.g||x.attrs.g===gTab" in html
    # tab click on f/m sets the shared AISLIB.gender (ais-gender) and syncs the mannequin; 전체 is a view filter only
    assert "if(v==='all'){gTab='all';drawPanel();return}" in html
    # GLB guard: no mannequin() while _lastGlb is set
    assert "if(_lastGlb)syncFig();else mannequin()" in html
    # the open panel is redrawn on a gender change
    assert "if(ch&&curK)drawPanel()" in html


def test_ko_and_en_studio3d_share_the_same_gender_bar_code():
    ko = (SITE / "ko" / "studio-3d.html").read_text(encoding="utf-8")
    en = (SITE / "en" / "studio-3d.html").read_text(encoding="utf-8")
    def block(html):
        m = re.search(r"(function genderBar\(\).*?window\.addEventListener\('ais-gender',function\(e\)\{applyGender\(e\.detail&&e\.detail\.g\)\}\);)", html, re.S)
        assert m, "gender helper block not found"
        return m.group(1)
    assert block(ko) == block(en), "ko and en studio-3d must carry the identical gender bar logic (labels via T())"


def test_studio3d_has_no_other_ais_gender_listener_that_clicks_fgf_fgm():
    """Old last script clicked #fgf/#fgm on ais-gender (mannequin() unconditionally, GLB overwritten): replaced by the hook."""
    for lang in ("ko", "en"):
        html = (SITE / lang / "studio-3d.html").read_text(encoding="utf-8")
        assert "function sync(g){if(g!=='f'&&g!=='m')return;if(cur()!==g)" not in html
        assert html.count("window.addEventListener('ais-gender'") == 2, "main hook listener + last script fallback listener"
