# Operations guide

## Configuration

`KAKAROT_DATA_DIR` stores the SQLite database and temporary upload/result folders. `KAKAROT_MAX_UPLOAD_BYTES` defaults to 250 MiB. `KAKAROT_RETENTION_SECONDS` defaults to 3600. `KAKAROT_WORKERS` controls the in-process worker pool. A single instance can use SQLite; deployments with multiple workers should use a shared queue and storage adapter before exposing the service publicly.

## Conversion engines

Pillow handles raster images. pypdf handles PDF page and metadata operations. python-docx handles basic DOCX text conversion. CSV, TSV and JSON use Python's standard library. LibreOffice is required for high-fidelity office format conversion and FFmpeg is required for audio/video conversion. Install `requirements-3d.txt` for common mesh conversions using trimesh, and `requirements-scientific.txt` for the optional NumPy, Parquet, Feather, MAT, HDF5, NetCDF and FITS handlers. Availability is reported by `/api/v1/tools` and `/api/v1/capabilities`.

## Production

Run behind HTTPS with a reverse proxy that limits request bodies and sets the public host. Mount a private volume for `KAKAROT_DATA_DIR`. Use a non-development secret, a dedicated OS user, a process supervisor, and a cleanup schedule. Keep optional conversion binaries patched. Do not mount application source directories read-write into a worker container.

## API access and limits

The `/api` page provides the endpoint reference, upload and option schemas, job lifecycle, partial batch downloads, error handling and rate limits. The same guide is available as [API documentation](api.md), with a machine-readable specification at `/api/v1/openapi.json`. All `/api/` requests share a limit of 10 per IP in a sliding 60-second window. This includes GET, POST, DELETE, polling and downloads. Invalid requests count. IP-limit HTTP `429` responses include `Retry-After` (queue saturation also returns `429`, without that header); API responses include `RateLimit-Limit`, `RateLimit-Remaining` and `RateLimit-Reset`. Do not poll faster than the remaining budget permits. The browser respects these headers automatically. See [API details](api.md).

The connection IP is authoritative by default. `KAKAROT_TRUSTED_PROXY_HOPS=0` ignores arbitrary `X-Forwarded-For` values. Set an exact trusted proxy hop count only behind a controlled proxy chain that sanitizes forwarding headers and prevents direct access to the application. The in-memory limiter holds at most 10,000 active client buckets, expires inactive buckets, and denies new addresses when capacity is full. Limits are process-local and reset on restart; use one web process as in the shipped container, or enforce an equivalent shared limit at a trusted gateway for a multi-process deployment.

## API lifecycle

Submit `multipart/form-data` to `/api/v1/convert` with one or more `files`, an `operation`, and a JSON `options` field. The response includes a random `job_id`. Poll `/api/v1/jobs/{job_id}` and download a completed result from `/api/v1/jobs/{job_id}/result`. Delete queued or processing jobs with `DELETE /api/v1/jobs/{job_id}`.

## Extended workers and capabilities

Read [conversion capabilities](conversion-capabilities.md) for input schemas, lossy features, optional engines and batch options. Set `KAKAROT_JOB_TIMEOUT_SECONDS`, `KAKAROT_WORKER_MEMORY_MB`, `KAKAROT_WORKER_STORAGE_MB`, `KAKAROT_TEMP_TOTAL_MB`, `KAKAROT_ENGINE_CONCURRENCY` and `KAKAROT_MAX_QUEUED_JOBS` to control resource use. Defaults are in `.env.example`. Linux/Android workers require POSIX resource/process-group support and `/proc` for RSS monitoring.

Use one Gunicorn worker when relying on the process-local concurrency/queue limits. The shipped container uses one web process with threads. Do not expose the data volume publicly. Resource limits do not replace an operating-system sandbox; restrict worker network access and mounts and apply cgroup memory/CPU/process limits in production.

Generate the runtime report with `python scripts/generate_conversion_matrix.py`. Test optional engines in the target deployment rather than copying another environment’s available status.

## Regression tests

The original API assertions remain in `tests/test_api.py`. Its polling helper now allows 30 seconds instead of 1.5 seconds because each asynchronous job starts an isolated Python process; startup on Android shared storage can exceed the historical polling window. This changes the test wait, not the API job contract. The generated test summary records skips separately from successful conversions.

The conversion regression tests use a larger test-only request budget so their rapid job polling measures converter behavior. `tests/test_rate_limit.py` restores the production limit of 10 and verifies actual request handling, timing, IP separation, concurrency, forwarded-header behavior and a conversion download after budget recovery.
