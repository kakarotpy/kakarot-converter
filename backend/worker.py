import json
import base64
import io
import os
import resource
import sys
from pathlib import Path


def main():
    payload = json.loads(Path(sys.argv[1]).read_text(encoding='utf-8'))
    limits = payload['limits']
    resource.setrlimit(resource.RLIMIT_CPU, (limits['cpu'], limits['cpu'] + 1))
    baseline = int(Path('/proc/self/statm').read_text().split()[0]) * os.sysconf('SC_PAGE_SIZE') if Path('/proc/self/statm').is_file() else 0
    address_limit = baseline + limits['memory']
    resource.setrlimit(resource.RLIMIT_AS, (address_limit, address_limit))
    resource.setrlimit(resource.RLIMIT_FSIZE, (limits['storage'], limits['storage']))
    resource.setrlimit(resource.RLIMIT_NOFILE, (128, 128))
    os.umask(0o077)
    reply = Path(sys.argv[2])
    try:
        if payload['action'] == 'compare':
            import warnings
            from PIL import Image, ImageOps
            warnings.simplefilter('error', Image.DecompressionBombWarning)
            result = {}
            for label, path in zip(('before', 'after'), payload['files']):
                with Image.open(path) as image:
                    frames = getattr(image, 'n_frames', 1)
                    fmt = image.format
                    image.seek(0)
                    oriented = ImageOps.exif_transpose(image)
                    size = oriented.size
                    oriented.thumbnail((1024, 1024), Image.Resampling.LANCZOS)
                    rendered = oriented.convert('RGBA' if 'A' in oriented.getbands() or 'transparency' in image.info else 'RGB')
                    rendered.info.clear()
                    output = io.BytesIO()
                    rendered.save(output, 'PNG', icc_profile=image.info.get('icc_profile'))
                    result[label] = {'width': size[0], 'height': size[1], 'frames': frames, 'format': fmt, 'size': Path(path).stat().st_size, 'preview_width': rendered.width, 'preview_height': rendered.height, 'image': 'data:image/png;base64,' + base64.b64encode(output.getvalue()).decode('ascii')}
            reply.write_text(json.dumps({'result': result}), encoding='utf-8')
            return
        if payload['action']=='convert' and payload['operation'] in ('hash','text_transform'):
            from converters.text import convert
            output=convert(payload['files'][0],payload['operation'],payload['options'],payload['job_id'],payload['names'][0])
            reply.write_text(json.dumps({'output':str(output)}),encoding='utf-8')
            return
        if payload['action'] == 'inspect':
            from converters.extended import detect_format, inspect_metadata
            detected, mime, signature = detect_format(payload['files'][0], payload['names'][0])
            result = {'format': detected, 'mime': mime, 'signature': signature}
            if payload.get('metadata', True):
                result['metadata'] = inspect_metadata(payload['files'][0], detected)
            reply.write_text(json.dumps({'result': result}), encoding='utf-8')
        else:
            from converters.engines import run_conversion
            output = run_conversion(payload['files'], payload['operation'], payload['output_format'], payload['options'], payload['job_id'], payload['names'], payload['formats'])
            if not output.is_file():
                raise ValueError('The engine did not produce an output file')
            reply.write_text(json.dumps({'output': str(output)}), encoding='utf-8')
    except Exception as exc:
        message = str(exc) if type(exc).__name__ in ('ConversionError','ExtendedError') else 'The input is invalid or contains unsupported features'
        reply.write_text(json.dumps({'error': message[:600]}), encoding='utf-8')


if __name__ == '__main__':
    main()
