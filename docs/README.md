# Operations guide

## Configuration

`KAKAROT_DATA_DIR` stores the SQLite database and temporary upload/result folders. `KAKAROT_MAX_UPLOAD_BYTES` defaults to 250 MiB. `KAKAROT_RETENTION_SECONDS` defaults to 3600. `KAKAROT_WORKERS` controls the in-process worker pool. A single instance can use SQLite; deployments with multiple workers should use a shared queue and storage adapter before exposing the service publicly.

## Conversion engines

Pillow handles raster images. pypdf handles PDF page and metadata operations. python-docx handles basic DOCX text conversion. CSV, TSV and JSON use Python's standard library. LibreOffice is required for high-fidelity office format conversion and FFmpeg is required for audio/video conversion. Availability is reported by `/api/v1/tools`.

## Production

Run behind HTTPS with a reverse proxy that limits request bodies and sets the public host. Mount a private volume for `KAKAROT_DATA_DIR`. Use a non-development secret, a dedicated OS user, a process supervisor, and a cleanup schedule. Keep optional conversion binaries patched. Do not mount application source directories read-write into a worker container.

## API lifecycle

Submit `multipart/form-data` to `/api/v1/convert` with one or more `files`, an `operation`, and a JSON `options` field. The response includes a random `job_id`. Poll `/api/v1/jobs/{job_id}` and download a completed result from `/api/v1/jobs/{job_id}/result`. Delete queued or processing jobs with `DELETE /api/v1/jobs/{job_id}`.
