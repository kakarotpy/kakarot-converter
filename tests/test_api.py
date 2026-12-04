import io
import json
import time
import zipfile
from PIL import Image
from pypdf import PdfReader, PdfWriter
from backend.app import app

app.config['TESTING'] = True

def wait_for(client, job_id):
    for _ in range(600):
        response=client.get(f'/api/v1/jobs/{job_id}')
        data=response.get_json()
        if data['status'] in ('completed','failed','cancelled'):
            return data
        time.sleep(.05)
    raise AssertionError('job did not finish')

def post(client, name, content, operation, options):
    response=client.post('/api/v1/convert', data={'files':(io.BytesIO(content),name),'operation':operation,'options':json.dumps(options)}, content_type='multipart/form-data')
    assert response.status_code==202, response.get_data(as_text=True)
    return wait_for(client,response.get_json()['job_id'])

def test_health_and_formats():
    client=app.test_client()
    assert client.get('/api/v1/health').get_json()['status']=='ok'
    assert len(client.get('/api/v1/tools').get_json()['tools']) >= 8
    specification=client.get('/api/v1/openapi.json').get_json()
    assert specification['openapi']=='3.1.0'
    assert '/api/v1/convert' in specification['paths']

def test_image_conversion():
    buffer=io.BytesIO(); Image.new('RGB',(8,6),(10,20,30)).save(buffer,'PNG')
    client=app.test_client(); job=post(client,'source.png',buffer.getvalue(),'image_convert',{'output_format':'webp','quality':80})
    assert job['status']=='completed'
    result=client.get(f"/api/v1/jobs/{job['id']}/result")
    assert result.status_code==200 and result.data[:4]==b'RIFF'

def test_pdf_merge():
    documents=[]
    for pages in (2,1):
        output=io.BytesIO(); writer=PdfWriter()
        for _ in range(pages): writer.add_blank_page(width=200,height=200)
        writer.write(output); documents.append(output.getvalue())
    client=app.test_client(); response=client.post('/api/v1/convert',data={'files':[(io.BytesIO(documents[0]),'one.pdf'),(io.BytesIO(documents[1]),'two.pdf')],'operation':'pdf_merge','options':'{}'},content_type='multipart/form-data')
    job=wait_for(client,response.get_json()['job_id']); assert job['status']=='completed'
    result=client.get(f"/api/v1/jobs/{job['id']}/result"); assert len(PdfReader(io.BytesIO(result.data)).pages)==3

def test_text_and_hash():
    client=app.test_client(); job=post(client,'notes.txt',b'one\ntwo','text_transform',{'mode':'upper'}); assert b'ONE' in client.get(f"/api/v1/jobs/{job['id']}/result").data
    hashed=post(client,'notes.txt',b'one\ntwo','hash',{'algorithm':'sha256'}); assert len(client.get(f"/api/v1/jobs/{hashed['id']}/result").data)==64

def test_invalid_operation_and_missing_job():
    client=app.test_client(); assert client.post('/api/v1/convert',data={'operation':'fake'},content_type='multipart/form-data').status_code==400; assert client.get('/api/v1/jobs/nope').status_code==404

def test_file_inspector_detects_content_and_returns_only_compatible_tools():
    client=app.test_client()
    body=io.BytesIO(b'\x89PNG\r\n\x1a\nnot-a-real-image')
    response=client.post('/api/v1/inspect',data={'file':(body,'misleading.txt')},content_type='multipart/form-data')
    assert response.status_code==200
    result=response.get_json()
    assert result['format']=='png'
    assert result['signature']=='png-signature'
    assert any(tool['operation']=='image_convert' for tool in result['conversions'])

def test_unknown_files_offer_only_operations_that_accept_any_format():
    client=app.test_client()
    response=client.post('/api/v1/inspect',data={'file':(io.BytesIO(b'\x00\xff\x00\xfe'),'unknown.dat')},content_type='multipart/form-data')
    assert response.status_code==200
    result=response.get_json()
    assert result['format']=='unknown'
    operations={tool['operation'] for tool in result['conversions']}
    assert 'hash' in operations and 'archive_create_zip' in operations

def test_extended_subtitle_upload_conversion_download():
    client=app.test_client()
    source=b'1\n00:00:01,000 --> 00:00:02,000\nBonjour\n'
    job=post(client,'sample.srt',source,'extended:srt-to-vtt',{})
    assert job['status']=='completed'
    result=client.get(f"/api/v1/jobs/{job['id']}/result")
    assert result.status_code==200
    assert result.data.startswith(b'WEBVTT')
    assert b'00:00:01.000 --> 00:00:02.000' in result.data

