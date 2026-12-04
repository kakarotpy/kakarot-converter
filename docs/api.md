# API documentation

The API runs on the application's origin under `/api/v1`. Examples use `http://127.0.0.1:8000`; replace it with your server address. No account or API key is required. Job IDs grant access to status, downloads and cancellation: keep them private. Cross-origin browser access is not configured; use the same origin or a server-side client.

The readable reference is at `/api`. Import `/api/v1/openapi.json` into an OpenAPI-compatible client for request and response schemas. Opening `/api` does not run a conversion.

## Quickstart

Inspect a file to obtain its content-detected format and compatible operations:

```sh
curl -F 'file=@source.png' \
  http://127.0.0.1:8000/api/v1/inspect
```

Submit the file directly with an `operation` returned by inspection. `options` is a JSON object encoded as a multipart text field, not a JSON request body.

```sh
curl -F 'files=@source.png' \
  -F 'operation=image_convert' \
  -F 'options={"output_format":"webp","quality":82}' \
  http://127.0.0.1:8000/api/v1/convert
```

Successful submission returns HTTP `202`:

```json
{"job_id":"YOUR_JOB_ID","status":"queued"}
```

Replace `YOUR_JOB_ID` with the returned value. Check status, then download only after `status` becomes `completed`:

```sh
curl http://127.0.0.1:8000/api/v1/jobs/YOUR_JOB_ID
curl -fOJ http://127.0.0.1:8000/api/v1/jobs/YOUR_JOB_ID/result
```

Honor rate-limit headers between requests. Do not put status requests in a tight loop. The aggregate result is deleted when its download response closes, or expires according to retention settings. Store the downloaded file; later requests can return `410`. A request rejected by the IP limiter does not consume the output.

## Endpoint reference

All paths below are relative to `/api/v1`.

| Method | Path | Response |
| --- | --- | --- |
| GET | `/health` | Service status, name and version |
| GET | `/version` | Application name, version and API version |
| GET | `/tools` | `tools` array with operation IDs, formats, options and availability |
| GET | `/formats` | Same `tools` payload as `/tools` |
| GET | `/conversions` | Filtered extended `converters` plus the full `tools` inventory |
| GET | `/capabilities` | Extended registry and worker resource limits |
| GET | `/openapi.json` | OpenAPI 3.1 specification |
| POST | `/inspect` | Detected format, MIME, signature, metadata and compatible conversions |
| POST | `/convert` | HTTP `202` with `job_id` and initial `status` |
| GET | `/jobs/{job_id}` | Job state, progress, timestamps and per-file outcomes |
| DELETE | `/jobs/{job_id}` | Current `status` after attempting cancellation |
| GET | `/jobs/{job_id}/result` | Aggregate result attachment |
| GET | `/jobs/{job_id}/items/{index}/result` | Completed batch item attachment |
| POST | `/uploads` | Start a resumable upload |
| GET / PATCH / DELETE | `/uploads/{upload_id}` | Read offset, append a verified chunk, or discard |
| POST | `/uploads/{upload_id}/inspect` | Inspect a completed staged file |
| GET | `/jobs/{job_id}/preview` | Actual image comparison and file facts |
| POST | `/files/upload` | Legacy upload metadata; does not create a job |

### Discovery

`GET /tools` returns both enabled and disabled entries for compatibility with existing API clients. Use entries with `available: true`. The public tools directory displays available tools automatically. Each tool exposes:

| Field | Meaning |
| --- | --- |
| `id`, `name`, `description`, `category` | Identity and display information |
| `operation` | Exact value to send in the conversion form |
| `inputs`, `outputs` | Lowercase format identifiers |
| `supported_pairs` | Input format to valid output format list; do not assume every input/output combination works |
| `available`, `status` | Runtime capability state |
| `options` | Registered option names; legacy option examples appear below |
| `required_dependencies`, `missing_dependencies`, `engine` | Runtime requirements |
| `max_recommended_input_mb` | Converter input-size ceiling in MiB |
| `processing_mode`, `documentation` | Execution mode and limitations reference |

`GET /conversions` accepts these optional, combined query parameters:

