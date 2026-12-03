import json
import os
import shutil
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from flask import Flask, jsonify, request, send_file, send_from_directory
from werkzeug.exceptions import RequestEntityTooLarge, HTTPException

from .config import MAX_BATCH_FILES, MAX_UPLOAD_BYTES, RETENTION_SECONDS, SECRET_KEY
from .db import create_job, get_job, init_db, update_job
from .storage import remove_expired, save_upload, new_id
from converters.engines import ConversionError, run_conversion

ROOT = Path(__file__).resolve().parent.parent
app = Flask(__name__, static_folder=str(ROOT / 'frontend' / 'static'), static_url_path='/static')
app.config['MAX_CONTENT_LENGTH'] = MAX_UPLOAD_BYTES * MAX_BATCH_FILES
app.config['SECRET_KEY'] = SECRET_KEY
executor = ThreadPoolExecutor(max_workers=int(os.environ.get('KAKAROT_WORKERS','2')))
rate_state = {}
rate_lock = threading.Lock()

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
 {'id':'archive-inspect','name':'Inspect archive','category':'Archive tools','description':'List archive paths and uncompressed sizes safely.','operation':'archive_inspect','inputs':['zip','tar','tgz','gz','bz2','xz'],'outputs':['json'],'available':True},
 {'id':'media-convert','name':'Audio and video converter','category':'Media tools','description':'Use an installed FFmpeg binary for media conversion.','operation':'media_convert','inputs':['mp3','wav','flac','ogg','opus','aac','m4a','mp4','mkv','mov','avi','webm','gif'],'outputs':['mp3','wav','flac','ogg','opus','mp4','mkv','mov','webm','gif'],'available':bool(shutil.which('ffmpeg'))},
 {'id':'text-tools','name':'Text utilities','category':'Text & data','description':'Transform case, sort lines, remove duplicates and minify JSON.','operation':'text_transform','inputs':['txt','json','csv'],'outputs':['txt'],'available':True},
 {'id':'hash','name':'File checksum','category':'Text & data','description':'Calculate SHA-256 or SHA-512 for an uploaded file.','operation':'hash','inputs':['any'],'outputs':['txt'],'available':True}
]

OPERATIONS = {tool['operation'] for tool in TOOLS}

def json_error(message, status=400):
    return jsonify({'error': {'code': 'invalid_request', 'message': message}}), status

def enforce_rate_limit():
    now=time.time(); ip=request.remote_addr or 'local'
    with rate_lock:
        recent=[stamp for stamp in rate_state.get(ip,[]) if now-stamp < 60]
        if len(recent)>=120: return False
        recent.append(now); rate_state[ip]=recent
    return True

def serialize_job(job):
    if not job: return None
    return {'id':job['id'],'status':job['status'],'operation':job['operation'],'progress':job['progress'],'result_name':job['result_name'],'error':job['error'],'created':job['created'],'updated':job['updated'],'expires':job['expires']}

def process_job(job_id):
    job=get_job(job_id)
    if not job: return
    paths=[]
    try:
        update_job(job_id,status='processing',progress=5)
        paths=[Path(item['path']) for item in job['files']]
        update_job(job_id,progress=20)
        destination=run_conversion(paths,job['operation'],job['options'].get('output_format'),job['options'],job_id,[item['name'] for item in job['files']])
        update_job(job_id,status='completed',progress=100,result_name=destination.name,result_path=str(destination))
    except ConversionError as exc:
        update_job(job_id,status='failed',progress=100,error=str(exc))
    except Exception:
        update_job(job_id,status='failed',progress=100,error='The conversion could not be completed')
    finally:
        for path in paths:
            try: path.unlink(missing_ok=True)
            except OSError: pass

def parse_options():
    raw=request.form.get('options') or request.form.get('options_json') or '{}'
    if isinstance(raw,dict): return raw
    try: return json.loads(raw)
    except (TypeError,json.JSONDecodeError): raise ValueError('options must be valid JSON')

@app.after_request
def headers(response):
    response.headers['X-Content-Type-Options']='nosniff'
    response.headers['X-Frame-Options']='DENY'
    response.headers['Referrer-Policy']='no-referrer'
    response.headers['Content-Security-Policy']="default-src 'self'; style-src 'self' 'unsafe-inline' https://fonts.googleapis.com https://cdnjs.cloudflare.com; font-src 'self' https://fonts.gstatic.com https://cdnjs.cloudflare.com; script-src 'self'; img-src 'self' data:"
    return response

