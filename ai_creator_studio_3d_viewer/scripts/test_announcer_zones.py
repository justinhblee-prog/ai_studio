"""Announcer zone contract: general vs special (both selectable).

The special zone holds the eighteen owner-portrait cards that closely resemble
real people. On 2027-01-02 the owner instructed that all special
announcers be unlocked ("I can select them"): the special-zone marking stays,
the selection restriction is gone.
The face-adjusted general-zone counterparts live under new *_adj ids.
"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SITE = ROOT / "site"
manifest = json.loads((SITE / "assets" / "announcers" / "announcers.json").read_text(encoding="utf-8"))
items = manifest["items"]
by_id = {x["id"]: x for x in items}

SPECIAL = [f"{b}_{p}" for b in ("harin", "rua", "mari", "thea", "adele", "sera", "ria", "vivian", "vivian_cream") for p in ("front", "stand")]
UNLOCKED = SPECIAL  # owner instruction 2027-01-02: all special announcers selectable
ADJUSTED = [f"{b}_adj_{p}" for b in ("harin", "rua", "mari", "thea", "adele", "sera", "ria") for p in ("front", "stand")]
ORIGINALS = {
    "harin": ("지수", "Jisoo", "하린"),
    "rua": ("카리나", "Karina", "루아"),
    "mari": ("모니카 벨루치", "Monica Bellucci", "마리"),
    "thea": ("엘리자베스 테일러", "Elizabeth Taylor", "테아"),
    "adele": ("오드리 헵번", "Audrey Hepburn", "아델"),
    # Sera/Ria came from Seoul-night-view user images with no real-person name:
    # the original-name slot keeps Sera/Ria and they stay locked with the rest.
    "sera": ("세라", "Sera", "세라"),
    "ria": ("리아", "Ria", "리아"),
    "vivian": ("비비안리", "Vivien Leigh", "비비안리"),
    "vivian_cream": ("비비안리", "Vivien Leigh", "비비안리"),
}

assert len(items) == 62, len(items)
assert len(by_id) == len(items), "duplicate announcer ids"

for x in items:
    assert x.get("zone") in ("general", "special"), x["id"]
    assert isinstance(x.get("locked"), bool), x["id"]
    tags = x.get("impressionTags")
    assert isinstance(tags, list) and 1 <= len(tags) <= 3, x["id"]
    assert all(t.get("ko") and t.get("en") for t in tags), x["id"]
    if x["zone"] == "general":
        assert x["locked"] is False, x["id"]

assert [x["id"] for x in items if x["zone"] == "special"] == SPECIAL
for cid in SPECIAL:
    x = by_id[cid]
    base = cid.rsplit("_", 1)[0]
    ko, en, alias_ko = ORIGINALS[base]
    assert x["locked"] is False and not x.get("hidden"), cid
    assert x["unlockNote"]["ko"] and x["unlockNote"]["en"], cid
    assert x["originalName"] == {"ko": ko, "en": en}, cid
    assert x["alias"]["ko"] == alias_ko and x["alias"]["en"], cid
    assert x["name"]["ko"].startswith(ko + " ") and x["name"]["en"].startswith(en + " "), cid
    for key in ("thumb", "loop"):
        assert (SITE / x[key]).is_file(), (cid, x[key])

for cid in ADJUSTED:
    x = by_id[cid]
    assert x["zone"] == "general" and x["locked"] is False and not x.get("hidden"), cid
    assert x["loop"] == f"assets/announcers/{cid}_loop_8s.mp4.b64", cid
    assert x["thumb"] == f"assets/announcers/{cid}_thumb.webp.b64", cid
    assert x["image"] == x["thumb"] and x["fps"] == 24 and x["gesturesVerified"] is False, cid
    for key in ("thumb", "loop"):
        assert (SITE / x[key]).is_file(), (cid, x[key])

# style features ride in the tags: neat neckline (Korean look) vs
# C-cup volume with a subtly visible neckline (foreign look)
for base in ("harin", "rua", "sera", "ria"):
    assert any("단정한 목선" in t["ko"] for t in by_id[f"{base}_adj_front"]["impressionTags"]), base
for base in ("mari", "thea", "adele"):
    assert any("C컵 볼륨" in t["ko"] and "가슴선" in t["ko"] for t in by_id[f"{base}_adj_front"]["impressionTags"]), base

# both pages: zone split, large-view modal, multi-layer selection block
for lang in ("ko", "en"):
    html = (SITE / lang / "studio-video.html").read_text(encoding="utf-8")
    for marker in (
        "function isLocked(it){ return !it || (it.zone!=='general' && it.zone!=='special') || it.locked===true; }",
        "filter(function(x){return !x.hidden||x.zone==='special';})",
        "if(isLocked(it)){ mmsg(lockMsg(it)); return; }",          # pickAnn guard
        "if(preset&&isLocked(preset)){ mmsg(lockMsg(preset)); return; }",  # setSel guard
        "if(preset&&preset.zone==='general'&&!isLocked(preset)){ $('mtl-rights').checked=true;",  # rights auto-check: general only, never unlocked special
        "if(_it&&!isLocked(_it)) pickAnn(_it,true); else selSave({ann:''});",  # session restore drops locked ids
        'id="mtl-annview"', 'id="mtl-av-pick"', 'id="mtl-av-voice"', 'id="mtl-av-close"',
        "b.onclick=function(){ if(!locked) pickAnn(it,false,true); openAnnView(it,b); };",  # card click selects quietly and opens the large view
        "data-zone", "data-locked", "mtl-lockbadge", "mtl-allowbadge", "mtl-tagchip",
        "if(!avIt) return; var v=avVoice();",                       # voice preview allowed even when selection locked
        "function playSample(v,quiet){",                            # voice preview button still plays the sample
        "mtl-annfilter", "function annFiltered()", "function annKind(id)", "avList=annFiltered()",
        # owner AI lock (2027-01-03): badge + owner-only switch; the switch never touches hand selection
        "function isAiLocked(it)", "mtl-aibadge", 'id="mtl-av-ailock-b"', "function aiLockToggle()",
        "/v1/announcers/ai-locks/me", "avSyncVoice(); avSyncAiLock();",
    ):
        assert marker in html, (lang, marker)
    # the voice plays only from the voice preview button: no autoplay on opening the
    # large view, on selecting an announcer, or on playing the silent preview loop
    for gone in (
        "if(v&&typeof playSample==='function') playSample(v,true);",
        "preset.voice&&!restore&&!isLocked(preset)",
        "med.addEventListener('play'",
        "med.addEventListener('pause'",
    ):
        assert gone not in html, (lang, gone)
    # the AI lock never blocks picking by hand
    assert "isAiLocked(it)) return" not in html and "isAiLocked(it)){ mmsg" not in html, lang

for cid in ("cg12_front",):
    x = by_id[cid]
    assert x["zone"] == "general" and x["locked"] is False and x["voice"] == "hayeon" and x["name"]["ko"] == "하연 정면", cid
    for key in ("thumb", "loop"):
        assert (SITE / x[key]).is_file(), (cid, x[key])

print("Announcer zones contract: 62 cards, 18 special (all announcers unlocked, zone marking kept), 14 adjusted general, tags + modal guards PASS")
