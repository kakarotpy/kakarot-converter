import json
import os
import shutil
import threading
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from flask import Flask, g, jsonify, request, send_file, send_from_directory
from werkzeug.exceptions import RequestEntityTooLarge, HTTPException
from werkzeug.middleware.proxy_fix import ProxyFix

from .config import MAX_BATCH_FILES, MAX_UPLOAD_BYTES, RETENTION_SECONDS, SECRET_KEY, TRUSTED_PROXY_HOPS
from .db import create_job, get_job, init_db, update_job
from .rate_limit import IPRateLimiter
from .storage import remove_expired, save_upload, new_id, result_path, safe_name, remove_job_results
from converters.engines import ConversionError, run_conversion
from converters.extended import detect_format, executable_available, inspect_metadata, public_registry
from converters.extended import ExtendedError
from .isolation import WorkerError, convert_isolated, inspect_isolated
from .isolation import compare_isolated
from . import uploads

ROOT = Path(__file__).resolve().parent.parent
app = Flask(__name__, static_folder=str(ROOT / 'frontend' / 'static'), static_url_path='/static')
app.config['MAX_CONTENT_LENGTH'] = MAX_UPLOAD_BYTES * MAX_BATCH_FILES
app.config['SECRET_KEY'] = SECRET_KEY
app.config['API_RATE_LIMIT'] = 10
if TRUSTED_PROXY_HOPS:
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=TRUSTED_PROXY_HOPS, x_proto=0, x_host=0, x_port=0, x_prefix=0)
executor = ThreadPoolExecutor(max_workers=int(os.environ.get('KAKAROT_WORKERS','2')))
queue_slots=threading.BoundedSemaphore(int(os.environ.get('KAKAROT_MAX_QUEUED_JOBS','16')))
api_limiter = IPRateLimiter()

TOOLS = [
 {'id':'image-convert','name':'Image converter','category':'Image tools','description':'Convert, resize, rotate and optimize common images.','operation':'image_convert','inputs':['png','jpg','jpeg','webp','gif','bmp','tiff','ico','avif'],'outputs':['png','jpg','webp','gif','bmp','tiff','ico','avif'],'available':True},
 {'id':'images-pdf','name':'Images to PDF','category':'PDF tools','description':'Combine images into a PDF while preserving their pixel content.','operation':'images_to_pdf','inputs':['png','jpg','jpeg','webp','tiff'],'outputs':['pdf'],'available':True},
 {'id':'pdf-merge','name':'Merge PDF','category':'PDF tools','description':'Join multiple PDF documents in their selected order.','operation':'pdf_merge','inputs':['pdf'],'outputs':['pdf'],'available':True},
 {'id':'pdf-pages','name':'PDF page tools','category':'PDF tools','description':'Extract, delete, reorder and rotate selected pages.','operation':'pdf_extract','inputs':['pdf'],'outputs':['pdf'],'available':True},
 {'id':'pdf-text','name':'PDF to text','category':'PDF tools','description':'Extract searchable text from a PDF.','operation':'pdf_text','inputs':['pdf'],'outputs':['txt'],'available':True},
 {'id':'pdf-metadata','name':'PDF metadata','category':'PDF tools','description':'Inspect or update document metadata.','operation':'pdf_metadata','inputs':['pdf'],'outputs':['json'],'available':True},
 {'id':'document-convert','name':'Document converter','category':'Document converters','description':'Convert text and DOCX files, with LibreOffice support for richer formats.','operation':'document_convert','inputs':['txt','docx','odt','rtf','html','md'],'outputs':['txt','docx','pdf','html','odt'],'available':True},
 {'id':'spreadsheet-convert','name':'Spreadsheet converter','category':'Spreadsheet tools','description':'Convert CSV, TSV, JSON and XLSX data.','operation':'spreadsheet_convert','inputs':['csv','tsv','json','xlsx'],'outputs':['csv','tsv','json','xlsx'],'available':True},
 {'id':'archive-create','name':'Create ZIP','category':'Archive tools','description':'Create a ZIP archive from uploaded files.','operation':'archive_create_zip','inputs':['any'],'outputs':['zip'],'available':True},
 {'id':'archive-create-tar','name':'Create TAR archive','category':'Archive tools','description':'Create a TAR archive from uploaded files.','operation':'archive_create_tar','inputs':['any'],'outputs':['tar'],'available':True},
 {'id':'archive-inspect','name':'Inspect archive','category':'Archive tools','description':'List archive paths and uncompressed sizes safely.','operation':'archive_inspect','inputs':['zip','tar'],'outputs':['json'],'available':True},
 {'id':'archive-extract','name':'Extract archive safely','category':'Archive tools','description':'Extract regular files into a safe ZIP download after path and size checks.','operation':'archive_extract','inputs':['zip','tar'],'outputs':['zip'],'available':True},
 {'id':'media-convert','name':'Audio and video converter','category':'Media tools','description':'Use an installed FFmpeg binary for media conversion.','operation':'media_convert','inputs':['mp3','wav','flac','ogg','opus','aac','m4a','mp4','mkv','mov','avi','webm','gif'],'outputs':['mp3','wav','flac','ogg','opus','mp4','mkv','mov','webm','gif'],'available':bool(shutil.which('ffmpeg'))},
 {'id':'text-tools','name':'Text utilities','category':'Text & data','description':'Transform case, sort lines, remove duplicates and minify JSON.','operation':'text_transform','inputs':['txt','json','csv','lua'],'outputs':['txt'],'available':True},
 {'id':'hash','name':'File checksum','category':'Text & data','description':'Calculate SHA-256 or SHA-512 for an uploaded file.','operation':'hash','inputs':['any'],'outputs':['txt'],'available':True}
]

