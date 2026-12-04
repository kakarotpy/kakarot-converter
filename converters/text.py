import hashlib
import json
from pathlib import Path
from backend.storage import result_path


def convert(path,operation,options,job_id,name):
    destination=result_path(job_id,f'{Path(name).stem}-converted.txt')
    if operation=='hash':
        digest=hashlib.new(options.get('algorithm','sha256'))
        with open(path,'rb') as handle:
            for chunk in iter(lambda:handle.read(1024*1024),b''): digest.update(chunk)
        destination.write_text(digest.hexdigest(),encoding='ascii')
    else:
        value=Path(path).read_text(encoding='utf-8',errors='replace')
        mode=options.get('mode','upper')
        if mode=='upper': value=value.upper()
        elif mode=='lower': value=value.lower()
        elif mode=='title': value=value.title()
        elif mode=='sort': value='\n'.join(sorted(value.splitlines()))
        elif mode=='unique': value='\n'.join(dict.fromkeys(value.splitlines()))
        elif mode=='minify_json': value=json.dumps(json.loads(value),separators=(',',':'))
        destination.write_text(value,encoding='utf-8')
    return destination
