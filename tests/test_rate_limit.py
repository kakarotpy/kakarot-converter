from concurrent.futures import ThreadPoolExecutor
import importlib
import pytest
from werkzeug.middleware.proxy_fix import ProxyFix
from backend.rate_limit import IPRateLimiter

web = importlib.import_module('backend.app')


@pytest.fixture
def limited_client(monkeypatch):
    now = [100.0]
    limiter = IPRateLimiter(clock=lambda: now[0])
    monkeypatch.setattr(web, 'api_limiter', limiter)
    monkeypatch.setitem(web.app.config, 'API_RATE_LIMIT', 10)
    return web.app.test_client(), now


def test_all_api_routes_share_ten_requests_per_ip(limited_client):
    client, now = limited_client
    paths = ['/api/v1/health', '/api/v1/version', '/api/v1/tools', '/api/v1/formats', '/api/v1/conversions', '/api/v1/capabilities', '/api/v1/openapi.json', '/api/v1/jobs/missing', '/api/v1/jobs/missing/result', '/api/v1/jobs/missing/items/0/result']
    for index, path in enumerate(paths):
        response = client.get(path)
        assert response.status_code != 429
        assert response.headers['RateLimit-Limit'] == '10'
        assert response.headers['RateLimit-Remaining'] == str(9 - index)
        assert response.headers['RateLimit-Reset'] == '60'
        assert response.headers['Cache-Control'] == 'no-store'
    blocked = client.get('/api/v1/health')
    assert blocked.status_code == 429
    assert blocked.get_json()['error']['code'] == 'rate_limit_exceeded'
    assert blocked.headers['Retry-After'] == '60'
    now[0] += 59.2
    assert client.get('/api/v1/health').headers['Retry-After'] == '1'
    now[0] += .8
    renewed = client.get('/api/v1/health')
    assert renewed.status_code == 200
    assert renewed.headers['RateLimit-Remaining'] == '9'


def test_invalid_posts_and_cancellation_consume_shared_budget(limited_client):
    client, _ = limited_client
    for _ in range(8):
        assert client.post('/api/v1/inspect').status_code == 400
    assert client.post('/api/v1/convert').status_code == 400
    assert client.delete('/api/v1/jobs/missing').status_code == 404
    assert client.post('/api/v1/files/upload').status_code == 429


def test_independent_ips_and_spoofed_forwarding_headers(limited_client):
    client, _ = limited_client
    for _ in range(10):
        assert client.get('/api/v1/health', environ_overrides={'REMOTE_ADDR': '192.0.2.1'}).status_code == 200
    blocked = client.get('/api/v1/health', environ_overrides={'REMOTE_ADDR': '192.0.2.1'}, headers={'X-Forwarded-For': '192.0.2.99'})
    assert blocked.status_code == 429
    other = client.get('/api/v1/health', environ_overrides={'REMOTE_ADDR': '192.0.2.2'})
    assert other.status_code == 200
    assert other.headers['RateLimit-Remaining'] == '9'


def test_explicit_trusted_proxy_uses_forwarded_client_ip(limited_client, monkeypatch):
    client, _ = limited_client
    monkeypatch.setattr(web.app, 'wsgi_app', ProxyFix(web.app.wsgi_app, x_for=1, x_proto=0, x_host=0, x_port=0, x_prefix=0))
    for _ in range(10):
        assert client.get('/api/v1/health', headers={'X-Forwarded-For': '192.0.2.1'}).status_code == 200
    assert client.get('/api/v1/health', headers={'X-Forwarded-For': '192.0.2.1'}).status_code == 429
    assert client.get('/api/v1/health', headers={'X-Forwarded-For': '192.0.2.2'}).status_code == 200


def test_static_pages_and_assets_do_not_consume_api_budget(limited_client):
    client, _ = limited_client
    for _ in range(12):
        for path in ('/', '/api', '/convert', '/static/styles.css', '/static/icons.svg'):
            response = client.get(path)
            assert response.status_code == 200
            assert 'RateLimit-Limit' not in response.headers
    assert client.get('/api/v1/health').headers['RateLimit-Remaining'] == '9'