for registered_tool in TOOLS:
    if registered_tool['operation'] == 'image_convert':
        from converters.engines import IMAGE_INPUTS, IMAGE_OUTPUTS
        registered_tool['inputs'] = sorted(IMAGE_INPUTS)
        registered_tool['outputs'] = sorted(IMAGE_OUTPUTS)

EXTENDED = public_registry()
for item in EXTENDED:
    TOOLS.append({'id':item['id'],'operation':'extended:'+item['id'],'name':item['name'],'category':item['category'],'description':item['description'],'inputs':item['input_formats'],'outputs':item['output_formats'],'available':item['available'],'missing_dependencies':item['missing_dependencies'],'required_dependencies':item['required_dependencies'],'options':item['options'],'max_recommended_input_mb':item['max_recommended_input_mb'],'processing_mode':item['processing_mode'],'engine':item['engine']})
for item in TOOLS:
    if item['operation']=='media_convert':
        item['available']=executable_available('ffmpeg')
        item['required_dependencies']=['ffmpeg']
        item['missing_dependencies']=[] if item['available'] else ['ffmpeg (must run successfully)']

from converters.catalog import enrich, outputs_for
enrich(TOOLS)

OPERATIONS = {tool['operation'] for tool in TOOLS if tool['available']}
TOOL_BY_OPERATION = {tool['operation']: tool for tool in TOOLS if tool['available']}

def json_error(message, status=400):
    return jsonify({'error': {'code': 'invalid_request', 'message': message}}), status

@app.before_request
def limit_api_access():
    if not request.path.startswith('/api/'):
        return None
    decision = api_limiter.check(request.remote_addr or 'unknown', app.config['API_RATE_LIMIT'])
    g.api_rate_decision = decision
    if not decision.allowed:
        response = jsonify({'error': {'code': 'rate_limit_exceeded', 'message': 'API limit reached: 10 requests per minute per IP address. Retry after the indicated delay.'}})
        response.status_code = 429
        response.headers['Retry-After'] = str(decision.reset)
        return response
    return None

def serialize_job(job):
    if not job: return None
    return {'id':job['id'],'status':job['status'],'operation':job['operation'],'progress':job['progress'],'result_name':job['result_name'],'error':job['error'],'batch_results':job['options'].get('_batch_results',[]),'created':job['created'],'updated':job['updated'],'expires':job['expires']}

