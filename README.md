# KAKAROT CONVERTER

KAKAROT CONVERTER is an open-source file conversion workspace for documents, images, data, archives and media. It runs on your own machine or server, accepts jobs without registration, and uses short-lived randomized temporary storage.

## Included now

- Responsive dark and light web interface with searchable tool directory
- Background jobs with queued, processing, completed, failed and cancelled states
- Pillow image conversion, resizing, rotation, GIF frame handling and metadata removal
- pypdf merge, split, extract, delete, reorder, rotate, unlock, metadata and text extraction
- Images to PDF, text and DOCX conversion, CSV/TSV/JSON conversion, ZIP creation and inspection
- SHA-256 and SHA-512 checksums and browser-friendly text utilities
- Optional LibreOffice document conversion and FFmpeg media conversion
- API health, formats, upload, conversion, job status, cancellation and download endpoints
- Upload size limits, random identifiers, safe names, MIME/signature inspection, security headers and cleanup

The `/api/v1/tools` endpoint is the source of truth for operations advertised by a deployment. Optional engines are marked unavailable when their executable is not installed.

## Local development

Python 3.11 or newer is recommended.

```sh
python -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
python run.py
```

Open `http://127.0.0.1:8000`. Change `PORT`, `KAKAROT_DATA_DIR`, `KAKAROT_MAX_UPLOAD_BYTES`, `KAKAROT_RETENTION_SECONDS`, `KAKAROT_WORKERS` and `KAKAROT_SECRET_KEY` through the environment.

## Docker

```sh
docker compose up --build
```

The image includes Python dependencies. FFmpeg and LibreOffice are optional integrations and can be added to a deployment image when those operations are needed.

## API example

```sh
curl -F files=@example.png -F operation=image_convert -F 'options={"output_format":"webp","quality":82}' http://127.0.0.1:8000/api/v1/convert
curl http://127.0.0.1:8000/api/v1/jobs/JOB_ID
curl -OJ http://127.0.0.1:8000/api/v1/jobs/JOB_ID/result
```

## Security

Uploaded filenames are reduced to safe basenames, files are written under randomized identifiers, archive creation uses basenames, subprocesses use argument arrays and timeouts, and user input never becomes a shell command. Put a TLS reverse proxy and rate limiting in front of a public deployment. The default development secret must be replaced before deployment.

## Testing

```sh
pytest -q
```

The integration tests exercise real image, PDF, text, spreadsheet and job lifecycle operations. Optional engines are tested only when their binaries are available.

## License

Apache License 2.0. See [LICENSE](LICENSE).
