import csv
import io
import json
import sqlite3
import wave
import zipfile
from pathlib import Path

import pytest

from converters.extended import ExtendedError, REGISTRY, public_registry


def ttf(path):
    from fontTools.fontBuilder import FontBuilder
    from fontTools.pens.ttGlyphPen import TTGlyphPen
    builder=FontBuilder(1000,isTTF=True)
    builder.setupGlyphOrder(['.notdef','A'])
    builder.setupCharacterMap({65:'A'})
    glyphs={}
    for name in ('.notdef','A'):
        pen=TTGlyphPen(None); pen.moveTo((0,0)); pen.lineTo((500,0)); pen.lineTo((500,700)); pen.lineTo((0,700)); pen.closePath(); glyphs[name]=pen.glyph()
    builder.setupGlyf(glyphs)
    builder.setupHorizontalMetrics({'.notdef':(600,0),'A':(600,0)})
    builder.setupHorizontalHeader(ascent=800,descent=-200)
    builder.setupNameTable({'familyName':'Fixture Sans','styleName':'Regular','fullName':'Fixture Sans Regular','psName':'FixtureSans-Regular'})
    builder.setupOS2(); builder.setupPost(); builder.setupMaxp(); builder.save(path)


def otf(path):
    from fontTools.fontBuilder import FontBuilder
    from fontTools.pens.t2CharStringPen import T2CharStringPen
    builder=FontBuilder(1000,isTTF=False)
    builder.setupGlyphOrder(['.notdef','A']); builder.setupCharacterMap({65:'A'})
    builder.setupHorizontalMetrics({'.notdef':(600,0),'A':(600,0)}); builder.setupHorizontalHeader(ascent=800,descent=-200)
    builder.setupNameTable({'familyName':'Fixture Sans','styleName':'Regular','fullName':'Fixture Sans Regular','psName':'FixtureSans-Regular'})
    builder.setupOS2(); builder.setupPost(); builder.setupMaxp(); strings={}
    for name in ('.notdef','A'):
        pen=T2CharStringPen(600,None); pen.moveTo((0,0)); pen.lineTo((500,0)); pen.lineTo((500,700)); pen.lineTo((0,700)); pen.closePath(); strings[name]=pen.getCharString()
    builder.setupCFF('FixtureSans-Regular',{'FullName':'Fixture Sans Regular','FamilyName':'Fixture Sans','Weight':'Regular'},strings,{})
    builder.save(path)


def font_fixture(tmp_path, kind):
    path=tmp_path/f'fixture.{kind}'
    base=tmp_path/'base.ttf'
    cff=tmp_path/'base.otf'
    ttf(base); otf(cff)
    from fontTools.ttLib import TTFont
    source=TTFont(cff if kind=='otf' else base)
    if kind in ('woff','woff2'):
        source=TTFont(cff if kind=='woff-cff' else base)
        source.flavor=kind.split('-')[0]
        source.save(path)
    elif kind in ('woff-cff','woff2-cff'):
        source=TTFont(cff); source.flavor=kind.split('-')[0]; source.save(path)
    elif kind=='ttf': base.replace(path)
    elif kind=='otf': cff.replace(path)
    return path


