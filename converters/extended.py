import colorsys
import base64
import csv
import email
import email.policy
import html
import io
import importlib
import json
import math
import mimetypes
import os
import re
import shutil
import sqlite3
import subprocess
import struct
import tempfile
import tarfile
import time
import urllib.parse
import xml.etree.ElementTree as ET
import zipfile
from email.parser import BytesParser
from pathlib import Path

from backend.storage import result_path


class ExtendedError(Exception):
    pass


REGISTRY = []
BY_ID = {}


def register(identifier, name, category, inputs, outputs, description, handler, packages=(), executables=(), options=(), max_size=250, mode='worker', requirements=()):
    if identifier in BY_ID or not callable(handler):
        raise ValueError('Converter IDs must be unique and handlers must be callable')
    item = {'id': identifier, 'name': name, 'category': category, 'input_formats': list(inputs), 'output_formats': list(outputs), 'description': description, 'engine': executables[0] if executables else (packages[0] if packages else 'python-standard-library'), 'required_dependencies': list(requirements) + list(packages) + list(executables), 'options': list(options), 'max_recommended_input_mb': max_size, 'processing_mode': mode, 'documentation': 'docs/conversion-capabilities.md', 'handler': handler, 'packages': tuple(packages), 'executables': tuple(executables)}
    REGISTRY.append(item)
    BY_ID[identifier] = item


def _import_ok(name):
    try:
        module=importlib.import_module(name)
        if name=='numpy':
            module.asarray([0]).shape
        elif name=='pandas':
            module.DataFrame({'value':[0]}).shape
        elif name=='pyarrow':
            module.array([0]).type
        elif name=='scipy':
            importlib.import_module('scipy.io').loadmat
        elif name=='trimesh':
            module.creation.box().bounds
        elif name=='cairosvg':
            module.svg2png(bytestring=b'<svg xmlns="http://www.w3.org/2000/svg" width="1" height="1"/>')
        elif name=='netCDF4':
            dataset=module.Dataset('kakarot-capability-probe',mode='w',diskless=True,persist=False)
            dataset.close()
        elif name=='astropy':
            importlib.import_module('astropy.io.fits').PrimaryHDU
        return True
    except Exception:
        return False


def _executable_ok(name):
    path = shutil.which(name)
    if not path:
        return False
    try:
        result = subprocess.run([path, '-version' if name in ('ffmpeg','ffprobe','gs') else '--version'], stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=3, check=False)
        return result.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


from functools import lru_cache

_import_ok = lru_cache(maxsize=None)(_import_ok)
_executable_ok = lru_cache(maxsize=None)(_executable_ok)


def capability(item):
    missing = [name for name in item['packages'] if not _import_ok(name)]
    missing += [name for name in item['executables'] if not _executable_ok(name)]
    return {'available': not missing, 'status': 'available' if not missing else 'unavailable', 'missing_dependencies': missing}


def executable_available(name):
    return _executable_ok(name)


def public_registry():
    output = []
    for item in REGISTRY:
        status = capability(item)
        output.append({key: value for key, value in item.items() if key not in ('handler', 'packages', 'executables')} | status)
    return output


def detect_format(path, original_name):
    try:
        with open(path, 'rb') as handle:
            data = handle.read(128)
    except OSError as exc:
        raise ExtendedError('Unable to inspect the uploaded file') from exc
    if data.startswith(b'%PDF-'):
        return 'pdf', 'application/pdf', 'pdf-signature'
    if data.startswith(b'\x89PNG\r\n\x1a\n'):
        return 'png', 'image/png', 'png-signature'
    if data.startswith(b'\xff\xd8\xff'):
        return 'jpg', 'image/jpeg', 'jpeg-signature'
    if data.startswith((b'GIF87a', b'GIF89a')):
        return 'gif', 'image/gif', 'gif-signature'
    if data.startswith(b'RIFF') and data[8:12] == b'WEBP':
        return 'webp', 'image/webp', 'webp-signature'
    if data.startswith(b'RIFF') and data[8:12] == b'WAVE': return 'wav','audio/wav','wave-container'
    if data.startswith(b'RIFF') and data[8:12] == b'AVI ': return 'avi','video/x-msvideo','avi-container'
    if data.startswith(b'fLaC'): return 'flac','audio/flac','flac-signature'
    if data.startswith(b'ID3') or len(data)>1 and data[0]==0xff and data[1]&0xe0==0xe0: return 'mp3','audio/mpeg','mpeg-audio-signature'
    if data.startswith(b'OggS'):
        with open(path,'rb') as handle: header=handle.read(1024*1024)
        return ('opus' if b'OpusHead' in header else 'ogg'),'audio/ogg','ogg-container'
    if data.startswith(b'FORM') and data[8:12] in (b'AIFF',b'AIFC'): return 'aiff','audio/aiff','aiff-container'
    if len(data)>=12 and data[4:8]==b'ftyp':
        brand=data[8:12]
        if brand in (b'heic', b'heix', b'hevc', b'hevx', b'mif1', b'msf1'):
            return 'heic', 'image/heic', 'heif-container'
        if brand in (b'avif', b'avis'):
            return 'avif', 'image/avif', 'avif-container'
        if brand==b'qt  ': return 'mov','video/quicktime','quicktime-container'
        if brand.startswith(b'M4A'): return 'm4a','audio/mp4','iso-media-container'
        return 'mp4','video/mp4','iso-media-container'
    if data.startswith(b'\x1aE\xdf\xa3'):
        with open(path,'rb') as handle: header=handle.read(1024*1024)
        return ('webm' if b'webm' in header.lower() else 'mkv'),'video/webm' if b'webm' in header.lower() else 'video/x-matroska','ebml-container'
    if data.startswith(b'PK\x03\x04'):
        try:
            with zipfile.ZipFile(path) as archive:
                entries = archive.infolist()
                names = {entry.filename for entry in entries[:10000]}
                mimetype = next((entry for entry in entries[:10] if entry.filename == 'mimetype'), None)
                if mimetype and mimetype.file_size <= 128 and mimetype.compress_type == zipfile.ZIP_STORED and archive.read(mimetype) == b'application/epub+zip':
                    return 'epub', 'application/epub+zip', 'epub-container'
                if 'word/document.xml' in names: return 'docx', 'application/vnd.openxmlformats-officedocument.wordprocessingml.document', 'docx-container'
                if 'xl/workbook.xml' in names: return 'xlsx', 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', 'xlsx-container'
                if 'ppt/presentation.xml' in names: return 'pptx', 'application/vnd.openxmlformats-officedocument.presentationml.presentation', 'pptx-container'
                if mimetype and mimetype.file_size <= 128 and archive.read(mimetype) == b'application/vnd.oasis.opendocument.text':
                    return 'odt', 'application/vnd.oasis.opendocument.text', 'opendocument-container'
                if any(name.lower().endswith('.kml') for name in names): return 'kmz', 'application/vnd.google-earth.kmz', 'kml-archive'
                if any(name.lower().endswith('.shp') for name in names): return 'shpzip', 'application/zip', 'shapefile-archive'
                if any(name.endswith('.npy') for name in names): return 'npz', 'application/x-npz', 'numpy-archive-content'
        except (OSError, zipfile.BadZipFile):
            pass
        return 'zip', 'application/zip', 'zip-signature'
    if data.startswith((b'OTTO',)):
        return 'otf', 'font/otf', 'opentype-signature'
    if data.startswith(b'wOF2'):
        return 'woff2', 'font/woff2', 'woff2-signature'
    if data.startswith(b'wOFF'):
        return 'woff', 'font/woff', 'woff-signature'
    if data.startswith(b'\x00\x01\x00\x00'):
        return 'ttf', 'font/ttf', 'truetype-signature'
    if data.startswith(b'SQLite format 3\x00'):
        with open(path, 'rb') as handle:
            handle.seek(68)
            if handle.read(4) == b'GPKG': return 'gpkg', 'application/geopackage+sqlite3', 'geopackage-application-id'
        return 'sqlite', 'application/vnd.sqlite3', 'sqlite-signature'
    if data.startswith(b'\x89HDF\r\n\x1a\n'):
        with open(path,'rb') as handle: hdf_head=handle.read(1024*1024)
        if b'_NCProperties' in hdf_head: return 'netcdf','application/x-netcdf','netcdf4-hdf5-container'
        return 'hdf5', 'application/x-hdf5', 'hdf5-signature'
    if data.startswith((b'CDF\x01', b'CDF\x02', b'CDF\x05')):
        return 'netcdf', 'application/x-netcdf', 'netcdf-signature'
    if data.startswith(b'GRIB'):
        return 'grib', 'application/x-grib', 'grib-signature'
    if data.startswith(b'SIMPLE  ='):
        return 'fits', 'application/fits', 'fits-header'
    if data.startswith(b'ARROW1'):
        return 'feather', 'application/vnd.apache.arrow.file', 'arrow-signature'
    if data.startswith(b'PAR1'):
        return 'parquet', 'application/vnd.apache.parquet', 'parquet-signature'
    if data.startswith(b'\x93NUMPY'):
        return 'npy', 'application/x-npy', 'numpy-signature'
    if data.startswith(b'MATLAB 5.0 MAT-file'):
        return 'mat', 'application/x-matlab-data', 'matlab-v5-header'
    if data.startswith(b'8BPS'):
        return 'psd', 'image/vnd.adobe.photoshop', 'photoshop-signature'
    if data.startswith(b'gimp xcf '):
        return 'xcf', 'image/x-xcf', 'gimp-xcf-signature'
    if data.startswith(b'7z\xbc\xaf\x27\x1c'):
        return '7z', 'application/x-7z-compressed', '7zip-signature'
    if len(data) >= 84:
        try:
            import struct
            faces = struct.unpack('<I', data[80:84])[0]
            if faces and 84 + faces * 50 == Path(path).stat().st_size:
                return 'stl', 'model/stl', 'binary-stl-length'
        except (OSError, struct.error):
            pass
    if len(data) >= 68 and data[60:68] in (b'BOOKMOBI', b'TEXtREAd'):
        if data[60:68]==b'BOOKMOBI':
            try:
                offset=struct.unpack('>I',data[78:82])[0]
                with open(path,'rb') as handle:
                    handle.seek(offset+16); mobi=handle.read(24)
                if mobi[:4]==b'MOBI' and len(mobi)>=24 and struct.unpack('>I',mobi[20:24])[0]>=8:
                    return 'azw3','application/vnd.amazon.ebook','mobi-kf8-container'
            except (OSError,struct.error): pass
        return 'mobi', 'application/x-mobipocket-ebook', 'palm-database-signature'
    if data.startswith(b'%!PS'):
        return ('eps' if b'EPSF' in data else 'ps'), 'application/postscript', 'postscript-signature'
    if data.startswith(b'glTF'):
        return 'glb', 'model/gltf-binary', 'gltf-binary-signature'
    if data.startswith(b'Kaydara FBX Binary'):
        return 'fbx', 'application/octet-stream', 'fbx-signature'
    if data.startswith(b'MM') and len(data) >= 6 and struct.unpack('<I', data[2:6])[0] == Path(path).stat().st_size:
        return '3ds', 'application/x-3ds', '3ds-chunk-header'
    try:
        from PIL import Image
        with Image.open(path) as image:
            image_format = image.format.lower()
            aliases = {'jpeg':'jpg','tiff':'tiff','jpeg2000':'jp2','ppm':'ppm','dib':'bmp'}
            detected = aliases.get(image_format, image_format)
            return detected, Image.MIME.get(image.format, 'application/octet-stream'), 'decoded-image-header'
    except Exception:
        pass
    try:
        if tarfile.is_tarfile(path):
            return 'tar', 'application/x-tar', 'tar-container'
    except (OSError, tarfile.TarError):
        pass
    with open(path, 'rb') as handle:
        raw = handle.read(1024 * 1024)
    try:
        text = raw.decode('utf-8-sig')
    except UnicodeDecodeError:
        return 'unknown', 'application/octet-stream', 'unrecognized-signature'
    stripped = text.lstrip()
    if stripped.startswith(('ply\n','ply\r\n')): return 'ply', 'application/octet-stream', 'ply-header'
    if stripped.startswith(('OFF\n','OFF\r\n')): return 'off', 'application/octet-stream', 'off-header'
    if re.search(r'(?m)^\s*v\s+-?\d',text): return 'obj', 'text/plain', 'obj-vertex-record'
    if re.search(r'(?im)^\s*solid(?:\s+[^\r\n]*)?\s*$', text[:4096]) and re.search(r'(?im)^\s*facet\s+normal\s+', text) and re.search(r'(?im)^\s*vertex\s+', text): return 'stl', 'model/stl', 'ascii-stl-structure'
    if re.search(r'(?is)^\s*(?:0\s*\r?\nSECTION\s*\r?\n|999\s*\r?\n)', text): return 'dxf', 'application/dxf', 'dxf-records'
    if re.match(r'(?is)^\s*(?:POINT|LINESTRING|POLYGON|MULTIPOINT|MULTILINESTRING|MULTIPOLYGON|GEOMETRYCOLLECTION)\s*\(', text): return 'wkt', 'text/plain', 'wkt-geometry'
    if stripped.startswith(('BEGIN:VCARD', 'begin:vcard')): return 'vcf', 'text/vcard', 'vcard-content'
    if stripped.upper().startswith('BEGIN:VCALENDAR'): return 'ics', 'text/calendar', 'icalendar-content'
    if stripped.startswith('WEBVTT'): return 'vtt', 'text/vtt', 'webvtt-header'
    if stripped.startswith('{\\rtf'): return 'rtf', 'application/rtf', 'rtf-header'
    if stripped.startswith('From '): return 'mbox', 'application/mbox', 'mbox-envelope'
    if re.match(r'(?im)^(?:From:|Date:|Subject:|To:|Message-ID:)', stripped): return 'eml', 'message/rfc822', 'email-headers'
    if re.match(r'(?is)^\s*(?:--[^\n]*\n\s*)?(?:BEGIN\s+TRANSACTION\s*;\s*)?(?:CREATE\s+TABLE|INSERT\s+INTO)\b',text): return 'sql', 'application/sql', 'sql-statement'
    if stripped.startswith('[Script Info]'): return 'ass', 'text/x-ssa', 'subtitle-header'
    if len(raw) < 1024 * 1024:
        from .lua import looks_like_lua
        if looks_like_lua(text): return 'lua', 'text/x-lua', 'lua-token-structure'
    if re.match(r'(?is)^\s*(?:<!doctype\s+html|<(?:html|head|body|h[1-6]|p|div|article|section)\b)', text): return 'html', 'text/html', 'html-structure'
    if re.match(r'(?s)^\s*(?:/\*.*?\*/\s*)?(?:[.#:@*\w][^{]*\{[^}]*:[^}]*\})', text): return 'css', 'text/css', 'css-rule-structure'
    if re.search(r'(?m)^\s*\d{1,2}:\d{2}:\d{2}[,.]\d{1,3}\s+-->\s+\d{1,2}:\d{2}:\d{2}[,.]\d{1,3}', text): return 'srt', 'application/x-subrip', 'subtitle-timing'
    if re.search(r'(?m)^\d{1,2}:\d{2}:\d{2}\.\d{3},\d{1,2}:\d{2}:\d{2}\.\d{3}$', text): return 'sbv', 'text/x-sbv', 'subtitle-timing'
    if stripped.startswith(('{', '[')):
        try:
            obj=json.loads(text)
            if isinstance(obj,dict) and isinstance(obj.get('asset'),dict) and obj['asset'].get('version') and isinstance(obj.get('scenes'),list) and isinstance(obj.get('nodes'),list):
                return 'gltf', 'model/gltf+json', 'gltf-document-structure'
            if isinstance(obj, dict) and obj.get('type') in ('Feature','FeatureCollection','Point','LineString','Polygon','MultiPoint','MultiPolygon','MultiLineString','GeometryCollection'):
                return 'geojson', 'application/geo+json', 'geojson-content'
            return 'json', 'application/json', 'json-content'
        except json.JSONDecodeError:
            if Path(path).stat().st_size>len(raw) and len(stripped)>1:
                probe=stripped[1:].lstrip()
                try:
                    first,_=json.JSONDecoder().raw_decode(probe)
                    if stripped.startswith('[') or isinstance(first,str) and ':' in probe:
                        return 'json','application/json','json-prefix-structure'
                except json.JSONDecodeError: pass
    if stripped.startswith('<'):
        try:
            from defusedxml import ElementTree as SafeET
            if Path(path).stat().st_size>len(raw):
                root=next(SafeET.iterparse(path,events=('start',)))[1]
            else: root=SafeET.fromstring(text)
            tag=root.tag.rsplit('}',1)[-1].lower()
            if tag == 'kml': return 'kml', 'application/vnd.google-earth.kml+xml', 'kml-xml-root'
            if tag == 'gpx': return 'gpx', 'application/gpx+xml', 'gpx-xml-root'
            if tag == 'fictionbook': return 'fb2', 'application/xml', 'fictionbook-xml-root'
            if tag == 'collada': return 'dae', 'model/vnd.collada+xml', 'collada-xml-root'
            if tag == 'svg':
                if any(element.tag.rsplit('}',1)[-1].lower() in ('font','glyph','missing-glyph') for element in root.iter()):
                    return 'svgfont', 'image/svg+xml', 'svg-font-structure'
                return 'svg', 'image/svg+xml', 'svg-xml-root'
            if tag in ('html','!doctype'): return 'html', 'text/html', 'html-document'
            if tag in ('tt','ttml'): return 'ttml', 'application/ttml+xml', 'ttml-xml-root'
            return 'xml', 'application/xml', 'xml-root'
        except Exception:
            if re.match(r'(?is)^\s*(?:<!doctype\s+html|<html\b)', text): return 'html', 'text/html', 'html-document'
    if re.match(r'(?m)^\s*(?:---\s*$|[A-Za-z0-9_.-]+:[ \t])', text):
        try:
            import yaml
            parsed=yaml.safe_load(text)
            if isinstance(parsed,(dict,list)): return 'yaml', 'application/yaml', 'yaml-parse'
        except Exception:
            pass
    if re.match(r'(?m)^\s*(?:#{1,6}\s+|```|[-*+]\s+|>\s+)', text) and len(text)<1024*1024:
        return 'md', 'text/markdown', 'markdown-structure'
    if '\x00' not in text and len(text) < 1024 * 1024:
        if '\t' in text.splitlines()[0] if text.splitlines() else False:
            try:
                rows=[line.split('\t') for line in text.splitlines()[:20]]
                if len(rows[0])>1 and all(len(row)==len(rows[0]) for row in rows[1:]): return 'tsv','text/tab-separated-values','tabular-text'
            except Exception:
                pass
        try:
            dialect=csv.Sniffer().sniff(text[:8192], delimiters=',;\t|')
            rows=list(csv.reader(text.splitlines()[:20], dialect))
            if rows and len(rows[0]) > 1 and any(len(row)==len(rows[0]) for row in rows[1:]):
                return 'csv', 'text/csv', 'delimited-text'
        except csv.Error:
            pass
    if text and '\x00' not in text:
        return 'txt', 'text/plain; charset=utf-8', 'utf8-text'
    return 'unknown', 'application/octet-stream', 'unrecognized-signature'

