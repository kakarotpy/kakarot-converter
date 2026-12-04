import base64
import hashlib
import io
import json
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from PIL import Image

from backend import db, storage, uploads
from backend.app import app
from test_api import wait_for


@pytest.fixture
def staged(monkeypatch, tmp_path):
    folder = tmp_path / 'uploads'
    folder.mkdir()
    monkeypatch.setattr(db, 'DB_PATH', tmp_path / 'jobs.sqlite3')
    monkeypatch.setattr(uploads, 'UPLOAD_DIR', folder)
    monkeypatch.setattr(storage, 'UPLOAD_DIR', folder)
    db.init_db()
    yield app.test_client(), folder
    with db.connect() as connection:
        for row in connection.execute('SELECT id FROM jobs'):
            storage.remove_job_results(row['id'])


def begin(client, data, name='notes.txt'):
    response = client.post('/api/v1/uploads', json={'name': name, 'size': len(data)})
    assert response.status_code == 201, response.get_json()
    return response.get_json()


def chunk(client, identifier, data, offset=0, digest=None):
    return client.patch(f'/api/v1/uploads/{identifier}', data=data, content_type='application/octet-stream', headers={'Upload-Offset': str(offset), 'Upload-Checksum': digest or hashlib.sha256(data).hexdigest()})


def test_resumes_after_disconnect_restart_and_duplicate_chunks(staged):
    client, folder = staged
    source = 'Bonjour 世界\n'.encode() * 80
    session = begin(client, source)
    token = session['id']
    response = chunk(client, token, source[:20])
    assert response.status_code == 200 and response.json['offset'] == 20
    with (folder / token).open('ab') as file:
        file.write(b'uncommitted bytes after an interrupted write')
    db.init_db()
    second = app.test_client()
    resumed = second.get(f'/api/v1/uploads/{token}').json
    assert resumed['offset'] == 20
    assert resumed['chunks'] == [{'offset': 0, 'size': 20, 'sha256': hashlib.sha256(source[:20]).hexdigest()}]
    assert chunk(second, token, source[:20]).json['offset'] == 20
    assert chunk(second, token, source[20:], 20).json['complete'] is True
    assert (folder / token).read_bytes() == source
    inspected = second.post(f'/api/v1/uploads/{token}/inspect')
    assert inspected.status_code == 200
    assert inspected.json['size'] == len(source) and inspected.json['format'] == 'txt'
    options = {'output_format': 'txt', 'mode': 'upper'}
    payload = {'upload_ids': [token], 'operation': 'text_transform', 'options': options}
    result = second.post('/api/v1/convert', json=payload)
    assert result.status_code == 202
    job = wait_for(second, result.json['job_id'])
    assert job['status'] == 'completed', job
    replay = second.post('/api/v1/convert', json=payload)
    assert replay.status_code == 202 and replay.json['job_id'] == job['id']
    changed = second.post('/api/v1/convert', json={**payload, 'options': {'mode': 'lower'}})
    assert changed.status_code == 409
    with db.connect() as connection:
        assert connection.execute('SELECT COUNT(*) FROM jobs').fetchone()[0] == 1
    download = second.get(f"/api/v1/jobs/{job['id']}/result")
    assert download.data.decode() == source.decode().upper()
    assert not (folder / token).exists()


def test_upload_rejects_corruption_reordering_overflow_and_invalid_fields(staged, monkeypatch):
    client, folder = staged
    session = begin(client, b'abcdef')
    token = session['id']
    assert chunk(client, token, b'abc', digest='0' * 64).status_code == 400
    assert chunk(client, token, b'abc', 2).status_code == 409
    assert chunk(client, token, b'abcdefg').status_code == 413
    assert client.post(f'/api/v1/uploads/{token}/inspect').status_code == 409
    assert client.post('/api/v1/convert', json={'upload_ids': [token], 'operation': 'hash'}).status_code == 409
    assert chunk(client, token, b'abc').status_code == 200
    assert chunk(client, token, b'xyz').status_code == 409
    assert client.patch(f'/api/v1/uploads/{token}', data=b'x').status_code == 400
    monkeypatch.setattr(uploads, 'CHUNK_BYTES', 2)
    assert chunk(client, token, b'def', 3).status_code == 413
    assert (folder / token).read_bytes() == b'abc'
    for value in ({'size': -1}, {'name': '', 'size': 1}, {'name': 'x', 'size': True}, {'name': 'x', 'size': '2'}, {'name': 'x', 'size': uploads.MAX_UPLOAD_BYTES + 1}):
        assert client.post('/api/v1/uploads', json=value).status_code in (400, 413)
    for ids in ([], [token, token], ['../etc/passwd'], 'not-a-list'):
        assert client.post('/api/v1/convert', json={'upload_ids': ids, 'operation': 'hash'}).status_code == 400
    assert client.post('/api/v1/convert', json={'upload_ids': [token], 'operation': 'hash', 'options': []}).status_code == 400


