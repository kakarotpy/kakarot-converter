# Conversion capabilities and options

The application extends the existing Flask routes, converters and browser workspace. It does not use external conversion services, AI APIs, paid services, DRM removal or uploaded-code execution.

The authoritative inventory is `/api/v1/conversions`. `/api/v1/tools` preserves the original API response and includes extended tools. Each entry records its ID, input/output formats, dependencies, options, size limit, processing mode, documentation and runtime capability status. Available means that the handler exists and the runtime dependency probes passed. It does not mean every feature of a source format can be represented in every target.

`/api/v1/capabilities` provides the deployment capability report and configured worker limits. Unavailable adapters are displayed with installation requirements and cannot be submitted. The generated [matrix](conversion-matrix.md) and [JSON report](conversion-matrix.json) are deployment snapshots, not promises about another server.

## Engines

Core requirements are listed in `requirements.txt`. Development tests use `requirements-dev.txt`. Optional dependencies are grouped in `requirements-3d.txt`, `requirements-scientific.txt` and `requirements-optional.txt`. No package installation is performed by application startup. Restart after changing dependencies.

For operators who choose to enable optional engines:

```sh
python -m pip install -r requirements-3d.txt
python -m pip install -r requirements-scientific.txt
python -m pip install -r requirements-optional.txt
```

Calibre supplies `ebook-convert`. Inkscape and, for PostScript inputs, Ghostscript supply vector conversion. FFmpeg and FFprobe supply media conversion and inspection. Install native engines using the operating system's supported distribution packages. A binary on PATH that fails its version probe stays unavailable. Some Python packages also need native libraries; an installed package with an import or basic operation failure stays unavailable.

## Ebooks

The sixteen specified EPUB-centered Calibre conversion paths have registered handlers, except EPUB-to-HTML is delivered as a ZIP of chapter HTML, images and styles using the native EPUB adapter. A ZIP avoids losing linked resources by returning only one HTML document. The native EPUB tools inspect metadata/manifest/spine, update title/creator/subject, extract the declared cover to JPEG and extract chapters/resources with `reading-order.json`.

EPUB operations validate the container, member paths, expanded size and package document. Metadata edits retain chapter and image bytes. Encrypted EPUB packages are rejected. Calibre determines compatibility for unprotected MOBI, AZW3, FB2, PDF, DOCX, TXT, HTML and RTF. Scanned PDFs require a separate OCR workflow. PDF reflow, typography, layout and unsupported target features can change; these conversions are not described as lossless. LIT, LRF, PDB and proprietary/DRM variants are not separately advertised.

Options: `title`, `authors`, `tags`; Calibre conversions may accept title, authors and language where listed. A cover must be explicitly declared in the EPUB package.

## Fonts

FontTools handles TTF/OTF/WOFF/WOFF2 containers, character maps, names, style, weight, table listing and glyph outlines. WOFF2 requires working Brotli support. WOFF/WOFF2-to-TTF requires TrueType outlines; the OTF target requires CFF outlines. A mismatched outline request fails clearly.

TTF-to-OTF and OTF-to-TTF support static monochrome outlines. Curve approximation and discarded hinting make these lossy conversions. Variable fonts, CFF2, color tables, SVG glyph tables and bitmap fonts are rejected for outline conversion. Compatible metadata and layout tables are retained. `max_error` is in font units, greater than zero and at most 100; the default is 1. Preview tools export actual glyph paths as SVG, using `text` when supplied. SVG Font and EOT conversion are not advertised.

## Vector graphics

SVG inputs reject unsafe XML declarations, scripts, event handlers, animations, foreign/embedded content, CSS imports, escaped CSS, external references and base URL overrides. CairoSVG supplies SVG-to-PNG/JPEG/WebP/PDF when it can render a real probe. Inkscape supplies registered EPS/PDF/PS/DXF/EMF/WMF paths when available; PostScript input also requires Ghostscript. Proprietary AI conversion is not advertised.