def _gltf_document(path, source_format):
    if source_format=='gltf':
        document=json.loads(Path(path).read_text(encoding='utf-8'))
    elif source_format=='glb':
        content=Path(path).read_bytes()
        if len(content)<20:
            raise ExtendedError('GLB header is invalid')
        magic,version,length=struct.unpack_from('<4sII',content,0)
        if magic!=b'glTF' or version!=2 or length!=len(content):
            raise ExtendedError('GLB header is invalid')
        chunk_length,chunk_type=struct.unpack_from('<II',content,12)
        if chunk_type!=0x4e4f534a or chunk_length>len(content)-20:
            raise ExtendedError('GLB JSON chunk is invalid')
        document=json.loads(content[20:20+chunk_length].rstrip(b' \t\r\n\x00').decode('utf-8'))
    else:
        return None
    if not isinstance(document,dict):
        raise ExtendedError('glTF document is invalid')
    for resource in list(document.get('buffers',[]))+list(document.get('images',[])):
        uri=resource.get('uri')
        if uri and not uri.startswith('data:'):
            raise ExtendedError('glTF external resources are not accepted; embed buffers and images first')
    return document

def _safe_model_load(path, source_format):
    if Path(path).stat().st_size>100*1024*1024:
        raise ExtendedError('3D model input exceeds the 100 MiB processing limit')
    if source_format in ('gltf','glb'):
        _gltf_document(path,source_format)
    if source_format=='obj':
        try:
            if re.search(r'(?im)^\s*mtllib\s+',Path(path).read_text(encoding='utf-8-sig')):
                raise ExtendedError('OBJ material libraries must be embedded separately and are not loaded')
        except UnicodeError as exc:
            raise ExtendedError('OBJ input is not valid UTF-8 text') from exc
    import trimesh
    try:
        scene=trimesh.load(str(path),file_type=source_format,force='scene',process=False)
    except Exception as exc:
        raise ExtendedError('The 3D model is invalid or this format is not supported by the installed engine') from exc
    if not isinstance(scene,trimesh.Scene):
        scene=trimesh.Scene(scene)
    if not scene.geometry:
        raise ExtendedError('The 3D model contains no mesh geometry')
    return scene

def _export_gltf(scene):
    exported=scene.export(file_type='gltf')
    if isinstance(exported,dict):
        main=next((value for name,value in exported.items() if str(name).lower().endswith('.gltf')),None)
        if main is None:
            raise ExtendedError('The glTF exporter did not create a scene document')
        document=json.loads(main.decode('utf-8') if isinstance(main,bytes) else main)
        resources={Path(str(name)).name:value for name,value in exported.items() if not str(name).lower().endswith('.gltf')}
    else:
        document=json.loads(exported.decode('utf-8') if isinstance(exported,bytes) else exported)
        resources={}
    import mimetypes
    for collection in ('buffers','images'):
        for item in document.get(collection,[]):
            uri=item.get('uri')
            if not uri or uri.startswith('data:'):
                continue
            resource=resources.get(Path(urllib.parse.unquote(uri)).name)
            if resource is None:
                raise ExtendedError('The glTF output references an unavailable embedded resource')
            if isinstance(resource,str):
                resource=resource.encode('utf-8')
            media=item.get('mimeType') or mimetypes.guess_type(uri)[0] or 'application/octet-stream'
            item['uri']=f'data:{media};base64,'+base64.b64encode(resource).decode('ascii')
    return json.dumps(document,separators=(',',':'),ensure_ascii=False).encode('utf-8')

def _model_convert(files,dst,output_format,options,original_names,identifier):
    source=Path(original_names[0]).suffix.lower().lstrip('.')
    scene=_safe_model_load(files[0],source)
    try:
        if output_format=='gltf':
            content=_export_gltf(scene)
        else:
            content=scene.export(file_type=output_format)
            if isinstance(content,str): content=content.encode('utf-8')
            if not isinstance(content,(bytes,bytearray)):
                raise ExtendedError('The selected model output is not a single-file format')
        Path(dst).write_bytes(content)
    except ExtendedError:
        raise
    except Exception as exc:
        raise ExtendedError('The 3D model could not be exported in the selected format') from exc

def _model_inspect(files,dst,output_format,options,original_names,identifier):
    source=Path(original_names[0]).suffix.lower().lstrip('.')
    scene=_safe_model_load(files[0],source)
    geometries=list(scene.geometry.values())
    bounds=scene.bounds
    data={'format':source,'geometry_count':len(geometries),'vertex_count':sum(len(getattr(mesh,'vertices',[])) for mesh in geometries),'face_count':sum(len(getattr(mesh,'faces',[])) for mesh in geometries),'bounding_box':bounds.tolist() if bounds is not None else None,'geometry_types':sorted({type(mesh).__name__ for mesh in geometries})}
    Path(dst).write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')


