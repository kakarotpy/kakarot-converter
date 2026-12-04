# KAKAROT CONVERTER

KAKAROT CONVERTER is an open-source, self-hostable file processing application. Its overview, conversion workspace, searchable tools directory, file inspector, API guide and documentation share a compact interface with responsive navigation and light/dark themes. Fonts and interface icons do not require external services. The overview links to dedicated pages. Conversion controls appear only at `/convert`, and public tool lists include only available tools without an availability selector. The workspace detects formats from file content, then offers only registered operations compatible with every selected file. The API repeats that validation before creating a job.

The runtime registry is the source of truth. It only enables an operation when its handler and required runtime dependencies are available. Query `/api/v1/conversions` for the full registry and legacy tools, or `/api/v1/capabilities` for the extended registry.

## Conversion workspace

- Image conversions offer before/after previews before downloading, including successful batch items. The previews are lossless PNG renderings of the actual input and output, bounded to 1024 pixels and the first frame. Dimensions, frame counts and byte sizes describe the actual files; a preview is not a full-resolution fidelity guarantee. Preview generation runs under the existing worker limits and never turns a successful conversion into a failure.
- On HTTPS or localhost with Web Crypto, selecting a file of at least 8 MiB enables resumable uploads for the whole batch. Files are sent in chunks up to 32 MiB with SHA-256 checksums. Pause/resume, network-failure recovery and reselecting the same files after a reload preserve confirmed chunks. The browser verifies previously uploaded bytes before resuming. Small files and browsers without Web Crypto retain the existing multipart workflow.
- Recent settings are opt-in, browser-local, limited to 20 conversions and expire after 30 days. History excludes filenames, content, passwords, free-text metadata and download/job/upload tokens. Reuse settings with compatible files, disable history or clear it. Pending resumable-upload tokens and hashed file identities are stored separately until submission, discard or expiry; original file bytes are never saved in browser storage.

## Implemented conversion groups

- Raster images supported by the installed Pillow codecs, including format inspection and conversion. Transparency is preserved where the target supports it; flattening to formats such as JPEG requires an explicit background color.
- PDF page operations, metadata, text extraction and image-to-PDF from the existing application.
- Fonts: TTF/OTF/WOFF/WOFF2 container conversion when the embedded outline type matches, plus real font names, outline, glyph count and character map inspection. Static TTF↔OTF outline conversion and actual SVG glyph previews are included; outline conversion discards hinting and may approximate curves.
- Subtitles: SRT, VTT, SBV and ASS/SSA paths listed in the runtime registry.
- GeoJSON/KML/GPX, point CSV, coordinate formatting, GIS/CRS inspection, optional Shapely WKT/validation, Fiona Shapefile/GPKG and rasterio GeoTIFF paths, without silent reprojection.
- Scientific data: CSV/JSON to Parquet, Parquet/Feather exports, NPY/NPZ and MAT numeric array paths, NetCDF variable exports, and metadata/schema inspection for FITS/HDF5/NetCDF/NPY/NPZ/CSV/JSON when their optional packages are installed.
- Database: SQLite, CSV, JSON, restricted SQLite SQL dumps and XLSX table import/export.
- Lua source: a documented Lua subset to Python 3 and ES2020 JavaScript, plus literal Lua tables to JSON. Unsupported Lua/Luau features fail explicitly; source is never executed during conversion.
- Developer text tools: JSON/YAML/XML, HTML/Markdown, URL and HTML entities, CSS formatting, line endings and encoding inspection.
- RGB/HEX/HSL/HSV/CMYK/LAB and alpha color conversion, CSS color parsing, contrast, image palettes and gradient generation, with documented sRGB/D65 assumptions.
- EML/MBOX, VCF/CSV/JSON and ICS/CSV/JSON conversions and inspection, retaining repeated contact properties and calendar timezone context.
- 3D meshes: OBJ, STL, PLY, OFF, GLB and glTF conversion through trimesh when installed, with actual vertex, face and bounds inspection. GLB/glTF external resource references and OBJ material-library reads are rejected to prevent access to files outside the upload.
- Native EPUB metadata editing, inspection, cover and chapter extraction; optional Calibre ebook conversion. SVG/CAD operations and optional vector/media integrations remain gated by runtime dependency checks.

The generated registry is the supported inventory. Geometry-only DAE imports and mesh PNG previews have optional adapters. FBX/3DS/USDZ, EOT/SVG Font interchange, GRIB, subtitle STL, DRM-protected ebooks and proprietary AI workflows are not advertised. Read [capabilities and limitations](docs/conversion-capabilities.md) before choosing a lossy export.

## Local development

Python 3.11 or newer is recommended.

```sh
python -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt -r requirements-dev.txt
python run.py
```

Open `http://127.0.0.1:8000`. Set `PORT`, `KAKAROT_DATA_DIR`, `KAKAROT_MAX_UPLOAD_BYTES`, `KAKAROT_RETENTION_SECONDS`, `KAKAROT_WORKERS` and `KAKAROT_SECRET_KEY` through the environment.

## Optional engines

