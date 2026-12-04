import io
import json
import struct
import wave
import zipfile
from pathlib import Path
from PIL import Image


def epub(path):
    image=io.BytesIO(); Image.new('RGB',(8,12),'blue').save(image,'PNG')
    with zipfile.ZipFile(path,'w') as archive:
        archive.writestr('mimetype','application/epub+zip',compress_type=zipfile.ZIP_STORED)
        archive.writestr('META-INF/container.xml','<container xmlns="urn:oasis:names:tc:opendocument:xmlns:container" version="1.0"><rootfiles><rootfile full-path="OEBPS/book.opf" media-type="application/oebps-package+xml"/></rootfiles></container>')
        archive.writestr('OEBPS/book.opf','<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="book-id"><metadata xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:identifier id="book-id">fixture-book</dc:identifier><dc:title>Fixture book</dc:title><dc:creator>Fixture author</dc:creator><dc:language>en</dc:language><meta property="dcterms:modified">2026-01-01T00:00:00Z</meta></metadata><manifest><item id="ch1" href="chapter.xhtml" media-type="application/xhtml+xml"/><item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/><item id="cover" href="cover.png" media-type="image/png" properties="cover-image"/></manifest><spine><itemref idref="ch1"/></spine></package>')
        archive.writestr('OEBPS/chapter.xhtml','<html xmlns="http://www.w3.org/1999/xhtml"><head><title>First chapter</title></head><body><h1>First chapter</h1><p>Actual ebook content.</p><img src="cover.png" alt="Cover"/></body></html>')
        archive.writestr('OEBPS/nav.xhtml','<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops"><head><title>Contents</title></head><body><nav epub:type="toc"><ol><li><a href="chapter.xhtml">First chapter</a></li></ol></nav></body></html>')
        archive.writestr('OEBPS/cover.png',image.getvalue())


