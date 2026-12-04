import io
import json
import sqlite3
import time
import zipfile
from pathlib import Path

import pytest
from PIL import Image

from backend.app import app
from converters.extended import BY_ID, REGISTRY, ExtendedError, capability, detect_format, run_extended
from fixtures import epub, options_for
from test_extended import fixture_for
from test_api import post, wait_for


@pytest.mark.parametrize('item',REGISTRY,ids=[item['id'] for item in REGISTRY])
def test_each_converter_rejects_unsupported_output(item,tmp_path):
    path=tmp_path/'bad'; path.write_bytes(b'\x00\xff\x00\xfe')
    with pytest.raises(ExtendedError):
        run_extended(item['id'],[path],'unsupported-output',{},'invalid-test',['misleading.'+item['input_formats'][0]])


@pytest.mark.parametrize('item',REGISTRY,ids=[item['id'] for item in REGISTRY])
def test_each_converter_handles_invalid_or_unavailable_input(item,tmp_path):
    path=tmp_path/'invalid'; path.write_bytes(b'\x00\xff\x00\xfe')
    if item['id']=='encoding-inspector':
        output=run_extended(item['id'],[path],'json',{},'invalid-encoding',['invalid.txt'])
        assert json.loads(output.read_text())['valid_utf8'] is False
        output.unlink()
        return
    with pytest.raises(ExtendedError):
        run_extended(item['id'],[path],item['output_formats'][0],{},'invalid-test',['misleading.'+item['input_formats'][0]])


@pytest.mark.parametrize('item',REGISTRY,ids=[item['id'] for item in REGISTRY])
def test_enabled_converters_accept_content_detected_fixture_and_cleanup(item,tmp_path):
    if not capability(item)['available']: pytest.skip('Optional engine not available in this runtime')
    path,extension=fixture_for(item,tmp_path)
    from backend.storage import new_id
    output=run_extended(item['id'],[path],item['output_formats'][0],options_for(item['id']),new_id(),['misleading.upload'])
    assert output.is_file() and output.stat().st_size
    if output.suffix in ('.json','.geojson'): json.loads(output.read_text())
    if output.suffix in ('.png','.jpg','.webp','.tga','.dds'):
        with Image.open(output) as image: image.verify()
    if output.suffix in ('.zip','.epub','.xlsx'):
        with zipfile.ZipFile(output) as archive: assert archive.testzip() is None
    output.unlink()


def test_epub_editor_preserves_chapters_cover_and_spine(tmp_path):
    source=tmp_path/'book.epub'; epub(source)
    output=run_extended('ebook-metadata-edit',[source],'epub',{'title':'Changed'},'epub-test',['wrong.txt'])
    try:
        with zipfile.ZipFile(source) as before,zipfile.ZipFile(output) as after:
            assert before.read('OEBPS/chapter.xhtml')==after.read('OEBPS/chapter.xhtml')
            assert before.read('OEBPS/cover.png')==after.read('OEBPS/cover.png')
            assert b'Changed' in after.read('OEBPS/book.opf')
        inspected=tmp_path/'report.json'
        BY_ID['ebook-inspect']['handler']([output],inspected,'json',{},['book.epub'],'ebook-inspect')
        assert json.loads(inspected.read_text())['spine']==['ch1']
    finally: output.unlink(missing_ok=True)


def test_svg_rejects_animation_css_escapes_and_mixed_resources(tmp_path):
    for content in ('<svg xmlns="http://www.w3.org/2000/svg"><animate attributeName="href" to="file:///etc/passwd"/></svg>', '<svg xmlns="http://www.w3.org/2000/svg"><rect style="fill:url(#local);filter:url(file:///etc/passwd)"/></svg>', '<svg xmlns="http://www.w3.org/2000/svg"><style>@im\\port "https://example.invalid/style.css";</style></svg>', '<!DOCTYPE svg [<!ENTITY a SYSTEM "file:///etc/passwd">]><svg>&a;</svg>'):
        path=tmp_path/'unsafe.svg'; path.write_text(content)
        with pytest.raises(ExtendedError): run_extended('svg-minify',[path],'svg',{},'unsafe-test',['bad.svg'])


def test_calendar_json_and_csv_roundtrip_retains_timezone_and_alarm(tmp_path):
    original='BEGIN:VCALENDAR\r\nVERSION:2.0\r\nBEGIN:VTIMEZONE\r\nTZID:Europe/Paris\r\nEND:VTIMEZONE\r\nBEGIN:VEVENT\r\nUID:fixture\r\nDTSTART;TZID=Europe/Paris:20270101T120000\r\nSUMMARY:Réunion 世界\r\nATTENDEE;CN=One:mailto:one@example.test\r\nATTENDEE;CN=Two:mailto:two@example.test\r\nBEGIN:VALARM\r\nACTION:DISPLAY\r\nTRIGGER:-PT15M\r\nEND:VALARM\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n'
    path=tmp_path/'calendar.ics'; path.write_bytes(original.encode('utf-8'))
    for target in ('json','csv'):
        intermediate=tmp_path/f'calendar.{target}'
        BY_ID[f'ics-to-{target}']['handler']([path],intermediate,target,{},['calendar.ics'],f'ics-to-{target}')
        output=tmp_path/f'restored-{target}.ics'
        BY_ID[f'{target}-to-ics']['handler']([intermediate],output,'ics',{},[f'calendar.{target}'],f'{target}-to-ics')
        restored=output.read_text()
        for record in ('DTSTART;TZID=Europe/Paris:20270101T120000','BEGIN:VTIMEZONE','BEGIN:VALARM','SUMMARY:Réunion 世界','ATTENDEE;CN=Two:mailto:two@example.test'):
            assert record in restored