Calibre provides registered ebook operations when `ebook-convert` and/or `ebook-meta` run successfully. CairoSVG enables safe SVG raster/PDF rendering. Inkscape enables registered vector format paths. FFmpeg and FFprobe are used only when their executables run successfully. Install these engines using the operating system's package manager or vendor instructions, then restart the application and check `/api/v1/capabilities`.

Install `requirements-3d.txt` to enable common mesh conversions and inspection. Those operations are detected independently; the core app and unrelated converters remain available without trimesh.

Install `requirements-scientific.txt` to enable optional Parquet, Feather, NumPy, MAT, HDF5, NetCDF and FITS operations. Each registry entry checks only the packages it uses. Numeric array exports are intentionally limited to one- and two-dimensional numeric data where stated; the original scientific metadata and dimensions are not silently claimed to be preserved by CSV.

The image engine supports codecs exposed by Pillow at runtime. PSD/XCF inputs are decoded as flattened previews when the installed codec supports them; layer preservation is not claimed.

## Docker

```sh
docker compose up --build
```

The base image installs Python dependencies. Optional native engines are not installed in the base image, so their operations remain unavailable until added to the deployment image.

## API

Open `/api` for the endpoint reference, multipart request examples, job states, batch downloads, error responses and rate limits. Read the [API guide](docs/api.md) or import `/api/v1/openapi.json` for request and response schemas. No API key is required. All `/api/` endpoints share **10 requests per sliding 60-second window per IP address**, including discovery, inspection, job submission, polling, cancellation and downloads. API responses include `RateLimit-Limit`, `RateLimit-Remaining` and `RateLimit-Reset` (seconds). Exhausted clients receive HTTP `429` with `Retry-After`; wait for that delay before retrying. Invalid API requests also consume the budget. HTML pages and static assets do not count.

The browser schedules requests against these headers, retries rate-limited requests, and reserves capacity during polling for cancellation and downloads. Large batches may pause during format detection to respect the limit. External clients must also pace polling and leave capacity for result downloads.

The limiter uses the connection IP by default and ignores untrusted forwarding headers. For a private instance behind a known proxy chain, set `KAKAROT_TRUSTED_PROXY_HOPS` to the exact number of trusted forwarding proxies; keep the default `0` when directly exposed. Restrict direct access to the application when trusting proxy headers. Counters are bounded, process-local and reset on restart; run one web process for a shared instance-wide budget. Read [the API guide](docs/api.md) for examples and deployment details.

Inspect a file before conversion:

```sh
curl -F file=@example.png http://127.0.0.1:8000/api/v1/inspect
```

Submit a job and retrieve its result:

```sh
curl -F files=@example.png -F operation=image_convert -F 'options={"output_format":"webp","quality":82}' http://127.0.0.1:8000/api/v1/convert
curl http://127.0.0.1:8000/api/v1/jobs/JOB_ID
curl -OJ http://127.0.0.1:8000/api/v1/jobs/JOB_ID/result
```

The API exposes `/api/v1/tools`, `/api/v1/formats`, `/api/v1/conversions`, `/api/v1/capabilities`, `/api/v1/health`, `/api/v1/version` and an OpenAPI document at `/api/v1/openapi.json`. Independent multi-file conversions return a ZIP with per-file outcomes; successful outputs remain available when another batch item fails. Results are removed after a successful download or at expiration.

## Security and limits

Uploads use randomized temporary names and configured size limits. File contents are checked against the selected operation before a job is accepted. ZIP/TAR extraction rejects traversal paths and links, and enforces member and expanded-size limits. SVG rendering rejects scripts, event handlers and external resource references. SQLite imports execute only in a new isolated database with restricted authorizer actions; uploaded SQL is never sent to the application's job database. Subprocess arguments are passed as arrays with timeouts. Set a non-development secret and use a dedicated unprivileged deployment account behind HTTPS.

The SQLite-backed queue remains local to the application. Conversion and inspection workers now run in isolated subprocesses with per-engine concurrency, CPU/memory/storage limits, timeouts and process-group cancellation. Queue/concurrency counters are per web process; use a single application worker for those global limits, and OS/container quotas for a production process tree. Authenticated per-user job ownership and a distributed queue are not implemented. See the [operations guide](docs/README.md).

## Tests

```sh
pytest -q
```

Tests execute real generated fixtures and content-detected dispatch for enabled registry operations, invalid/unsupported inputs, metadata preservation and isolation controls and the upload-to-download path. Tests for optional Calibre, Inkscape, CairoSVG and FFprobe integrations are skipped when their engines are unavailable. Run `python scripts/generate_conversion_matrix.py` in the target deployment environment to write a JSON and Markdown capability report from the live registry.

## License

Apache License 2.0. See [LICENSE](LICENSE).

## Part 2 extension

The conversion registry drives discovery, file inspection and the existing workspace. No library or system dependency was installed during this implementation. The repository includes optional dependency lists for operators; missing or broken engines stay disabled. See [the generated matrix](docs/conversion-matrix.md), [machine-readable capabilities](docs/conversion-matrix.json) and [conversion options](docs/conversion-capabilities.md).

Frontend behavior checks use only built-in JavaScript facilities: `node tests/frontend_behavior.js`. See [frontend notes](docs/frontend.md) for the design system and verification limits.
