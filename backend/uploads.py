import hashlib
import json
import os
import re
import time
from pathlib import Path

from . import storage
from .config import MAX_BATCH_FILES, MAX_UPLOAD_BYTES, RETENTION_SECONDS, UPLOAD_DIR
from .db import connect, create_job

CHUNK_BYTES = 32 * 1024 * 1024


class UploadError(ValueError):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def _row(db, identifier):
    row = db.execute('SELECT * FROM uploads WHERE id=?', (identifier,)).fetchone()
    if not row:
        raise UploadError('Upload not found', 404)
    if row['expires'] < time.time():
        raise UploadError('Upload expired; choose the file again', 410)
    return dict(row)


def _public(row):
    return {key: row[key] for key in ('id', 'name', 'size', 'offset', 'expires', 'job_id')} | {
        'chunk_bytes': CHUNK_BYTES,
        'chunks': json.loads(row['chunks']),
        'complete': row['offset'] == row['size']
    }


def create(name, size):
    if not isinstance(name, str) or not name.strip() or len(name) > 1000:
        raise UploadError('Provide a file name')
    if type(size) is not int or size < 0:
        raise UploadError('File size must be a nonnegative integer')
    if size > MAX_UPLOAD_BYTES:
        raise UploadError('File exceeds the configured upload limit', 413)
    now = time.time()
    identifier = storage.new_id()
    with connect() as db:
        db.execute('BEGIN IMMEDIATE')
        count = db.execute('SELECT COUNT(*) FROM uploads WHERE expires>? AND job_id IS NULL', (now,)).fetchone()[0]
        if count >= 256:
            raise UploadError('Too many unfinished uploads; retry after cleanup', 429)
        occupied = storage.storage_usage()
        reserved = db.execute('SELECT COALESCE(SUM(size-offset),0) FROM uploads WHERE expires>? AND job_id IS NULL', (now,)).fetchone()[0]
        if occupied + reserved + size > storage.TOTAL_STORAGE_BYTES:
            raise UploadError('Temporary storage quota is full', 413)
        db.execute('INSERT INTO uploads(id,name,size,expires) VALUES(?,?,?,?)', (identifier, storage.safe_name(name), size, now + RETENTION_SECONDS))
        (UPLOAD_DIR / identifier).touch(exist_ok=False)
        return _public(_row(db, identifier))


def status(identifier):
    with connect() as db:
        return _public(_row(db, identifier))


def append(identifier, offset, digest, body):
    if type(offset) is not int or offset < 0 or not isinstance(digest, str) or not re.fullmatch('[a-f0-9]{64}', digest):
        raise UploadError('Provide Upload-Offset and a lowercase SHA-256 Upload-Checksum')
    if not body or len(body) > CHUNK_BYTES:
        raise UploadError('Chunk must contain between 1 byte and 32 MiB', 413)
    if hashlib.sha256(body).hexdigest() != digest:
        raise UploadError('Chunk checksum mismatch')
    with connect() as db:
        db.execute('BEGIN IMMEDIATE')
        row = _row(db, identifier)
        if row['job_id']:
            raise UploadError('Upload has already been submitted', 409)
        chunks = json.loads(row['chunks'])
        if offset < row['offset']:
            if any(c == {'offset': offset, 'size': len(body), 'sha256': digest} for c in chunks):
                return _public(row)
            raise UploadError('Chunk conflicts with previously received bytes', 409)
        if offset != row['offset']:
            raise UploadError('Upload offset does not match the confirmed offset', 409)
        if len(chunks) >= 1024:
            raise UploadError('Too many chunks; discard this upload and use larger chunks', 413)
        if offset + len(body) > row['size']:
            raise UploadError('Chunk exceeds the declared file size', 413)
        target = UPLOAD_DIR / identifier
        if not target.is_file() or target.stat().st_size < offset:
            raise UploadError('Upload data is no longer available', 410)
        with storage.STORAGE_LOCK:
            if storage.storage_usage() + len(body) > storage.TOTAL_STORAGE_BYTES:
                raise UploadError('Temporary storage quota is full', 413)
            with target.open('r+b') as output:
                output.truncate(offset)
                output.seek(offset)
                output.write(body)
                output.flush()
                os.fsync(output.fileno())
        chunks.append({'offset': offset, 'size': len(body), 'sha256': digest})
        row.update(offset=offset + len(body), chunks=json.dumps(chunks))
        db.execute('UPDATE uploads SET offset=?,chunks=? WHERE id=?', (row['offset'], row['chunks'], identifier))
        return _public(row)


