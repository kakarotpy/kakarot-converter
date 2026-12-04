# API access

The application exposes its local conversion and inspection engines through `/api/v1`. No account or API key is required. The API has the same content validation, temporary storage and resource limits as the browser workspace.

Read `/api/v1/tools` to discover tool operations, input and output formats, options and availability. `/api/v1/conversions` supports `q`, `input`, `output` and `available=true` filters. `/api/v1/capabilities` reports engine dependencies and resource limits. `/api/v1/openapi.json` describes the request and response contract. The `/api` page displays examples using the current server address.

## Rate limit

Every request under `/api/` consumes the same IP budget: **10 requests in a sliding 60-second window**. This includes metadata endpoints, uploads, inspection, job submission, job status, downloads, cancellation, invalid requests and different browser sessions from the same IP. Requests rejected by the limiter do not extend the window. Pages such as `/api`, `/tools` and static assets do not consume it.

API responses include:

| Header | Meaning |
| --- | --- |
| `RateLimit-Limit` | Maximum requests in the window: 10 |
| `RateLimit-Remaining` | Requests remaining after this attempt |
| `RateLimit-Reset` | Seconds until the oldest counted request expires |
| `RateLimit-Policy` | `10;w=60` |
| `Retry-After` | Included on rate-limit HTTP 429 responses; seconds to wait |

On exhaustion, the API returns HTTP `429` and an error object with `code: "rate_limit_exceeded"`. Wait for `Retry-After`, then retry the same request. Remaining capacity can change if another client shares your public IP. Queue saturation can also return HTTP `429`, with a separate message and without the IP limiter's `Retry-After` header.

Pace status polling and keep capacity for cancellation and result downloads. The browser polls active jobs at seven-second intervals when capacity allows, pauses when the budget approaches its reserve, and retries rate-limited API requests. Larger file batches can pause between inspection requests. A rate-limited download does not delete its result; retry after the indicated delay, within the configured result retention period.

## Inspect, convert and download

Examples use the default development address. Substitute your deployment's origin.

```sh
curl http://127.0.0.1:8000/api/v1/tools
curl -F 'file=@source.png' http://127.0.0.1:8000/api/v1/inspect
curl -F 'files=@source.png' \
  -F 'operation=image_convert' \
  -F 'options={"output_format":"webp"}' \
  http://127.0.0.1:8000/api/v1/convert
```

The submission returns HTTP `202` and a `job_id`. Use that ID to read status and retrieve the result:

```sh
curl http://127.0.0.1:8000/api/v1/jobs/JOB_ID
curl -OJ http://127.0.0.1:8000/api/v1/jobs/JOB_ID/result
```

Completed jobs expose a result filename. Independent batch jobs return a ZIP with per-file outcomes, including failures. Download a successful batch item through `/api/v1/jobs/JOB_ID/items/INDEX/result`, using the item's index from the status response. Results remain subject to automatic cleanup and retention limits.

Cancel queued or processing jobs with:

```sh
curl -X DELETE http://127.0.0.1:8000/api/v1/jobs/JOB_ID
```

## Proxy deployment

The connection IP is used by default. Arbitrary `X-Forwarded-For` values cannot create a fresh budget. For a known, controlled reverse-proxy chain, set `KAKAROT_TRUSTED_PROXY_HOPS` to its exact hop count, from 1 to 5. The default `0` trusts no forwarding proxies. The trusted chain must sanitize forwarding headers, and the application must not be directly reachable around it. Only client-IP forwarding is enabled; host, scheme and port headers are not trusted by this setting.

The limiter is thread-safe and uses monotonic time. It tracks at most 10,000 active IP buckets, removes expired buckets and denies new addresses if that storage is full. Counters are process-local and reset on restart. The supplied container runs one web process; multiple web processes need a shared gateway limit to enforce one budget across the deployment.