def save_comparison(job_id, index, before, after):
    try:
        comparison = compare_isolated(before, after)
        encoded = json.dumps(comparison).encode('utf-8')
        from .storage import STORAGE_LOCK, TOTAL_STORAGE_BYTES, storage_usage
        with STORAGE_LOCK:
            if storage_usage() + len(encoded) <= TOTAL_STORAGE_BYTES:
                result_path(job_id, f'preview-{index}.json').write_bytes(encoded)
    except (WorkerError, OSError, ValueError):
        pass

def process_job(job_id):
    job=get_job(job_id)
    if not job or job['status'] != 'queued': return
    paths=[]
    outputs=[]
    try:
        if not update_job(job_id,status='processing',progress=5,expected_status='queued'): return
        paths=[Path(item['path']) for item in job['files']]
        formats=[item.get('format') or detect_format(item['path'],item['name'])[0] for item in job['files']]
        names=[item['name'] for item in job['files']]
        operation=job['operation']
        options=job['options']
        batch_operation=operation not in ('pdf_merge','images_to_pdf','archive_create_zip','archive_create_tar')
        if len(paths)>1 and batch_operation:
            batch_results=[]
            for index,(path,name,file_format) in enumerate(zip(paths,names,formats),1):
                current=get_job(job_id)
                if not current or current['status'] != 'processing': return
                subjob_id=f'{job_id}-item-{index}'
                try:
                    item_options=dict(options, **options.get('per_file',{}).get(str(index-1),{}))
                    output=convert_isolated([path],operation,item_options.get('output_format'),item_options,subjob_id,[name],[file_format],lambda: get_job(job_id)['status']!='processing')
                    outputs.append(output)
                    if operation == 'image_convert':
                        save_comparison(job_id, index - 1, path, output)
                    batch_results.append({'index':index-1,'name':safe_name(name),'status':'completed','result_name':output.name})
                except (ConversionError,WorkerError):
                    remove_job_results(subjob_id)
                    batch_results.append({'index':index-1,'name':safe_name(name),'status':'failed','error':'This file could not be converted.'})
                options['_batch_results']=batch_results
                update_job(job_id,options=json.dumps(options),progress=20+int(index*70/len(paths)),expected_status='processing')
            options['_batch_results']=batch_results
            update_job(job_id,options=json.dumps(options),expected_status='processing')
            if not outputs:
                raise ConversionError('None of the uploaded files could be converted')
            destination=result_path(job_id, f'{Path(names[0]).stem}-converted.zip')
            completed_names=[item['name'] for item in batch_results if item['status']=='completed']
            with zipfile.ZipFile(destination,'w',zipfile.ZIP_DEFLATED) as archive:
                for index,(output,name) in enumerate(zip(outputs,completed_names),1):
                    extension=output.suffix
                    archive_name=safe_name(f'{Path(name).stem}-converted{extension}')
                    if any(item.filename == archive_name for item in archive.infolist()):
                        archive_name=safe_name(f'{Path(name).stem}-{index}-converted{extension}')
                    archive.write(output,archive_name)
                if any(item['status']=='failed' for item in batch_results):
                    archive.writestr('conversion-results.json',json.dumps(batch_results,ensure_ascii=False,indent=2))
        else:
            update_job(job_id,progress=20,expected_status='processing')
            destination=convert_isolated(paths,operation,options.get('output_format'),options,job_id,names,formats,lambda: get_job(job_id)['status']!='processing')
            if operation == 'image_convert':
                save_comparison(job_id, 0, paths[0], destination)
        if not update_job(job_id,status='completed',progress=100,result_name=destination.name,result_path=str(destination),expected_status='processing'):
            destination.unlink(missing_ok=True)
    except (ConversionError,WorkerError) as exc:
        update_job(job_id,status='failed',progress=100,error=str(exc),expected_status='processing')
    except Exception:
        update_job(job_id,status='failed',progress=100,error='The conversion could not be completed',expected_status='processing')
    finally:
        for path in paths:
            try: path.unlink(missing_ok=True)
            except OSError: pass
        final=get_job(job_id)
        if not final or final['status']!='completed' and not any(item['status']=='completed' for item in final['options'].get('_batch_results',[])):
            remove_job_results(job_id)

