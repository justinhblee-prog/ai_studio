"""Turns the committed site/ folder into something a plain static host (GitHub Pages under /<repo>/) can serve.
 - '/_blob/<hash>' (picture ids that the demo server answers) -> the real file under _blob_hires/, _blob_cat/ or _blob_local/;
   a model whose thumbnail picture is missing is answered with that model's full-size picture, as tools/run_demo.py does
 - root-absolute picture paths get a runtime prefix (AISROOT), so the site works under a sub-path as well as at a domain root
 They are also listed in site/_redirects and site/vercel.json (tools/pages/gen_blob_routes.py) for Cloudflare Pages and Vercel,
 which serve the committed folder as it is and need the mapping as rules instead of this script.
usage: build_pages.py <extracted site dir>"""
import re, sys, json, pathlib
out = pathlib.Path(sys.argv[1])

def stem_map(folder):
    return {p.stem: folder + "/" + p.name for p in (out / folder).glob("*") if p.is_file()}

cat, loc, hi = stem_map("_blob_cat"), stem_map("_blob_local"), stem_map("_blob_hires")
mp = {**loc, **cat, **hi}
lib = (out / "assets" / "lib.js")
if lib.is_file():
    for m in re.finditer(r"kind:'model'[^\n]*?src:'/_blob/([0-9a-f]{32})'[^\n]*?full:'/_blob/([0-9a-f]{32})'", lib.read_text(encoding="utf-8", errors="replace")):
        thumb, full = m.group(1), m.group(2)          # the thumbnail and the full picture must show the same person
        if thumb not in mp and full in mp:
            mp[thumb] = mp[full]
(out / "assets" / "blobmap.js").write_text("window.AISMAP=" + json.dumps(mp, separators=(",", ":")) + ";window.AISBLOB=function(h){return (window.AISROOT||'/')+(window.AISMAP[h]||('_blob_cat/'+h+'.webp'))};\n", encoding="utf-8")
re_qabs = re.compile(r"""(["'])/_blob/([0-9a-f]{32})\1""")
re_dyn = re.compile(r"""(["'])/_blob/\1\s*\+\s*([A-Za-z_][\w.\[\]]*)""")
re_rel = re.compile(r"""_blob/([0-9a-f]{32})""")
def q(m):
    h = m.group(2); return "AISBLOB('" + h + "')" if h in mp else m.group(0)
def rel(m):
    h = m.group(1); return mp.get(h, m.group(0))
n = 0; head = 0
for p in list(out.rglob("*.js")) + list(out.rglob("*.html")):
    if "_blob" in p.parts[-2:] and p.suffix == ".js" and False: continue
    t = p.read_text(encoding="utf-8"); o = t
    if p.name != "blobmap.js":
        t = re_qabs.sub(q, t); t = re_dyn.sub(lambda m: "AISBLOB(" + m.group(2) + ")", t)
        t = re_rel.sub(rel, t)           # the remaining relative ones (catalog.js) -> the real file path
    if p.suffix == ".html" and "<head>" in t and "window.AISROOT" not in t:
        d = p.relative_to(out).parts; pre = "../" * (len(d) - 1)
        t = t.replace("<head>", "<head><script>window.AISROOT=(function(){var p=location.pathname,m=p.match(/^(.*\\/)(?:ko|en)\\/[^\\/]*$/);return m?m[1]:p.replace(/[^\\/]*$/,'')})();</script><script src=\"" + pre + "assets/blobmap.js\"></script>", 1); head += 1
    if t != o: p.write_text(t, encoding="utf-8", newline="\n"); n += 1
print(f"files changed: {n}   pages given AISROOT: {head}   picture ids mapped: {len(mp)}")
