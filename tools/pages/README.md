# Public copy of the site (GitHub Pages)

The committed `site/` folder is published as a plain static site at https://justinhblee-prog.github.io/ai_studio/ (branch `gh-pages` of this repository, source: branch `gh-pages` / root).

- `publish_pages.ps1` (run it on a PC with git + gh signed in): takes `site/` from HEAD, runs `build_pages.py`, force-pushes the result to `gh-pages`. GitHub rebuilds the site in about half a minute.
- `build_pages.py`: maps the picture ids that the demo server answers (`/_blob/<hash>`) to the real files (`_blob_cat/` and `_blob_local/`) and adds a run-time prefix (`AISROOT`) so the site also works under the `/ai_studio/` sub-path.
- This is a static copy: there is no engine behind it (no real try-on / angle views / 3D), the studios need the site's own sign-in, and everything a visitor saves stays in that visitor's browser.