def parse_options():
    raw=request.form.get('options') or request.form.get('options_json') or '{}'
    if isinstance(raw,dict): return raw
    try: options=json.loads(raw)
    except (TypeError,json.JSONDecodeError): raise ValueError('options must be valid JSON')
    if not isinstance(options,dict): raise ValueError('options must be a JSON object')
    return options

def inspect_saved_file(entry):
    inspected=inspect_isolated(entry['path'],entry['name'],metadata=False)
    detected,mime,signature=(inspected[key] for key in ('format','mime','signature'))
    entry.update({'format':detected,'mime':mime,'signature':signature})
    return detected

def inspection_response(saved):
    inspected = inspect_isolated(saved['path'], saved['name'])
    detected, mime, signature = (inspected[key] for key in ('format', 'mime', 'signature'))
    tools_for_format = [dict(tool, outputs=outputs_for(tool, detected)) for tool in TOOLS if outputs_for(tool, detected)]
    return jsonify({'name': saved['name'], 'size': saved['size'], 'format': detected, 'mime': mime, 'signature': signature, 'metadata': inspected['metadata'], 'conversions': [{key: tool.get(key, []) for key in ('id', 'operation', 'name', 'category', 'description', 'outputs', 'options')} for tool in tools_for_format]})

def validate_conversion(operation, options, entries):
    tool=TOOL_BY_OPERATION.get(operation)
    if not tool: raise ValueError('Unsupported conversion operation')
    formats=[inspect_saved_file(entry) for entry in entries]
    accepted=set(tool['inputs'])
    if 'any' not in accepted and any(file_format not in accepted for file_format in formats):
        raise ValueError('One or more file contents do not match the selected converter')
    if operation=='pdf_merge' and len(entries)<2:
        raise ValueError('Choose at least two PDF files to merge')
    if operation not in ('pdf_merge','images_to_pdf','archive_create_zip') and len(entries)>1:
        operation_outputs=tool['outputs']
        if not operation_outputs: raise ValueError('This operation does not support batch conversion')
    output=options.get('output_format') or (tool['outputs'][0] if tool['outputs'] else None)
    if output not in tool['outputs'] or any(output not in outputs_for(tool,source) for source in formats) and not options.get('per_file'):
        raise ValueError('Choose a supported output format for this converter')
    options['output_format']=output
    for index,entry in enumerate(entries):
        item_options=dict(options,**options.get('per_file',{}).get(str(index),{}))
        if item_options.get('output_format') not in outputs_for(tool,formats[index]): raise ValueError('Per-file output format is unsupported')
        limit=tool.get('max_recommended_input_mb',250)*1024*1024
        if entry['size']>limit: raise ValueError('Input exceeds this converter size limit')
    return formats

@app.after_request
def headers(response):
    decision = getattr(g, 'api_rate_decision', None)
    if decision is not None:
        response.headers['RateLimit-Limit'] = str(decision.limit)
        response.headers['RateLimit-Remaining'] = str(decision.remaining)
        response.headers['RateLimit-Reset'] = str(decision.reset)
        response.headers['RateLimit-Policy'] = f'{decision.limit};w=60'
        response.headers['Cache-Control'] = 'no-store'
    response.headers['X-Content-Type-Options']='nosniff'
    response.headers['X-Frame-Options']='DENY'
    response.headers['Referrer-Policy']='no-referrer'
    response.headers['Content-Security-Policy']="default-src 'self'; style-src 'self' 'unsafe-inline' https://fonts.googleapis.com https://cdnjs.cloudflare.com; font-src 'self' https://fonts.gstatic.com https://cdnjs.cloudflare.com; script-src 'self'; img-src 'self' data:"
    return response

@app.errorhandler(RequestEntityTooLarge)
def too_large(_): return json_error('Request exceeds the configured upload limit',413)

@app.errorhandler(uploads.UploadError)
def upload_error(error): return json_error(str(error), error.status)

@app.errorhandler(Exception)
def server_error(error):
    if isinstance(error, HTTPException): return error
    return json_error('The server could not complete this request',500)