def fixture_for(item,tmp_path):
    from fixtures import extra_fixture
    extra=extra_fixture(item,tmp_path)
    if extra is not None: return extra
    identifier=item['id']; extension=item['input_formats'][0]
    if identifier=='media-inspect': extension='wav'
    if item['category']=='3D models':
        import trimesh
        extension=item['input_formats'][0]
        path=tmp_path/f'fixture.{extension}'
        if extension=='obj':
            path.write_text('o triangle\nv 0 0 0\nv 1 0 0\nv 0 1 0\nf 1 2 3\n')
        else:
            scene=trimesh.Scene(trimesh.creation.box())
            if extension=='gltf':
                source=tmp_path/'fixture.glb'; source.write_bytes(scene.export(file_type='glb'))
                from converters.extended import _model_convert
                _model_convert([str(source)],str(path),'gltf',{},['fixture.glb'],'glb-to-gltf')
            else:
                exported=scene.export(file_type=extension)
                path.write_bytes(exported.encode('utf-8') if isinstance(exported,str) else exported)
        return path,extension
    if identifier in {'csv-to-parquet','parquet-to-csv','json-to-parquet','parquet-to-json','csv-to-feather','feather-to-csv','npy-to-csv','npz-to-csv','csv-to-npy','mat-to-csv','netcdf-to-csv','netcdf-to-json','csv-preview','json-preview','npy-inspect','npz-inspect','fits-inspect','hdf5-inspect','netcdf-inspect'}:
        if identifier not in ('csv-to-parquet','parquet-to-csv','json-to-parquet','parquet-to-json','csv-to-feather','feather-to-csv','csv-preview','json-preview','hdf5-inspect'):
            import numpy as np
        extension=item['input_formats'][0]
        path=tmp_path/f'fixture.{extension}'
        if identifier in ('csv-to-parquet','csv-to-feather','csv-preview'):
            path.write_text('name,value\nA,1\nB,2\n')
        elif identifier=='csv-to-npy':
            path.write_text('1,2\n3,4\n')
        elif identifier in ('json-to-parquet','json-preview'):
            path.write_text('[{"name":"A","value":1},{"name":"B","value":2}]')
        elif identifier in ('parquet-to-csv','parquet-to-json'):
            import pyarrow as pa
            import pyarrow.parquet as pq
            pq.write_table(pa.table({'name':['A','B'],'value':[1,2]}),path)
        elif identifier=='feather-to-csv':
            import pyarrow as pa
            import pyarrow.feather as feather
            feather.write_feather(pa.table({'name':['A','B'],'value':[1,2]}),path)
        elif identifier=='npy-to-csv':
            with path.open('wb') as handle: np.save(handle,np.array([[1,2],[3,4]],dtype=np.int32),allow_pickle=False)
        elif identifier=='npz-to-csv':
            with path.open('wb') as handle: np.savez(handle,values=np.array([[1,2],[3,4]],dtype=np.int32))
        elif identifier=='npy-inspect':
            with path.open('wb') as handle: np.save(handle,np.array([[1,2],[3,4]],dtype=np.int32),allow_pickle=False)
        elif identifier=='npz-inspect':
            with path.open('wb') as handle: np.savez(handle,values=np.array([[1,2],[3,4]],dtype=np.int32))
        elif identifier=='mat-to-csv':
            from scipy.io import savemat
            savemat(path,{'values':np.array([[1,2],[3,4]])})
        elif identifier in ('netcdf-to-csv','netcdf-to-json','netcdf-inspect'):
            import netCDF4
            with netCDF4.Dataset(path,'w') as dataset:
                dataset.createDimension('row',2); dataset.createDimension('column',2)
                variable=dataset.createVariable('values','i4',('row','column')); variable[:]=np.array([[1,2],[3,4]])
        elif identifier=='hdf5-inspect':
            import h5py
            with h5py.File(path,'w') as file: file.create_dataset('values',data=np.array([[1,2],[3,4]]))
        elif identifier=='fits-inspect':
            from astropy.io import fits
            fits.PrimaryHDU(np.array([[1,2],[3,4]],dtype=np.int16)).writeto(path)
        return path,extension
    if identifier in ('ttf-to-woff','ttf-to-woff2','font-inspect'):
        if identifier=='font-inspect': extension='ttf'
        path=font_fixture(tmp_path,'ttf')
    elif identifier in ('otf-to-woff','otf-to-woff2'):
        extension='otf'; path=font_fixture(tmp_path,'otf')
    elif identifier in ('woff-to-ttf','woff-to-otf'):
        extension='woff'; path=font_fixture(tmp_path,'woff' if identifier.endswith('ttf') else 'woff-cff')
    elif identifier in ('woff2-to-ttf','woff2-to-otf'):
        extension='woff2'; path=font_fixture(tmp_path,'woff2' if identifier.endswith('ttf') else 'woff2-cff')
    else:
        samples={
            'srt':'1\n00:00:01,000 --> 00:00:02,000\nBonjour\n',
            'vtt':'WEBVTT\n\n00:00:01.000 --> 00:00:02.000\nBonjour\n',
            'sbv':'0:00:01.000,0:00:02.000\nBonjour\n',
            'ass':'[Script Info]\n[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\nDialogue: 0,0:00:01.00,0:00:02.00,Default,,0,0,0,,Bonjour\n',
            'geojson':'{"type":"FeatureCollection","features":[{"type":"Feature","properties":{"name":"A"},"geometry":{"type":"Point","coordinates":[4,36]}}]}',
            'kml':'<kml xmlns="http://www.opengis.net/kml/2.2"><Document><Placemark><name>A</name><Point><coordinates>4,36</coordinates></Point></Placemark></Document></kml>',
            'csv':'name,value\nA,1\nB,2\n',
            'json':'[{"name":"A","value":1},{"name":"B","value":2}]',
            'sqlite':'',
            'sql':'CREATE TABLE data (name TEXT, value INTEGER); INSERT INTO data VALUES (\'A\',1);',
            'yaml':'name: A\nvalue: 1\n',
            'xml':'<root><name>A</name><value>1</value></root>',
            'txt':'hello, world\n',
            'html':'<h1>Hello</h1><p>World</p>',
            'md':'# Hello\n\nWorld\n',
            'css':'a { color: red; margin: 0; }',
            'rtf':'{\\rtf1 Hello}',
            'eml':'From: a@example.test\nTo: b@example.test\nSubject: Hello\nContent-Type: text/plain; charset=utf-8\n\nBody\n',
            'vcf':'BEGIN:VCARD\nVERSION:3.0\nFN:Example Person\nEMAIL:person@example.test\nEND:VCARD\n',
            'ics':'BEGIN:VCALENDAR\nBEGIN:VEVENT\nSUMMARY:Meeting\nDTSTART;TZID=Europe/Paris:20270101T120000\nEND:VEVENT\nEND:VCALENDAR\n',
            'svg':'<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10" viewBox="0 0 10 10"><title>Fixture</title><rect width="10" height="10" fill="#336699"/></svg>',
            'mp4':'',
        }
        if identifier in ('hex-to-rgb','hex-to-hsl','hex-to-cmyk','color-contrast'):
            samples['txt']='#336699'
        value=samples.get(extension)
        if extension=='sqlite':
            path=tmp_path/'fixture.sqlite'; db=sqlite3.connect(path); db.execute('CREATE TABLE data(name TEXT,value INTEGER)'); db.execute('INSERT INTO data VALUES (?,?)',('A',1)); db.commit(); db.close(); return path,extension
        if extension=='xlsx':
            import openpyxl
            path=tmp_path/'fixture.xlsx'; workbook=openpyxl.Workbook(); sheet=workbook.active; sheet.title='data'; sheet.append(['name','value']); sheet.append(['A',1]); workbook.save(path); return path,extension
        if extension=='mp4':
            path=tmp_path/'fixture.mp4'; path.write_bytes(b'not a media file'); return path,extension
        if extension=='wav':
            path=tmp_path/'fixture.wav'
            with wave.open(str(path),'wb') as output:
                output.setnchannels(1); output.setsampwidth(2); output.setframerate(8000); output.writeframes(b'\x00\x00'*800)
            return path,extension
        if value is None:
            raise AssertionError(f'No real fixture for registered converter {identifier}')
        path=tmp_path/f'fixture.{extension}'; path.write_text(value,encoding='utf-8')
    return path,extension


