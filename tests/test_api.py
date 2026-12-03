import io
import json
import time
from PIL import Image
from pypdf import PdfReader, PdfWriter
from backend.app import app

app.config['TESTING'] = True

def wait_for(client, job_id):
    for _ in range(30):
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