@app.get('/')
def home(): return send_from_directory(app.static_folder,'index.html')

@app.get('/about')
def about(): return send_from_directory(app.static_folder,'about.html')

@app.get('/tools')
def tools_page(): return send_from_directory(app.static_folder,'tools.html')

@app.get('/convert')
def convert_page(): return send_from_directory(app.static_folder,'convert.html')

@app.get('/inspect')
def inspect_page(): return send_from_directory(app.static_folder,'inspector.html')

@app.get('/privacy')
def privacy_page(): return send_from_directory(app.static_folder,'privacy.html')

@app.get('/api')
def api_page(): return send_from_directory(app.static_folder,'api.html')

@app.get('/docs')
def docs_page(): return send_from_directory(app.static_folder,'docs.html')

@app.get('/docs/<path:filename>')
def docs_file(filename): return send_from_directory(str(ROOT / 'docs'), filename)

@app.get('/<path:filename>')
def project_file(filename):
    target=ROOT / filename
    if filename in ('README.md','CONTRIBUTING.md','SECURITY.md','CHANGELOG.md','LICENSE') and target.is_file(): return send_from_directory(str(ROOT), filename)
    return send_from_directory(app.static_folder,'index.html')

@app.get('/api/v1/health')
def health(): return jsonify({'status':'ok','service':'kakarot-converter','version':'1.0.0'})

@app.get('/api/v1/version')
def version(): return jsonify({'name':'KAKAROT CONVERTER','version':'1.0.0','api_version':'v1'})

@app.get('/api/v1/formats')
def formats(): return jsonify({'tools':TOOLS})

@app.get('/api/v1/tools')
def tools(): return jsonify({'tools':TOOLS})

@app.get('/api/v1/capabilities')
def capabilities():
    from .isolation import MEMORY_BYTES, STORAGE_BYTES, ENGINE_LIMIT
    return jsonify({'converters':EXTENDED,'resource_limits':{'memory_bytes':MEMORY_BYTES,'temporary_bytes':STORAGE_BYTES,'engine_concurrency':ENGINE_LIMIT,'isolated_workers':True}})

@app.get('/api/v1/conversions')
def conversions():
    query=request.args.get('q','').lower().strip()
    source=request.args.get('input')
    target=request.args.get('output')
    matches=[item for item in EXTENDED if (not query or query in (item['name']+' '+item['id'].replace('-',' ')).lower()) and (not source or source in item['input_formats']) and (not target or target in item['output_formats'])]
    if request.args.get('available')=='true': matches=[item for item in matches if item['available']]
    return jsonify({'converters':matches,'tools':TOOLS})

@app.get('/api/v1/openapi.json')
def openapi_document():
    from .api_schema import api_specification
    return jsonify(api_specification(OPERATIONS, MAX_BATCH_FILES, MAX_UPLOAD_BYTES, RETENTION_SECONDS))

@app.post('/api/v1/inspect')
def inspect_file():
    item=request.files.get('file')
    if not item or not item.filename: return json_error('Attach one file to inspect')
    saved=None
    try:
        saved=save_upload(item.stream,item.filename)
        return inspection_response(saved)
    except ValueError as exc:
        return json_error(str(exc),413)
    except WorkerError as exc:
        return json_error(str(exc))
    finally:
        if saved: Path(saved['path']).unlink(missing_ok=True)

@app.post('/api/v1/files/upload')
def upload():
    items=request.files.getlist('files')
    if not items: return json_error('Attach at least one file')
    if len(items)>MAX_BATCH_FILES: return json_error(f'At most {MAX_BATCH_FILES} files may be uploaded at once')
    saved=[]
    try:
        if len(items)>MAX_BATCH_FILES: return json_error(f'At most {MAX_BATCH_FILES} files may be uploaded at once')
        for item in items:
            if not item.filename: continue
            saved.append(save_upload(item.stream,item.filename))
    except ValueError as exc:
        for entry in saved: Path(entry['path']).unlink(missing_ok=True)
        return json_error(str(exc),413)
    return jsonify({'files':[{'id':entry['id'],'name':entry['name'],'size':entry['size'],'signature':entry['signature'],'mime':entry['mime']} for entry in saved]})