def discard(identifier):
    with connect() as db:
        db.execute('BEGIN IMMEDIATE')
        row = _row(db, identifier)
        if row['job_id']:
            raise UploadError('Submitted files belong to the conversion job', 409)
        (UPLOAD_DIR / identifier).unlink(missing_ok=True)
        db.execute('DELETE FROM uploads WHERE id=?', (identifier,))


def identifiers(value):
    if not isinstance(value, list) or not 1 <= len(value) <= MAX_BATCH_FILES:
        raise UploadError(f'Provide between 1 and {MAX_BATCH_FILES} upload IDs')
    if any(not isinstance(item, str) or not re.fullmatch('[A-Za-z0-9_-]{24}', item) for item in value) or len(set(value)) != len(value):
        raise UploadError('Upload IDs must be distinct valid identifiers')
    return value


def entries(upload_ids):
    saved = []
    with connect() as db:
        for identifier in identifiers(upload_ids):
            row = _row(db, identifier)
            if row['job_id']:
                raise UploadError('Upload has already been submitted', 409)
            if row['offset'] != row['size']:
                raise UploadError('Upload is incomplete', 409)
            path = UPLOAD_DIR / identifier
            if not path.is_file() or path.stat().st_size < row['size']:
                raise UploadError('Upload data is no longer available', 410)
            saved.append({'id': identifier, 'name': row['name'], 'size': row['size'], 'path': str(path)})
    return saved


def submission_key(upload_ids, operation, options):
    return json.dumps({'upload_ids': identifiers(upload_ids), 'operation': operation, 'options': options}, sort_keys=True, separators=(',', ':'))


def _replay(rows, key):
    used = [row for row in rows if row['job_id']]
    if not used:
        return None
    if len(used) != len(rows) or len({row['job_id'] for row in rows}) != 1 or any(row['submission'] != key for row in rows):
        raise UploadError('Uploads were submitted with different files or settings', 409)
    return rows[0]['job_id']


def replay(upload_ids, key):
    with connect() as db:
        return _replay([_row(db, item) for item in identifiers(upload_ids)], key)


def submit(upload_ids, key, operation, options, saved):
    with connect() as db:
        db.execute('BEGIN IMMEDIATE')
        rows = [_row(db, item) for item in identifiers(upload_ids)]
        existing = _replay(rows, key)
        if existing:
            return existing, False
        if any(row['offset'] != row['size'] or not (UPLOAD_DIR / row['id']).is_file() for row in rows):
            raise UploadError('Upload is incomplete or no longer available', 409)
        job_id = storage.new_id()
        create_job(job_id, operation, saved, options, time.time() + RETENTION_SECONDS, connection=db)
        for row in rows:
            os.utime(UPLOAD_DIR / row['id'], None)
            db.execute('UPDATE uploads SET job_id=?,submission=? WHERE id=?', (job_id, key, row['id']))
        return job_id, True


def cleanup():
    with connect() as db:
        db.execute('BEGIN IMMEDIATE')
        expired = db.execute('SELECT id,job_id FROM uploads WHERE expires<?', (time.time(),)).fetchall()
        for row in expired:
            if not row['job_id']:
                (UPLOAD_DIR / row['id']).unlink(missing_ok=True)
        db.execute('DELETE FROM uploads WHERE expires<?', (time.time(),))
