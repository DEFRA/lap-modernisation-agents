# Stack pack: frontend-web (browser payload, rendering and request count)

Load when the journey includes HTML pages, scripts, stylesheets, images or client-side rendering: Razor/MVC/Web Forms output, GOV.UK
Frontend, SPA code, `wwwroot`, bundling configuration. Evidence normally comes from the developer's browser dev tools (Network and
Performance panels, Lighthouse); you cannot measure these yourself.
Primary guidance: web.dev (Core Web Vitals, performance guides), MDN Web Performance, the framework's asset and bundling documentation.

Each pattern: **Look for**, **Why it hurts**, **Confirm by measuring**, **Standard fix**, **Trade-offs**.
Set `stackPack: frontend-web`; category `Frontend`.

---

## FE-01 Large payloads (HTML, JSON, data)

- **Look for:** pages or endpoints returning every row; JSON with fields the UI never displays; full entity graphs; base64 images
  embedded in HTML/JSON; unpaged tables.
- **Why it hurts:** transfer, parse and render time grow with payload, especially on slow links and mobile.
- **Confirm:** Network panel transferred and uncompressed sizes for the document and XHR/fetch calls; time to first byte versus download time.
- **Fix:** paginate and project to the fields displayed; compress at the proxy/CDN; remove embedded base64.
- **Trade-offs:** paging changes the UX; projection needs DTOs.

## FE-02 Bundling, minification and caching of static assets

- **Look for:** many separate `<script>`/`<link>` tags (especially on HTTP/1.1); unminified assets in production; no content hash or no
  `Cache-Control` for static files; large libraries loaded for one feature; the same library loaded twice in different versions.
- **Why it hurts:** more requests, bytes and parse time on first load; no caching means repeat visits pay full cost.
- **Confirm:** request count and sizes in the Network panel with cache disabled and enabled; Lighthouse "Reduce unused JavaScript".
- **Fix:** bundle and minify at build; fingerprint file names and set long `Cache-Control: max-age` with `immutable`; remove or lazily load unused libraries.
- **Trade-offs:** build pipeline changes; fingerprinting needs cache-busting in references.

## FE-03 Render-blocking resources

- **Look for:** `<script>` in `<head>` without `defer`/`async`; large CSS loaded synchronously for below-the-fold content; web fonts
  without `font-display`; synchronous third-party scripts.
- **Why it hurts:** the browser cannot paint until blocking CSS and synchronous scripts are downloaded and executed.
- **Confirm:** Lighthouse "Eliminate render-blocking resources"; Performance panel timeline (First Contentful Paint).
- **Fix:** `defer` scripts, inline critical CSS or split CSS, `font-display: swap`, load third-party scripts asynchronously.
- **Trade-offs:** scripts that depend on execution order need care; avoid flash of unstyled content.

## FE-04 Images and media

- **Look for:** full-resolution images scaled down in CSS; no `width`/`height` attributes; no `loading="lazy"` for below-the-fold images;
  PNG for photographs; no responsive `srcset`.
- **Why it hurts:** bytes transferred and decode time; layout shifts when sizes are unknown.
- **Confirm:** image transfer sizes versus displayed size; Lighthouse image audits; Cumulative Layout Shift.
- **Fix:** resize at build or on upload, modern formats (WebP/AVIF) with fallback, `srcset`, explicit dimensions, lazy loading below the fold.
- **Trade-offs:** build/tooling cost; browser support and fallbacks.

## FE-05 Too many requests and waterfalls

- **Look for:** a page that issues many sequential `fetch`/XHR calls (a call whose result is needed to start the next);
  one call per row for details; polling at short intervals; unused preloads.
- **Why it hurts:** latency adds across dependent calls; polling creates constant server load.
- **Confirm:** Network panel waterfall (sequential bars), request count per interaction.
- **Fix:** batch endpoints or include details in the first response; run independent calls in parallel; replace polling with longer intervals,
  conditional requests (ETag), or server push (SignalR/SSE) where appropriate.
- **Trade-offs:** API contract changes; persistent connections have their own server cost.

## FE-06 Client-side rendering of large tables and DOM size

- **Look for:** rendering thousands of rows into the DOM (`innerHTML` loops, framework lists without virtualisation); client-side sort/filter of
  entire datasets; per-row event listeners; layout thrashing (reading layout properties inside write loops).
- **Why it hurts:** DOM nodes cost memory and layout time; the main thread blocks, so the page feels frozen.
- **Confirm:** Performance panel (long tasks, scripting and rendering time), DOM node count, interaction delay (INP).
- **Fix:** server-side paging/filtering, list virtualisation, event delegation, batch DOM writes (document fragment), debounce input handlers.
- **Trade-offs:** server round trips for sort/filter; accessibility of virtualised lists must be retained.

## FE-07 Third-party and tracking scripts

- **Look for:** analytics, chat or tag-manager scripts loaded synchronously on every page; multiple tag managers.
- **Why it hurts:** they compete for network and main thread and can block rendering; they are outside your control.
- **Confirm:** Network panel by domain; Lighthouse third-party summary.
- **Fix:** load after interaction/idle, remove unused tags, self-host where licensing allows.
- **Trade-offs:** analytics data fidelity; privacy and consent rules still apply.
