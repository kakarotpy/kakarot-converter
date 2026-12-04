import csv
import io
import json
import os
import re
import shutil
import stat
import subprocess
import tarfile
import tempfile
import zipfile
from pathlib import Path, PurePosixPath
from xml.etree import ElementTree

from PIL import Image, ImageOps

from backend.storage import detect_signature, result_path, safe_name
from converters.extended import BY_ID, ExtendedError, run_extended

try:
    from pypdf import PdfReader, PdfWriter
except Exception:
    PdfReader = PdfWriter = None

try:
    from docx import Document
except Exception:
    Document = None

try:
    from reportlab.lib.pagesizes import letter
    from reportlab.pdfgen.canvas import Canvas
except Exception:
    Canvas = None

IMAGE_INPUTS = {suffix.lstrip('.').lower() for suffix, image_format in Image.registered_extensions().items() if image_format in Image.OPEN}
IMAGE_OUTPUTS = {suffix.lstrip('.').lower() for suffix, image_format in Image.registered_extensions().items() if image_format in Image.SAVE}
AUDIO_INPUTS = {'mp3','wav','flac','ogg','opus','aac','m4a','aiff'}
VIDEO_INPUTS = {'mp4','mkv','mov','avi','webm','gif'}

class ConversionError(Exception):
    pass

def ext(name):
    return Path(name).suffix.lower().lstrip('.')

def output_name(source, output_format, suffix='converted'):
    return f'{Path(source).stem}-{suffix}.{output_format.lower().lstrip(".")}'

def ensure_parent(path):
    Path(path).parent.mkdir(parents=True, exist_ok=True)

def image_convert(src, dst, fmt, options):
    try:
        with Image.open(src) as source:
            original_info = dict(source.info)
            frames = []
            for index in range(getattr(source, 'n_frames', 1)):
                source.seek(index)
                frame = ImageOps.exif_transpose(source.copy())
                if options.get('remove_metadata'):
                    frame.info = {}
                if options.get('width') or options.get('height'):
                    width = int(options.get('width') or 0)
                    height = int(options.get('height') or 0)
                    if width and not height:
                        height = round(frame.height * width / frame.width)
                    if height and not width:
                        width = round(frame.width * height / frame.height)
                    frame.thumbnail((width, height), Image.Resampling.LANCZOS)
                if options.get('rotate'):
                    frame = frame.rotate(float(options['rotate']), expand=True)
                if options.get('flip') == 'horizontal':
                    frame = ImageOps.mirror(frame)
                if options.get('flip') == 'vertical':
                    frame = ImageOps.flip(frame)
                frames.append(frame)
            fmt = fmt.lower()
            save_fmt = Image.registered_extensions().get('.' + fmt)
            if save_fmt not in Image.SAVE:
                raise ConversionError('This image output format is unavailable in the installed image engine')
            if save_fmt in ('JPEG','BMP'):
                converted=[]
                for frame in frames:
                    has_alpha=frame.mode in ('RGBA','LA') or (frame.mode == 'P' and 'transparency' in original_info)
                    if has_alpha:
                        alpha=frame.convert('RGBA').getchannel('A')
                        if alpha.getextrema() != (255,255):
                            background=options.get('background')
                            if not background or not re.fullmatch(r'#[0-9a-fA-F]{6}',str(background)):
                                raise ConversionError('The output format cannot store transparency. Choose a solid background color to flatten it explicitly.')
                            base=Image.new('RGB',frame.size,tuple(bytes.fromhex(str(background)[1:])))
                            base.paste(frame.convert('RGBA'),mask=alpha)
                            converted.append(base)
                        else: converted.append(frame.convert('RGB'))
                    else: converted.append(frame.convert('RGB') if frame.mode != 'RGB' else frame)
                frames=converted
            save_options = {}
            if save_fmt in ('JPEG','WEBP','AVIF'):
                save_options['quality'] = max(1, min(100, int(options.get('quality', 85))))
            if save_fmt == 'PNG':
                save_options['optimize'] = True
            if save_fmt == 'JPEG' and original_info.get('exif') and not options.get('remove_metadata'):
                save_options['exif']=original_info['exif']
            if save_fmt in ('JPEG','PNG','WEBP','TIFF') and original_info.get('icc_profile') and not options.get('remove_metadata'):
                save_options['icc_profile']=original_info['icc_profile']
            if len(frames) > 1 and fmt == 'gif':
                frames[0].save(dst, save_fmt, save_all=True, append_images=frames[1:], duration=source.info.get('duration', 100), loop=source.info.get('loop', 0), **save_options)
            else:
                frames[0].save(dst, save_fmt, **save_options)
    except Exception as exc:
        raise ConversionError(f'Image conversion failed: {exc}') from exc

