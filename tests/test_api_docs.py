import io
import json
import re
import time
import zipfile
from html.parser import HTMLParser
from pathlib import Path

import pytest
from PIL import Image
from backend.app import app


class DocumentationLinks(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids = set()
        self.links = []

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        if 'id' in attributes:
            assert attributes['id'] not in self.ids
            self.ids.add(attributes['id'])
        if tag == 'a' and 'href' in attributes:
            self.links.append(attributes['href'])


def specification(client):
    response = client.get('/api/v1/openapi.json')
    assert response.status_code == 200
    return response.get_json()


def completed_job(client, job_id):
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        response = client.get(f'/api/v1/jobs/{job_id}')
        assert response.status_code == 200
        job = response.get_json()
        if job['status'] in ('completed', 'failed', 'cancelled'):
            assert job['status'] == 'completed', job
            return job
        time.sleep(.05)
    raise AssertionError('Documented conversion did not finish')


def test_openapi_covers_every_implemented_api_method_and_resolves_references():
    client = app.test_client()
    document = specification(client)
    implemented = {
        (re.sub(r'<(?:[^:>]+:)?([^>]+)>', r'{\1}', rule.rule), method.lower())
        for rule in app.url_map.iter_rules() if rule.rule.startswith('/api/')
        for method in rule.methods - {'HEAD', 'OPTIONS'}
    }
    documented = {(path, method) for path, item in document['paths'].items() for method in item}
    assert documented == implemented
    identifiers = []
    for path, method in documented:
        operation = document['paths'][path][method]
        identifiers.append(operation['operationId'])
        assert {'429', '500'} <= operation['responses'].keys()
        placeholders = set(re.findall(r'{([^}]+)}', path))
        assert placeholders == {item['name'] for item in operation.get('parameters', []) if item['in'] == 'path' and item['required']}
    assert len(identifiers) == len(set(identifiers))

    def inspect_references(value):
        if isinstance(value, dict):
            if '$ref' in value:
                assert value['$ref'].startswith('#/')
                resolved = document
                for part in value['$ref'][2:].split('/'):
                    resolved = resolved[part]
                assert isinstance(resolved, dict)
            for item in value.values():
                inspect_references(item)
        elif isinstance(value, list):
            for item in value:
                inspect_references(item)

    inspect_references(document)
    tools = client.get('/api/v1/tools').get_json()['tools']
    form = document['paths']['/api/v1/convert']['post']['requestBody']['content']['multipart/form-data']['schema']
    assert set(form['properties']['operation']['enum']) == {tool['operation'] for tool in tools if tool['available']}
    assert form['properties']['options']['type'] == 'string'
    assert json.loads(form['properties']['options']['example']) == {'output_format': 'webp', 'quality': 82}


def test_documented_discovery_filters_match_runtime_results():
    client = app.test_client()
    document = specification(client)
    parameters = document['paths']['/api/v1/conversions']['get']['parameters']
    assert {item['name'] for item in parameters} == {'q', 'input', 'output', 'available'}
    response = client.get('/api/v1/conversions', query_string={'q': 'srt to vtt', 'input': 'srt', 'output': 'vtt', 'available': 'true'})
    assert response.status_code == 200
    payload = response.get_json()
    assert [item['id'] for item in payload['converters']] == ['srt-to-vtt']
    assert payload['converters'][0]['available'] is True
    assert len(payload['tools']) > len(payload['converters'])


def test_documented_upload_batch_and_download_examples():
    client = app.test_client()
    document = specification(client)
    source = io.BytesIO()
    Image.new('RGB', (8, 6), (10, 20, 30)).save(source, 'PNG')
    image = source.getvalue()
    response = client.post('/api/v1/inspect', data={'file': (io.BytesIO(image), 'source.png')})
    assert response.status_code == 200
    inspection = response.get_json()
    assert set(document['components']['schemas']['Inspection']['required']) <= inspection.keys()
    assert inspection['format'] == 'png' and inspection['size'] == len(image)
    assert any(item['operation'] == 'image_convert' and 'webp' in item['outputs'] for item in inspection['conversions'])
    options = {'output_format': 'webp', 'per_file': {'1': {'output_format': 'png'}}}
    response = client.post('/api/v1/convert', data={
        'files': [(io.BytesIO(image), 'first.png'), (io.BytesIO(image), 'second.png')],
        'operation': 'image_convert', 'options': json.dumps(options)
    })
    assert response.status_code == 202
    assert response.get_json()['status'] == 'queued'
    job = completed_job(client, response.get_json()['job_id'])
    assert set(document['components']['schemas']['Job']['required']) == job.keys()
    assert job['progress'] == 100 and job['error'] is None
    assert job['created'] <= job['updated'] < job['expires']
    assert [item['index'] for item in job['batch_results']] == [0, 1]
    item = client.get(f"/api/v1/jobs/{job['id']}/items/0/result")
    assert item.status_code == 200
    with Image.open(io.BytesIO(item.data)) as output:
        assert output.format == 'WEBP' and output.size == (8, 6)
    result = client.get(f"/api/v1/jobs/{job['id']}/result")
    assert result.status_code == 200 and 'attachment' in result.headers['Content-Disposition']
    with zipfile.ZipFile(io.BytesIO(result.data)) as archive:
        assert len(archive.namelist()) == 2
        for name in archive.namelist():
            with Image.open(io.BytesIO(archive.read(name))) as output:
                assert output.size == (8, 6)
                assert output.format == ('PNG' if name.endswith('.png') else 'WEBP')


def test_documented_subtitle_offset_and_finished_job_cancellation():
    client = app.test_client()
    response = client.post('/api/v1/convert', data={
        'files': (io.BytesIO('1\n00:00:01,000 --> 00:00:02,000\nBonjour 世界\n'.encode()), 'subtitles.srt'),
        'operation': 'extended:srt-to-vtt', 'options': '{"output_format":"vtt","offset_ms":500}'
    })
    assert response.status_code == 202
    job = completed_job(client, response.get_json()['job_id'])
    cancelled = client.delete(f"/api/v1/jobs/{job['id']}")
    assert cancelled.get_json() == {'status': 'completed'}
    result = client.get(f"/api/v1/jobs/{job['id']}/result")
    assert result.status_code == 200
    assert result.data.startswith(b'WEBVTT')
    assert b'00:00:01.500 --> 00:00:02.500' in result.data
    assert 'Bonjour 世界' in result.data.decode()


@pytest.mark.parametrize('path,method,data,status', [
    ('/api/v1/convert', 'post', {'operation': 'image_convert', 'options': '[]'}, 400),
    ('/api/v1/inspect', 'post', {}, 400),
    ('/api/v1/jobs/nonexistent-doc-example', 'get', None, 404),
    ('/api/v1/jobs/nonexistent-doc-example/result', 'get', None, 404)
])
def test_documented_error_envelope(path, method, data, status):
    client = app.test_client()
    document = specification(client)
    response = getattr(client, method)(path, data=data)
    assert response.status_code == status
    assert response.get_json()['error']['code'] == 'invalid_request'
    assert isinstance(response.get_json()['error']['message'], str)
    path = path.replace('nonexistent-doc-example', '{job_id}')
    assert str(status) in document['paths'][path][method]['responses']


def test_api_guide_navigation_links_and_no_conversion_controls():
    client = app.test_client()
    response = client.get('/api')
    assert response.status_code == 200
    page = response.get_data(as_text=True)
    assert '<h1>API documentation</h1>' in page
    links = DocumentationLinks()
    links.feed(page)
    assert {'endpoints', 'request-fields', 'batches', 'jobs', 'errors', 'rate-limits'} <= links.ids
    assert not {'file-input', 'convert-button'} & links.ids
    for link in links.links:
        if link.startswith('#'):
            assert link[1:] in links.ids
        if link.startswith('/docs/'):
            assert (Path(__file__).resolve().parent.parent / link.lstrip('/')).is_file()
    assert '/docs/api.md' in links.links
    assert client.get('/docs/api.md').status_code == 200