SVG optimization removes metadata and redundant non-text XML whitespace; it does not promise geometric simplification. Minification preserves text content. SVG-to-DXF exports lines, polylines, polygons, rectangles and circles as DXF R12; paths, text, rounded rectangles, transforms and clipping are rejected. Set `allow_style_loss` to acknowledge that CAD output omits SVG colors/fills/stroke styling. SVG Y coordinates are inverted for CAD orientation. Other vector engines may rasterize unsupported content or lose application-specific features.

## 3D models

Trimesh handles registered OBJ/STL/PLY/OFF/GLB/glTF paths, mesh statistics and bounds. glTF output embeds its resources. External glTF buffers/images and OBJ material library reads are rejected. Geometry-only DAE-to-GLB additionally requires pycollada; external DAE resources are rejected.

STL has no materials, textures or scene hierarchy. OBJ export may discard materials. Conversions are never labeled lossless. Mesh metadata counts the stored geometry; world-space bounds reflect the scene. PNG thumbnails/previews are orthographic mesh renders without original materials, textures, animation or lighting. They accept up to 100,000 triangles; `size` is constrained to 128–1024 pixels. FBX, 3DS and USDZ are not advertised.

## GIS

Native adapters handle supported GeoJSON/KML geometry, GPX waypoint and untimed track interchange, point CSV import/export, GIS metadata/CRS inspection and DMS/decimal coordinate formatting. Shapely supplies WKT and topology validation. Fiona/GDAL supplies Shapefile/GPKG paths. Shapefiles are uploaded/downloaded as ZIP packages with their component files; input must include a CRS definition. A multi-layer dataset requires `layer`.

These geometry adapters require WGS84 longitude/latitude and refuse non-WGS84 declarations. They never silently reproject. CSV uses `x_column` (default `longitude`), `y_column` (default `latitude`) and explicit `crs=EPSG:4326`. GPX rejects polygons and timed track points that would lose timestamps in this workflow. GeoJSON-to-WKT requires one geometry and explicit `allow_property_loss` when properties exist. Shapefile export rejects names that would be truncated to ten characters. GeoTIFF-to-TIFF uses raster blocks and preserves CRS, transform, dtype and bands through rasterio.

## Scientific data

Arrow supplies Parquet/Feather paths; NumPy supplies NPY/NPZ; SciPy supplies MAT; h5py, netCDF4 and Astropy supply dataset/header inspection. CSV preview and sampled column/type analysis use bounded records. Reports label the sample scope instead of inferring whole-file guarantees from a sample.

NPY/NPZ loading never enables pickle. Numeric CSV-to-NPY expects headerless numbers and writes float64. Array-to-CSV supports at most two dimensions, retains integer values without float conversion and uses sufficient precision for float64. Select `array` for multi-array NPZ or `variable` for MAT/NetCDF. MAT/NetCDF CSV export requires `allow_metadata_loss` because CSV cannot retain scientific attributes and dimension names. Masked NetCDF variables are rejected until a missing-data export policy is supplied. NetCDF JSON retains selected-variable dimensions, shape, dtype and attributes. JSON cannot preserve every binary scientific dtype exactly; retain the original dataset for archival use.

CSV-to-Parquet and Parquet exports process record batches. Other loaders that require a complete selected array/table run within worker memory limits. Inputs that exceed those limits fail rather than exhausting the web process. GRIB conversion and unrestricted multidimensional interchange are not advertised.

## Subtitles

SRT/VTT/SBV/ASS/SSA and explicit-paragraph TTML paths preserve supported cue timing and Unicode text. ASS-to-SRT discards styling. WebVTT regions/styles, inherited TTML timing and timed TTML spans are rejected. ASS has centisecond precision: nonrepresentable SRT milliseconds require `allow_timing_rounding`. Subtitle validators report actual cue counts, timing and overlaps. STL subtitle conversion is not advertised.

Options: `offset_ms`, `encoding`, `target_encoding`, `allow_timing_rounding`. Timing offsets clamp negative timestamps to zero. Encoding conversion uses strict errors and never silently replaces multilingual characters.

## Color and design

RGB channels use 0–255, alpha 0–1, HSL/HSV hue 0–360 and saturation/lightness/value 0–100. CMYK uses percentages. LAB uses L 0–100 and a/b −160–160. Channel inputs are JSON arrays; HEX inputs use #RGB/#RGBA/#RRGGBB/#RRGGBBAA. CSS input accepts the syntax implemented by Pillow's ImageColor parser.

