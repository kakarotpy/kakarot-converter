# Frontend

The interface keeps the existing Flask routes, static HTML, CSS and vanilla JavaScript. It uses the project's paper, sage and green colors with a system font, local SVG icons, compact page headers, a fixed navigation rail on desktop and an expandable navigation menu on mobile. Light and dark themes share the same layout and persist through the existing theme preference.

The redesign follows the explicitly requested [no-slop-ui skill](https://github.com/LeoStehlik/no-slop-ui/blob/master/SKILL.md). It uses direct task labels, ordinary form controls and table rows instead of decorative hero sections, invented metrics or animated cards. No frontend packages or remote font/icon services are required. The original conversion engines and API routes are retained.

## Screens

- `/`: navigation overview linking to conversion, available tools, inspection and API access.
- `/convert`: the dedicated conversion workspace with content detection, compatible tools, options and batch results. Conversion controls appear only on this route.
- `/tools`: registry-backed table with search, category, input and output filters. Only available tools appear, and filter choices come only from those tools. There is no availability selector. Missing-engine details remain in the capability report for administrators.
- `/inspect`: content-signature inspection, full returned metadata and compatible conversions.
- `/api`: endpoint reference, upload/options examples, job lifecycle, batch downloads, error handling and the shared IP request budget. The guide has section navigation and links to the Markdown and OpenAPI references; it does not upload or convert files.
- `/docs`, `/privacy`, `/about`: reference pages using the same navigation and typography.

## Interaction

Tabs support arrow keys, Home and End, with focus and selected-state updates. Escape closes mobile navigation and returns focus to its button. Inputs have visible labels and keyboard focus styles. Job status and inspection results use live regions, and conversion progress exposes its current numeric value.

Files and conversion settings remain fixed during an active upload or conversion. Cancellation unlocks the workspace and invalidates pending status polling. Batch retry sends only failed files and reindexes their individual output settings. API requests honor rate-limit headers, and paused status polling leaves reserved capacity usable for cancellation. Native result links continue to use the server's file download responses.

## Verification

Run the dependency-free behavior harness from the project root:

```sh
node tests/frontend_behavior.js
```

It executes the actual client sources with controlled DOM and HTTP doubles. Checks cover theme persistence, mobile keyboard behavior, proactive request scheduling, HTTP 429 retries, cancellation capacity, available-only discovery and combined directory filters, per-file compatibility, late registry loading without repeated uploads, tab keyboard navigation, batch partial results and retry, safe metadata rendering and inspection failure states. It checks behavior rather than browser layout.

During this redesign the nine behavior groups passed in a V8 execution environment. The device's Node executable failed before startup with a missing native linker symbol, and no browser executable was available. The design-taste browser gate and screenshot checks could not run. Responsive layout and visual appearance therefore still require verification in a functioning browser. No libraries or tools were installed to bypass this limitation.

The recorded results are in [frontend-verification.json](frontend-verification.json).

The Python regression suite and IP-limit integration tests run with `python -m pytest -q`. Conversion integration tests use a larger test-only request budget; rate-limit tests restore the production limit and exercise it through Flask.