def test_parallel_retries_commit_once(staged):
    client, folder = staged
    data = b'concurrent bytes'
    session = begin(client, data)
    def send(_):
        return chunk(app.test_client(), session['id'], data)
    with ThreadPoolExecutor(max_workers=3) as pool:
        results = list(pool.map(send, range(3)))
    assert [item.status_code for item in results] == [200, 200, 200]
    assert (folder / session['id']).read_bytes() == data
    assert len(client.get(f"/api/v1/uploads/{session['id']}").json['chunks']) == 1
    payload = {'upload_ids': [session['id']], 'operation': 'hash', 'options': {'output_format': 'txt'}}
    def submit(_):
        return app.test_client().post('/api/v1/convert', json=payload)
    with ThreadPoolExecutor(max_workers=3) as pool:
        results = list(pool.map(submit, range(3)))
    assert {item.status_code for item in results} == {202}
    assert len({item.json['job_id'] for item in results}) == 1
    wait_for(client, results[0].json['job_id'])


def test_expiry_discard_reservations_and_limits(staged, monkeypatch):
    client, folder = staged
    monkeypatch.setattr(storage, 'TOTAL_STORAGE_BYTES', 10)
    monkeypatch.setattr(storage, 'storage_usage', lambda: sum(p.stat().st_size for p in folder.iterdir()))
    session = begin(client, b'12345678', '../../unsafe name.txt')
    assert session['name'] == 'unsafe-name.txt'
    assert client.post('/api/v1/uploads', json={'name': 'second.txt', 'size': 3}).status_code == 413
    assert chunk(client, session['id'], b'1234').status_code == 200
    assert client.delete(f"/api/v1/uploads/{session['id']}").status_code == 200
    assert not list(folder.iterdir())
    empty = begin(client, b'')
    assert empty['complete'] is True
    client.delete(f"/api/v1/uploads/{empty['id']}")
    expired = begin(client, b'12')
    with db.connect() as connection:
        connection.execute('UPDATE uploads SET expires=? WHERE id=?', (time.time() - 1, expired['id']))
    assert client.get(f"/api/v1/uploads/{expired['id']}").status_code == 410
    assert chunk(client, expired['id'], b'12').status_code == 410
    uploads.cleanup()
    assert not (folder / expired['id']).exists()
    assert client.get(f"/api/v1/uploads/{expired['id']}").status_code == 404


def test_preview_uses_actual_files_preserves_result_and_handles_batch(staged):
    client, folder = staged
    image = io.BytesIO()
    Image.new('RGB', (64, 48), (40, 120, 210)).save(image, 'PNG')
    original = image.getvalue()
    response = client.post('/api/v1/convert', data={'files': [(io.BytesIO(original), 'one.png'), (io.BytesIO(original), 'two.png')], 'operation': 'image_convert', 'options': json.dumps({'output_format': 'webp', 'width': 32, 'quality': 50})})
    assert response.status_code == 202
    job = wait_for(client, response.json['job_id'])
    assert job['status'] == 'completed', job
    for index in (0, 1):
        preview = client.get(f"/api/v1/jobs/{job['id']}/preview?index={index}")
        assert preview.status_code == 200
        assert preview.headers['Cache-Control'] == 'no-store'
        before, after = preview.json['before'], preview.json['after']
        assert (before['width'], before['height'], before['size'], before['format']) == (64, 48, len(original), 'PNG')
        assert (after['width'], after['height'], after['format']) == (32, 24, 'WEBP')
        actual = client.get(f"/api/v1/jobs/{job['id']}/items/{index}/result")
        assert after['size'] == len(actual.data)
        for item in (before, after):
            decoded = base64.b64decode(item['image'].split(',', 1)[1], validate=True)
            with Image.open(io.BytesIO(decoded)) as rendered:
                assert rendered.format == 'PNG'
                assert rendered.size == (item['preview_width'], item['preview_height'])
                rendered.verify()
    assert client.get(f"/api/v1/jobs/{job['id']}/preview?index=-1").status_code == 400
    assert client.get(f"/api/v1/jobs/{job['id']}/preview?index=3").status_code == 409
    assert client.get(f"/api/v1/jobs/{job['id']}/result").status_code == 200
    assert client.get(f"/api/v1/jobs/{job['id']}/preview").status_code == 200
    with db.connect() as connection:
        connection.execute('UPDATE jobs SET expires=? WHERE id=?', (time.time() - 1, job['id']))
    assert client.get(f"/api/v1/jobs/{job['id']}/preview").status_code == 410