| Parameter | Example | Behavior |
| --- | --- | --- |
| `q` | `srt to vtt` | Case-insensitive search in converter name and ID |
| `input` | `srt` | Exact lowercase input-format match |
| `output` | `vtt` | Exact lowercase output-format match |
| `available` | `true` | Exclude disabled extended converters |

Filters apply to `converters` only. The accompanying `tools` array remains the full inventory. Extended converter entries use `input_formats` and `output_formats`; submit them as `operation=extended:ID`, or copy the corresponding tool's `operation`.

```sh
curl --get \
  --data-urlencode 'q=srt to vtt' \
  --data-urlencode 'input=srt' \
  --data-urlencode 'output=vtt' \
  --data-urlencode 'available=true' \
  http://127.0.0.1:8000/api/v1/conversions
```

`GET /capabilities` includes `converters` and `resource_limits`: `memory_bytes`, `temporary_bytes`, `engine_concurrency` and `isolated_workers`. Check the running server rather than another deployment's conversion matrix.

### Inspection

`POST /inspect` takes one multipart `file`. It returns `name`, `size` in bytes, `format`, `mime`, `signature`, `metadata` and `conversions`. Compatible conversions include `operation`, valid `outputs`, identity and registered options. Metadata varies by format and can report unavailable fields. Detection identifies content rather than trusting filenames; it does not guarantee a damaged file can be converted.

The inspected upload is removed after the request. Upload it again to `/convert`; inspection does not create a reusable file ID.

### Conversion submission

`POST /convert` accepts:

| Multipart field | Required | Meaning |
| --- | --- | --- |
| `files` | Yes | One file, or repeat the field for a batch |
| `operation` | Yes | An available tool's exact operation identifier |
| `options` | No | JSON object serialized as text; defaults to `{}` |

Legacy aliases `options_json` and `options.operation` are accepted; prefer the fields above. File IDs from `/files/upload` are not accepted in place of files. HTTP `202` means queued, not converted. Errors can appear later in job status.

Specify `output_format` explicitly. Other options depend on the operation:

