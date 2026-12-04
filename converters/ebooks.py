import json
import posixpath
import urllib.parse
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET


def fail(message):
    from .extended import ExtendedError
    raise ExtendedError(message)


def _tag(node):
    return node.tag.rsplit('}',1)[-1]


def _package(path):
    from defusedxml import ElementTree
    archive=zipfile.ZipFile(path)
    try:
        entries=archive.infolist()
        if len(entries)>10000 or sum(entry.file_size for entry in entries)>100*1024*1024: fail('EPUB exceeds its expanded size or member limit')
        for entry in entries:
            if entry.filename.startswith('/') or '..' in Path(entry.filename).parts or '\\' in entry.filename or entry.flag_bits&1: fail('EPUB has unsafe paths or encrypted members')
        if 'META-INF/encryption.xml' in archive.namelist(): fail('Encrypted EPUB resources are not supported; DRM is never removed')
        container=ElementTree.fromstring(archive.read('META-INF/container.xml'))
        rootfile=next((node.attrib.get('full-path') for node in container.iter() if _tag(node)=='rootfile'),None)
        if not rootfile or rootfile not in archive.namelist(): fail('EPUB package document is missing')
        package=ElementTree.fromstring(archive.read(rootfile))
        if _tag(package)!='package': fail('Invalid EPUB package root')
        return archive,rootfile,package
    except Exception:
        archive.close()
        raise


def convert(files,dst,output_format,options,names,identifier):
    archive,package_name,package=_package(files[0])
    try:
        parent=posixpath.dirname(package_name)
        manifest={node.attrib['id']:dict(node.attrib) for node in package.iter() if _tag(node)=='item' and 'id' in node.attrib}
        spine=[node.attrib.get('idref') for node in package.iter() if _tag(node)=='itemref']
        metadata={}
        for node in package:
            if _tag(node)=='metadata':
                for child in node:
                    if child.text: metadata.setdefault(_tag(child),[]).append(child.text)
        def member(item):
            href=urllib.parse.unquote(item.get('href','')).split('#',1)[0]
            if urllib.parse.urlsplit(href).scheme or href.startswith('/'): fail('EPUB resource must use a relative archive path')
            name=posixpath.normpath(posixpath.join(parent,href))
            if name.startswith('../') or name not in archive.namelist(): fail('EPUB references a missing or unsafe resource')
            return name
        if identifier=='ebook-inspect':
            data={'format':'epub','metadata':metadata,'chapter_count':len(spine),'spine':spine,'manifest':[dict(item,path=member(item)) for item in manifest.values()],'package_version':package.attrib.get('version'),'compression':{'members':len(archive.infolist()),'expanded_bytes':sum(entry.file_size for entry in archive.infolist())}}
            Path(dst).write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
        elif identifier=='ebook-cover':
            cover_id=next((node.attrib.get('content') for node in package.iter() if _tag(node)=='meta' and node.attrib.get('name')=='cover'),None)
            cover=manifest.get(cover_id) or next((item for item in manifest.values() if 'cover-image' in item.get('properties','').split()),None)
            if not cover: fail('EPUB does not declare a cover image')
            from PIL import Image
            import io
            with Image.open(io.BytesIO(archive.read(member(cover)))) as image:
                image.convert('RGB').save(dst,'JPEG')
        elif identifier in ('ebook-extract-chapters','epub-to-html'):
            if not spine: fail('EPUB has no reading-order spine')
            with zipfile.ZipFile(dst,'w',zipfile.ZIP_DEFLATED) as output:
                for entry in archive.infolist():
                    if entry.filename.startswith(('META-INF/','mimetype')) or entry.is_dir(): continue
                    output.writestr(entry.filename,archive.read(entry))
                output.writestr('reading-order.json',json.dumps([member(manifest[key]) for key in spine],ensure_ascii=False,indent=2))
        elif identifier=='ebook-metadata-edit':
            mapping={'title':'title','authors':'creator','tags':'subject'}
            requested={key:value for key,value in options.items() if key in mapping and value}
            if not requested: fail('Provide a title, authors or tags value')
            node=next((node for node in package if _tag(node)=='metadata'),None)
            if node is None: fail('EPUB metadata element is missing')
            for key,value in requested.items():
                for child in list(node):
                    if _tag(child)==mapping[key]: node.remove(child)
                ET.SubElement(node,'{http://purl.org/dc/elements/1.1/}'+mapping[key]).text=str(value)
            with zipfile.ZipFile(dst,'w') as output:
                output.writestr('mimetype',b'application/epub+zip',compress_type=zipfile.ZIP_STORED)
                for entry in archive.infolist():
                    if entry.filename=='mimetype': continue
                    content=ET.tostring(package,encoding='utf-8',xml_declaration=True) if entry.filename==package_name else archive.read(entry)
                    output.writestr(entry,content)
        else: fail('Unsupported EPUB operation')
    finally: archive.close()


def register_tools(register,by_id):
    by_id['epub-to-html']['output_formats']=['zip']
    by_id['epub-to-html']['name']='EPUB to HTML bundle'
    by_id['epub-to-html']['description']='Extract chapter HTML and related images/styles as a ZIP, retaining the EPUB resource structure and reading order.'
    for key in ('ebook-inspect','ebook-cover','ebook-extract-chapters','ebook-metadata-edit','epub-to-html'):
        item=by_id[key]
        item.update(handler=convert, input_formats=['epub'], packages=('defusedxml','PIL') if key=='ebook-cover' else ('defusedxml',), executables=(), required_dependencies=['defusedxml','PIL'] if key=='ebook-cover' else ['defusedxml'], engine='python-epub')
    by_id['ebook-inspect']['description']='Inspect actual EPUB metadata, resources and reading order without DRM removal.'
    by_id['ebook-cover']['description']='Extract the declared EPUB cover as JPEG; other ebook formats require Calibre.'
    by_id['ebook-extract-chapters']['description']='Export EPUB chapter resources in a ZIP with reading-order.json.'
    by_id['ebook-metadata-edit']['description']='Update EPUB title, creator and subject while retaining chapter and resource bytes.'