@pytest.mark.parametrize('item',[item for item in REGISTRY],ids=[item['id'] for item in REGISTRY])
def test_registered_conversion_produces_inspectable_output(item,tmp_path):
    status=next(value for value in public_registry() if value['id']==item['id'])
    if not status['available']:
        pytest.skip('Missing optional conversion engine: '+', '.join(status['missing_dependencies']))
    path,extension=fixture_for(item,tmp_path)
    output=tmp_path/f'output.{item["output_formats"][0]}'
    item['handler']([str(path)],str(output),item['output_formats'][0],__import__('fixtures').options_for(item['id']),[f'fixture.{extension}'],item['id'])
    assert output.is_file() and output.stat().st_size>0
    if output.suffix=='.json': json.loads(output.read_text(encoding='utf-8'))
    if output.suffix=='.sqlite':
        with sqlite3.connect(output) as db: assert db.execute('PRAGMA quick_check').fetchone()[0]=='ok'
    if output.suffix=='.woff':
        from fontTools.ttLib import TTFont
        assert 'name' in TTFont(output)
    if output.suffix=='.woff2':
        from fontTools.ttLib import TTFont
        assert 'name' in TTFont(output)
    if output.suffix=='.ttf':
        from fontTools.ttLib import TTFont
        assert 'glyf' in TTFont(output)
    if output.suffix=='.otf':
        from fontTools.ttLib import TTFont
        assert 'CFF ' in TTFont(output)
    if output.suffix=='.kml': ET_root=__import__('xml.etree.ElementTree',fromlist=['ElementTree']).parse(output).getroot(); assert ET_root is not None
    if output.suffix=='.geojson': assert json.loads(output.read_text())['type']=='FeatureCollection'
    if output.suffix=='.csv':
        with output.open(newline='') as handle: assert next(csv.reader(handle))
    if item['category']=='3D models' and output.suffix in ('.obj','.stl','.ply','.off','.glb','.gltf'):
        import trimesh
        from converters.extended import _safe_model_load
        loaded=_safe_model_load(output,output.suffix.lstrip('.'))
        assert loaded.geometry
    if output.suffix=='.npy':
        import numpy as np
        assert np.load(output,allow_pickle=False).shape==(2,2)
    if output.suffix=='.parquet':
        import pyarrow.parquet as parquet
        assert parquet.read_metadata(output).num_rows==2
    if output.suffix=='.feather':
        import pyarrow.feather as feather
        assert feather.read_table(output).num_rows==2


