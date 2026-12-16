# Public copy of the site (Cloudflare Pages / GitHub Pages)

The committed `site/` folder is a plain static site. It can be published as it is (Cloudflare Pages: `wrangler.jsonc` at the repository root with
`pages_build_output_dir = "site"`, plus this folder's `_headers` and `_redirects`), or prepared for GitHub Pages under `/ai_studio/`
(`build_pages.py` + `publish_pages.ps1`, branch `gh-pages`). The whole procedure is `docs/EXTERNAL_DEPLOYMENT_GUIDE.md`.

| file | what it is |
|---|---|
| `gen_blob_routes.py` | writes `site/_redirects` and `site/vercel.json`: every `/_blob/<hash>` address the pages and scripts ask for, mapped to the real webp file (`_blob_hires/`, `_blob_local/`, `_blob_cat/`). A model whose thumbnail picture is missing is answered with that model's full-size picture, as `tools/run_demo.py` does. Run it after pictures change; `--check` exits 1 when the files no longer match the copy (the browser e2e asserts the same). |
| `build_pages.py` | turns `site/` into a copy a plain sub-path host can serve: maps `/_blob/<hash>` to the real file through `AISMAP`/`AISBLOB`, adds the `AISROOT` runtime prefix to root-absolute picture paths. |
| `publish_pages.ps1` | run on a PC with git + gh signed in: takes `site/` from HEAD, runs `build_pages.py`, force-pushes the result to `gh-pages`. GitHub rebuilds in about half a minute. |

`site/_headers` (cache and security headers) is written by hand; Pages reads it from the published folder.
This is a static copy: there is no engine behind it (no real try-on / angle views / 3D), the studios need the site's own sign-in, everything a
visitor saves stays in that visitor's browser, and the engine server address is entered by the person using the site (the "engine server" panel
on the try-on and photo screens, stored in that browser's localStorage).