def test_conversion_registry_and_inspector_routes():
    client=app.test_client()
    registry=client.get('/api/v1/capabilities').get_json()['converters']
    subtitle=next(item for item in registry if item['id']=='srt-to-vtt')
    assert subtitle['input_formats']==['srt'] and subtitle['output_formats']==['vtt']
    for route in ('/convert','/inspect'):
        assert client.get(route).status_code==200

def test_detected_tga_converts_and_transparency_loss_requires_choice():
    client=app.test_client()
    image=io.BytesIO(); Image.new('RGB',(4,3),(11,22,33)).save(image,'TGA')
    converted=post(client,'texture.tga',image.getvalue(),'image_convert',{'output_format':'png'})
    assert converted['status']=='completed'
    png=client.get(f"/api/v1/jobs/{converted['id']}/result")
    assert png.status_code==200 and png.data.startswith(b'\x89PNG')
    transparent=io.BytesIO(); Image.new('RGBA',(2,2),(0,0,0,0)).save(transparent,'PNG')
    blocked=post(client,'alpha.png',transparent.getvalue(),'image_convert',{'output_format':'jpg'})
    assert blocked['status']=='failed'
    flattened=post(client,'alpha.png',transparent.getvalue(),'image_convert',{'output_format':'jpg','background':'#ffffff'})
    assert flattened['status']=='completed'

def test_convert_rejects_a_converter_that_does_not_match_detected_contents():
    image=io.BytesIO(); Image.new('RGB',(3,2),(1,2,3)).save(image,'PNG')
    client=app.test_client()
    response=client.post('/api/v1/convert',data={'files':(io.BytesIO(image.getvalue()),'subtitles.srt'),'operation':'extended:srt-to-vtt','options':'{}'},content_type='multipart/form-data')
    assert response.status_code==400
    assert 'contents do not match' in response.get_json()['error']['message']

def test_extensionless_docx_is_detected_and_converted_from_content():
    from docx import Document
    source=io.BytesIO(); document=Document(); document.add_paragraph('Detected from its document structure'); document.save(source)
    job=post(app.test_client(),'misnamed.txt',source.getvalue(),'document_convert',{'output_format':'txt'})
    assert job['status']=='completed'
    result=app.test_client().get(f"/api/v1/jobs/{job['id']}/result")
    assert result.status_code==200 and b'Detected from its document structure' in result.data

def test_batch_conversion_keeps_good_results_and_allows_retry():
    valid=io.BytesIO(); Image.new('RGB',(3,2),(30,40,50)).save(valid,'PNG')
    client=app.test_client()
    response=client.post('/api/v1/convert',data={'files':[(io.BytesIO(valid.getvalue()),'good.png'),(io.BytesIO(b'\x89PNG\r\n\x1a\ntruncated'),'bad.png')],'operation':'image_convert','options':json.dumps({'output_format':'webp'})},content_type='multipart/form-data')
    assert response.status_code==202
    job=wait_for(client,response.get_json()['job_id'])
    assert job['status']=='completed'
    assert [item['status'] for item in job['batch_results']]==['completed','failed']
    result=client.get(f"/api/v1/jobs/{job['id']}/result")
    with zipfile.ZipFile(io.BytesIO(result.data)) as archive:
        assert any(name.endswith('.webp') for name in archive.namelist())
        report=json.loads(archive.read('conversion-results.json'))
        assert report[1]['index']==1 and report[1]['status']=='failed'

def test_archive_extraction_rejects_symlinks_and_parent_paths():
    import stat
    for entry_name,mode in (('folder/link',stat.S_IFLNK|0o777),('../escape.txt',stat.S_IFREG|0o600)):
        source=io.BytesIO()
        with zipfile.ZipFile(source,'w') as archive:
            info=zipfile.ZipInfo(entry_name); info.external_attr=mode<<16; archive.writestr(info,'unsafe')
        job=post(app.test_client(),'input.zip',source.getvalue(),'archive_extract',{})
        assert job['status']=='failed'
        assert 'unsafe path' in job['error'] or 'link or special' in job['error']

def test_downloaded_result_is_removed_after_response_closes():
    client=app.test_client()
    job=post(client,'note.txt',b'one','text_transform',{'mode':'upper'})
    with app.test_request_context(f"/api/v1/jobs/{job['id']}/result"):
        response=app.view_functions['result'](job['id'])
        assert response.status_code==200
        response.close()
    assert client.get(f"/api/v1/jobs/{job['id']}/result").status_code==410