@app.errorhandler(RequestEntityTooLarge)
def too_large(_): return json_error('Request exceeds the configured upload limit',413)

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

@app.get('/privacy')
def privacy_page(): return send_from_directory(app.static_folder,'privacy.html')

@app.get('/docs')
def docs_page(): return send_from_directory(app.static_folder,'docs.html')

@app.get('/docs/<path:filename>')
def docs_file(filename): return send_from_directory(str(ROOT / 'docs'), filename)

@app.get('/<path:filename>')
def project_file(filename):
    target=ROOT / filename
    if target.is_file() and target.suffix in ('.md','.txt','.json'): return send_from_directory(str(ROOT), filename)
    return send_from_directory(app.static_folder,'index.html')

@app.get('/api/v1/health')
def health(): return jsonify({'status':'ok','service':'kakarot-converter','version':'1.0.0'})

@app.get('/api/v1/version')
def version(): return jsonify({'name':'KAKAROT CONVERTER','version':'1.0.0','api_version':'v1'})

@app.get('/api/v1/formats')
def formats(): return jsonify({'tools':TOOLS})

@app.get('/api/v1/tools')
def tools(): return jsonify({'tools':TOOLS})

@app.post('/api/v1/files/upload')
def upload():
    if not enforce_rate_limit(): return json_error('Too many requests',429)
    items=request.files.getlist('files')
    if not items: return json_error('Attach at least one file')
    if len(items)>MAX_BATCH_FILES: return json_error(f'At most {MAX_BATCH_FILES} files may be uploaded at once')
    saved=[]
    try:
        for item in items:
            if not item.filename: continue
            saved.append(save_upload(item.stream,item.filename,request.content_length))
    except ValueError as exc:
        for entry in saved: Path(entry['path']).unlink(missing_ok=True)
        return json_error(str(exc),413)
    return jsonify({'files':[{'id':entry['id'],'name':entry['name'],'size':entry['size'],'signature':entry['signature'],'mime':entry['mime']} for entry in saved]})

@app.post('/api/v1/convert')
def convert():
    if not enforce_rate_limit(): return json_error('Too many requests',429)
    try: options=parse_options()
    except ValueError as exc: return json_error(str(exc))
    operation=request.form.get('operation') or options.get('operation')
    if operation not in OPERATIONS: return json_error('Unsupported conversion operation')
    files=request.files.getlist('files')
    saved=[]
    try:
        for item in files:
            if item.filename: saved.append(save_upload(item.stream,item.filename,request.content_length))
    except ValueError as exc:
        for entry in saved: Path(entry['path']).unlink(missing_ok=True)
        return json_error(str(exc),413)
    if not saved: return json_error('Attach at least one file')
    job_id=new_id()
    expires=time.time()+RETENTION_SECONDS
    create_job(job_id,operation,saved,options,expires)
    executor.submit(process_job,job_id)
    return jsonify({'job_id':job_id,'status':'queued'}),202

@app.get('/api/v1/jobs/<job_id>')
def job_status(job_id):
    job=get_job(job_id)
    if not job: return json_error('Job not found',404)
    if job['expires']<time.time() and job['status']!='completed': return json_error('Job expired',410)
    return jsonify(serialize_job(job))

@app.get('/api/v1/jobs/<job_id>/result')
def result(job_id):
    job=get_job(job_id)
    if not job: return json_error('Job not found',404)
    if job['status']!='completed' or not job['result_path']: return json_error('Result is not ready',409)
    path=Path(job['result_path'])
    if not path.is_file(): return json_error('Result expired',410)
    return send_file(path,as_attachment=True,download_name=job['result_name'],max_age=0)

@app.delete('/api/v1/jobs/<job_id>')
def cancel(job_id):
    job=get_job(job_id)
    if not job: return json_error('Job not found',404)
    if job['status'] in ('queued','processing'): update_job(job_id,status='cancelled',progress=100,error='Cancelled by user')
    return jsonify({'status':'cancelled'})

def cleanup_loop():
    while True:
        remove_expired(); time.sleep(300)

init_db()
threading.Thread(target=cleanup_loop,daemon=True).start()

if __name__ == '__main__':
    app.run(host='127.0.0.1',port=int(os.environ.get('PORT',8000)),debug=False)