def test_registry_has_unique_ids_and_real_dispatch_functions():
    assert len({item['id'] for item in REGISTRY})==len(REGISTRY)
    assert all(callable(item['handler']) for item in REGISTRY)


def test_invalid_subtitle_and_sqlite_input_fail_without_outputs(tmp_path):
    subtitle=tmp_path/'bad.srt'; subtitle.write_text('not subtitle data')
    item=next(item for item in REGISTRY if item['id']=='srt-to-vtt')
    with pytest.raises(ExtendedError): item['handler']([str(subtitle)],str(tmp_path/'bad.vtt'),'vtt',{},['bad.srt'],item['id'])
    database=tmp_path/'bad.sqlite'; database.write_bytes(b'not sqlite')
    item=next(item for item in REGISTRY if item['id']=='sqlite-to-json')
    with pytest.raises(ExtendedError): item['handler']([str(database)],str(tmp_path/'bad.json'),'json',{},['bad.sqlite'],item['id'])


def test_sql_import_rejects_attachment_and_pragma(tmp_path):
    item=next(item for item in REGISTRY if item['id']=='sql-to-sqlite')
    source=tmp_path/'unsafe.sql'; source.write_text("ATTACH DATABASE '/tmp/untrusted.sqlite' AS other; CREATE TABLE data (value TEXT);")
    with pytest.raises(ExtendedError): item['handler']([str(source)],str(tmp_path/'unsafe.sqlite'),'sqlite',{},['unsafe.sql'],item['id'])


def test_svg_security_rejects_scripts_and_remote_references(tmp_path):
    from converters.extended import ExtendedError
    item=next(item for item in REGISTRY if item['id']=='svg-minify')
    for content in ('<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>','<svg xmlns="http://www.w3.org/2000/svg"><image href="https://example.invalid/x.png"/></svg>'):
        source=tmp_path/'unsafe.svg'; source.write_text(content)
        with pytest.raises(ExtendedError): item['handler']([str(source)],str(tmp_path/'unsafe-out.svg'),'svg',{},['unsafe.svg'],item['id'])
