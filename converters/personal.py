import csv
import email.policy
import io
import json
import mailbox
import re
import uuid
import zipfile
from email.parser import BytesParser
from pathlib import Path


def fail(message):
    from .extended import ExtendedError
    raise ExtendedError(message)


def _parse(path, component):
    raw = Path(path).read_text(encoding='utf-8-sig')
    lines = re.sub(r'\r?\n[ \t]', '', raw).splitlines()
    if not lines or lines[0].upper() != f'BEGIN:{component}': fail('Content does not match the selected contact/calendar format')
    stack = []
    root = None
    for line in lines:
        if not line: continue
        if ':' not in line: fail('Malformed content line')
        key, value = line.split(':', 1)
        if key.upper() == 'BEGIN':
            child = {'component':value.upper(),'properties':[],'children':[]}
            if stack: stack[-1]['children'].append(child)
            elif root is None: root = child
            else: fail('Unexpected component after the root')
            stack.append(child)
        elif key.upper() == 'END':
            if not stack or stack[-1]['component'] != value.upper(): fail('Mismatched calendar/contact component')
            stack.pop()
        elif stack:
            if not re.fullmatch(r'[A-Za-z0-9_.-]+(?:;[^\r\n:]*)?',key): fail('Invalid property name or parameter')
            stack[-1]['properties'].append([key,value])
        else: fail('Property outside component')
    if stack or root is None: fail('Unclosed component')
    return root


def _cards(path):
    raw = Path(path).read_text(encoding='utf-8-sig')
    cards = re.findall(r'(?ims)^BEGIN:VCARD\s*\r?\n.*?^END:VCARD[ \t]*(?:\r?\n|$)',raw)
    if not cards or re.sub(r'(?ims)^BEGIN:VCARD\s*\r?\n.*?^END:VCARD[ \t]*(?:\r?\n|$)', '',raw).strip(): fail('Invalid vCard document')
    result = []
    for card in cards:
        data = {}
        for line in re.sub(r'\r?\n[ \t]', '',card).splitlines()[1:-1]:
            if ':' not in line: fail('Malformed vCard property')
            key,value = line.split(':',1)
            if not re.fullmatch(r'[A-Za-z0-9_.-]+(?:;[^\r\n:]*)?',key): fail('Invalid contact property name')
            data.setdefault(key,[]).append(value)
        result.append(data)
    return result


def _fold(line):
    chunks = []
    current = ''
    size = 0
    for ch in line:
        encoded = len(ch.encode('utf-8'))
        if size+encoded > 74:
            chunks.append(current)
            current = ' '
            size = 1
        current += ch
        size += encoded
    chunks.append(current)
    return '\r\n'.join(chunks)


def _property(key, value):
    if not isinstance(key,str) or not re.fullmatch(r'[A-Za-z0-9_.-]+(?:;[^\r\n:]*)?',key): fail('Invalid property key')
    value = str(value).replace('\\','\\\\').replace('\r\n','\n').replace('\r','\n').replace('\n',r'\n') if '\n' in str(value) or '\r' in str(value) else str(value)
    return _fold(f'{key}:{value}')


def _write_cards(dst, rows):
    if not isinstance(rows,list) or not rows or any(not isinstance(row,dict) for row in rows): fail('Contacts must be an array of property objects')
    cards=[]
    for row in rows:
        normalized={key.upper():value for key,value in row.items()}
        if not normalized.get('FN'): fail('Each contact requires an FN field')
        lines=['BEGIN:VCARD','VERSION:3.0']
        for key,value in row.items():
            if key.upper() in ('BEGIN','END','VERSION'): continue
            for item in value if isinstance(value,list) else [value]:
                if item is not None: lines.append(_property(key,item))
        lines.append('END:VCARD')
        cards.extend(lines)
    Path(dst).write_bytes(('\r\n'.join(cards)+'\r\n').encode('utf-8'))


def _csv_read(path):
    with open(path,newline='',encoding='utf-8-sig') as handle:
        reader=csv.DictReader(handle)
        if not reader.fieldnames or len(set(reader.fieldnames))!=len(reader.fieldnames): fail('CSV needs unique property headers')
        rows=[]
        for row in reader:
            parsed={}
            for key,value in row.items():
                if key is None: fail('CSV row has too many columns')
                if value:
                    try: parsed[key]=json.loads(value)
                    except json.JSONDecodeError: parsed[key]=value
            rows.append(parsed)
        return rows


def _csv_write(dst, rows):
    fields=list(dict.fromkeys(key for row in rows for key in row))
    if not fields: fail('No exportable records')
    with open(dst,'w',encoding='utf-8',newline='') as handle:
        writer=csv.DictWriter(handle,fieldnames=fields)
        writer.writeheader()
        for row in rows:
            writer.writerow({key:json.dumps(value,ensure_ascii=False) if isinstance(value,(list,dict)) else value for key,value in row.items()})


def _render(node):
    if not isinstance(node,dict) or not re.fullmatch(r'[A-Z0-9-]+',str(node.get('component',''))): fail('Invalid calendar component')
    lines=['BEGIN:'+node['component']]
    for pair in node.get('properties',[]):
        if not isinstance(pair,list) or len(pair)!=2: fail('Invalid calendar property')
        if str(pair[0]).upper() in ('BEGIN','END'): fail('Reserved calendar property')
        lines.append(_property(*pair))
    for child in node.get('children',[]): lines.extend(_render(child))
    lines.append('END:'+node['component'])
    return lines