def images_to_pdf(files, dst):
    images = []
    try:
        for path in files:
            image = Image.open(path).convert('RGB')
            images.append(image)
        if not images:
            raise ConversionError('At least one image is required')
        images[0].save(dst, 'PDF', save_all=True, append_images=images[1:])
    except Exception as exc:
        raise ConversionError(f'Image to PDF failed: {exc}') from exc
    finally:
        for image in images:
            image.close()

def pdf_writer():
    if not PdfReader:
        raise ConversionError('PDF support requires pypdf')
    return PdfReader, PdfWriter

def parse_pages(value, count):
    if not value:
        return list(range(count))
    result = []
    for part in str(value).split(','):
        part = part.strip()
        if '-' in part:
            start, end = part.split('-', 1)
            a, b = int(start), int(end)
            result.extend(range(max(1,a), min(count,b)+1))
        else:
            result.append(int(part))
    return [page - 1 for page in result if 1 <= page <= count]

def pdf_process(files, operation, dst, options):
    Reader, Writer = pdf_writer()
    try:
        if operation == 'pdf_merge':
            writer = Writer()
            for path in files:
                reader = Reader(path, strict=False)
                if reader.is_encrypted:
                    password = str(options.get('password',''))
                    if not reader.decrypt(password):
                        raise ConversionError('A PDF password is required')
                for page in reader.pages:
                    writer.add_page(page)
            with open(dst, 'wb') as output: writer.write(output)
            return
        reader = Reader(files[0], strict=False)
        if reader.is_encrypted:
            if not reader.decrypt(str(options.get('password',''))):
                raise ConversionError('Incorrect PDF password')
        pages = parse_pages(options.get('pages'), len(reader.pages))
        writer = Writer()
        if operation in ('pdf_split','pdf_extract','pdf_delete','pdf_reorder','pdf_rotate'):
            if operation == 'pdf_delete': pages = [i for i in range(len(reader.pages)) if i not in pages]
            if operation == 'pdf_reorder' and options.get('order'): pages = parse_pages(options['order'], len(reader.pages))
            for index in pages:
                page = reader.pages[index]
                if operation == 'pdf_rotate': page.rotate(int(options.get('degrees', 90)))
                writer.add_page(page)
            with open(dst, 'wb') as output: writer.write(output)
        elif operation == 'pdf_compress' or operation == 'pdf_repair':
            for page in reader.pages: writer.add_page(page)
            with open(dst, 'wb') as output: writer.write(output)
        elif operation == 'pdf_unlock':
            for page in reader.pages: writer.add_page(page)
            with open(dst, 'wb') as output: writer.write(output)
        elif operation == 'pdf_metadata':
            metadata = {str(k).lstrip('/'): str(v) for k,v in (reader.metadata or {}).items()}
            with open(dst, 'w', encoding='utf8') as output: json.dump(metadata, output, indent=2)
        elif operation == 'pdf_set_metadata':
            for page in reader.pages: writer.add_page(page)
            metadata = {f'/{key}': str(value) for key,value in options.get('metadata', {}).items()}
            writer.add_metadata(metadata)
            with open(dst, 'wb') as output: writer.write(output)
        elif operation == 'pdf_protect':
            for page in reader.pages: writer.add_page(page)
            password = str(options.get('password',''))
            if not password: raise ConversionError('A password is required')
            writer.encrypt(password)
            with open(dst, 'wb') as output: writer.write(output)
        elif operation == 'pdf_search':
            query = str(options.get('query','')).lower()
            if not query: raise ConversionError('A search query is required')
            matches = []
            for number, page in enumerate(reader.pages, 1):
                if query in (page.extract_text() or '').lower(): matches.append(number)
            with open(dst, 'w', encoding='utf8') as output: json.dump({'query':query,'pages':matches}, output)
        elif operation == 'pdf_compare':
            if len(files) < 2: raise ConversionError('Two PDF files are required')
            other = Reader(files[1], strict=False)
            left = '\n'.join(page.extract_text() or '' for page in reader.pages)
            right = '\n'.join(page.extract_text() or '' for page in other.pages)
            with open(dst, 'w', encoding='utf8') as output: json.dump({'same_text':left == right,'left_pages':len(reader.pages),'right_pages':len(other.pages)}, output)
        elif operation == 'pdf_text':
            text = '\n\n'.join(page.extract_text() or '' for page in reader.pages)
            with open(dst, 'w', encoding='utf8') as output: output.write(text)
        else:
            raise ConversionError('Unsupported PDF operation')
    except ConversionError:
        raise
    except Exception as exc:
        raise ConversionError(f'PDF processing failed: {exc}') from exc