def extra_fixture(item,tmp_path):
    identifier=item['id']; extension=item['input_formats'][0]; path=tmp_path/f'fixture.{extension}'
    value=None
    if identifier in ('lua-to-python', 'lua-to-javascript'):
        value='local total = 0\nfor index = 1, 3 do\n  total = total + index\nend\nprint(total)\n'
    if identifier=='lua-table-to-json':
        value='return {name = "Fixture", values = {1, 2, 3}, enabled = true}\n'
    if item['category']=='Game assets' and extension in ('png','dds','tga','bmp'):
        Image.new('RGB',(8,8),'red').save(path,Image.registered_extensions()['.'+extension]); return path,extension
    if item['category']=='Color tools':
        source=identifier.split('-to-')[0]
        values={'rgb':[51,102,153],'rgba':[51,102,153,.5],'hsl':[210,50,40],'hsla':[210,50,40,.5],'hsv':[210,66.6666666667,60],'cmyk':[66.6666666667,33.3333333333,0,40],'lab':[42.008,-.152,-32.846],'css-color':'rebeccapurple'}
        if identifier=='image-palette': Image.new('RGB',(8,8),'red').save(path,'PNG'); return path,'png'
        value=json.dumps(values[source]) if source in values and not isinstance(values[source],str) else values.get(source,'#336699')
        if identifier=='gradient-css': value='["#336699","#ffffff"]'
    if identifier in ('ebook-inspect','ebook-cover','ebook-extract-chapters','ebook-metadata-edit') or extension=='epub':
        epub(path); return path,'epub'
    if extension=='gpx': value='<gpx xmlns="http://www.topografix.com/GPX/1/1" version="1.1" creator="test"><wpt lat="36" lon="4"><name>A</name></wpt></gpx>'
    if extension=='ttml': value='<tt xmlns="http://www.w3.org/ns/ttml"><body><div><p begin="00:00:01.000" end="00:00:02.000">Bonjour<br/>世界</p></div></body></tt>'
    if identifier=='coordinate-format': value='{"longitude":4,"latitude":36}'
    if identifier=='csv-to-geojson': value='name,longitude,latitude\nA,4,36\n'
    if identifier=='csv-to-vcf': value='FN,EMAIL\nExample Person,person@example.test\n'
    if identifier=='json-to-vcf': value='[{"FN":["Example Person"],"EMAIL;TYPE=HOME":["person@example.test"]}]'
    if identifier=='csv-to-ics': value='SUMMARY,DTSTART;TZID=Europe/Paris\nMeeting,20270101T120000\n'
    if identifier=='json-to-ics': value=json.dumps({'component':'VCALENDAR','properties':[['VERSION','2.0']],'children':[{'component':'VEVENT','properties':[['UID','fixture'],['DTSTART;TZID=Europe/Paris','20270101T120000'],['SUMMARY','Meeting']],'children':[]}]})
    if extension=='mbox': value='From sender@example.test Fri Jan 01 00:00:00 2027\nFrom: sender@example.test\nSubject: Hello\nContent-Type: text/plain; charset=utf-8\n\nBody\n'
    if extension=='wkt': value='POINT (4 36)'
    if identifier=='geojson-to-wkt': value='{"type":"FeatureCollection","features":[{"type":"Feature","properties":{},"geometry":{"type":"Point","coordinates":[4,36]}}]}'
    if identifier in ('parquet-inspect','feather-inspect'):
        import pyarrow as pa
        import pyarrow.parquet as pq
        import pyarrow.feather as feather
        table=pa.table({'name':['A','B'],'value':[1,2]})
        (pq.write_table if identifier=='parquet-inspect' else feather.write_feather)(table,path)
        return path,extension
    if identifier=='geotiff-to-tiff':
        import rasterio
        import numpy as np
        from rasterio.transform import from_origin
        with rasterio.open(path,'w',driver='GTiff',width=2,height=2,count=1,dtype='uint16',crs='EPSG:4326',transform=from_origin(4,36,.01,.01)) as image:
            image.write(np.array([[[1,2],[3,4]]],dtype='uint16'))
        return path,extension
    if identifier in ('sqlite-to-parquet','parquet-to-sqlite'):
        if extension=='sqlite':
            import sqlite3
            with sqlite3.connect(path) as db:
                db.execute('CREATE TABLE data(name TEXT,value INTEGER)'); db.executemany('INSERT INTO data VALUES (?,?)',[('A',1),('B',2)])
        else:
            import pyarrow as pa
            import pyarrow.parquet as pq
            pq.write_table(pa.table({'name':['A','B'],'value':[1,2]}),path)
        return path,extension
    if identifier in ('font-preview','font-glyph-preview','ttf-to-otf','otf-to-ttf'):
        from test_extended import font_fixture
        return font_fixture(tmp_path,extension),extension
    if extension=='docx':
        from docx import Document
        document=Document(); document.add_heading('First chapter',1); document.add_paragraph('Ebook content'); document.save(path)
        return path,extension
    if extension=='pdf':
        from converters.engines import text_pdf
        text_pdf('First chapter\nEbook content',path); return path,extension
    if extension in ('mobi','azw3','fb2') and item['category']=='Ebooks':
        if extension=='fb2': value='<FictionBook xmlns="http://www.gribuser.ru/xml/fictionbook/2.0"><description><title-info><genre>sf</genre><author><first-name>Fixture</first-name><last-name>Author</last-name></author><book-title>Fixture</book-title><lang>en</lang></title-info></description><body><section><title><p>First chapter</p></title><p>Content</p></section></body></FictionBook>'
        else:
            import subprocess
            source=tmp_path/'base.epub'; epub(source)
            subprocess.run(['ebook-convert',str(source),str(path)],check=True,capture_output=True,timeout=120)
            return path,extension
    if extension in ('eps','ps'): value='%!PS-Adobe-3.0 EPSF-3.0\n%%BoundingBox: 0 0 100 100\nnewpath 10 10 moveto 90 90 lineto stroke\nshowpage\n'
    if extension=='dxf': value='0\nSECTION\n2\nENTITIES\n0\nLINE\n8\n0\n10\n0\n20\n0\n30\n0\n11\n10\n21\n10\n31\n0\n0\nENDSEC\n0\nEOF\n'
    if extension=='emf':
        fail=NotImplementedError('EMF fixture generation requires the vector fixture set')
        raise fail
    if value is None: return None
    path.write_text(value,encoding='utf-8')
    return path,extension


def options_for(identifier):
    return {'mat-to-csv':{'allow_metadata_loss':True},'netcdf-to-csv':{'allow_metadata_loss':True},'ebook-metadata-edit':{'title':'Updated fixture'},'svg-to-dxf':{'allow_style_loss':True},'geojson-to-wkt':{'allow_property_loss':True}}.get(identifier,{})