def convert(files,dst,output_format,options,names,identifier):
    path=files[0]
    if identifier in ('eml-to-txt','email-inspect','eml-to-mbox'):
        with open(path,'rb') as handle: message=BytesParser(policy=email.policy.default).parse(handle)
        if not message.keys(): fail('No email headers were found')
        if identifier=='email-inspect':
            data={'headers':{key:str(message.get(key,'')) for key in ('From','To','Date','Subject','Message-ID')},'content_type':message.get_content_type(),'parts':[{'content_type':part.get_content_type(),'charset':part.get_content_charset(),'filename':part.get_filename()} for part in message.walk()]}
            Path(dst).write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
        elif identifier=='eml-to-mbox':
            box=mailbox.mbox(dst,create=True)
            try: box.add(mailbox.mboxMessage(message)); box.flush()
            finally: box.close()
        else:
            parts=[part.get_content() for part in message.walk() if part.get_content_type()=='text/plain' and not part.get_filename()]
            if not parts:
                from .source import html_text
                parts=[html_text(part.get_content()) for part in message.walk() if part.get_content_type()=='text/html' and not part.get_filename()]
            headers='\n'.join(f'{key}: {message.get(key, "")}' for key in ('From','To','Date','Subject'))
            Path(dst).write_text(headers+'\n\n'+'\n'.join(parts),encoding='utf-8')
    elif identifier=='mbox-to-eml':
        box=mailbox.mbox(path,create=False)
        try:
            count=0
            with zipfile.ZipFile(dst,'w',zipfile.ZIP_DEFLATED) as archive:
                for count,message in enumerate(box,1):
                    if count>10000: fail('Mailbox exceeds the 10000 message limit')
                    archive.writestr(f'message-{count:05}.eml',message.as_bytes(policy=email.policy.default))
            if not count: fail('Mailbox contains no messages')
        finally: box.close()
    elif identifier in ('vcf-to-csv','vcf-to-json','contact-inspect'):
        rows=_cards(path)
        if output_format=='csv': _csv_write(dst,rows)
        else: Path(dst).write_text(json.dumps(rows,ensure_ascii=False,indent=2),encoding='utf-8')
    elif identifier in ('csv-to-vcf','json-to-vcf'):
        rows=_csv_read(path) if identifier.startswith('csv') else json.loads(Path(path).read_text(encoding='utf-8-sig'))
        _write_cards(dst,rows)
    elif identifier in ('ics-to-json','ics-to-csv','calendar-inspect'):
        calendar=_parse(path,'VCALENDAR')
        if output_format=='csv':
            shared={'component':'VCALENDAR','properties':calendar['properties'],'children':[child for child in calendar['children'] if child['component']!='VEVENT']}
            rows=[]
            for child in calendar['children']:
                if child['component']!='VEVENT': continue
                row={'_calendar':shared}
                for key,value in child['properties']: row.setdefault(key,[]).append(value)
                if child['children']: row['_children']=child['children']
                rows.append(row)
            _csv_write(dst,rows)
        else: Path(dst).write_text(json.dumps(calendar,ensure_ascii=False,indent=2),encoding='utf-8')
    elif identifier in ('json-to-ics','csv-to-ics'):
        if identifier=='json-to-ics': calendar=json.loads(Path(path).read_text(encoding='utf-8-sig'))
        else:
            rows=_csv_read(path)
            calendar=rows[0].get('_calendar') if rows else None
            calendar=calendar or {'component':'VCALENDAR','properties':[['VERSION','2.0'],['PRODID','-//KAKAROT//Converter//EN']],'children':[]}
            for row in rows:
                if row.get('_calendar') and row['_calendar']!=rows[0].get('_calendar'): fail('CSV contains conflicting calendar/timezone contexts')
                properties=[]
                for key,value in row.items():
                    if key.startswith('_'): continue
                    for item in value if isinstance(value,list) else [value]: properties.append([key,str(item)])
                if not any(key.startswith('DTSTART') for key,value in properties): fail('Each event requires DTSTART')
                if not any(key=='UID' for key,value in properties): properties.append(['UID',str(uuid.uuid4())])
                calendar['children'].append({'component':'VEVENT','properties':properties,'children':row.get('_children',[])})
        if not isinstance(calendar,dict) or calendar.get('component')!='VCALENDAR': fail('JSON must contain a VCALENDAR component document')
        Path(dst).write_bytes(('\r\n'.join(_render(calendar))+'\r\n').encode('utf-8'))
    else: fail('Unsupported contact/calendar operation')


def register_tools(register, by_id):
    for key in ('eml-to-txt','vcf-to-csv','vcf-to-json','csv-to-vcf','ics-to-json'):
        by_id[key]['handler']=convert
        by_id[key]['max_recommended_input_mb']=25
    for source,target,outputs in (('mbox','eml',('zip',)),('eml','mbox',('mbox',)),('json','vcf',('vcf',)),('ics','csv',('csv',)),('csv','ics',('ics',)),('json','ics',('ics',))):
        register(f'{source}-to-{target}',f'{source.upper()} to {target.upper()}','Contacts and calendars',(source,),outputs,'Convert local messages or structured records. Repeated properties and timezone parameters are retained; MBOX exports a ZIP of EML files.',convert,max_size=25)
    for key,name,inputs in (('email-inspect','Email metadata inspector',('eml',)),('contact-inspect','Contact information inspector',('vcf',)),('calendar-inspect','Calendar event inspector',('ics',))):
        register(key,name,'Contacts and calendars',inputs,('json',),'Inspect actual headers and structured properties without logging private content.',convert,max_size=25,mode='inspect')
    by_id['ics-to-json']['description']='Export a component tree retaining property parameters, repeated fields, nested alarms and timezone definitions.'