def text_pdf(text, dst):
    if not Canvas:
        raise ConversionError('Text to PDF requires reportlab')
    canvas = Canvas(str(dst), pagesize=letter)
    width, height = letter
    y = height - 54
    for line in text.splitlines() or ['']:
        for segment in [line[i:i+95] for i in range(0, max(len(line),1), 95)] or ['']:
            if y < 50:
                canvas.showPage(); y = height - 54
            canvas.drawString(54, y, segment)
            y -= 14
    canvas.save()

def document_convert(src, dst, output_format, options, source_format=None):
    source_ext = source_format or ext(src)
    if source_ext == 'docx' and output_format == 'txt':
        if not Document: raise ConversionError('DOCX support requires python-docx')
        doc = Document(src)
        Path(dst).write_text('\n'.join(p.text for p in doc.paragraphs), encoding='utf8')
        return
    if source_ext == 'txt' and output_format == 'docx':
        if not Document: raise ConversionError('DOCX support requires python-docx')
        doc = Document()
        for line in Path(src).read_text(encoding='utf8', errors='replace').splitlines(): doc.add_paragraph(line)
        doc.save(dst); return
    if source_ext == 'txt' and output_format == 'pdf':
        text_pdf(Path(src).read_text(encoding='utf8', errors='replace'), dst); return
    if source_ext == 'docx' and output_format == 'pdf':
        libreoffice_convert(src, dst, 'pdf', source_ext); return
    if source_ext in ('docx','odt','rtf') and output_format in ('docx','odt','pdf','txt'):
        libreoffice_convert(src, dst, output_format, source_ext); return
    if source_ext in ('html','htm') and output_format == 'txt':
        from html.parser import HTMLParser
        class Parser(HTMLParser):
            def __init__(self): super().__init__(); self.parts=[]
            def handle_data(self, data): self.parts.append(data)
        parser=Parser(); parser.feed(Path(src).read_text(encoding='utf8', errors='replace')); Path(dst).write_text(' '.join(''.join(parser.parts).split()), encoding='utf8'); return
    if source_ext == 'md' and output_format == 'html':
        try:
            import markdown
            Path(dst).write_text(markdown.markdown(Path(src).read_text(encoding='utf8')), encoding='utf8'); return
        except ImportError: raise ConversionError('Markdown conversion requires markdown')
    raise ConversionError('This document conversion requires LibreOffice or is unsupported')

def libreoffice_convert(src, dst, output_format, source_format=None):
    executable = shutil.which('libreoffice') or shutil.which('soffice')
    if not executable: raise ConversionError('This conversion requires LibreOffice')
    with tempfile.TemporaryDirectory() as temp:
        source_path = Path(src)
        source_format = source_format or source_path.suffix.lstrip('.')
        input_dir = Path(temp) / 'input'
        output_dir = Path(temp) / 'output'
        input_dir.mkdir()
        output_dir.mkdir()
        staged_source = input_dir / f'{safe_name(source_path.stem)}.{source_format}'
        shutil.copyfile(source_path, staged_source)
        command = [executable, '--headless', '--convert-to', output_format, '--outdir', str(output_dir), str(staged_source)]
        try: subprocess.run(command, check=True, timeout=300, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        except (OSError, subprocess.SubprocessError) as exc: raise ConversionError(f'LibreOffice conversion failed: {exc}') from exc
        candidate = output_dir / f'{safe_name(Path(src).stem)}.{output_format}'
        if not candidate.exists(): raise ConversionError('LibreOffice did not produce an output file')
        shutil.copyfile(candidate, dst)

def spreadsheet_convert(src, dst, output_format, source_format=None):
    source_ext = source_format or ext(src)
    if source_ext in ('csv','tsv') and output_format in ('csv','tsv','json'):
        delimiter = '\t' if source_ext == 'tsv' else ','
        with open(src, encoding='utf8', errors='replace', newline='') as handle: rows = list(csv.reader(handle, delimiter=delimiter))
        if output_format == 'json':
            headers = rows[0] if rows else []
            data = [dict(zip(headers, row)) for row in rows[1:]]
            Path(dst).write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding='utf8')
        else:
            out_delimiter = '\t' if output_format == 'tsv' else ','
            with open(dst,'w',encoding='utf8',newline='') as handle: csv.writer(handle, delimiter=out_delimiter).writerows(rows)
        return
    if source_ext == 'json' and output_format == 'csv':
        data=json.loads(Path(src).read_text(encoding='utf8'))
        if not isinstance(data,list): raise ConversionError('JSON to CSV expects an array of objects')
        keys=sorted({key for row in data if isinstance(row,dict) for key in row})
        with open(dst,'w',encoding='utf8',newline='') as handle:
            writer=csv.DictWriter(handle,fieldnames=keys); writer.writeheader(); writer.writerows(data)
        return
    try:
        import openpyxl
        if source_ext == 'xlsx' and output_format == 'csv':
            book=openpyxl.load_workbook(src, read_only=True, data_only=False); sheet=book.active
            with open(dst,'w',encoding='utf8',newline='') as handle: csv.writer(handle).writerows(sheet.iter_rows(values_only=True))
            return
        if source_ext == 'csv' and output_format == 'xlsx':
            book=openpyxl.Workbook(); sheet=book.active
            with open(src,encoding='utf8',newline='') as handle:
                for row in csv.reader(handle): sheet.append(row)
            book.save(dst); return
    except ImportError: pass
    raise ConversionError('Spreadsheet conversion requires openpyxl for this format')

