def api_specification(operations, max_files, max_upload_bytes, retention_seconds):
    def reference(name):
        return {'$ref': f'#/components/schemas/{name}'}

    def array(items):
        return {'type': 'array', 'items': items}

    def object_schema(properties, required=None):
        return {'type': 'object', 'properties': properties, 'required': required or list(properties)}

    text = {'type': 'string'}
    integer = {'type': 'integer'}
    strings = array(text)
    status = {'type': 'string', 'enum': ['queued', 'processing', 'completed', 'failed', 'cancelled']}
    nullable_text = {'type': ['string', 'null']}
    rate_headers = {
        'RateLimit-Limit': {'description': 'Maximum requests per sliding window.', 'schema': {'type': 'integer', 'const': 10}},
        'RateLimit-Remaining': {'description': 'Remaining requests shared by all clients on this IP.', 'schema': {'type': 'integer', 'minimum': 0}},
        'RateLimit-Reset': {'description': 'Seconds until the oldest counted request expires; not a Unix timestamp.', 'schema': {'type': 'integer', 'minimum': 1}},
        'RateLimit-Policy': {'description': 'Sliding window policy.', 'schema': {'type': 'string', 'const': '10;w=60'}}
    }

    def json_response(description, schema, example=None):
        media = {'schema': schema}
        if example is not None:
            media['example'] = example
        return {'description': description, 'headers': dict(rate_headers), 'content': {'application/json': media}}

    error_messages = {
        '400': 'Invalid fields, unsupported operation or content mismatch.',
        '404': 'Job not found.',
        '409': 'Result or batch item is not ready.',
        '410': 'Job or result expired, or aggregate result already downloaded.',
        '413': 'Request/file size or storage quota exceeded.',
        '429': 'IP budget exhausted, or conversion queue full. Retry-After is present only for the IP limiter.',
        '500': 'Unexpected server failure.'
    }
    errors = {code: json_response(message, reference('Error')) for code, message in error_messages.items()}
    errors['429']['headers']['Retry-After'] = {
        'description': 'Seconds to wait after an IP-limit rejection. Absent on queue saturation.',
        'schema': {'type': 'integer', 'minimum': 1}
    }

    def responses(success_code, success, failure_codes=()):
        return {str(success_code): success, **{code: errors[code] for code in set(failure_codes) | {'429', '500'}}}

    def multipart(properties, required):
        return {'required': True, 'content': {'multipart/form-data': {'schema': object_schema(properties, required)}}}

    job_parameter = {'name': 'job_id', 'in': 'path', 'required': True, 'description': 'Private job ID returned by conversion submission.', 'schema': text}
    attachment = {
        'description': 'Result attachment. Aggregate results are removed when the download response closes; batch item downloads remain until cleanup.',
        'headers': {**rate_headers, 'Content-Disposition': {'description': 'Attachment filename.', 'schema': text}},
        'content': {'*/*': {'schema': {'type': 'string', 'format': 'binary'}}}
    }
    binary = {'type': 'string', 'format': 'binary'}
    files = {**array(binary), 'minItems': 1, 'maxItems': max_files, 'description': 'Repeat this multipart field for multiple files. File IDs and remote URLs are not accepted.'}
    tool_fields = {
        'id': text, 'name': text, 'category': text, 'description': text,
        'operation': text, 'inputs': strings, 'outputs': strings,
        'available': {'type': 'boolean'}, 'status': {'type': 'string', 'enum': ['available', 'unavailable']},
        'options': strings, 'required_dependencies': strings, 'missing_dependencies': strings,
        'engine': text, 'processing_mode': text, 'documentation': text,
        'max_recommended_input_mb': {'type': 'number'},
        'supported_pairs': {'type': 'object', 'additionalProperties': strings}
    }
    converter_fields = {key: value for key, value in tool_fields.items() if key not in ('operation', 'inputs', 'outputs', 'supported_pairs')}
    converter_fields.update({'input_formats': strings, 'output_formats': strings})
    schemas = {
        'Error': object_schema({'error': object_schema({
            'code': {'type': 'string', 'enum': ['invalid_request', 'rate_limit_exceeded']},
            'message': text
        })}),
        'Tool': object_schema(tool_fields),
        'Converter': object_schema(converter_fields),
        'Tools': object_schema({'tools': array(reference('Tool'))}),
        'ConversionOptions': {
            'type': 'object', 'additionalProperties': True,
            'description': 'Operation-specific object, serialized to JSON text in the multipart options field. Reserved keys beginning with _ are not accepted as user settings.',
            'properties': {
                'output_format': {'type': 'string', 'description': 'Use a target from the detected input format’s supported_pairs entry.'},
                'per_file': {'type': 'object', 'description': 'Zero-based upload indices mapped to supported option overrides.', 'patternProperties': {'^[0-9]+$': {'type': 'object'}}, 'additionalProperties': False}
            },
            'examples': [{'output_format': 'webp', 'quality': 82}, {'output_format': 'webp', 'per_file': {'1': {'output_format': 'png'}}}]
        },
        'BatchItem': object_schema({
            'index': {'type': 'integer', 'minimum': 0}, 'name': text,
            'status': {'type': 'string', 'enum': ['completed', 'failed']},
            'result_name': text, 'error': text
        }, ['index', 'name', 'status']),
        'Job': object_schema({
            'id': text, 'status': status, 'operation': text,
            'progress': {'type': 'integer', 'minimum': 0, 'maximum': 100},
            'result_name': nullable_text, 'error': nullable_text,
            'batch_results': array(reference('BatchItem')),
            **{key: {'type': 'number', 'description': 'Unix timestamp in seconds.'} for key in ('created', 'updated', 'expires')}
        }),
        'Inspection': object_schema({
            'name': text, 'size': {'type': 'integer', 'minimum': 0}, 'format': text,
            'mime': text, 'signature': text, 'metadata': {'type': 'object', 'additionalProperties': True},
            'conversions': array(object_schema({key: tool_fields[key] for key in ('id', 'operation', 'name', 'category', 'description', 'outputs', 'options')}))
        }),
        'ResumableUpload': object_schema({
            'id': text, 'name': text, 'size': integer, 'offset': integer,
            'expires': {'type': 'number'}, 'job_id': nullable_text,
            'chunk_bytes': integer, 'complete': {'type': 'boolean'},
            'chunks': array(object_schema({'offset': integer, 'size': integer, 'sha256': text}))
        }),
        'ImageComparison': object_schema({label: object_schema({
            'width': integer, 'height': integer, 'frames': integer, 'format': text,
            'size': integer, 'preview_width': integer, 'preview_height': integer,
            'image': {'type': 'string', 'description': 'Lossless PNG data URL, at most 1024 pixels on each axis. First frame only; metadata is omitted except the color profile.'}
        }) for label in ('before', 'after')}),
        'Upload': object_schema({'files': array(object_schema({
            'id': text, 'name': text, 'size': integer, 'signature': text, 'mime': text
        }))})
    }
    paths = {
        '/api/v1/health': {'get': {
            'operationId': 'getHealth', 'tags': ['Service'], 'summary': 'Check service health',
            'responses': responses(200, json_response('Service information; does not probe every engine.', object_schema({'status': text, 'service': text, 'version': text})))
        }},
        '/api/v1/version': {'get': {
            'operationId': 'getVersion', 'tags': ['Service'], 'summary': 'Read application and API versions',
            'responses': responses(200, json_response('Version information.', object_schema({'name': text, 'version': text, 'api_version': text})))
        }},
        '/api/v1/tools': {'get': {
            'operationId': 'listTools', 'tags': ['Discovery'], 'summary': 'List registered tools and availability',
            'description': 'Includes disabled tools for API compatibility. Submit only available operations. supported_pairs is authoritative for each input/output pair.',
            'responses': responses(200, json_response('Full tool inventory.', reference('Tools')))
        }},
        '/api/v1/formats': {'get': {
            'operationId': 'listFormats', 'tags': ['Discovery'], 'summary': 'Read the tool inventory with format pairs',
            'description': 'Alias of the tools payload; includes unavailable entries.',
            'responses': responses(200, json_response('Full tool inventory.', reference('Tools')))
        }},
        '/api/v1/conversions': {'get': {
            'operationId': 'findConversions', 'tags': ['Discovery'], 'summary': 'Search the extended registry',
            'description': 'Filters affect converters only. The tools array remains the full inventory. Extended operation identifiers use extended: followed by the converter ID.',
            'parameters': [
                {'name': name, 'in': 'query', 'required': False, 'schema': text, 'description': description}
                for name, description in (
                    ('q', 'Case-insensitive search in converter name and ID.'),
                    ('input', 'Exact lowercase input format, for example srt.'),
                    ('output', 'Exact lowercase output format, for example vtt.'),
                    ('available', 'The literal string true excludes disabled converters; other values leave them included.')
                )
            ],
            'responses': responses(200, json_response('Filtered converters and unfiltered tools.', object_schema({'converters': array(reference('Converter')), 'tools': array(reference('Tool'))})))
        }},
        '/api/v1/capabilities': {'get': {
            'operationId': 'getCapabilities', 'tags': ['Discovery'], 'summary': 'Read engine capabilities and worker limits',
            'responses': responses(200, json_response('Runtime extended registry and resource limits.', object_schema({
                'converters': array(reference('Converter')),
                'resource_limits': object_schema({'memory_bytes': integer, 'temporary_bytes': integer, 'engine_concurrency': integer, 'isolated_workers': {'type': 'boolean'}})
            })))
        }},
        '/api/v1/openapi.json': {'get': {
            'operationId': 'getOpenApi', 'tags': ['Service'], 'summary': 'Read this OpenAPI specification',
            'responses': responses(200, json_response('OpenAPI 3.1 document generated with currently available operation identifiers.', {'type': 'object', 'additionalProperties': True}))
        }},
        '/api/v1/inspect': {'post': {
            'operationId': 'inspectFile', 'tags': ['Files'], 'summary': 'Detect a file and recommend compatible operations',
            'description': 'Inspects actual content. Metadata varies by format. The upload is removed after inspection; send the file again to convert it.',
            'requestBody': multipart({'file': binary}, ['file']),
            'responses': responses(200, json_response('Detected file information and compatible available tools.', reference('Inspection')), ['400', '413'])
        }},
        '/api/v1/files/upload': {'post': {
            'operationId': 'uploadFiles', 'tags': ['Files'], 'summary': 'Store files and return basic metadata (legacy)',
            'description': 'Does not create a job. Returned IDs cannot be submitted to convert. MIME is filename-derived and signature detection is basic. Prefer inspect for content detection and direct convert uploads.',
            'requestBody': multipart({'files': files}, ['files']),
            'responses': responses(200, json_response('Stored upload metadata; files remain until cleanup.', reference('Upload')), ['400', '413'])
        }},
        '/api/v1/convert': {'post': {
            'operationId': 'createConversion', 'tags': ['Jobs'], 'summary': 'Submit one operation as an asynchronous job',
            'description': 'Send multipart files, or application/json with completed upload_ids, operation and an options object. The same ordered upload IDs and exact settings return the original job on retry. Reusing IDs with changed settings returns 409. Direct multipart submissions are not idempotent.',
            'requestBody': multipart({
                'files': files,
                'operation': {'type': 'string', 'enum': sorted(operations), 'description': 'Available registry operation identifier.'},
                'options': {'type': 'string', 'default': '{}', 'description': 'JSON-serialized ConversionOptions object. See the ConversionOptions schema and registry documentation.', 'example': '{"output_format":"webp","quality":82}'}
            }, ['files', 'operation']),
            'responses': responses(202, json_response('Accepted, or the original job on resumable-submission replay. Use job_id to poll sparingly.', object_schema({'job_id': text, 'status': status}), {'job_id': 'YOUR_JOB_ID', 'status': 'queued'}), ['400', '404', '409', '410', '413'])
        }},
        '/api/v1/jobs/{job_id}': {
            'get': {
                'operationId': 'getJob', 'tags': ['Jobs'], 'summary': 'Read job status and per-file outcomes',
                'description': 'A completed independent batch can contain failed items. Read batch_results. Failed conversions return HTTP 200 with status failed. Poll within the shared IP budget.',
                'parameters': [job_parameter],
                'responses': responses(200, json_response('Job state. Timestamps are Unix seconds.', reference('Job')), ['404', '410'])
            },
            'delete': {
                'operationId': 'cancelJob', 'tags': ['Jobs'], 'summary': 'Cancel a queued or processing job',
                'description': 'Finished jobs keep their state. Returns status only. Completed batch items remain available until cleanup. Conversion execution cannot resume; interrupted uploads use the separate upload endpoints.',
                'parameters': [job_parameter],
                'responses': responses(200, json_response('Current status after cancellation attempt.', object_schema({'status': status})), ['404'])
            }
        },
        '/api/v1/jobs/{job_id}/result': {'get': {
            'operationId': 'downloadResult', 'tags': ['Jobs'], 'summary': 'Download the aggregate result',
            'description': 'Requires a completed job. The output is removed when the response closes. Store the file locally; another attempt may return 410. IP-limit rejection does not remove it. Content-Type depends on the output format.',
            'parameters': [job_parameter],
            'responses': responses(200, attachment, ['404', '409', '410'])
        }},
        '/api/v1/jobs/{job_id}/items/{index}/result': {'get': {
            'operationId': 'downloadBatchItem', 'tags': ['Jobs'], 'summary': 'Download a completed batch item',
            'description': 'Available during processing and after completion/cancellation when the item succeeded. Item downloads remain until cleanup. Content-Type depends on the output format.',
            'parameters': [job_parameter, {'name': 'index', 'in': 'path', 'required': True, 'description': 'Zero-based index from batch_results.', 'schema': {'type': 'integer', 'minimum': 0}}],
            'responses': responses(200, attachment, ['404', '409', '410'])
        }}
    }
    paths['/api/v1/convert']['post']['requestBody']['content']['application/json'] = {'schema': object_schema({
        'upload_ids': {**strings, 'minItems': 1, 'maxItems': max_files, 'uniqueItems': True},
        'operation': {'type': 'string', 'enum': sorted(operations)},
        'options': reference('ConversionOptions')
    }, ['upload_ids', 'operation'])}
    upload_parameter = {'name': 'upload_id', 'in': 'path', 'required': True, 'description': 'Private resumable upload token. Keep it secret like a job ID.', 'schema': text}
    paths['/api/v1/uploads'] = {'post': {
        'operationId': 'beginUpload', 'tags': ['Files'], 'summary': 'Begin a resumable upload',
        'description': 'Reserves temporary storage up to the file size limit. Expires after the configured retention period from creation; chunks do not extend it.',
        'requestBody': {'required': True, 'content': {'application/json': {'schema': object_schema({'name': text, 'size': {'type': 'integer', 'minimum': 0, 'maximum': max_upload_bytes}})}}},
        'responses': responses(201, json_response('Upload token, confirmed offset, chunk limit and expiry.', reference('ResumableUpload')), ['400', '413'])
    }}
    paths['/api/v1/uploads/{upload_id}'] = {
        'get': {
            'operationId': 'getUpload', 'tags': ['Files'], 'summary': 'Read the confirmed offset and chunk checksums',
            'parameters': [upload_parameter],
            'responses': responses(200, json_response('Verify local bytes against these checksums before resuming.', reference('ResumableUpload')), ['404', '410'])
        },
        'patch': {
            'operationId': 'appendUpload', 'tags': ['Files'], 'summary': 'Append one verified chunk',
            'description': 'At most 32 MiB. Confirmed chunks are committed atomically with their offsets. An exact replay is accepted; conflicting or out-of-order bytes return 409. Every chunk counts toward the IP request limit.',
            'parameters': [upload_parameter, {'name': 'Upload-Offset', 'in': 'header', 'required': True, 'schema': {'type': 'integer', 'minimum': 0}}, {'name': 'Upload-Checksum', 'in': 'header', 'required': True, 'description': 'Lowercase hexadecimal SHA-256 of this chunk.', 'schema': {'type': 'string', 'pattern': '^[a-f0-9]{64}$'}}],
            'requestBody': {'required': True, 'content': {'application/octet-stream': {'schema': binary}}},
            'responses': responses(200, json_response('Updated confirmed offset.', reference('ResumableUpload')), ['400', '404', '409', '410', '413'])
        },
        'delete': {
            'operationId': 'discardUpload', 'tags': ['Files'], 'summary': 'Delete an unfinished or unsubmitted upload',
            'parameters': [upload_parameter],
            'responses': responses(200, json_response('Upload deleted.', object_schema({'status': {'type': 'string', 'const': 'deleted'}})), ['404', '409', '410'])
        }
    }
    paths['/api/v1/uploads/{upload_id}/inspect'] = {'post': {
        'operationId': 'inspectUpload', 'tags': ['Files'], 'summary': 'Inspect a completed staged upload without sending it again',
        'parameters': [upload_parameter],
        'responses': responses(200, json_response('Content detection and compatible conversions. File stays staged until submission, deletion or expiry.', reference('Inspection')), ['400', '404', '409', '410'])
    }}
    paths['/api/v1/jobs/{job_id}/preview'] = {'get': {
        'operationId': 'getImageComparison', 'tags': ['Jobs'], 'summary': 'Compare original and converted images',
        'description': 'Available for successful image_convert items, including batch items. Bounded previews are created in isolated workers. Returns actual file sizes and dimensions. Downloading the aggregate file does not consume previews; they expire with the job.',
        'parameters': [job_parameter, {'name': 'index', 'in': 'query', 'required': False, 'schema': {'type': 'integer', 'minimum': 0, 'default': 0}}],
        'responses': responses(200, json_response('Before and after PNG previews and actual file facts.', reference('ImageComparison')), ['400', '404', '409', '410'])
    }}
    return {
        'openapi': '3.1.0',
        'info': {
            'title': 'KAKAROT CONVERTER API', 'version': '1.0.0',
            'description': 'Content-detected inspection and asynchronous conversion. No API key is required. Keep job IDs private. All /api/ requests share 10 requests per sliding 60 seconds per IP, including polling, downloads and invalid requests. Follow Retry-After on IP-limit 429 responses. Counters are per web process and reset on restart.',
            'license': {'name': 'Apache 2.0', 'identifier': 'Apache-2.0'}
        },
        'servers': [{'url': '/'}], 'security': [],
        'externalDocs': {'description': 'API guide', 'url': '/docs/api.md'},
        'tags': [{'name': name} for name in ('Service', 'Discovery', 'Files', 'Jobs')],
        'x-rate-limit': {'requests': 10, 'window_seconds': 60, 'scope': 'client IP across all /api/ routes'},
        'x-file-limits': {'max_files': max_files, 'max_upload_bytes': max_upload_bytes, 'retention_seconds': retention_seconds},
        'paths': paths, 'components': {'schemas': schemas}
    }