Conversions assume sRGB IEC 61966-2-1 and CIELAB D65 with the 2-degree observer. Out-of-gamut LAB-to-RGB results report clipping. CMYK is an arithmetic, unprofiled approximation suitable for comparison, not a press ICC workflow. Alpha is reported separately and retained in HEX output. Contrast requires opaque foreground/background colors and reports WCAG AA/AAA thresholds. Image palettes sample decoded pixels, composite transparency over white and disclose that no ICC conversion occurs. Palette/gradient generation uses actual input colors, `count` and `angle` where supported.

## Databases

Uploaded SQLite databases are read separately from the application job database. SQL-to-SQLite executes only a restricted SQLite-compatible table/index/insert subset in a new worker database. Attach/detach, pragmas, extensions, triggers, virtual tables and views in uploaded dumps are denied. Uploaded SQL is never executed against the job store.

CSV imports preserve quoted column names as TEXT. JSON imports preserve primitive values and NULL; nested values become explicit JSON strings. SQL and JSON exports stream records; table CSV and Parquet export support `table`. Parquet import/export supports primitive types; nested/timestamp/decimal types and incompatible mixed SQLite column types fail instead of silently changing types. XLSX import stores formulas as text. XLSX export protects against spreadsheet formula injection, which can alter the representation of leading formula characters. CSV has no intrinsic type or NULL distinction; use SQL/Parquet when that distinction is required.

## Email, contacts and calendars

EML text export decodes actual MIME text bodies; HTML-only bodies become inert text. EML/MBOX conversion does not log message bodies. MBOX-to-EML returns a ZIP of individual messages. vCard JSON/CSV retain repeated fields and parameterized property names. Contact import requires an `FN` field.

ICS JSON uses a component tree with ordered property pairs, preserving repeated properties, `TZID` parameters, VTIMEZONE and nested alarms. Calendar CSV carries `_calendar` and `_children` JSON fields to preserve that context through a round trip. JSON-to-ICS expects the component-tree schema produced by ICS-to-JSON. A simple CSV import requires `DTSTART`; missing UID values are generated. Character encoding is UTF-8; folded output lines respect UTF-8 byte boundaries.

## Images, game assets and media

Image input/output capabilities come from installed Pillow codecs. TGA/DDS/BMP texture paths share the existing image engine. Formats such as HEIC/HEIF/JXL require an installed decoder/plugin; unsupported codecs are not enabled. PSD/XCF, when decodable, provide flattened preview/export only. Layers, mipmaps and proprietary asset metadata are not promised. Transparent images require an explicit background before conversion to JPEG/BMP.

FFmpeg supplies WAV/OGG/FLAC paths and existing media conversions. OGG/Vorbis encoding is lossy. FFprobe metadata comes from actual streams and reports codecs, containers, dimensions, duration, bitrate and frame rate. A broken native engine remains unavailable even if its executable exists.

## Developer tools

Source files are treated as data. HTML-to-Markdown handles basic headings/lists/links/emphasis and omits executable content. HTML/Markdown-to-PDF exports text content, not browser CSS layout or images; ReportLab's available font coverage applies. JSON-to-TypeScript derives types from actual values and accepts `name`. XML uses safe parsing; mixed-content XML is refused by the formatter when indentation could change semantics. CSS formatting uses tinycss2; JavaScript uses rjsmin/jsbeautifier; SQL formatting uses sqlparse. Parser-dependent tools are disabled when those packages are absent. No uploaded JavaScript, SQL source, Python, or other source code is executed by these tools.

## Lua source and data

The available registry operations are `lua-to-python`, `lua-to-javascript` and `lua-table-to-json`. They share one bounded lexer/parser and require no optional engines. Upload UTF-8 Lua source, optionally with a BOM. The inspector detects characteristic Lua tokens from content; ambiguous programs such as `print("Hello")` remain plain text and are also accepted. The filename alone never establishes Lua format. Binary Lua bytecode and obfuscated/packed scripts are unsupported.