def test_sliding_window_does_not_reset_at_a_calendar_boundary():
    now = [59.0]
    limiter = IPRateLimiter(clock=lambda: now[0])
    for _ in range(10):
        assert limiter.check('one').allowed
    now[0] = 60
    blocked = limiter.check('one')
    assert not blocked.allowed and blocked.reset == 59
    now[0] = 119
    assert limiter.check('one').allowed


def test_window_expires_individual_requests():
    now = [0.0]
    limiter = IPRateLimiter(clock=lambda: now[0])
    for index in range(10):
        now[0] = float(index)
        assert limiter.check('one').allowed
    now[0] = 60
    allowed = limiter.check('one')
    assert allowed.allowed and allowed.remaining == 0 and allowed.reset == 1
    assert not limiter.check('one').allowed
    now[0] = 61
    assert limiter.check('one').allowed


def test_concurrent_requests_cannot_exceed_the_budget():
    limiter = IPRateLimiter(clock=lambda: 0)
    with ThreadPoolExecutor(max_workers=20) as executor:
        results = list(executor.map(lambda _: limiter.check('one'), range(50)))
    assert sum(result.allowed for result in results) == 10
    assert len(limiter.clients['one']) == 10


def test_client_storage_is_bounded_and_expired_entries_are_cleaned():
    now = [0.0]
    limiter = IPRateLimiter(max_clients=2, clock=lambda: now[0])
    assert limiter.check('one').allowed
    assert limiter.check('two').allowed
    assert not limiter.check('three').allowed
    assert len(limiter.clients) == 2
    now[0] = 60
    assert limiter.check('three').allowed
    assert list(limiter.clients) == ['three']


def test_openapi_documents_rate_limits_on_every_operation(limited_client):
    client, _ = limited_client
    document = client.get('/api/v1/openapi.json').get_json()
    assert document['x-rate-limit']['requests'] == 10
    assert document['x-rate-limit']['window_seconds'] == 60
    for path in document['paths'].values():
        for operation in path.values():
            assert '429' in operation['responses']
            assert 'Retry-After' in operation['responses']['429']['headers']


def test_limited_conversion_can_be_downloaded_after_budget_recovers(limited_client):
    import io
    import json
    import time
    from PIL import Image
    from backend.db import get_job

    client, now = limited_client
    source = io.BytesIO()
    Image.new('RGB', (3, 2), (10, 20, 30)).save(source, 'PNG')
    assert client.get('/api/v1/tools').status_code == 200
    inspected = client.post('/api/v1/inspect', data={'file': (io.BytesIO(source.getvalue()), 'fixture.png')}, content_type='multipart/form-data')
    assert inspected.status_code == 200 and inspected.get_json()['format'] == 'png'
    submitted = client.post('/api/v1/convert', data={'files': (io.BytesIO(source.getvalue()), 'fixture.png'), 'operation': 'image_convert', 'options': json.dumps({'output_format': 'webp'})}, content_type='multipart/form-data')
    assert submitted.status_code == 202
    job_id = submitted.get_json()['job_id']
    deadline = time.monotonic() + 30
    while get_job(job_id)['status'] not in ('completed', 'failed') and time.monotonic() < deadline:
        time.sleep(.05)
    status = client.get(f'/api/v1/jobs/{job_id}')
    assert status.get_json()['status'] == 'completed'
    for _ in range(6):
        assert client.get('/api/v1/health').status_code == 200
    blocked = client.get(f'/api/v1/jobs/{job_id}/result')
    assert blocked.status_code == 429
    now[0] += 60
    result = client.get(f'/api/v1/jobs/{job_id}/result')
    assert result.status_code == 200
    with Image.open(io.BytesIO(result.data)) as image:
        assert image.format == 'WEBP' and image.size == (3, 2)