def archive_member_path(value):
    if not value or '\x00' in value or '\\' in value or re.match(r'^[a-zA-Z]:', value): raise ConversionError('Archive contains an unsafe path')
    relative=PurePosixPath(value)
    if not relative.parts or relative.is_absolute() or any(part in ('..','.') for part in relative.parts): raise ConversionError('Archive contains an unsafe path')
    return relative.as_posix()

def archive_convert(files, operation, dst, options):
    if operation == 'archive_create_zip':
        with zipfile.ZipFile(dst,'w',zipfile.ZIP_DEFLATED) as archive:
            for path in files: archive.write(path, safe_name(Path(path).name))
        return
    if operation == 'archive_create_tar':
        with tarfile.open(dst,'w') as archive:
            for path in files: archive.add(path, arcname=safe_name(Path(path).name), recursive=False)
        return
    if operation == 'archive_inspect':
        source=files[0]
        limit=100*1024*1024
        if zipfile.is_zipfile(source):
            with zipfile.ZipFile(source) as archive:
                members=archive.infolist()
                if len(members)>1000: raise ConversionError('Archive contains too many files')
                data=[]; total=0
                for member in members:
                    name=archive_member_path(member.filename)
                    if member.is_dir(): continue
                    mode=(member.external_attr >> 16) & 0xffff
                    if stat.S_ISLNK(mode) or (stat.S_IFMT(mode) and not stat.S_ISREG(mode)): raise ConversionError('Archive contains a link or special file')
                    total+=member.file_size
                    if total>limit: raise ConversionError('Archive exceeds the inspection size limit')
                    data.append({'name':name,'size':member.file_size})
        elif tarfile.is_tarfile(source):
            with tarfile.open(source) as archive:
                members=archive.getmembers()
                if len(members)>1000: raise ConversionError('Archive contains too many files')
                data=[]; total=0
                for member in members:
                    name=archive_member_path(member.name)
                    if member.isdir(): continue
                    if not member.isfile(): raise ConversionError('Archive contains a link or special file')
                    total+=member.size
                    if total>limit: raise ConversionError('Archive exceeds the inspection size limit')
                    data.append({'name':name,'size':member.size})
        else: raise ConversionError('Unsupported archive')
        Path(dst).write_text(json.dumps(data,indent=2),encoding='utf8'); return
    if operation == 'archive_extract':
        source=files[0]; limit=100*1024*1024; count=0; total=0
        def copy_member(source_handle, output_handle, expected_size):
            nonlocal total
            written=0
            while True:
                chunk=source_handle.read(1024*1024)
                if not chunk: break
                written+=len(chunk); total+=len(chunk)
                if total>limit or written>expected_size: raise ConversionError('Archive exceeds the extraction size limit')
                output_handle.write(chunk)
            if written!=expected_size: raise ConversionError('Archive contains a truncated file')
        with zipfile.ZipFile(dst,'w',zipfile.ZIP_DEFLATED) as output:
            if zipfile.is_zipfile(source):
                with zipfile.ZipFile(source) as archive:
                    members=archive.infolist()
                    if len(members)>1000: raise ConversionError('Archive contains too many files')
                    for member in members:
                        name=archive_member_path(member.filename)
                        if member.is_dir(): continue
                        mode=(member.external_attr >> 16) & 0xffff
                        if stat.S_ISLNK(mode) or (stat.S_IFMT(mode) and not stat.S_ISREG(mode)): raise ConversionError('Archive contains a link or special file')
                        if member.file_size>limit-total: raise ConversionError('Archive exceeds the extraction size limit')
                        count+=1
                        if count>1000: raise ConversionError('Archive contains too many files')
                        with archive.open(member,'r') as source_handle, output.open(name,'w') as output_handle:
                            copy_member(source_handle,output_handle,member.file_size)
            elif tarfile.is_tarfile(source):
                with tarfile.open(source) as archive:
                    members=archive.getmembers()
                    if len(members)>1000: raise ConversionError('Archive contains too many files')
                    for member in members:
                        name=archive_member_path(member.name)
                        if member.isdir(): continue
                        if not member.isfile(): raise ConversionError('Archive contains a link or special file')
                        if member.size<0 or member.size>limit-total: raise ConversionError('Archive exceeds the extraction size limit')
                        count+=1
                        if count>1000: raise ConversionError('Archive contains too many files')
                        handle=archive.extractfile(member)
                        if not handle: raise ConversionError('Archive contains an unreadable file')
                        with handle, output.open(name,'w') as output_handle:
                            copy_member(handle,output_handle,member.size)
            else: raise ConversionError('Unsupported archive')
        return
    raise ConversionError('Unsupported archive operation')