@app.post('/api/v1/uploads')
def begin_upload():
    body = request.get_json(silent=True)
    if not isinstance(body, dict): return json_error('Provide a JSON file name and size')
    return jsonify(uploads.create(body.get('name'), body.get('size'))), 201

@app.get('/api/v1/uploads/<upload_id>')
def upload_status(upload_id):
    return jsonify(uploads.status(upload_id))

@app.patch('/api/v1/uploads/<upload_id>')
def upload_chunk(upload_id):
    raw_offset = request.headers.get('Upload-Offset', '')
    if not raw_offset.isascii() or not raw_offset.isdigit(): return json_error('Provide an integer Upload-Offset')
    if request.content_length is not None and request.content_length > uploads.CHUNK_BYTES:
        return json_error('Chunk exceeds 32 MiB', 413)
    if request.mimetype != 'application/octet-stream': return json_error('Send chunks as application/octet-stream')
    body = request.stream.read(uploads.CHUNK_BYTES + 1)
    return jsonify(uploads.append(upload_id, int(raw_offset), request.headers.get('Upload-Checksum'), body))

@app.delete('/api/v1/uploads/<upload_id>')
def discard_upload(upload_id):
    uploads.discard(upload_id)
    return jsonify({'status': 'deleted'})

@app.post('/api/v1/uploads/<upload_id>/inspect')
def inspect_upload(upload_id):
    try:
        return inspection_response(uploads.entries([upload_id])[0])
    except WorkerError as exc:
        return json_error(str(exc))

def convert_uploaded(body, operation, options):
    upload_ids = uploads.identifiers(body.get('upload_ids'))
    key = uploads.submission_key(upload_ids, operation, options)
    existing = uploads.replay(upload_ids, key)
    if existing:
        return jsonify({'job_id': existing, 'status': get_job(existing)['status']}), 202
    try:
        saved = uploads.entries(upload_ids)
        validate_conversion(operation, options, saved)
    except (ValueError, ExtendedError, WorkerError) as exc:
        existing = uploads.replay(upload_ids, key)
        if existing:
            return jsonify({'job_id': existing, 'status': get_job(existing)['status']}), 202
        if isinstance(exc, uploads.UploadError): raise
        return json_error(str(exc))
    if not queue_slots.acquire(blocking=False):
        return json_error('Conversion queue is full; retry after an active job finishes', 429)
    try:
        job_id, created = uploads.submit(upload_ids, key, operation, options, saved)
        if created:
            try:
                future = executor.submit(process_job, job_id)
            except Exception:
                update_job(job_id, status='failed', progress=100, error='The conversion worker could not be started')
                raise
            future.add_done_callback(lambda _: queue_slots.release())
        else:
            queue_slots.release()
    except Exception:
        queue_slots.release()
        raise
    return jsonify({'job_id': job_id, 'status': get_job(job_id)['status']}), 202

@app.post('/api/v1/convert')
def convert():
    body = request.get_json(silent=True) if request.is_json else None
    if request.is_json and not isinstance(body, dict): return json_error('Provide a JSON object')
    try:
        options = body.get('options', {}) if body is not None else parse_options()
        if not isinstance(options, dict): raise ValueError('options must be a JSON object')
    except ValueError as exc: return json_error(str(exc))
    options={key:value for key,value in options.items() if not key.startswith('_')}
    per_file=options.get('per_file',{})
    if not isinstance(per_file,dict) or any(not str(key).isdigit() or not isinstance(value,dict) or any(k.startswith('_') for k in value) for key,value in per_file.items()): return json_error('per_file must map file indices to option objects')
    operation=(body.get('operation') if body is not None else request.form.get('operation')) or options.get('operation')
    if not isinstance(operation, str) or operation not in OPERATIONS: return json_error('Unsupported conversion operation')
    if body is not None: return convert_uploaded(body, operation, options)
    files=request.files.getlist('files')
    if len(files)>MAX_BATCH_FILES: return json_error(f'At most {MAX_BATCH_FILES} files may be uploaded at once')
    saved=[]
    try:
        for item in files:
            if item.filename: saved.append(save_upload(item.stream,item.filename))
    except ValueError as exc:
        for entry in saved: Path(entry['path']).unlink(missing_ok=True)
        return json_error(str(exc),413)
    if not saved: return json_error('Attach at least one file')
    try:
        validate_conversion(operation,options,saved)
    except (ValueError,ExtendedError,WorkerError) as exc:
        for entry in saved: Path(entry['path']).unlink(missing_ok=True)
        return json_error(str(exc))
    if not queue_slots.acquire(blocking=False):
        for entry in saved: Path(entry['path']).unlink(missing_ok=True)
        return json_error('Conversion queue is full; retry after an active job finishes',429)
    job_id=new_id()
    expires=time.time()+RETENTION_SECONDS
    try:
        create_job(job_id,operation,saved,options,expires)
        future=executor.submit(process_job,job_id)
        future.add_done_callback(lambda _: queue_slots.release())
    except Exception:
        queue_slots.release()
        for entry in saved: Path(entry['path']).unlink(missing_ok=True)
        raise
    return jsonify({'job_id':job_id,'status':'queued'}),202

