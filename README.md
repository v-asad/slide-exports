# slide-exports

A FastAPI rendering service for the HTML slide decks produced by the HTML Slides
lab. Post a deck, get back a **PDF**, a **zip of PNGs**, a **PPTX**, or a single
**cover thumbnail**.

The decks are plain HTML: each slide is a self-contained
`<section class="slide">` on a fixed 1920×1080 canvas, paired with the
stylesheet it was authored against. This service renders them in a real browser,
which is the only way to get them right — they use CSS grid, flexbox,
`aspect-ratio`, `backdrop-filter`, inline SVG charts and multi-stop gradients.

## Quick start

```bash
python3.11 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env                 # optional; every setting has a default
uvicorn app.main:app --reload --port 8000
```

Playwright drives the **installed Google Chrome** by default (`channel=chrome`),
so there is no 150 MB browser download and the deployment story matches
`app/api/export-pdf/route.ts`, which shells out to system Chrome. To use
Playwright's own build instead, set `BROWSER_CHANNEL=` and run
`playwright install chromium`.

Interactive docs: <http://127.0.0.1:8000/docs> · health: `GET /health`.

## The endpoint

One route does everything. The deck goes in the body exactly as the client holds
it; the format and its options are query parameters.

```
POST /export?format=pdf
POST /export?format=png&scale=2
POST /export?format=pptx
POST /export?format=thumbnail&width=640
POST /export?format=thumbnail&slide_id=7
```

| `format` | Returns | Notes |
|---|---|---|
| `pdf` | `application/pdf` | One 1920×1080 page per slide, real vector text |
| `png` | `application/zip` | One PNG per slide, named by slide id |
| `pptx` | `…presentationml.presentation` | 16:9, one full-bleed render per slide |
| `thumbnail` | `image/png` | A single slide, by default the cover |

`GET /health` reports renderer status, CORS config and limits.

### Query options

| Option | Applies to | Default | Range |
|---|---|---|---|
| `format` | *required* | — | `pdf` · `png` · `pptx` · `thumbnail` |
| `scale` | `png`, `pptx` | `1` for png, `2` for pptx | 0.25–3 (device pixel ratio) |
| `width` | `thumbnail` | `1280` | 320–1920 (16:9 is kept) |
| `index` | `thumbnail` | `0` | 0-based position; 0 is the cover |
| `slide_id` | `thumbnail` | — | Select by the client's `id` instead of position |

An option that does not apply to the chosen format is a 400, not a silent no-op
— `?format=pdf&width=640` answers
`width applies to format=thumbnail, not format=pdf`. Unknown parameters are
rejected too, so `?fromat=pdf` fails loudly rather than exporting a default.

### Request body

```jsonc
{
  "slideCount": 12,                    // optional; checked against the array
  "theme": "…css…",                    // the deck stylesheet
  "title": "Q3 Board Review",          // optional, used for the filename
  "slides": [
    { "id": 1, "html": "<div class=\"slide\">…</div>" },
    { "id": 2, "html": "<div class=\"slide\">…</div>" }
  ]
}
```

* **`theme`** is one deck-wide stylesheet. It accepts raw CSS (what the client
  sends, and what `theme.css` on disk holds) or a full `<style>…</style>` block —
  the service wraps it either way.
* **`slideCount`**, when present, must match `slides.length`. A mismatch usually
  means a truncated body, so it fails with a 400 rather than quietly exporting a
  short deck.
* **`id`** is the client's own slide id. It names the files in the PNG zip
  (`deck-01.png`, `deck-07.png`, zero-padded so they sort in order) and can
  select a slide for a thumbnail. Omit it and position is used instead.
* A per-slide **`theme`** is still accepted and overrides the deck theme for
  that slide, so the older Next.js export call (`slides: [{html, theme}]`) keeps
  working unchanged.

```bash
curl -s -X POST 'localhost:8000/export?format=pdf' \
  -H 'content-type: application/json' -d @deck.json -o deck.pdf

curl -s -X POST 'localhost:8000/export?format=thumbnail&width=640' \
  -H 'content-type: application/json' \
  -d '{"theme":"…","slides":[{"id":1,"html":"…"}]}' -o cover.png
```

### Errors

`{"error": "…"}` with a matching status, the shape the Node routes use and the
only field the client reads:

| Status | When |
|---|---|
| `400` | Missing or malformed input — including validation failures, which FastAPI would otherwise report as a 422 with a `detail` array |
| `413` | Body over `MAX_BODY_MB` |
| `501` | No browser could be launched (the client can fall back to its HTML export) |
| `500` | The render itself failed |

## Why it is built this way

**One browser, one context per request.** Chromium is launched with the app and
reused; every request gets a fresh context so one deck's stylesheet can never
leak into the next.