def inspect_metadata(path, file_format):
    size = Path(path).stat().st_size
    metadata = {'size_bytes': size}
    if file_format in ('png','jpg','gif','webp','bmp','tiff','ico','avif','pcx','tga','dds','jp2','j2k','ppm','pbm','pgm','pnm','cur','psd'):
        try:
            from PIL import Image
            with Image.open(path) as image:
                metadata.update({'width': image.width, 'height': image.height, 'mode': image.mode, 'frames': getattr(image, 'n_frames', 1), 'image_format': image.format})
        except Exception:
            pass
    elif file_format == 'pdf':
        try:
            from pypdf import PdfReader
            reader = PdfReader(path, strict=False)
            metadata.update({'pages': len(reader.pages), 'encrypted': reader.is_encrypted, 'document_info': {str(key).lstrip('/'): str(value) for key, value in (reader.metadata or {}).items()}})
        except Exception:
            metadata['pages'] = None
    elif file_format in ('ttf','otf','woff','woff2'):
        try:
            from fontTools.ttLib import TTFont
            font = TTFont(path, lazy=True)
            names = font['name'].names if 'name' in font else []
            records = {}
            for record in names:
                if record.nameID in (1,2,4,6,16,17):
                    try: records.setdefault(str(record.nameID), record.toUnicode())
                    except Exception: pass
            metadata.update({'family': records.get('16') or records.get('1'), 'style': records.get('17') or records.get('2'), 'glyphs': len(font.getGlyphOrder()), 'tables': sorted(font.keys())})
            font.close()
        except Exception:
            pass
    elif file_format in ('obj','stl','ply','off','glb','gltf','3ds','dae','fbx'):
        if size<=100*1024*1024:
            try:
                scene=_safe_model_load(path,file_format)
                meshes=list(scene.geometry.values())
                bounds=scene.bounds
                metadata.update({'geometry_count':len(meshes),'vertices':sum(len(getattr(mesh,'vertices',[])) for mesh in meshes),'faces':sum(len(getattr(mesh,'faces',[])) for mesh in meshes),'bounding_box':bounds.tolist() if bounds is not None else None})
            except Exception:
                metadata['model_inspection']='unavailable for this input or runtime'
        else:
            metadata['model_inspection']='file exceeds the 100 MiB inspection limit'
    elif file_format == 'sqlite':
        connection = None
        try:
            connection = sqlite3.connect(f'file:{Path(path).resolve().as_posix()}?mode=ro', uri=True, timeout=2)
            connection.enable_load_extension(False)
            metadata['tables'] = [row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
        except sqlite3.Error:
            metadata['database'] = 'unreadable'
        finally:
            if connection: connection.close()
    elif file_format in ('mp3','wav','flac','ogg','opus','aac','m4a','aiff','mp4','mkv','mov','avi','webm','gif'):
        executable=shutil.which('ffprobe')
        if executable and _executable_ok('ffprobe'):
            try:
                result=subprocess.run([executable,'-v','error','-show_format','-show_streams','-of','json',str(path)],stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=30,check=True)
                probe=json.loads(result.stdout)
                metadata['media']=probe.get('format',{})
                metadata['streams']=[{key:stream.get(key) for key in ('codec_type','codec_name','width','height','duration','bit_rate','sample_rate','channels','avg_frame_rate') if key in stream} for stream in probe.get('streams',[])]
            except (OSError,subprocess.SubprocessError,json.JSONDecodeError):
                metadata['media']='metadata unavailable'
    elif file_format in ('zip','epub'):
        try:
            with zipfile.ZipFile(path) as archive:
                entries = archive.infolist()
                metadata.update({'entry_count': len(entries), 'uncompressed_bytes': sum(entry.file_size for entry in entries), 'entries': [entry.filename for entry in entries[:200]]})
        except (OSError, zipfile.BadZipFile):
            pass
    elif file_format in ('csv','txt','json','xml','html','yaml','md','srt','vtt','sbv','ass','ssa','ics','vcf','eml') and size <= 1024 * 1024:
        try:
            text = Path(path).read_text(encoding='utf-8-sig')
            metadata.update({'encoding': 'utf-8', 'characters': len(text), 'lines': text.count('\n') + bool(text)})
            if file_format == 'csv':
                reader = csv.reader(text.splitlines())
                first = next(reader, [])
                metadata.update({'columns': len(first), 'headers': first[:100]})
        except (OSError, UnicodeError):
            metadata['text'] = 'not valid UTF-8'
    return metadata


def _font(files, dst, output_format, options, original_names, identifier=None):
    from fontTools.ttLib import TTFont
    source_format = Path(original_names[0]).suffix.lower().lstrip('.')
    try:
        font = TTFont(files[0], recalcBBoxes=False, recalcTimestamp=False)
        outline = 'glyf' if 'glyf' in font else 'CFF' if 'CFF ' in font or 'CFF2' in font else None
        if output_format in ('ttf', 'otf'):
            expected = 'glyf' if output_format == 'ttf' else 'CFF'
            if expected != outline:
                raise ExtendedError('This font uses a different outline type; changing TTF and OTF outlines is not supported')
            font.flavor = None
        elif output_format in ('woff', 'woff2'):
            font.flavor = output_format
        else:
            raise ExtendedError('Unsupported font output format')
        if source_format not in ('ttf', 'otf', 'woff', 'woff2'):
            raise ExtendedError('This input font container is unsupported')
        font.save(dst)
    except ExtendedError:
        raise
    except Exception as exc:
        raise ExtendedError('Font conversion failed; the file may be invalid or use unsupported tables') from exc


def _font_info(files, dst, output_format, options, original_names, identifier=None):
    from fontTools.ttLib import TTFont
    try:
        font = TTFont(files[0], lazy=True)
        names = font['name'].names if 'name' in font else []
        values = {}
        for record in names:
            if record.nameID in (1, 2, 4, 6, 16, 17):
                try:
                    values.setdefault(str(record.nameID), record.toUnicode())
                except Exception:
                    continue
        cmap = sorted({code for table in font['cmap'].tables for code in table.cmap}) if 'cmap' in font else []
        data = {'family': values.get('16') or values.get('1'), 'subfamily': values.get('17') or values.get('2'), 'full_name': values.get('4'), 'postscript_name': values.get('6'), 'weight': font['OS/2'].usWeightClass if 'OS/2' in font else None, 'italic': bool(font['head'].macStyle & 2) if 'head' in font else None, 'glyph_count': len(font.getGlyphOrder()), 'character_count': len(cmap), 'characters': [f'U+{code:04X}' for code in cmap[:4096]], 'outline': 'TrueType' if 'glyf' in font else 'CFF/CFF2' if 'CFF ' in font or 'CFF2' in font else 'unknown', 'tables': sorted(font.keys()), 'format': Path(original_names[0]).suffix.lower().lstrip('.')}
        Path(dst).write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')
        font.close()
    except Exception as exc:
        raise ExtendedError('Font metadata could not be read') from exc


def _time_ms(value):
    match = re.fullmatch(r'\s*(\d{1,2}):(\d{2}):(\d{2})[,.](\d{1,3})\s*', value)
    if not match:
        raise ExtendedError('Subtitle timestamp is invalid')
    hour, minute, second, fraction = match.groups()
    if int(minute) > 59 or int(second) > 59:
        raise ExtendedError('Subtitle minutes and seconds must be less than 60')
    return ((int(hour) * 60 + int(minute)) * 60 + int(second)) * 1000 + int(fraction.ljust(3, '0'))


def _stamp(ms, separator=','):
    ms = max(0, ms)
    hours, remainder = divmod(ms, 3600000)
    minutes, remainder = divmod(remainder, 60000)
    seconds, millis = divmod(remainder, 1000)
    return f'{hours:02}:{minutes:02}:{seconds:02}{separator}{millis:03}'


def _parse_srt(text):
    normalized = text.replace('\r\n', '\n').replace('\r', '\n').strip('\ufeff\n ')
    entries = []
    for block in re.split(r'\n\s*\n', normalized):
        lines = block.splitlines()
        timing_index = next((index for index, line in enumerate(lines) if '-->' in line), None)
        if timing_index is None:
            continue
        match = re.fullmatch(r'\s*(\S+)\s*-->\s*(\S+)(?:\s+.*)?', lines[timing_index])
        if not match:
            raise ExtendedError('Subtitle timing line is invalid')
        start, end = map(_time_ms, match.groups())
        if end < start:
            raise ExtendedError('Subtitle cue ends before it starts')
        entries.append((start, end, '\n'.join(lines[timing_index + 1:])))
    if not entries:
        raise ExtendedError('No valid subtitle cues were found')
    return entries


def _subtitle(files, dst, output_format, options, original_names, identifier):
    try:
        text = Path(files[0]).read_text(encoding=options.get('encoding', 'utf-8-sig'))
    except (UnicodeError, LookupError) as exc:
        raise ExtendedError('Subtitle encoding is not supported; choose a valid encoding') from exc
    source = Path(original_names[0]).suffix.lower().lstrip('.')
    if source in ('srt', 'vtt'):
        if source == 'vtt':
            text = re.sub(r'^WEBVTT[^\n]*\n+', '', text.lstrip('\ufeff'), count=1)
            text = re.sub(r'(?m)^\d+\s*\n(?=\d{1,2}:)', '', text)
        entries = _parse_srt(text)
    elif source == 'sbv':
        entries = []
        for block in re.split(r'\n\s*\n', text.replace('\r', '').strip()):
            lines = block.splitlines()
            if not lines or ',' not in lines[0]:
                continue
            pair = lines[0].split(',', 1)
            entries.append((_time_ms(pair[0].replace('.', ',')), _time_ms(pair[1].replace('.', ',')), '\n'.join(lines[1:])))
        if not entries:
            raise ExtendedError('No valid subtitle cues were found')
    elif source in ('ass', 'ssa') and output_format == 'srt':
        entries = []
        for line in text.splitlines():
            if not line.startswith('Dialogue:'):
                continue
            parts = line.split(',', 9)
            if len(parts) != 10:
                continue
            def ass_ms(raw):
                match = re.fullmatch(r'(\d+):(\d{2}):(\d{2})\.(\d{2})', raw.strip())
                if not match:
                    raise ExtendedError('ASS subtitle timestamp is invalid')
                h, m, s, cs = map(int, match.groups())
                return ((h * 60 + m) * 60 + s) * 1000 + cs * 10
            caption = re.sub(r'\{[^}]*\}', '', parts[9]).replace(r'\N', '\n').replace(r'\n', '\n')
            entries.append((ass_ms(parts[1]), ass_ms(parts[2]), caption))
        if not entries:
            raise ExtendedError('No ASS dialogue cues were found')
    else:
        raise ExtendedError('This subtitle format pair is not implemented')
    offset = int(options.get('offset_ms', 0))
    entries = [(max(0, start + offset), max(0, end + offset), caption) for start, end, caption in entries]
    if output_format == 'srt':
        result = '\n\n'.join(f'{index}\n{_stamp(start)} --> {_stamp(end)}\n{caption}' for index, (start, end, caption) in enumerate(entries, 1)) + '\n'
    elif output_format == 'vtt':
        result = 'WEBVTT\n\n' + '\n\n'.join(f'{_stamp(start, ".")} --> {_stamp(end, ".")}\n{caption}' for start, end, caption in entries) + '\n'
    elif output_format == 'sbv':
        result = '\n\n'.join(f'{_stamp(start, ".")},{_stamp(end, ".")}\n{caption}' for start, end, caption in entries) + '\n'
    else:
        raise ExtendedError('This subtitle output format is not supported')
    Path(dst).write_text(result, encoding='utf-8', newline='')


def _geojson(files, dst, output_format, options, original_names, identifier):
    if identifier == 'geojson-to-kml':
        from converters.geospatial import features as validate_features
        validate_features(files[0])
        try:
            data = json.loads(Path(files[0]).read_text(encoding='utf-8'))
        except (UnicodeError, json.JSONDecodeError) as exc:
            raise ExtendedError('GeoJSON input is invalid') from exc
        crs=data.get('crs') if isinstance(data,dict) else None
        if crs:
            name=str(crs.get('properties',{}).get('name','')).lower() if isinstance(crs,dict) else ''
            if name not in ('urn:ogc:def:crs:ogc:1.3:crs84','urn:ogc:def:crs:epsg::4326','epsg:4326'):
                raise ExtendedError('Only WGS84 longitude/latitude GeoJSON coordinates can be written to KML')
        if data.get('type') == 'FeatureCollection': features=data.get('features',[])
        elif data.get('type') == 'Feature': features=[data]
        else: features=[{'type':'Feature','geometry':data,'properties':{}}]
        root = ET.Element('kml', xmlns='http://www.opengis.net/kml/2.2')
        doc = ET.SubElement(root, 'Document')
        for feature in features:
            geometry = feature.get('geometry') or {}
            props = feature.get('properties') or {}
            placemark = ET.SubElement(doc, 'Placemark')
            if props:
                name = props.get('name') or props.get('title')
                if name is not None:
                    ET.SubElement(placemark, 'name').text = str(name)
                desc = {key: value for key, value in props.items() if key not in ('name', 'title')}
                if desc:
                    ET.SubElement(placemark, 'description').text = json.dumps(desc, ensure_ascii=False)
            kind = geometry.get('type')
            coords = geometry.get('coordinates')
            if kind == 'Point':
                node = ET.SubElement(placemark, 'Point')
                ET.SubElement(node, 'coordinates').text = ','.join(map(str, coords[:3]))
            elif kind in ('LineString', 'MultiPoint'):
                node = ET.SubElement(placemark, 'LineString' if kind == 'LineString' else 'MultiGeometry')
                if kind == 'LineString':
                    ET.SubElement(node, 'coordinates').text = ' '.join(','.join(map(str, point[:3])) for point in coords)
                else:
                    for point in coords:
                        p = ET.SubElement(node, 'Point'); ET.SubElement(p, 'coordinates').text = ','.join(map(str, point[:3]))
            elif kind == 'Polygon':
                polygon = ET.SubElement(placemark, 'Polygon')
                for index, ring in enumerate(coords):
                    boundary = ET.SubElement(polygon, 'outerBoundaryIs' if index == 0 else 'innerBoundaryIs')
                    linear = ET.SubElement(boundary, 'LinearRing')
                    ET.SubElement(linear, 'coordinates').text = ' '.join(','.join(map(str, point[:3])) for point in ring)
            else:
                raise ExtendedError('Only Point, MultiPoint, LineString and Polygon geometries are supported')
        ET.ElementTree(root).write(dst, encoding='utf-8', xml_declaration=True)
    elif identifier == 'kml-to-geojson':
        try:
            from defusedxml import ElementTree as SafeET
            root = SafeET.parse(files[0]).getroot()
        except ET.ParseError as exc:
            raise ExtendedError('KML input is invalid') from exc
        if root.tag.rsplit('}',1)[-1] != 'kml': raise ExtendedError('KML root is invalid')
        features = []
        def tag(node):
            return node.tag.rsplit('}', 1)[-1]
        def parse_coords(node):
            raw = next((child.text or '' for child in node.iter() if tag(child) == 'coordinates'), '')
            points = [[float(value) for value in pair.split(',')[:3]] for pair in raw.split()]
            return points
        for placemark in (item for item in root.iter() if tag(item) == 'Placemark'):
            geometries = []
            for node in placemark.iter():
                kind = tag(node)
                if kind == 'Point': geometries.append({'type': 'Point', 'coordinates': parse_coords(node)[0]})
                elif kind == 'LineString': geometries.append({'type': 'LineString', 'coordinates': parse_coords(node)})
                elif kind == 'Polygon':
                    rings=[]
                    for boundary in node:
                        for ring in boundary:
                            if tag(ring)=='LinearRing': rings.append(parse_coords(ring))
                    if rings: geometries.append({'type':'Polygon','coordinates':rings})
            if not geometries:
                raise ExtendedError('KML placemark has no supported Point, LineString or Polygon geometry')
            geometry = geometries[0] if len(geometries) == 1 else {'type': 'GeometryCollection', 'geometries': geometries}
            props = {}
            for child in placemark:
                if tag(child) in ('name', 'description') and child.text:
                    props[tag(child)] = child.text
            features.append({'type': 'Feature', 'properties': props, 'geometry': geometry})
        if not features: raise ExtendedError('KML contains no supported placemarks')
        Path(dst).write_text(json.dumps({'type': 'FeatureCollection', 'features': features}, ensure_ascii=False, indent=2), encoding='utf-8')
    else:
        raise ExtendedError('Unsupported geospatial conversion')


def _database(files, dst, output_format, options, original_names, identifier):
    source = Path(original_names[0]).suffix.lower().lstrip('.')
    if identifier == 'csv-to-sqlite':
        table = options.get('table', 'data')
        if not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]{0,62}', table):
            raise ExtendedError('Table name must use letters, numbers and underscores')
        connection = sqlite3.connect(dst)
        try:
            with open(files[0], encoding='utf-8-sig', newline='') as handle:
                reader = csv.reader(handle)
                headers = next(reader, [])
                if not headers or any(not h or '\x00' in h or len(h)>255 for h in headers) or len({h.casefold() for h in headers}) != len(headers):
                    raise ExtendedError('CSV headers must be nonempty and unique in SQLite')
                quoted_table = '"' + table + '"'
                columns = ','.join('"' + header.replace('"', '""') + '" TEXT' for header in headers)
                connection.execute(f'CREATE TABLE {quoted_table} ({columns})')
                placeholders = ','.join('?' for _ in headers)
                connection.executemany(f'INSERT INTO {quoted_table} VALUES ({placeholders})', reader)
                connection.commit()
        finally:
            connection.close()
        return
    if identifier == 'json-to-sqlite':
        try:
            rows = json.loads(Path(files[0]).read_text(encoding='utf-8'))
        except (UnicodeError, json.JSONDecodeError) as exc:
            raise ExtendedError('JSON input is invalid') from exc
        if not isinstance(rows, list) or not rows or any(not isinstance(row, dict) for row in rows):
            raise ExtendedError('JSON to SQLite expects a non-empty array of objects')
        columns = list(dict.fromkeys(key for row in rows for key in row))
        if any(not isinstance(key, str) or not key or '\x00' in key or len(key)>255 for key in columns) or len({key.casefold() for key in columns}) != len(columns):
            raise ExtendedError('Object keys must be nonempty and unique in SQLite')
        connection = sqlite3.connect(dst)
        try:
            connection.execute('CREATE TABLE "data" (' + ','.join('"' + key.replace('"', '""') + '"' for key in columns) + ')')
            connection.executemany('INSERT INTO "data" VALUES (' + ','.join('?' for _ in columns) + ')', [[json.dumps(row.get(key), ensure_ascii=False) if isinstance(row.get(key), (dict, list)) else row.get(key) for key in columns] for row in rows])
            connection.commit()
        finally:
            connection.close()
        return
    if identifier == 'sql-to-sqlite':
        try:
            script=Path(files[0]).read_text(encoding='utf-8-sig')
        except UnicodeError as exc:
            raise ExtendedError('SQL dump must be UTF-8 text') from exc
        if re.search(r'(?i)\b(?:attach|detach|pragma|vacuum|load_extension|create\s+virtual\s+table|create\s+trigger|create\s+view)\b',script):
            raise ExtendedError('This SQL dump contains operations outside the supported table, index and insert subset')
        connection=sqlite3.connect(dst)
        allowed={sqlite3.SQLITE_CREATE_TABLE,sqlite3.SQLITE_CREATE_INDEX,sqlite3.SQLITE_INSERT,sqlite3.SQLITE_READ,sqlite3.SQLITE_SELECT,sqlite3.SQLITE_TRANSACTION}
        def authorize(action,arg1,arg2,database,trigger):
            if action==sqlite3.SQLITE_UPDATE and arg1=='sqlite_master' and database=='main': return sqlite3.SQLITE_OK
            return sqlite3.SQLITE_OK if action in allowed else sqlite3.SQLITE_DENY
        try:
            connection.set_authorizer(authorize)
            connection.set_progress_handler(lambda:1, 2_000_000)
            connection.executescript(script)
            connection.commit()
        except sqlite3.Error as exc:
            raise ExtendedError('SQL dump failed isolated SQLite validation') from exc
        finally:
            connection.close()
        return
    if identifier == 'xlsx-to-sqlite':
        try:
            import openpyxl
            workbook=openpyxl.load_workbook(files[0],read_only=True,data_only=False)
        except Exception as exc:
            raise ExtendedError('XLSX workbook is invalid or openpyxl is unavailable') from exc
        connection=sqlite3.connect(dst)
        try:
            for index,sheet in enumerate(workbook.worksheets):
                table=re.sub(r'[^A-Za-z0-9_]', '_',sheet.title)[:60] or f'sheet_{index+1}'
                if table[0].isdigit(): table='sheet_'+table
                rows=sheet.iter_rows(values_only=True)
                headers=list(next(rows,()))
                headers=[str(value).strip() if value is not None else f'column_{idx+1}' for idx,value in enumerate(headers)]
                if not headers or any(not value or '\x00' in value for value in headers) or len({value.casefold() for value in headers})!=len(headers):
                    raise ExtendedError('Workbook headers are empty or conflict in SQLite')
                quoted='"'+table.replace('"','""')+'"'
                connection.execute(f'CREATE TABLE {quoted} ('+','.join('"'+key.replace('"','""')+'"' for key in headers)+')')
                placeholders=','.join('?' for _ in headers)
                for batch in _batches(rows,1000): connection.executemany(f'INSERT INTO {quoted} VALUES ({placeholders})',[tuple(row[:len(headers)]) for row in batch])
            connection.commit()
        finally:
            workbook.close(); connection.close()
        return
    try:
        connection = sqlite3.connect(f'file:{Path(files[0]).resolve().as_posix()}?mode=ro', uri=True, timeout=3)
        connection.enable_load_extension(False)
        connection.execute('PRAGMA trusted_schema=OFF')
        result = connection.execute('PRAGMA quick_check').fetchone()
        if not result or result[0] != 'ok':
            raise ExtendedError('SQLite database integrity check failed')
        table = options.get('table')
        tables = [row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
        if identifier == 'sqlite-to-sql':
            with open(dst, 'w', encoding='utf-8', newline='') as output:
                for line in connection.iterdump():
                    if line.upper().startswith('PRAGMA '): continue
                    output.write(line + '\n')
        elif identifier == 'sqlite-to-json':
            with open(dst, 'w', encoding='utf-8') as output:
                output.write('{')
                for table_index, table_name in enumerate(tables):
                    if table_index: output.write(',')
                    output.write('\n' + json.dumps(table_name, ensure_ascii=False) + ': [')
                    rows = connection.execute('SELECT * FROM "' + table_name.replace('"', '""') + '"')
                    names = [column[0] for column in rows.description]
                    first_row=True
                    while True:
                        batch=rows.fetchmany(1000)
                        if not batch: break
                        for row in batch:
                            if not first_row: output.write(',')
                            output.write(json.dumps(dict(zip(names,row)),ensure_ascii=False,default=str))
                            first_row=False
                    output.write(']')
                output.write('\n}\n')
        elif identifier == 'sqlite-to-csv':
            if table not in tables:
                if not tables:
                    raise ExtendedError('Database contains no exportable tables')
                table = tables[0]
            cursor = connection.execute('SELECT * FROM "' + table.replace('"', '""') + '"')
            with open(dst, 'w', encoding='utf-8', newline='') as output:
                writer = csv.writer(output); writer.writerow([column[0] for column in cursor.description])
                while True:
                    batch = cursor.fetchmany(1000)
                    if not batch: break
                    writer.writerows(batch)
        elif identifier == 'sqlite-schema':
            rows = connection.execute("SELECT type,name,tbl_name,sql FROM sqlite_master WHERE sql IS NOT NULL ORDER BY type,name")
            Path(dst).write_text(json.dumps([dict(zip(('type','name','table','sql'), row)) for row in rows], indent=2), encoding='utf-8')
        elif identifier == 'sqlite-to-xlsx':
            import openpyxl
            workbook=openpyxl.Workbook(write_only=True)
            for index,table_name in enumerate(tables):
                safe_title=re.sub(r'[\\/*?:\[\]]','_',table_name)[:31] or f'Sheet{index+1}'
                sheet=workbook.create_sheet(safe_title)
                cursor=connection.execute('SELECT * FROM "'+table_name.replace('"','""')+'"')
                sheet.append([column[0] for column in cursor.description])
                while True:
                    batch=cursor.fetchmany(1000)
                    if not batch: break
                    for row in batch:
                        sheet.append([("'"+value if isinstance(value,str) and value.startswith(('=','+','-','@')) else value) for value in row])
            workbook.save(dst)
        else:
            raise ExtendedError('Unsupported database conversion')
    except ExtendedError:
        raise
    except sqlite3.Error as exc:
        raise ExtendedError('SQLite input is invalid or could not be read') from exc
    finally:
        if 'connection' in locals():
            connection.close()


def _batches(iterator,size):
    while True:
        batch=[]
        try:
            for _ in range(size): batch.append(next(iterator))
        except StopIteration:
            if batch: yield batch
            return
        yield batch


def _scientific(files, dst, output_format, options, original_names, identifier):
    source = Path(original_names[0]).suffix.lower().lstrip('.')
    if source == 'csv' and output_format == 'json':
        with open(files[0], encoding='utf-8-sig', newline='') as handle, open(dst,'w',encoding='utf-8') as output:
            reader = csv.DictReader(handle)
            output.write('[')
            for index,row in enumerate(reader):
                if index: output.write(',')
                if index % 100 == 0: output.write('\n')
                output.write(json.dumps(row,ensure_ascii=False))
            output.write('\n]\n')
    elif source == 'json' and output_format == 'csv':
        try:
            rows = json.loads(Path(files[0]).read_text(encoding='utf-8'))
        except (UnicodeError, json.JSONDecodeError) as exc:
            raise ExtendedError('JSON input is invalid') from exc
        if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
            raise ExtendedError('JSON to CSV expects an array of objects')
        headers = list(dict.fromkeys(key for row in rows for key in row))
        with open(dst, 'w', encoding='utf-8', newline='') as handle:
            writer = csv.DictWriter(handle, fieldnames=headers); writer.writeheader(); writer.writerows(rows)
    elif identifier=='csv-to-parquet':
        from pyarrow import csv as arrow_csv
        import pyarrow as pa
        import pyarrow.parquet as parquet
        reader=arrow_csv.open_csv(files[0])
        writer=parquet.ParquetWriter(dst,reader.schema)
        try:
            for batch in reader:
                writer.write_table(pa.Table.from_batches([batch]))
        finally:
            writer.close()
    elif identifier=='parquet-to-csv':
        from pyarrow import csv as arrow_csv
        import pyarrow as pa
        import pyarrow.parquet as parquet
        source_file=parquet.ParquetFile(files[0])
        with arrow_csv.CSVWriter(dst,source_file.schema_arrow) as writer:
            for batch in source_file.iter_batches(batch_size=10000):
                writer.write_table(pa.Table.from_batches([batch]))
    elif identifier=='json-to-parquet':
        import pandas as pd
        value=pd.read_json(files[0])
        value.to_parquet(dst,index=False)
    elif identifier=='parquet-to-json':
        import pyarrow.parquet as parquet
        source_file=parquet.ParquetFile(files[0])
        with open(dst,'w',encoding='utf-8') as output:
            output.write('[')
            first=True
            for batch in source_file.iter_batches(batch_size=10000):
                for row in batch.to_pylist():
                    if not first: output.write(',')
                    output.write(json.dumps(row,ensure_ascii=False,default=str))
                    first=False
            output.write(']\n')
    elif identifier=='csv-to-feather':
        import pyarrow.csv as arrow_csv
        import pyarrow.feather as feather
        feather.write_feather(arrow_csv.read_csv(files[0]),dst,compression='zstd')
    elif identifier=='feather-to-csv':
        import pyarrow.csv as arrow_csv
        import pyarrow.feather as feather
        arrow_csv.write_csv(feather.read_table(files[0]),dst)
    elif identifier in ('npy-to-csv','npz-to-csv','mat-to-csv','netcdf-to-csv'):
        import numpy as np
        if identifier=='npy-to-csv':
            data=np.load(files[0],mmap_mode='r',allow_pickle=False)
        elif identifier=='npz-to-csv':
            archive=np.load(files[0],allow_pickle=False)
            names=list(archive.files)
            selected=options.get('array') or (names[0] if len(names)==1 else None)
            if selected not in names: raise ExtendedError('Choose an array by name when the NPZ contains multiple arrays')
            data=archive[selected]
        elif identifier=='mat-to-csv':
            from scipy.io import loadmat
            variables=loadmat(files[0])
            selected=options.get('variable')
            candidates={name:value for name,value in variables.items() if not name.startswith('__') and getattr(value,'ndim',0) in (1,2) and getattr(value,'dtype',None) is not None and value.dtype.kind in 'biufc'}
            selected=selected or (next(iter(candidates)) if len(candidates)==1 else None)
            if selected not in candidates: raise ExtendedError('Choose a numeric MAT variable by name; only one- or two-dimensional arrays are supported')
            data=candidates[selected]
        else:
            import netCDF4
            with netCDF4.Dataset(files[0],'r') as dataset:
                selected=options.get('variable')
                candidates={name:value for name,value in dataset.variables.items() if value.ndim in (1,2) and np.dtype(value.dtype).kind in 'biufc'}
                selected=selected or (next(iter(candidates)) if len(candidates)==1 else None)
                if selected not in candidates: raise ExtendedError('Choose a numeric NetCDF variable by name; only one- or two-dimensional arrays are supported')
                data=candidates[selected][:]
            if np.ma.is_masked(data): raise ExtendedError('Masked NetCDF values require an explicit missing-data export policy')
            data=np.asarray(data)
        if data.ndim>2 or data.dtype.kind not in 'biufc': raise ExtendedError('Only numeric arrays with at most two dimensions can be written as CSV')
        if data.ndim==1: data=data.reshape((-1,1))
        if identifier in ('netcdf-to-csv','mat-to-csv') and not options.get('allow_metadata_loss'):
            raise ExtendedError('CSV omits scientific attributes and dimension names; set allow_metadata_loss explicitly')
        np.savetxt(dst,data,delimiter=',',fmt='%d' if data.dtype.kind in 'biu' else '%s' if data.dtype.kind=='c' else '%.18g')
    elif identifier=='csv-to-npy':
        import numpy as np
        try: data=np.loadtxt(files[0],delimiter=',',dtype=np.float64)
        except (ValueError,UnicodeError) as exc: raise ExtendedError('CSV to NPY supports numeric comma-separated values without a header') from exc
        np.save(dst,data,allow_pickle=False)
    elif identifier in ('fits-inspect','hdf5-inspect','netcdf-inspect','npy-inspect','npz-inspect','csv-preview','json-preview'):
        _scientific_inspect(files[0],dst,source,identifier,options)
    elif identifier in ('netcdf-to-json',):
        import netCDF4
        import numpy as np
        with netCDF4.Dataset(files[0],'r') as dataset:
            selected=options.get('variable')
            candidates={name:value for name,value in dataset.variables.items() if value.ndim in (1,2) and np.dtype(value.dtype).kind in 'biufc'}
            selected=selected or (next(iter(candidates)) if len(candidates)==1 else None)
            if selected not in candidates: raise ExtendedError('Choose a numeric NetCDF variable by name; only one- or two-dimensional arrays are supported')
            value=candidates[selected][:]
            if np.ma.is_masked(value): raise ExtendedError('Masked NetCDF values require an explicit missing-data export policy')
            value=np.asarray(value)
            variable=candidates[selected]
            result={'variable':selected,'dimensions':list(variable.dimensions),'shape':list(value.shape),'dtype':str(value.dtype),'attributes':{key:variable.getncattr(key) for key in variable.ncattrs()},'dataset_attributes':{key:dataset.getncattr(key) for key in dataset.ncattrs()},'values':value.tolist()}
        Path(dst).write_text(json.dumps(result,ensure_ascii=False,indent=2,default=lambda value:value.tolist() if hasattr(value,'tolist') else str(value),allow_nan=False),encoding='utf-8')
    else:
        raise ExtendedError('This scientific data format requires an installed array or columnar data engine')

def _scientific_inspect(path,dst,source,identifier,options):
    if identifier=='csv-preview':
        with open(path,encoding='utf-8-sig',newline='') as handle:
            reader=csv.reader(handle)
            sample=[]
            for _,row in zip(range(21),reader): sample.append(row)
        data={'format':'csv','columns':sample[0] if sample else [],'sample_rows':sample[1:21],'sample_count':max(0,len(sample)-1)}
    elif identifier=='json-preview':
        value=json.loads(Path(path).read_text(encoding='utf-8'))
        rows=value if isinstance(value,list) else [value]
        sample=rows[:20]
        data={'format':'json','top_level_type':type(value).__name__,'row_count':len(rows) if isinstance(value,list) else None,'sample':sample}
    elif identifier=='npy-inspect':
        import numpy as np
        value=np.load(path,mmap_mode='r',allow_pickle=False)
        data={'format':'npy','shape':list(value.shape),'dtype':str(value.dtype),'dimensions':value.ndim,'preview':value.reshape(-1)[:20].tolist()}
    elif identifier=='npz-inspect':
        import numpy as np
        archive=np.load(path,allow_pickle=False)
        data={'format':'npz','arrays':{name:{'shape':list(archive[name].shape),'dtype':str(archive[name].dtype)} for name in archive.files[:100]}}
        archive.close()
    elif identifier=='fits-inspect':
        from astropy.io import fits
        with fits.open(path,memmap=True) as hdus:
            data={'format':'fits','hdus':[{'index':index,'name':hdu.name,'type':type(hdu).__name__,'shape':list(hdu.shape) if hdu.shape else None,'header':{str(key):str(value) for key,value in list(hdu.header.items())[:200]}} for index,hdu in enumerate(hdus[:100])]}
    elif identifier=='hdf5-inspect':
        import h5py
        data={'format':'hdf5','datasets':[],'groups':[]}
        with h5py.File(path,'r') as file:
            def visitor(name,item):
                if len(data['datasets'])+len(data['groups'])>=1000: return
                if isinstance(item,h5py.Dataset): data['datasets'].append({'name':name,'shape':list(item.shape),'dtype':str(item.dtype)})
                elif isinstance(item,h5py.Group): data['groups'].append(name)
            file.visititems(visitor)
            data['attributes']={str(key):str(value) for key,value in list(file.attrs.items())[:100]}
    elif identifier=='netcdf-inspect':
        import netCDF4
        with netCDF4.Dataset(path,'r') as dataset:
            data={'format':'netcdf','dimensions':{name:{'size':len(dim),'unlimited':dim.isunlimited()} for name,dim in list(dataset.dimensions.items())[:500]},'variables':{name:{'dimensions':list(variable.dimensions),'shape':list(variable.shape),'dtype':str(variable.dtype),'attributes':{attr:str(variable.getncattr(attr)) for attr in variable.ncattrs()[:100]}} for name,variable in list(dataset.variables.items())[:500]},'attributes':{attr:str(dataset.getncattr(attr)) for attr in dataset.ncattrs()[:100]}}
    else:
        raise ExtendedError('Scientific dataset inspection is unavailable for this format')
    Path(dst).write_text(json.dumps(data,ensure_ascii=False,indent=2,default=str),encoding='utf-8')


def _web(files, dst, output_format, options, original_names, identifier):
    source = Path(original_names[0]).suffix.lower().lstrip('.')
    try:
        text = Path(files[0]).read_text(encoding=options.get('encoding', 'utf-8-sig'))
    except (UnicodeError, LookupError) as exc:
        raise ExtendedError('Text encoding is invalid or unsupported') from exc
    if identifier == 'json-to-yaml':
        import yaml
        result = yaml.safe_dump(json.loads(text), allow_unicode=True, sort_keys=False)
    elif identifier == 'yaml-to-json':
        import yaml
        result = json.dumps(yaml.safe_load(text), ensure_ascii=False, indent=2)
    elif identifier == 'json-to-xml':
        obj = json.loads(text)
        root = ET.Element('root')
        def add(parent, key, value):
            node = ET.SubElement(parent, re.sub(r'[^A-Za-z0-9_.-]', '_', str(key)) or 'item')
            if isinstance(value, dict):
                for child_key, child in value.items(): add(node, child_key, child)
            elif isinstance(value, list):
                for child in value: add(node, 'item', child)
            elif value is not None:
                node.text = str(value)
        if isinstance(obj, dict):
            for key, value in obj.items(): add(root, key, value)
        else: add(root, 'item', obj)
        result = ET.tostring(root, encoding='unicode')
    elif identifier == 'xml-to-json':
        try:
            from defusedxml import ElementTree as SafeET
            root = SafeET.fromstring(text)
        except Exception as exc:
            raise ExtendedError('XML input is invalid or contains unsafe declarations') from exc
        def node_value(node):
            children = list(node)
            if not children: return node.text or ''
            output = {}
            for child in children:
                value = node_value(child)
                if child.tag in output:
                    if not isinstance(output[child.tag], list): output[child.tag] = [output[child.tag]]
                    output[child.tag].append(value)
                else: output[child.tag] = value
            return output
        result = json.dumps({root.tag: node_value(root)}, ensure_ascii=False, indent=2)
    elif identifier in ('url-encode', 'url-decode'):
        result = urllib.parse.quote(text, safe='') if identifier == 'url-encode' else urllib.parse.unquote(text, errors='strict')
    elif identifier in ('html-entity-encode', 'html-entity-decode'):
        result = html.escape(text, quote=True) if identifier == 'html-entity-encode' else html.unescape(text)
    elif identifier in ('css-minify', 'js-minify'):
        if identifier == 'css-minify':
            result = re.sub(r'/\*[\s\S]*?\*/', '', text)
            result = re.sub(r'\s+', ' ', result)
            result = re.sub(r'\s*([{}:;,>])\s*', r'\1', result).strip()
        else:
            raise ExtendedError('JavaScript minification is not offered without a parser')
    elif identifier in ('css-beautify',):
        result = re.sub(r'\s*([{}])\s*', r'\1\n', text).replace(';', ';\n')
    elif identifier == 'html-to-markdown':
        class TextParser(__import__('html.parser', fromlist=['HTMLParser']).HTMLParser):
            def __init__(self): super().__init__(); self.parts=[]
            def handle_starttag(self, tag, attrs):
                if tag in ('h1','h2','h3','h4','h5','h6'): self.parts.append('\n' + '#' * int(tag[1]) + ' ')
                elif tag == 'li': self.parts.append('\n- ')
                elif tag in ('p','div','br'): self.parts.append('\n')
                elif tag == 'a': self.parts.append('[')
            def handle_endtag(self, tag):
                if tag in ('p','div','li','h1','h2','h3','h4','h5','h6'): self.parts.append('\n')
            def handle_data(self, data): self.parts.append(data)
        parser=TextParser(); parser.feed(text); result='\n'.join(line.strip() for line in ''.join(parser.parts).splitlines() if line.strip()) + '\n'
    elif identifier == 'markdown-to-html':
        import markdown
        result = markdown.markdown(text)
    elif identifier == 'line-endings':
        ending = options.get('line_ending', 'lf')
        if ending not in ('lf', 'crlf', 'cr'): raise ExtendedError('Select LF, CRLF or CR line endings')
        result = text.replace('\r\n', '\n').replace('\r', '\n').replace('\n', {'lf':'\n','crlf':'\r\n','cr':'\r'}[ending])
    elif identifier == 'encoding-inspector':
        raw = Path(files[0]).read_bytes()
        data = {'encoding': 'utf-8' if raw.decode('utf-8', errors='strict') is not None else 'unknown', 'bytes': len(raw), 'characters': len(text), 'bom': raw.startswith((b'\xef\xbb\xbf', b'\xff\xfe', b'\xfe\xff'))}
        result = json.dumps(data, indent=2)
    else:
        raise ExtendedError('Unsupported source conversion')
    Path(dst).write_text(result, encoding='utf-8', newline='')


def _color(files, dst, output_format, options, original_names, identifier):
    raw = Path(files[0]).read_text(encoding='utf-8').strip()
    if raw.startswith('#'): raw = raw[1:]
    if not re.fullmatch(r'(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})', raw):
        raise ExtendedError('Enter an sRGB color as #RGB or #RRGGBB')
    if len(raw) == 3: raw = ''.join(ch * 2 for ch in raw)
    rgb = [int(raw[index:index+2], 16) / 255 for index in (0,2,4)]
    h, l, s = colorsys.rgb_to_hls(*rgb)
    hsl = [round(h * 360, 2), round(s * 100, 2), round(l * 100, 2)]
    if identifier == 'hex-to-rgb': data = {'rgb': [round(channel * 255) for channel in rgb]}
    elif identifier == 'hex-to-hsl': data = {'hsl': hsl}
    elif identifier == 'hex-to-cmyk':
        k = 1 - max(rgb); data = {'cmyk': [0, 0, 0, 100] if k == 1 else [round((1-channel-k)/(1-k)*100, 2) for channel in rgb] + [round(k*100, 2)]}
    elif identifier == 'color-contrast':
        linear = [c / 12.92 if c <= .04045 else ((c + .055) / 1.055) ** 2.4 for c in rgb]
        luminance = sum(weight * channel for weight, channel in zip((.2126,.7152,.0722), linear))
        data = {'hex': '#' + raw.upper(), 'relative_luminance_srgb_d65': round(luminance, 6), 'contrast_against_white': round(1.05/(luminance+.05), 3), 'contrast_against_black': round((luminance+.05)/.05, 3)}
    else: raise ExtendedError('Unsupported color conversion')
    Path(dst).write_text(json.dumps(data, indent=2), encoding='utf-8')


def _calibre(files, dst, output_format, options, original_names, identifier):
    converter=shutil.which('ebook-convert')
    metadata=shutil.which('ebook-meta')
    if identifier=='ebook-inspect' and not metadata: raise ExtendedError('Ebook inspection requires Calibre ebook-meta')
    if identifier!='ebook-inspect' and identifier!='ebook-cover' and identifier!='ebook-extract-chapters' and not converter: raise ExtendedError('Ebook conversion requires Calibre ebook-convert')
    if identifier in ('ebook-cover','ebook-inspect') and not metadata: raise ExtendedError('Ebook metadata tools require Calibre ebook-meta')
    source_format=Path(original_names[0]).suffix.lower().lstrip('.')
    try:
        with tempfile.TemporaryDirectory(prefix='kakarot-ebook-',dir=str(Path(files[0]).parent)) as folder:
            source=Path(folder)/('input.'+source_format)
            shutil.copyfile(files[0],source)
            if identifier=='ebook-inspect':
                result=subprocess.run([metadata,str(source)],stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,timeout=45,check=True)
                data={}
                for line in result.stdout.splitlines():
                    if ':' in line:
                        key,value=line.split(':',1); data[key.strip().lower().replace(' ','_')]=value.strip()
                Path(dst).write_text(json.dumps({'format':source_format,'metadata':data},ensure_ascii=False,indent=2),encoding='utf-8')
                return
            if identifier=='ebook-metadata-edit':
                args=[metadata,str(source)]
                if options.get('title'): args.extend(['--title',str(options['title'])])
                if options.get('authors'): args.extend(['--authors',str(options['authors'])])
                if options.get('tags'): args.extend(['--tags',str(options['tags'])])
                if len(args)==2: raise ExtendedError('Provide at least one metadata field to change')
                subprocess.run(args,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=120,check=True)
                shutil.copyfile(source,dst)
                return
            if identifier=='ebook-cover':
                subprocess.run([metadata,str(source),'--get-cover',str(dst)],stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=60,check=True)
                return
            result_format='htmlz' if identifier=='ebook-extract-chapters' else output_format
            result_path=Path(folder)/('output.'+result_format)
            args=[converter,str(source),str(result_path)]
            for key,flag in (('title','--title'),('authors','--authors'),('language','--language')):
                if options.get(key): args.extend([flag,str(options[key])])
            subprocess.run(args,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=900,check=True)
            if not result_path.is_file() or result_path.stat().st_size==0: raise ExtendedError('Calibre did not create an output file')
            shutil.copyfile(result_path,dst)
    except ExtendedError:
        raise
    except (OSError,subprocess.SubprocessError,zipfile.BadZipFile) as exc:
        raise ExtendedError('Calibre could not process the ebook; DRM-protected inputs are not supported') from exc


def _svg_bytes(path):
    try:
        from defusedxml import ElementTree as SafeET
        root=SafeET.parse(path).getroot()
    except Exception as exc:
        raise ExtendedError('SVG input is invalid or contains unsafe XML') from exc
    if root.tag.rsplit('}',1)[-1].lower()!='svg': raise ExtendedError('Vector input is not an SVG document')
    for node in root.iter():
        tag=node.tag.rsplit('}',1)[-1].lower()
        if tag in ('script','foreignobject','iframe','object','embed','animate','animatetransform','animatemotion','set','discard'):
            raise ExtendedError('SVG contains an active or embedded content element')
        if tag=='style' and node.text and ('\\' in node.text or re.search(r'@import',node.text,re.I) or re.search(r'url\(\s*(?![\"\']?#)',node.text,re.I)):
            raise ExtendedError('SVG stylesheet references to external resources are not accepted')
        for key,value in node.attrib.items():
            name=key.rsplit('}',1)[-1].lower()
            if name.startswith('on'): raise ExtendedError('SVG event handlers are not accepted')
            if name in ('href','src') and value.strip() and not value.strip().startswith('#'):
                raise ExtendedError('SVG external and embedded resource references are not accepted')
            if '\\' in value or '@import' in value.lower():
                raise ExtendedError('SVG escaped CSS and imports are not accepted')
            references=re.findall(r'url\(\s*([^)]*)\)',value,re.I)
            if value.lower().count('url(')!=len(references): raise ExtendedError('SVG contains a malformed resource reference')
            for reference in references:
                if not re.fullmatch(r"[\"']?#[A-Za-z_][\w:.-]*[\"']?",reference.strip()):
                    raise ExtendedError('SVG external resource references are not accepted')
            if name=='base': raise ExtendedError('SVG base URL overrides are not accepted')
    return root,ET.tostring(root,encoding='utf-8',xml_declaration=True)


def _vector(files,dst,output_format,options,original_names,identifier):
    source_format=Path(original_names[0]).suffix.lower().lstrip('.')
    if identifier in ('svg-minify','svg-optimize','svg-inspect'):
        root,serialized=_svg_bytes(files[0])
        if identifier=='svg-inspect':
            tags={}
            title=None
            for node in root.iter():
                key=node.tag.rsplit('}',1)[-1]
                tags[key]=tags.get(key,0)+1
                if key=='title' and node.text: title=node.text
            data={'width':root.attrib.get('width'),'height':root.attrib.get('height'),'viewBox':root.attrib.get('viewBox'),'title':title,'elements':tags}
            Path(dst).write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8'); return
        parents={child:parent for parent in root.iter() for child in parent}
        def text_sensitive(node):
            while node is not None:
                if node.tag.rsplit('}',1)[-1] in ('text','tspan','textPath') or node.attrib.get('{http://www.w3.org/XML/1998/namespace}space')=='preserve': return True
                node=parents.get(node)
            return False
        for node in list(root.iter()):
            if not text_sensitive(node) and node.text: node.text=node.text.strip()
            if node.tail and not text_sensitive(parents.get(node)): node.tail=node.tail.strip()
            if identifier=='svg-optimize' and node.tag.rsplit('}',1)[-1].lower()=='metadata':
                for parent in root.iter():
                    if node in list(parent): parent.remove(node); break
        ET.ElementTree(root).write(dst,encoding='utf-8',xml_declaration=True,short_empty_elements=True)
        return
    if source_format=='svg':
        _,content=_svg_bytes(files[0])
        safe_source=Path(dst).with_name(Path(dst).stem+'-sanitized-input.svg')
        safe_source.write_bytes(content)
        source=str(safe_source)
    else:
        safe_source=None
        source=files[0]
    if identifier in ('svg-to-png','svg-to-jpg','svg-to-webp','svg-to-pdf'):
        try:
            import cairosvg
            if output_format=='png': cairosvg.svg2png(url=source,write_to=dst)
            elif output_format=='pdf': cairosvg.svg2pdf(url=source,write_to=dst)
            else:
                png=Path(dst).with_suffix('.png')
                cairosvg.svg2png(url=source,write_to=str(png))
                from PIL import Image
                with Image.open(png) as image: image.convert('RGB').save(dst,'JPEG' if output_format=='jpg' else 'WEBP')
                png.unlink(missing_ok=True)
            if safe_source: safe_source.unlink(missing_ok=True)
            return
        except ExtendedError:
            if safe_source: safe_source.unlink(missing_ok=True)
            raise
        except Exception as exc:
            Path(dst).unlink(missing_ok=True)
            if safe_source: safe_source.unlink(missing_ok=True)
            raise ExtendedError('SVG rendering failed') from exc
    executable=shutil.which('inkscape')
    if not executable: raise ExtendedError('This vector conversion requires Inkscape')
    try:
        subprocess.run([executable,source,'--export-filename='+str(dst)],stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=180,check=True)
    except (OSError,subprocess.SubprocessError) as exc:
        if safe_source: safe_source.unlink(missing_ok=True)
        raise ExtendedError('Inkscape could not convert this vector input') from exc
    if safe_source: safe_source.unlink(missing_ok=True)


def _email_contacts(files, dst, output_format, options, original_names, identifier):
    source = Path(original_names[0]).suffix.lower().lstrip('.')
    if identifier == 'eml-to-txt':
        try:
            msg = BytesParser(policy=email.policy.default).parse(open(files[0], 'rb'))
            body = []
            if msg.is_multipart():
                for part in msg.walk():
                    if part.get_content_type() == 'text/plain' and not part.get_filename(): body.append(part.get_content())
            elif msg.get_content_type() == 'text/plain': body.append(msg.get_content())
            headers = '\n'.join(f'{key}: {msg.get(key, "")}' for key in ('From','To','Date','Subject'))
            Path(dst).write_text(headers + '\n\n' + '\n'.join(body), encoding='utf-8')
        except Exception as exc:
            raise ExtendedError('Email message is invalid') from exc
    elif identifier in ('vcf-to-json', 'vcf-to-csv'):
        text = Path(files[0]).read_text(encoding='utf-8-sig')
        cards = re.split(r'(?im)^END:VCARD\s*$', text)
        contacts=[]
        for card in cards:
            if 'BEGIN:VCARD' not in card.upper(): continue
            item={}
            for line in re.sub(r'\r?\n[ \t]', '', card).splitlines():
                if ':' not in line or line.upper().startswith('BEGIN:'): continue
                key, value=line.split(':',1); name=key.split(';',1)[0].upper()
                item.setdefault(name, []).append(value.replace(r'\,', ',').replace(r'\;', ';').replace(r'\n', '\n'))
            contacts.append({key: (values[0] if len(values)==1 else values) for key,values in item.items()})
        if identifier == 'vcf-to-json': Path(dst).write_text(json.dumps(contacts,ensure_ascii=False,indent=2),encoding='utf-8')
        else:
            fields=list(dict.fromkeys(key for item in contacts for key in item))
            with open(dst,'w',encoding='utf-8',newline='') as handle:
                writer=csv.DictWriter(handle,fieldnames=fields); writer.writeheader(); writer.writerows(contacts)
    elif identifier == 'csv-to-vcf':
        with open(files[0],encoding='utf-8-sig',newline='') as handle: rows=list(csv.DictReader(handle))
        cards=[]
        for row in rows:
            cards.append('BEGIN:VCARD\nVERSION:3.0\n' + '\n'.join(f'{key}:{str(value).replace(chr(10), r"\\n")}' for key,value in row.items() if value) + '\nEND:VCARD')
        Path(dst).write_text('\r\n'.join(cards)+'\r\n',encoding='utf-8')
    elif identifier == 'ics-to-json':
        try: text=Path(files[0]).read_text(encoding='utf-8-sig')
        except UnicodeError as exc: raise ExtendedError('Calendar encoding is invalid') from exc
        unfolded=re.sub(r'\r?\n[ \t]', '', text); events=[]; current=None
        for line in unfolded.splitlines():
            if line == 'BEGIN:VEVENT': current={}
            elif line == 'END:VEVENT' and current is not None: events.append(current); current=None
            elif current is not None and ':' in line:
                key,value=line.split(':',1); current[key.split(';',1)[0]]=value.replace(r'\,',',').replace(r'\n','\n')
        Path(dst).write_text(json.dumps(events,ensure_ascii=False,indent=2),encoding='utf-8')
    else:
        raise ExtendedError('This contact or calendar format pair is not implemented')



def _media_inspect(files,dst,output_format,options,original_names,identifier):
    executable=shutil.which('ffprobe')
    if not executable or not _executable_ok('ffprobe'): raise ExtendedError('Media metadata inspection requires a working FFprobe executable')
    try:
        result=subprocess.run([executable,'-v','error','-show_format','-show_streams','-of','json',str(files[0])],stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=60,check=True)
        value=json.loads(result.stdout)
        data={'container':value.get('format',{}),'streams':value.get('streams',[])}
        Path(dst).write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
    except (OSError,subprocess.SubprocessError,json.JSONDecodeError) as exc:
        raise ExtendedError('FFprobe could not inspect this media file') from exc


register('ttf-to-woff', 'TTF to WOFF', 'Fonts', ('ttf',), ('woff',), 'Wrap a TrueType font in WOFF; font tables are retained where the format allows.', _font, packages=('fontTools.ttLib',))
register('ttf-to-woff2', 'TTF to WOFF2', 'Fonts', ('ttf',), ('woff2',), 'Compress a TrueType font as WOFF2; Brotli support is required.', _font, packages=('fontTools.ttLib','brotli'))
register('otf-to-woff', 'OTF to WOFF', 'Fonts', ('otf',), ('woff',), 'Wrap a CFF OpenType font in WOFF.', _font, packages=('fontTools.ttLib',))
register('otf-to-woff2', 'OTF to WOFF2', 'Fonts', ('otf',), ('woff2',), 'Compress a CFF OpenType font as WOFF2; Brotli support is required.', _font, packages=('fontTools.ttLib','brotli'))
register('woff-to-ttf', 'WOFF to TTF', 'Fonts', ('woff',), ('ttf',), 'Unwrap a WOFF font with TrueType outlines.', _font, packages=('fontTools.ttLib',))
register('woff2-to-ttf', 'WOFF2 to TTF', 'Fonts', ('woff2',), ('ttf',), 'Unwrap a WOFF2 font with TrueType outlines; Brotli support is required.', _font, packages=('fontTools.ttLib','brotli'))
register('woff-to-otf', 'WOFF to OTF', 'Fonts', ('woff',), ('otf',), 'Unwrap a WOFF font with CFF outlines.', _font, packages=('fontTools.ttLib',))
register('woff2-to-otf', 'WOFF2 to OTF', 'Fonts', ('woff2',), ('otf',), 'Unwrap a WOFF2 font with CFF outlines; Brotli support is required.', _font, packages=('fontTools.ttLib','brotli'))
register('font-inspect', 'Font information and character map', 'Fonts', ('ttf','otf','woff','woff2'), ('json',), 'Inspect real family names, outline type, glyph count, character coverage and font tables.', _font_info, packages=('fontTools.ttLib',), mode='inspect')
for source_format, target_format in (('epub','pdf'),('pdf','epub'),('epub','docx'),('docx','epub'),('epub','mobi'),('mobi','epub'),('azw3','epub'),('epub','html'),('html','epub'),('epub','txt'),('txt','epub'),('fb2','epub'),('epub','fb2'),('epub','azw3'),('epub','rtf'),('rtf','epub')):
    register(f'{source_format}-to-{target_format}',f'{source_format.upper()} to {target_format.upper()}','Ebooks',(source_format,),(target_format,),f'Convert {source_format.upper()} to {target_format.upper()} with Calibre; DRM-protected inputs are unsupported.',_calibre,executables=('ebook-convert',),max_size=100)
register('ebook-metadata-edit','Edit EPUB metadata','Ebooks',('epub',),('epub',),'Update EPUB title, author or tags using Calibre ebook-meta.',_calibre,executables=('ebook-meta',),options=('title','authors','tags'),max_size=100)
register('ebook-cover','Extract ebook cover','Ebooks',('epub','mobi','azw3','fb2'),('jpg',),'Extract a cover with Calibre ebook-meta.',_calibre,executables=('ebook-meta',),max_size=100)
register('ebook-extract-chapters','Extract EPUB chapter files','Ebooks',('epub',),('zip',),'Convert an EPUB package to an HTML bundle with Calibre; output contains its chapter resources.',_calibre,executables=('ebook-convert',),max_size=100)
register('ebook-inspect','Inspect ebook metadata','Ebooks',('epub','mobi','azw3','fb2','pdf'),('json',),'Read ebook metadata through Calibre without attempting DRM removal.',_calibre,executables=('ebook-meta',),mode='inspect',max_size=100)
register('svg-to-png','SVG to PNG','Vector graphics',('svg',),('png',),'Render sanitized SVG to PNG with CairoSVG; scripts and external references are rejected.',_vector,packages=('cairosvg',),max_size=50)
register('svg-to-jpg','SVG to JPG','Vector graphics',('svg',),('jpg',),'Render sanitized SVG to JPEG with CairoSVG.',_vector,packages=('cairosvg',),max_size=50)
register('svg-to-webp','SVG to WEBP','Vector graphics',('svg',),('webp',),'Render sanitized SVG to WEBP with CairoSVG and Pillow.',_vector,packages=('cairosvg',),max_size=50)
register('svg-to-pdf','SVG to PDF','Vector graphics',('svg',),('pdf',),'Render sanitized SVG to PDF with CairoSVG.',_vector,packages=('cairosvg',),max_size=50)
register('svg-minify','SVG minifier','Vector graphics',('svg',),('svg',),'Serialize sanitized SVG with compact XML formatting.',_vector,packages=('defusedxml',),max_size=50)
register('svg-optimize','SVG optimizer','Vector graphics',('svg',),('svg',),'Remove non-rendering metadata and redundant XML whitespace from sanitized SVG.',_vector,packages=('defusedxml',),max_size=50)
register('svg-inspect','SVG metadata inspector','Vector graphics',('svg',),('json',),'Inspect SVG dimensions, viewBox, title and element counts.',_vector,packages=('defusedxml',),mode='inspect',max_size=50)
for source_format,target_format in (('svg','eps'),('eps','svg'),('eps','pdf'),('pdf','svg'),('ps','pdf'),('pdf','eps'),('dxf','svg'),('emf','svg'),('wmf','svg')):
    register(f'{source_format}-to-{target_format}',f'{source_format.upper()} to {target_format.upper()}','Vector graphics',(source_format,),(target_format,),f'Convert {source_format.upper()} to {target_format.upper()} using Inkscape; compatibility depends on input features.',_vector,executables=('inkscape','gs') if source_format in ('eps','ps') else ('inkscape',),max_size=100)
register('srt-to-vtt', 'SRT to VTT', 'Subtitles', ('srt',), ('vtt',), 'Convert UTF-8 SRT cues to WebVTT while preserving cue timing and text.', _subtitle)
register('vtt-to-srt', 'VTT to SRT', 'Subtitles', ('vtt',), ('srt',), 'Convert WebVTT cues to SRT while preserving cue timing and text.', _subtitle)
register('srt-to-sbv', 'SRT to SBV', 'Subtitles', ('srt',), ('sbv',), 'Convert SRT cue timing to SBV notation.', _subtitle)
register('sbv-to-srt', 'SBV to SRT', 'Subtitles', ('sbv',), ('srt',), 'Convert SBV cue timing to SRT notation.', _subtitle)
register('ass-to-srt', 'ASS/SSA to SRT', 'Subtitles', ('ass','ssa'), ('srt',), 'Convert timed dialogue; advanced styling and positioning are discarded.', _subtitle)
register('geojson-to-kml', 'GeoJSON to KML', 'GIS', ('geojson','json'), ('kml',), 'Convert WGS84 Point, MultiPoint, LineString and Polygon features; no coordinate transformation.', _geojson)
register('kml-to-geojson', 'KML to GeoJSON', 'GIS', ('kml',), ('geojson',), 'Convert KML points, line strings and polygon rings to GeoJSON coordinates.', _geojson)
register('csv-to-sqlite', 'CSV to SQLite', 'Databases', ('csv',), ('sqlite',), 'Import tabular CSV rows and values into an isolated SQLite database.', _database, options=('table',), mode='chunked')
register('json-to-sqlite', 'JSON to SQLite', 'Databases', ('json',), ('sqlite',), 'Import an array of JSON objects into an isolated SQLite database.', _database, mode='worker')
register('sqlite-to-csv', 'SQLite table to CSV', 'Databases', ('sqlite',), ('csv',), 'Export one table in bounded row batches; choose a table or export the first table.', _database, options=('table',), mode='chunked')
register('sqlite-to-json', 'SQLite to JSON', 'Databases', ('sqlite',), ('json',), 'Export SQLite tables as JSON; values are returned as stored by SQLite.', _database, mode='chunked')
register('sqlite-to-sql', 'SQLite to SQL', 'Databases', ('sqlite',), ('sql',), 'Export schema and rows as a SQL dump.', _database, mode='chunked')
register('sqlite-schema', 'SQLite schema inspector', 'Databases', ('sqlite',), ('json',), 'Inspect table, index and column definitions without executing database code.', _database, mode='inspect')
register('sql-to-sqlite', 'SQL dump to SQLite', 'Databases', ('sql',), ('sqlite',), 'Load a restricted SQLite-compatible schema and insert dump into a new isolated database.', _database, max_size=25, mode='worker')
register('xlsx-to-sqlite', 'XLSX to SQLite', 'Databases', ('xlsx',), ('sqlite',), 'Import workbook sheets as tables; formulas are stored as formulas, not recalculated values.', _database, packages=('openpyxl',), max_size=25, mode='chunked')
register('sqlite-to-xlsx', 'SQLite to XLSX', 'Databases', ('sqlite',), ('xlsx',), 'Export database tables to workbook sheets using bounded row batches.', _database, packages=('openpyxl',), max_size=25, mode='chunked')
register('csv-to-json-data', 'CSV to JSON data', 'Scientific data', ('csv',), ('json',), 'Convert tabular CSV rows to JSON while preserving cell text.', _scientific, mode='chunked')
register('json-to-csv-data', 'JSON to CSV data', 'Scientific data', ('json',), ('csv',), 'Convert a JSON array of objects to tabular CSV.', _scientific, mode='chunked')
register('json-to-yaml', 'JSON to YAML', 'Developer tools', ('json',), ('yaml',), 'Convert JSON to YAML using safe parsing.', _web)
register('yaml-to-json', 'YAML to JSON', 'Developer tools', ('yaml','yml'), ('json',), 'Parse YAML safely and serialize its data as JSON.', _web)
register('json-to-xml', 'JSON to XML', 'Developer tools', ('json',), ('xml',), 'Serialize JSON values into a simple XML tree.', _web)
register('xml-to-json', 'XML to JSON', 'Developer tools', ('xml',), ('json',), 'Parse XML with external entities and declarations disabled.', _web, packages=('defusedxml',))
register('url-encode', 'URL encode', 'Developer tools', ('txt',), ('txt',), 'Percent-encode UTF-8 text.', _web)
register('url-decode', 'URL decode', 'Developer tools', ('txt',), ('txt',), 'Decode percent-encoded UTF-8 text.', _web)
register('html-entity-encode', 'HTML entity encode', 'Developer tools', ('txt','html'), ('txt',), 'Encode text as HTML entities.', _web)
register('html-entity-decode', 'HTML entity decode', 'Developer tools', ('txt','html'), ('txt',), 'Decode HTML character references.', _web)
register('html-to-markdown', 'HTML to Markdown', 'Developer tools', ('html','htm'), ('md',), 'Extract text and basic headings and lists from HTML without executing it.', _web)
register('markdown-to-html', 'Markdown to HTML', 'Developer tools', ('md','markdown'), ('html',), 'Render Markdown to HTML; output is a file and is never executed by the server.', _web, packages=('markdown',))
register('css-minify', 'CSS minifier', 'Developer tools', ('css',), ('css',), 'Remove CSS comments and compact whitespace.', _web)
register('css-beautify', 'CSS beautifier', 'Developer tools', ('css',), ('css',), 'Format CSS rules with line breaks.', _web)
register('line-endings', 'Line ending converter', 'Developer tools', ('txt','md','csv','json','xml','html','css'), ('txt',), 'Convert text line endings to LF, CRLF or CR.', _web, options=('line_ending',))
register('encoding-inspector', 'Text encoding inspector', 'Developer tools', ('txt','md','csv','json','xml','html','css'), ('json',), 'Inspect UTF-8 decodability, byte length, character count and BOM.', _web, mode='inspect')
register('hex-to-rgb', 'HEX to RGB', 'Color tools', ('txt',), ('json',), 'Convert sRGB HEX to integer RGB values.', _color)
register('hex-to-hsl', 'HEX to HSL', 'Color tools', ('txt',), ('json',), 'Convert sRGB HEX to HSL.', _color)
register('hex-to-cmyk', 'HEX to CMYK', 'Color tools', ('txt',), ('json',), 'Approximate RGB-to-CMYK conversion using a naive device-independent formula.', _color)
register('color-contrast', 'Color contrast analyzer', 'Color tools', ('txt',), ('json',), 'Calculate WCAG relative luminance and contrast against black and white using sRGB D65.', _color)
register('eml-to-txt', 'EML to text', 'Contacts and calendars', ('eml',), ('txt',), 'Extract standard message headers and plain-text body without logging message content.', _email_contacts)
register('vcf-to-json', 'VCF to JSON', 'Contacts and calendars', ('vcf',), ('json',), 'Read vCard properties and preserve repeated fields as arrays.', _email_contacts)
register('vcf-to-csv', 'VCF to CSV', 'Contacts and calendars', ('vcf',), ('csv',), 'Export basic vCard properties as columns.', _email_contacts)
register('csv-to-vcf', 'CSV to VCF', 'Contacts and calendars', ('csv',), ('vcf',), 'Convert CSV columns to basic vCard 3.0 properties.', _email_contacts)
register('ics-to-json', 'ICS events to JSON', 'Contacts and calendars', ('ics',), ('json',), 'Extract calendar event properties while retaining raw date and timezone parameters only where present in the property name.', _email_contacts)
register('media-inspect','Inspect audio/video metadata','Media',('mp3','wav','flac','ogg','opus','aac','m4a','aiff','mp4','mkv','mov','avi','webm'),('json',),'Read actual stream codecs, channels, resolution, bitrate, duration and frame rate using FFprobe.',_media_inspect,executables=('ffprobe',),mode='inspect',max_size=100)
for source_format,target_format in (('obj','stl'),('stl','obj'),('obj','glb'),('glb','obj'),('ply','obj'),('obj','ply'),('stl','ply'),('ply','stl'),('off','obj'),('obj','off'),('gltf','glb'),('glb','gltf')):
    note='Geometry is converted through trimesh. Mesh colors and materials are retained only when both formats represent them; STL and OBJ outputs can discard material data.'
    register(f'{source_format}-to-{target_format}',f'{source_format.upper()} to {target_format.upper()}','3D models',(source_format,),(target_format,),note,_model_convert,packages=('trimesh',),max_size=100)
register('model-inspect','Inspect mesh statistics','3D models',('obj','stl','ply','off','glb','gltf'),('json',),'Read mesh geometry counts and world-space bounds from the model.',_model_inspect,packages=('trimesh',),mode='inspect',max_size=100)
register('csv-to-parquet','CSV to Parquet','Scientific data',('csv',),('parquet',),'Stream CSV record batches into a Parquet file with Arrow type inference.',_scientific,packages=('pyarrow',),max_size=100,mode='chunked')
register('parquet-to-csv','Parquet to CSV','Scientific data',('parquet',),('csv',),'Write Parquet row groups to CSV in bounded Arrow batches.',_scientific,packages=('pyarrow',),max_size=100,mode='chunked')
register('json-to-parquet','JSON to Parquet','Scientific data',('json',),('parquet',),'Convert a JSON array of objects to Parquet with pandas and PyArrow.',_scientific,packages=('pandas','pyarrow'),max_size=50)
register('parquet-to-json','Parquet to JSON','Scientific data',('parquet',),('json',),'Stream Parquet batches into a JSON array.',_scientific,packages=('pyarrow',),max_size=100,mode='chunked')
register('csv-to-feather','CSV to Feather','Scientific data',('csv',),('feather',),'Convert a tabular CSV file to Arrow Feather with inferred column types.',_scientific,packages=('pyarrow',),max_size=50)
register('feather-to-csv','Feather to CSV','Scientific data',('feather',),('csv',),'Export an Arrow Feather table as CSV.',_scientific,packages=('pyarrow',),max_size=100)
register('npy-to-csv','NPY array to CSV','Scientific data',('npy',),('csv',),'Write numeric one- or two-dimensional NPY arrays as CSV values.',_scientific,packages=('numpy',),max_size=50)
register('npz-to-csv','NPZ array to CSV','Scientific data',('npz',),('csv',),'Export one numeric array from an NPZ archive; select its key when there are several.',_scientific,packages=('numpy',),options=('array',),max_size=50)
register('csv-to-npy','Numeric CSV to NPY','Scientific data',('csv',),('npy',),'Convert headerless, numeric comma-separated values to a float64 NPY array.',_scientific,packages=('numpy',),max_size=50)
register('mat-to-csv','MAT matrix to CSV','Scientific data',('mat',),('csv',),'Export one numeric one- or two-dimensional MAT variable as CSV.',_scientific,packages=('scipy','numpy'),options=('variable',),max_size=50)
register('netcdf-to-csv','NetCDF variable to CSV','Scientific data',('netcdf',),('csv',),'Export one numeric one- or two-dimensional NetCDF variable; select a variable when required.',_scientific,packages=('netCDF4','numpy'),options=('variable',),max_size=100)
register('netcdf-to-json','NetCDF variable to JSON','Scientific data',('netcdf',),('json',),'Export one numeric one- or two-dimensional NetCDF variable with dimension names and shape.',_scientific,packages=('netCDF4','numpy'),options=('variable',),max_size=100)
register('csv-preview','Preview CSV dataset','Scientific data',('csv',),('json',),'Inspect headers and the first twenty data rows without loading the full dataset.',_scientific,mode='inspect',max_size=250)
register('json-preview','Preview JSON dataset','Scientific data',('json',),('json',),'Inspect JSON structure and up to twenty top-level rows.',_scientific,mode='inspect',max_size=20)
register('npy-inspect','Inspect NPY dataset schema','Scientific data',('npy',),('json',),'Read NPY dimensions, dtype and a small sample without enabling pickle.',_scientific,packages=('numpy',),mode='inspect',max_size=100)
register('npz-inspect','Inspect NPZ dataset schema','Scientific data',('npz',),('json',),'Read array names, dimensions and dtype without enabling pickle.',_scientific,packages=('numpy',),mode='inspect',max_size=100)
register('fits-inspect','Inspect FITS headers','Scientific data',('fits',),('json',),'Read HDU shapes and bounded FITS header metadata without loading image data.',_scientific,packages=('astropy',),mode='inspect',max_size=100)
register('hdf5-inspect','Inspect HDF5 structure','Scientific data',('hdf5',),('json',),'List HDF5 dataset shapes and dtypes without reading dataset values.',_scientific,packages=('h5py',),mode='inspect',max_size=100)
register('netcdf-inspect','Inspect NetCDF schema','Scientific data',('netcdf',),('json',),'Read NetCDF dimensions, variable schemas and attributes without reading variable values.',_scientific,packages=('netCDF4',),mode='inspect',max_size=100)

from converters.colors import register_tools as _register_color_tools
from converters.geospatial import register_tools as _register_geo_tools
from converters.personal import register_tools as _register_personal_tools
_register_color_tools(register, BY_ID)
_register_geo_tools(register, BY_ID)
_register_personal_tools(register, BY_ID)
from converters.source import register_tools as _register_source_tools
from converters.subtitles import register_tools as _register_subtitle_tools
from converters.ebooks import register_tools as _register_ebook_tools
_register_source_tools(register, BY_ID)
from converters.lua import register_tools as _register_lua_tools
_register_lua_tools(register)
_register_subtitle_tools(register, BY_ID)
_register_ebook_tools(register, BY_ID)
from converters.database import register_tools as _register_database_tools
_register_database_tools(register, BY_ID)
from converters.fonts import register_tools as _register_font_tools
_register_font_tools(register, BY_ID)
from converters.assets import register_tools as _register_asset_tools
_register_asset_tools(register, BY_ID)
from converters.vector import register_tools as _register_vector_tools
_register_vector_tools(register, BY_ID)
from converters.datasets import register_tools as _register_dataset_tools
_register_dataset_tools(register, BY_ID)
for _scientific_id in ('mat-to-csv','netcdf-to-csv'):
    BY_ID[_scientific_id]['options'].append('allow_metadata_loss')
    BY_ID[_scientific_id]['description'] += ' Explicit allow_metadata_loss is required because CSV cannot retain scientific attributes.'


def run_extended(identifier, files, output_format, options, job_id, original_names):
    item = BY_ID.get(identifier)
    if not item:
        raise ExtendedError('Unsupported conversion operation')
    status = capability(item)
    if not status['available']:
        raise ExtendedError('This conversion engine is unavailable: ' + ', '.join(status['missing_dependencies']))
    source, _, _ = detect_format(files[0], original_names[0])
    if source not in item['input_formats']:
        raise ExtendedError('Input file format is not supported by this converter')
    if output_format not in item['output_formats']:
        raise ExtendedError('Output file format is not supported by this converter')
    if source in ('epub','docx','xlsx','npz','zip','shpzip','kmz'):
        with zipfile.ZipFile(files[0]) as archive:
            entries=archive.infolist()
            if len(entries)>10000 or sum(entry.file_size for entry in entries)>512*1024*1024:
                raise ExtendedError('Compressed input exceeds expanded storage limits')
    if Path(files[0]).stat().st_size > item['max_recommended_input_mb'] * 1024 * 1024:
        raise ExtendedError('Input file is above this converter recommended size')
    target = result_path(job_id, f'{Path(original_names[0]).stem}.{output_format}')
    try:
        normalized_names=[str(Path(name).with_suffix('.'+source)) for name in original_names]
        item['handler'](files, target, output_format, options, normalized_names, identifier)
    except ExtendedError:
        target.unlink(missing_ok=True)
        raise
    except Exception as exc:
        target.unlink(missing_ok=True)
        raise ExtendedError('The conversion failed because the input is invalid or the selected operation is unsupported') from exc
    if not target.is_file() or target.stat().st_size == 0:
        target.unlink(missing_ok=True)
        raise ExtendedError('The converter did not produce a valid output')
    return target