| Operation | Example options |
| --- | --- |
| `image_convert` | `{"output_format":"webp","quality":82,"width":1200}` |
| `image_convert` with transparent input to JPEG | `{"output_format":"jpg","background":"#ffffff"}` |
| `pdf_merge` | `{"output_format":"pdf"}` with at least two PDFs |
| `text_transform` | `{"output_format":"txt","mode":"upper"}` |
| `hash` | `{"output_format":"txt","algorithm":"sha256"}` |
| `extended:lua-to-python` | `{"output_format":"py"}` for the [documented Lua subset](conversion-capabilities.md#lua-source-and-data) |
| `extended:lua-to-javascript` | `{"output_format":"js"}` for the same Lua subset |
| `extended:lua-table-to-json` | `{"output_format":"json"}` for literal tables only |
| `extended:srt-to-vtt` | `{"output_format":"vtt","offset_ms":500}` |

Registered options and [conversion limitations](conversion-capabilities.md) describe additional settings and feature-loss acknowledgements. Options cannot make an unavailable engine usable.

### Job status and cancellation

`GET /jobs/{job_id}` returns:

| Field | Meaning |
| --- | --- |
| `id`, `operation` | Job identity and submitted operation |
| `status` | `queued`, `processing`, `completed`, `failed` or `cancelled` |
| `progress` | Integer from 0 to 100; not an ETA |
| `result_name` | Aggregate filename, or `null` before a result is ready |
| `error` | Failure/cancellation message, otherwise `null` |
| `batch_results` | Per-file outcomes for independent batches, otherwise `[]` |
| `created`, `updated`, `expires` | Unix timestamps in seconds, possibly fractional |

A `completed` independent batch can contain failed items. Inspect `batch_results` before treating every input as successful. Items contain a zero-based `index`, sanitized original `name`, `status` and either `result_name` or `error`.

```sh
curl -X DELETE http://127.0.0.1:8000/api/v1/jobs/YOUR_JOB_ID
```

Cancellation affects queued or processing jobs and returns `{"status":"cancelled"}`. Finished jobs retain their existing state. Cancellation can race with completion; use the returned status. Completed batch items remain downloadable until cleanup, including after cancellation. There is no resume or server-side retry endpoint.

### Batches and partial results

Repeat `files` to run one operation on several inputs. `options.per_file` overrides supported settings by zero-based upload index. All files must be accepted by the operation.

```sh
curl -F 'files=@first.png' \
  -F 'files=@second.png' \
  -F 'operation=image_convert' \
  -F 'options={"output_format":"webp","per_file":{"1":{"output_format":"png"}}}' \
  http://127.0.0.1:8000/api/v1/convert
```

Independent batches return a ZIP of successful outputs. If some files fail, the ZIP includes `conversion-results.json`. If all inputs fail, the job is `failed`. PDF merge, images-to-PDF and ZIP/TAR creation combine inputs into one result instead.

Download a completed item while other files run, or after completion/cancellation:

```sh
curl -fOJ http://127.0.0.1:8000/api/v1/jobs/YOUR_JOB_ID/items/0/result
```

Item downloads remain available until retention cleanup. Retry failed inputs with a new `/convert` request containing their original files and settings; reindex `per_file` for the new upload order.

### Resumable uploads

The original multipart workflow remains supported. For large files, use staged uploads:

1. `POST /uploads` with `application/json` containing `{"name":"source.png","size":12345}`. HTTP `201` returns `id`, `name`, `size`, `offset`, `chunks`, `chunk_bytes`, `complete`, `expires` and `job_id`. The upload token is private. The server reserves storage for the declared size, enforces the per-file limit and caps unfinished sessions.
2. `PATCH /uploads/{upload_id}` with `Content-Type: application/octet-stream`, `Upload-Offset` (confirmed byte offset), `Upload-Checksum` (lowercase SHA-256 hexadecimal of this chunk) and raw bytes. Each chunk is 1 byte to 32 MiB; at most 1024 chunks per file. The response returns the new confirmed offset. An exact duplicate chunk is accepted without appending it twice. Conflicting, out-of-order or oversized chunks are rejected.
3. After a disconnect or restart, `GET /uploads/{upload_id}` returns the committed offset and each chunk's `offset`, `size` and `sha256`. Verify local bytes against those hashes before sending remaining bytes. The browser does this automatically when the same files are reselected. A pause lets an in-flight request finish; it does not discard committed bytes.
4. Once `complete` is true, `POST /uploads/{upload_id}/inspect` detects content without uploading it again. The file stays staged.
5. `POST /convert` with `application/json` containing `{"upload_ids":["UPLOAD_ID"],"operation":"image_convert","options":{"output_format":"webp"}}`. JSON options are an object, unlike the serialized multipart field. Batch IDs are ordered, unique and limited to the configured batch count. The same content validation and worker limits apply.

Repeating a staged conversion with the same ordered upload IDs and exact settings returns the original job, even after an ambiguous network failure. Changed settings or mixing files already used by different submissions returns `409`. Direct multipart requests remain non-idempotent. Legacy IDs from `/files/upload` are not resumable tokens.

`DELETE /uploads/{upload_id}` removes an unsubmitted upload. Submitted files belong to the job lifecycle and cannot be discarded through this route. Sessions expire after the configured retention period from creation, including across server restarts; sending chunks does not extend expiry. Expired tokens return `410` before periodic cleanup, then `404`. Keep tokens secret. Every chunk, status, inspection and deletion request counts toward the shared 10/minute/IP budget; honor its headers. Configure reverse proxies to accept at least 32 MiB request bodies for this workflow.

The browser enables this flow for batches containing a file of at least 8 MiB when Web Crypto is available on HTTPS or localhost. It stores tokens, hashed file identities and expiry locally, never file contents. It verifies committed chunks using bounded buffers, and keeps files and settings fixed during transfer.

### Image comparisons

`GET /jobs/{job_id}/preview?index=0` returns `before` and `after` for successful `image_convert` items. Each contains actual `format`, `width`, `height`, `frames`, `size` in bytes, rendered `preview_width` and `preview_height`, and `image` as a PNG data URL. `index` is the zero-based source index; it defaults to `0`.

Previews show the first frame, corrected for EXIF orientation, at most 1024 pixels on either axis. They omit source metadata except color profiles. They do not claim lossless conversion or replace full-resolution inspection. The PNGs are generated from actual files in isolated, bounded workers. Preview failures do not fail conversion; missing or unsupported comparisons return `409`. Expired jobs return `410`.

Loading a comparison never consumes the downloadable result. Preview data remains until job expiry/cleanup, including after the aggregate download. Responses use `Cache-Control: no-store`; the application does not save images to browser storage.

### Legacy upload route

`POST /files/upload` accepts repeated `files` and returns `{"files":[...]}` containing each file's `id`, `name`, `size`, `signature` and `mime`. It stores files until cleanup; it does not create a job or provide a staged conversion workflow. MIME here is filename-derived and signatures are basic. Use `/inspect` for content detection and `/convert` for direct submissions.

## Errors

Handled API errors use this JSON envelope:

```json
{"error":{"code":"invalid_request","message":"Attach at least one file"}}
```

| HTTP status | Meaning / action |
| --- | --- |
| `400` | Invalid fields, unsupported operation/output, content mismatch or inspection failure; correct the request |
| `404` | Unknown job ID |
| `409` | Aggregate result or batch item is not ready |
| `410` | Job/result expired or aggregate result already removed |
| `413` | Request/file size or storage quota exceeded |
| `429` with `Retry-After` | Shared IP budget exhausted; wait before retrying |
| `429` without `Retry-After` | Conversion queue full; back off until capacity is available |
| `500` | Unexpected server failure |

Except for IP limiting (`rate_limit_exceeded`), handled errors currently use `invalid_request`, including queue and server failures; branch on HTTP status. Unmatched routes, unsupported methods and proxy-generated errors can return non-JSON bodies. Conversion failure after acceptance appears as `status: "failed"` in an HTTP `200` status response.

## Rate limit

Every request under `/api/` consumes one shared IP budget: **10 requests in a sliding 60-second window**. Discovery, uploads, inspection, submissions, polling, downloads, cancellation and invalid requests count. Rejected requests do not extend the window. HTML pages such as `/api` and static documentation do not count.

| Header | Meaning |
| --- | --- |
| `RateLimit-Limit` | Maximum requests in the window: 10 |
| `RateLimit-Remaining` | Requests remaining after this attempt |
| `RateLimit-Reset` | Seconds until the oldest counted request expires; not a Unix timestamp |
| `RateLimit-Policy` | `10;w=60` |
| `Retry-After` | On IP-limit HTTP `429`: seconds to wait |

Wait for `Retry-After` and retry the same request after an IP-limit rejection. Rate-limited downloads do not delete results. Keep capacity for cancellation and downloads. The browser polls active jobs at seven-second intervals when capacity allows and reserves requests for user actions. Clients on the same public IP share capacity. Do not automatically replay a direct multipart conversion POST after a network failure: it may already have created a job, and direct multipart submissions have no idempotency-key support. Staged JSON submissions can safely replay the same upload IDs and settings.

## File limits and retention

Defaults: 250 MiB per file, 20 files per request and one hour retention from job creation. Converters can enforce smaller ceilings. Worker execution defaults to 900 seconds with bounded memory and temporary storage. Operators can change these settings; check deployment configuration, `/capabilities`, and each tool's size limit. Periodic cleanup means storage deletion can lag expiry. Aggregate downloads also remove outputs when their response closes.

## Proxy deployment

The connection IP is used by default. Arbitrary `X-Forwarded-For` values cannot create a fresh budget. Behind a controlled reverse-proxy chain, set `KAKAROT_TRUSTED_PROXY_HOPS` to its exact hop count, from 1 to 5. Default `0` trusts no proxies. The trusted chain must sanitize forwarding headers and prevent direct access to the application. Only client-IP forwarding is enabled by this setting.

The thread-safe limiter tracks at most 10,000 active IP buckets, removes expired buckets and denies new addresses when full. Counters are process-local and reset on restart. The supplied container runs one web process; multiple processes need a shared gateway limit to enforce one deployment-wide budget.