**Animations are frozen before capture.** Every slide stages its reveal with
`animation: rise … both`, which *starts at `opacity: 0`*. Capturing or printing
without neutralising it races the animation and can emit a blank element. Both
the capture and print documents disable animation, so output is deterministic
rather than dependent on how fast fonts arrived. `tests/test_render.py` asserts
the heading actually renders.

**Mixed-theme decks stay correct.** The parent app binds a theme per slide
precisely because a partial restyle can leave slides on different stylesheets.
Concatenating two themes into one document would let the later `:root` win and
silently restyle earlier slides, so:

* captures group slides by stylesheet and render each group in its own page;
* PDFs print each consecutive run of one stylesheet separately and stitch the
  parts with `pypdf`, preserving slide order.

A deck with a single theme — the normal case — takes the one-render fast path
and never touches `pypdf`.

**Webfonts are waited for.** Themes `@import` from Google Fonts. The renderer
waits for network idle and `document.fonts.ready`, then a short settle. If the
font network is slow the export still completes in a fallback face rather than
failing.

**Thumbnails scale before capture,** not after: the slide is rendered into a
viewport of the requested width with a CSS transform, so type and SVG stay
vector-crisp instead of being downsampled from a 1920px raster.

**PPTX slides are images.** These decks are CSS — there is no lossless mapping
from `backdrop-filter`, gradients and inline SVG charts to PowerPoint shapes.
Re-drawing them as native shapes would quietly change the design, so each slide
goes in as one full-bleed render at 2× and the deck opens looking exactly as
authored. The trade is that the text is rasterised, so it is not editable in
PowerPoint. PDF keeps real, selectable text; use that when text matters.

## Configuration

| Variable | Default | Purpose |
|---|---|---|
| `BROWSER_CHANNEL` | `chrome` | Playwright channel; empty falls back to bundled Chromium |
| `BROWSER_EXECUTABLE` | — | Explicit browser path; overrides the channel |
| `MAX_SLIDES` | `200` | Rejects oversized decks |
| `MAX_BODY_MB` | `64` | Hydrated decks carry base64 photographs inline, so bodies are large by design |
| `RENDER_CONCURRENCY` | `4` | Simultaneous browser contexts |
| `RENDER_TIMEOUT_MS` | `120000` | Per-page timeout |
| `FONT_SETTLE_MS` | `1500` | Grace period after `document.fonts.ready` |
| `CORS_ORIGINS` | *(empty)* | Comma-separated allow-list for deployed front ends, or `*` |
| `CORS_ORIGIN_REGEX` | loopback, any port | Overrides the default origin pattern |
| `CORS_ALLOW_CREDENTIALS` | `false` | Only if the client sends cookies |

## CORS

Any **loopback origin on any port** is allowed out of the box —
`http://localhost:3000`, `http://127.0.0.1:3000`, `:3001`, `:5173`, `[::1]`.
Those are all *different* origins to a browser, so allowing only one of them is
the usual cause of a surprise CORS failure. For a deployed front end, set an
explicit list:

```bash
CORS_ORIGINS=https://decks.example.com,https://staging.example.com
```

`GET /health` echoes the active CORS configuration, which is the fastest way to
tell whether a rejected request is a config problem or something else.

Three details that make a browser say "CORS error" when the cause is elsewhere,
all handled here and pinned by `tests/test_cors.py`:

* **Request headers are unrestricted** (`allow_headers=["*"]`). Listing them
  explicitly breaks preflight the moment the client adds an auth or tracing
  header.
* **`Content-Disposition` is exposed**, so JavaScript can read the download
  filename. Without it the fetch succeeds but the file saves with no name.
* **Error responses carry CORS headers too.** The body-size guard returns a 413
  without reaching the router, so it is registered *inside* the CORS layer —
  otherwise the browser reports a generic CORS failure instead of the 413 the
  client can act on.

## Tests

```bash
pytest                       # contract tests + real-browser render tests
pytest tests/test_contract.py    # no browser needed
```

`tests/test_cors.py` and `tests/test_contract.py` need no browser; the render
tests skip themselves when none can be launched. They check
page count and PDF page size (1440×810 pt = 1920×1080 px at 96 dpi — anything
else means Chrome rescaled to A4), PNG dimensions and scaling, PPTX slide size
and media count, that PDF text stays selectable, that the reveal animation does
not capture blank, and that a mixed-theme deck keeps each slide on its own
stylesheet.

Against a real deck from the lab:

```bash
python scripts/smoke.py ../templates/boardroom      # in-process, writes out/
python scripts/smoke.py ../templates/haze --url http://127.0.0.1:8000
```

It calls every format against a real deck and reports page/image counts.

## Known limits

* **Photographs must already be hydrated.** Slides carry `data-img` briefs that
  the client fills in with generated images; this service renders whatever HTML
  it is given, so an unhydrated deck exports with its gradient placeholders.
* **PPTX text is not editable** — see above.
* **Fonts need network at render time** unless you self-host them; an offline
  runner will silently substitute faces.