def ffmpeg_convert(src, dst, options):
    executable=shutil.which('ffmpeg')
    if not executable: raise ConversionError('This conversion requires FFmpeg')
    command=[executable,'-nostdin','-protocol_whitelist','file,pipe','-y','-i',str(src),'-threads','1']
    if options.get('video_codec'): command += ['-c:v',str(options['video_codec'])]
    if options.get('audio_codec'): command += ['-c:a',str(options['audio_codec'])]
    if options.get('bitrate'): command += ['-b:a',str(options['bitrate'])]
    command.append(str(dst))
    try: subprocess.run(command,check=True,timeout=900,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
    except Exception as exc: raise ConversionError('FFmpeg could not process this file') from exc

def run_conversion(files, operation, output_format, options, job_id, original_names, original_formats=None):
    first=files[0]
    original_formats = original_formats or [ext(name) for name in original_names]
    first_format = original_formats[0] if original_formats else ''
    defaults={'text_transform':'txt','hash':'txt','pdf_text':'txt','pdf_metadata':'json','archive_inspect':'json','images_to_pdf':'pdf','pdf_merge':'pdf','pdf_extract':'pdf','pdf_delete':'pdf','pdf_reorder':'pdf','pdf_rotate':'pdf','pdf_compress':'pdf','pdf_repair':'pdf','pdf_unlock':'pdf','pdf_set_metadata':'pdf','pdf_protect':'pdf','pdf_search':'json','pdf_compare':'json','archive_extract':'zip'}
    extended_id=operation.split(':',1)[1] if operation.startswith('extended:') else None
    extended_output=BY_ID.get(extended_id,{}).get('output_formats',[''])[0] if extended_id else ''
    output_format=output_format or defaults.get(operation) or extended_output or ext(original_names[0]) or 'bin'
    destination=result_path(job_id, output_name(original_names[0], output_format))
    ensure_parent(destination)
    if operation.startswith('extended:'):
        try:
            return run_extended(operation.split(':', 1)[1], files, output_format, options, job_id, original_names)
        except ExtendedError as exc:
            raise ConversionError(str(exc)) from exc
    if operation.startswith('image_'):
        image_convert(first, destination, output_format, options)
    elif operation == 'images_to_pdf':
        destination=result_path(job_id, output_name(original_names[0], 'pdf')); images_to_pdf(files,destination)
    elif operation.startswith('pdf_'):
        pdf_process(files,operation,destination,options)
    elif operation.startswith('document_'):
        document_convert(first,destination,output_format,options,first_format)
    elif operation.startswith('spreadsheet_'):
        spreadsheet_convert(first,destination,output_format,first_format)
    elif operation.startswith('archive_'):
        archive_convert(files,operation,destination,options)
    elif operation.startswith('media_'):
        ffmpeg_convert(first,destination,options)
    elif operation in ('text_transform','hash'):
        from converters.text import convert
        return convert(first,operation,options,job_id,original_names[0])
    else:
        raise ConversionError('Unsupported conversion operation')
    return destination