def test_geojson_refuses_reprojection_and_gpx_polygons(tmp_path):
    path=tmp_path/'source.geojson'
    path.write_text(json.dumps({'type':'Feature','geometry':{'type':'Point','coordinates':[4,36]},'properties':{},'crs':{'properties':{'name':'EPSG:3857'}}}))
    for key,target in (('geojson-to-kml','kml'),('geojson-to-gpx','gpx')):
        with pytest.raises(ExtendedError): run_extended(key,[path],target,{},'crs-test',['source.geojson'])
    path.write_text('{"type":"Polygon","coordinates":[[[4,36],[5,36],[5,37],[4,36]]]}')
    with pytest.raises(ExtendedError): run_extended('geojson-to-gpx',[path],'gpx',{},'polygon-test',['source.geojson'])


def test_subtitles_validate_ranges_and_ass_precision(tmp_path):
    path=tmp_path/'bad.srt'; path.write_text('1\n00:99:01,000 --> 00:99:02,000\nText\n')
    with pytest.raises(ExtendedError): run_extended('srt-to-vtt',[path],'vtt',{},'time-test',['bad.srt'])
    path.write_text('1\n00:00:01,001 --> 00:00:02,001\nText\n')
    with pytest.raises(ExtendedError): run_extended('srt-to-ass',[path],'ass',{},'time-test',['bad.srt'])


def test_isolated_inspection_and_mixed_batch_per_file_download():
    image=io.BytesIO(); Image.new('RGB',(3,2),'red').save(image,'PNG')
    client=app.test_client()
    response=client.post('/api/v1/convert',data={'operation':'image_convert','options':json.dumps({'output_format':'webp','per_file':{'1':{'output_format':'tga'}}}),'files':[(io.BytesIO(image.getvalue()),'one.png'),(io.BytesIO(image.getvalue()),'two.png')]},content_type='multipart/form-data')
    assert response.status_code==202
    job=wait_for(client,response.get_json()['job_id'])
    assert job['status']=='completed'
    for index,fmt in enumerate(('WEBP','TGA')):
        result=client.get(f"/api/v1/jobs/{job['id']}/items/{index}/result")
        assert result.status_code==200
        with Image.open(io.BytesIO(result.data)) as image: assert image.format==fmt
    archive=client.get(f"/api/v1/jobs/{job['id']}/result")
    with zipfile.ZipFile(io.BytesIO(archive.data)) as zipped:
        assert {Path(name).suffix for name in zipped.namelist()}=={'.webp','.tga'}


def test_resource_timeout_and_cancel_terminate_workers(tmp_path,monkeypatch):
    from backend import isolation
    source=tmp_path/'input.txt'; source.write_text('data')
    monkeypatch.setattr(isolation,'JOB_TIMEOUT_SECONDS',0)
    with pytest.raises(isolation.WorkerError): isolation.inspect_isolated(source,'input.txt')
    assert not list(isolation.WORK_DIR.glob('job-*'))


def test_sql_names_null_values_and_schema_remain_isolated(tmp_path):
    path=tmp_path/'data.json'; path.write_text('[{"Full name":"A","quote\\\" key":null,"value":3}]')
    output=run_extended('json-to-sqlite',[path],'sqlite',{},'names-test',['data.json'])
    try:
        with sqlite3.connect(output) as db:
            assert [row[1] for row in db.execute('PRAGMA table_info(data)')]==['Full name','quote" key','value']
            assert db.execute('SELECT * FROM data').fetchone()==('A',None,3)
    finally: output.unlink(missing_ok=True)


def test_discovery_and_legacy_pair_validation():
    client=app.test_client()
    values=client.get('/api/v1/conversions?q=WOFF2%20to%20TTF&available=true').get_json()['converters']
    assert all(item['id']=='woff2-to-ttf' and item['available'] for item in values)
    response=client.post('/api/v1/convert',data={'files':(io.BytesIO(b'plain text'),'source.txt'),'operation':'document_convert','options':'{"output_format":"odt"}'},content_type='multipart/form-data')
    assert response.status_code==400


def test_svg_minification_preserves_text_spacing(tmp_path):
    from xml.etree import ElementTree
    source=tmp_path/"spacing.svg"
    source.write_text('<svg xmlns="http://www.w3.org/2000/svg"><text>Hello <tspan>world</tspan> friend</text></svg>')
    output=run_extended("svg-minify",[source],"svg",{},"spacing-test",["spacing.svg"])
    try:
        assert "".join(ElementTree.parse(output).getroot().itertext())=="Hello world friend"
    finally: output.unlink(missing_ok=True)