def test_preview_bounded_failure_does_not_fail_conversion(staged, monkeypatch):
    from backend import isolation
    from importlib import import_module
    application = import_module('backend.app')
    client, folder = staged
    image = io.BytesIO()
    Image.new('RGBA', (1600, 1200), (50, 80, 110, 128)).save(image, 'PNG')
    data = image.getvalue()
    from backend.isolation import compare_isolated
    before = folder / 'before.png'
    before.write_bytes(data)
    report = compare_isolated(before, before)
    assert (report['before']['preview_width'], report['before']['preview_height']) == (1024, 768)
    assert report['before']['width'] == 1600
    def failed(*args):
        raise isolation.WorkerError('Preview memory limit')
    monkeypatch.setattr(application, 'compare_isolated', failed)
    response = client.post('/api/v1/convert', data={'files': (io.BytesIO(data), 'image.png'), 'operation': 'image_convert', 'options': '{"output_format":"webp"}'})
    job = wait_for(client, response.json['job_id'])
    assert job['status'] == 'completed'
    assert client.get(f"/api/v1/jobs/{job['id']}/preview").status_code == 409
    assert client.get(f"/api/v1/jobs/{job['id']}/result").status_code == 200


def test_staged_routes_and_previews_share_ip_limit(staged, monkeypatch):
    from importlib import import_module
    from backend.rate_limit import IPRateLimiter
    web = import_module('backend.app')
    now = [100.0]
    monkeypatch.setattr(web, 'api_limiter', IPRateLimiter(clock=lambda: now[0]))
    monkeypatch.setitem(app.config, 'API_RATE_LIMIT', 10)
    client, folder = staged
    session = begin(client, b'abc')
    assert chunk(client, session['id'], b'a').status_code == 200
    assert client.get(f"/api/v1/uploads/{session['id']}").status_code == 200
    assert client.post(f"/api/v1/uploads/{session['id']}/inspect").status_code == 409
    assert client.get('/api/v1/jobs/missing/preview').status_code == 404
    for _ in range(5):
        assert client.get('/api/v1/health').status_code == 200
    blocked = chunk(client, session['id'], b'bc', 1)
    assert blocked.status_code == 429 and blocked.headers['Retry-After'] == '60'
    assert (folder / session['id']).read_bytes() == b'a'
    now[0] += 60
    assert chunk(client, session['id'], b'bc', 1).json['complete'] is True


def test_invalid_staged_conversion_leaves_upload_reusable(staged):
    client, folder = staged
    session = begin(client, b'ordinary text')
    assert chunk(client, session['id'], b'ordinary text').status_code == 200
    response = client.post('/api/v1/convert', json={'upload_ids': [session['id']], 'operation': 'image_convert', 'options': {'output_format': 'png'}})
    assert response.status_code == 400
    assert client.get(f"/api/v1/uploads/{session['id']}").json['job_id'] is None
    assert (folder / session['id']).read_bytes() == b'ordinary text'
    response = client.post('/api/v1/convert', json={'upload_ids': [session['id']], 'operation': 'hash'})
    assert response.status_code == 202
    assert wait_for(client, response.json['job_id'])['status'] == 'completed'