@app.get('/api/v1/jobs/<job_id>')
def job_status(job_id):
    job=get_job(job_id)
    if not job: return json_error('Job not found',404)
    if job['expires']<time.time(): return json_error('Job expired',410)
    return jsonify(serialize_job(job))

@app.get('/api/v1/jobs/<job_id>/result')
def result(job_id):
    job=get_job(job_id)
    if not job: return json_error('Job not found',404)
    if job['expires']<time.time(): return json_error('Result expired',410)
    if job['status']!='completed' or not job['result_path']: return json_error('Result is not ready',409)
    path=Path(job['result_path'])
    if not path.is_file(): return json_error('Result expired',410)
    response=send_file(path,as_attachment=True,download_name=job['result_name'],max_age=0)
    response.call_on_close(lambda: path.unlink(missing_ok=True))
    return response

@app.get('/api/v1/jobs/<job_id>/items/<int:index>/result')
def batch_result(job_id,index):
    job=get_job(job_id)
    if not job: return json_error('Job not found',404)
    if job['expires']<time.time(): return json_error('Result expired',410)
    item=next((item for item in job['options'].get('_batch_results',[]) if item['index']==index and item['status']=='completed'),None)
    if not item: return json_error('Item result is not ready',409)
    from .config import RESULT_DIR
    path=RESULT_DIR / safe_name(item['result_name'])
    if not path.is_file(): return json_error('Result expired',410)
    return send_file(path,as_attachment=True,download_name=path.name,max_age=0)

@app.get('/api/v1/jobs/<job_id>/preview')
def image_preview(job_id):
    job = get_job(job_id)
    if not job: return json_error('Job not found', 404)
    if job['expires'] < time.time(): return json_error('Preview expired', 410)
    raw_index = request.args.get('index', '0')
    if not raw_index.isascii() or not raw_index.isdigit(): return json_error('Choose a valid file index')
    index = int(raw_index)
    if job['operation'] != 'image_convert' or index >= len(job['files']):
        return json_error('Image comparison is unavailable for this file', 409)
    path = result_path(job_id, f'preview-{index}.json')
    if not path.is_file(): return json_error('Image comparison is unavailable for this file', 409)
    return send_file(path, mimetype='application/json', max_age=0)

@app.delete('/api/v1/jobs/<job_id>')
def cancel(job_id):
    job=get_job(job_id)
    if not job: return json_error('Job not found',404)
    if job['status'] in ('queued','processing'):
        update_job(job_id,status='cancelled',progress=100,error='Cancelled by user',expected_status=('queued','processing'))
    updated=get_job(job_id)
    return jsonify({'status':updated['status']})

def cleanup_loop():
    while True:
        try: remove_expired()
        except OSError: pass
        time.sleep(300)

init_db()
threading.Thread(target=cleanup_loop,daemon=True).start()

if __name__ == '__main__':
    app.run(host='127.0.0.1',port=int(os.environ.get('PORT',8000)),debug=False)
