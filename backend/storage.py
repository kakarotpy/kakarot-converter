import hashlib
import mimetypes
import os
import secrets
import shutil
import time
from pathlib import Path
from .config import MAX_UPLOAD_BYTES, RETENTION_SECONDS, UPLOAD_DIR, RESULT_DIR

MAGIC = {
    b'%PDF-': 'pdf', b'PK\x03\x04': 'zip', b'GIF87a': 'gif', b'GIF89a': 'gif',
    b'\x89PNG\r\n\x1a\n': 'png', b'\xff\xd8\xff': 'jpg', b'BM': 'bmp', b'II*\x00': 'tiff', b'MM\x00*': 'tiff',
    b'RIFF': 'riff', b'ID3': 'mp3', b'OggS': 'ogg', b'\x1aE\xdf\xa3': 'webm'
}

def safe_name(name):
    base = Path(name or 'upload.bin').name
    clean = ''.join(ch for ch in base if ch.isalnum() or ch in '._- ').strip().replace(' ', '-')
    return clean[:120] or 'upload.bin'

def new_id():
    return secrets.token_urlsafe(18)

def detect_signature(path):
    with open(path, 'rb') as handle:
        head = handle.read(16)
    for signature, kind in MAGIC.items():
        if head.startswith(signature):
            return kind
    return 'unknown'

def save_upload(stream, original_name, content_length=None):
    if content_length and content_length > MAX_UPLOAD_BYTES:
        raise ValueError('File exceeds the configured upload limit')
    token = new_id()
    target = UPLOAD_DIR / token
    total = 0
    with open(target, 'wb') as output:
        while True:
            chunk = stream.read(1024 * 1024)
            if not chunk:
                break
            total += len(chunk)
            if total > MAX_UPLOAD_BYTES:
                output.close()
                target.unlink(missing_ok=True)
                raise ValueError('File exceeds the configured upload limit')
            output.write(chunk)
    return {'id': token, 'path': str(target), 'name': safe_name(original_name), 'size': total, 'signature': detect_signature(target), 'mime': mimetypes.guess_type(original_name or '')[0] or 'application/octet-stream'}

def result_path(job_id, name):
    return RESULT_DIR / f'{job_id}-{safe_name(name)}'

def remove_expired():
    cutoff = time.time() - RETENTION_SECONDS
    for folder in (UPLOAD_DIR, RESULT_DIR):
        for item in folder.iterdir():
            try:
                if item.is_file() and item.stat().st_mtime < cutoff:
                    item.unlink()
            except OSError:
                pass

def sha256(path):
    digest = hashlib.sha256()
    with open(path, 'rb') as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()