Code translation supports scalar `nil`/boolean/number/string values, local declarations, plain variable assignments, simultaneous assignment, `if`/`elseif`/`else`, `while`, numeric inclusive `for`, `do` blocks, loop `break`, and top-level named functions with single-value returns. Recursion, local shadowing, captured-variable reads and missing/excess function arguments are handled. Function calls must refer to already-declared functions, `print`, or `math.abs`, `math.floor`, `math.ceil`, `math.sqrt`, `math.min`, `math.max`. Unknown functions are rejected even in branches that would not execute.

Arithmetic supports `+`, `-`, `*`, `/`, `//`, `%`, `^`, unary minus, comparisons, `not`, lazy operand-returning `and`/`or`, and `..` concatenation. Runtime helpers retain Lua truthiness: zero and empty strings are true. Names are renamed to avoid Python/JavaScript keyword collisions; comments are omitted. Python output targets Python 3.11+; JavaScript targets ES2020 with `console.log`. Generated source includes the required runtime helpers and needs no third-party libraries. Number-to-text formatting can differ between languages, particularly floating-point values; source comments and original variable names are not preserved.

This is explicitly a supported subset, not a general Lua transpiler. Tables in executable code, property/index/method access, modules/`require`, I/O/OS APIs, generic iterators/`pairs`/`ipairs`, repeat-until, goto, varargs, multiple returns, anonymous/nested/first-class functions, function reassignment/forward references, captured/global writes inside functions, bitwise operators, and Luau/Roblox APIs are rejected. Built-in print/math shadowing is unsupported. Values must be finite with absolute value at most 9,007,199,254,740,991; generated runtimes reject values outside that range, numeric-string arithmetic and zero-step loops. Large-integer/wraparound semantics are not supported. Invalid UTF-8 byte escapes are rejected; use literal Unicode or `\u{...}`. Preserve originals and review generated code before integrating it into another program.

Literal-table JSON export accepts `{...}` or `return {...}` only. Nested pure arrays and string-key objects, booleans, finite numbers and UTF-8 strings are supported. Empty tables become `[]`, because Lua does not distinguish empty arrays from objects. Mixed/numeric/boolean keys, duplicate keys, nil entries, calls, variables and computed expressions are rejected rather than evaluated or silently discarded.

Lua adapters enforce 1 MiB per file, 20,000 tokens and bounded syntax depth, in addition to the existing isolated-worker limits. No uploaded source or generated program runs on the server: the Python output is syntax-checked using `ast.parse`, and JSON is serialized from literal syntax. Runtime behavior tests execute only repository-owned, bounded fixtures. In this environment trusted Python fixtures are compared with Lua 5.4, and JavaScript fixtures run in V8; the native Node check skips if Node cannot start.

## Jobs, limits and batch API

Conversions and inspections run in separate subprocesses with their own working directories. Workers enforce CPU time, wall time, memory/allocation, file size and file descriptor limits. The supervisor monitors worker RSS/storage and kills the process group on timeout/cancellation. These are process resource boundaries, not a complete operating-system filesystem/network sandbox; production should additionally use unprivileged containers with restricted mounts/network and cgroup limits for entire process trees.

Independent batch jobs keep successful per-file outputs, stream progress into job status and package successful outputs into a ZIP. `/api/v1/jobs/{id}/items/{index}/result` downloads a completed item while other files are running. Failed files can be resubmitted from the browser. Cancellation terminates the active worker; already-completed item downloads remain until retention expiry. Aggregate result downloads retain the original delete-after-download behavior.

`options.per_file` maps zero-based file indices to option overrides. Each output format is validated against the actual converter/source pair. The browser offers per-file output overrides where multiple outputs exist. Combined operations such as PDF merge and archive creation retain their original multi-file semantics.

Configuration defaults: 250 MiB per upload, 20 files/batch, 16 queued/active jobs per web process, one concurrent worker per engine per web process, 900 seconds CPU/wall time, 1024 MiB worker memory, 512 MiB worker temporary storage and 2048 MiB aggregate upload/result storage. The queue/concurrency counters are process-local; run one application worker to enforce those counters globally for a small deployment. Use cgroups/volume quotas and a shared job queue before scaling to multiple instances. Cleanup removes expired uploads/results and abandoned worker workspaces.
