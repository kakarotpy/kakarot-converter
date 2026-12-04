import json
import re
from pathlib import Path


def fail(message):
    from .extended import ExtendedError
    raise ExtendedError(message)


def _parse(text, source):
    from .extended import _parse_srt, _time_ms
    if source=='ttml':
        from defusedxml import ElementTree
        try: root=ElementTree.fromstring(text)
        except Exception: fail('TTML is invalid or contains unsafe XML')
        def timing(value):
            if re.fullmatch(r'\d+(?:\.\d+)?(?:ms|s|m|h)',value):
                match=re.fullmatch(r'(\d+(?:\.\d+)?)(ms|s|m|h)',value)
                return round(float(match[1])*{'ms':1,'s':1000,'m':60000,'h':3600000}[match[2]])
            if re.fullmatch(r'\d{2}:\d{2}:\d{2}',value): value+=' .000'.replace(' ','')
            return _time_ms(value)
        entries=[]
        for node in root.iter():
            local=node.tag.rsplit('}',1)[-1]
            if local!='p' and any(k in node.attrib for k in ('begin','end','dur')): fail('Inherited TTML timing requires a full TTML engine')
            if local=='p':
                if 'begin' not in node.attrib: fail('Each TTML cue requires an explicit begin time')
                for child in node.iter():
                    if child is not node and any(k in child.attrib for k in ('begin','end','dur')): fail('Timed TTML spans are unsupported')
                start=timing(node.attrib['begin'])
                end=timing(node.attrib['end']) if 'end' in node.attrib else start+timing(node.attrib['dur']) if 'dur' in node.attrib else None
                if end is None: fail('Each TTML cue requires end or dur')
                def content(element):
                    value=element.text or ''
                    for child in element:
                        value+=('\n' if child.tag.rsplit('}',1)[-1]=='br' else content(child))+(child.tail or '')
                    return value
                entries.append((start,end,content(node)))
        if not entries: fail('No timed TTML paragraphs found')
        return entries
    if source in ('srt','vtt'):
        if source=='vtt':
            text=re.sub(r'^WEBVTT[^\n]*\n+','',text.lstrip('\ufeff'),count=1)
            text=re.sub(r'(?m)^(\d{2}:\d{2}\.\d{3})',r'00:\1',text)
            text=re.sub(r'-->\s*(\d{2}:\d{2}\.\d{3})',r'--> 00:\1',text)
            if re.search(r'(?m)^(STYLE|REGION)\b',text): fail('WebVTT styles and regions cannot be preserved in SRT')
        return _parse_srt(text)
    if source=='sbv':
        text=re.sub(r'(?m)^(\d+:\d{2}:\d{2}\.\d{3}),(\d+:\d{2}:\d{2}\.\d{3})$',r'\1 --> \2',text)
        return _parse_srt(text)
    if source in ('ass','ssa'):
        entries=[]
        fields=None
        for line in text.splitlines():
            if line.startswith('Format:'): fields=[field.strip().lower() for field in line.partition(':')[2].split(',')]
            if line.startswith('Dialogue:'):
                if not fields or any(key not in fields for key in ('start','end','text')): fail('ASS requires an Events Format definition')
                parts=line.partition(':')[2].lstrip().split(',',len(fields)-1)
                if len(parts)!=len(fields): fail('ASS dialogue does not match its Format')
                row=dict(zip(fields,parts))
                caption=re.sub(r'\{[^}]*\}','',row['text']).replace(r'\N','\n').replace(r'\n','\n').replace(r'\h','\u00a0')
                entries.append((_time_ms(row['start']),_time_ms(row['end']),caption))
        if not entries: fail('No ASS/SSA dialogue found')
        return entries
    fail('Unsupported subtitle input')


def convert(files,dst,output_format,options,names,identifier):
    from .extended import _stamp
    try: text=Path(files[0]).read_text(encoding=options.get('encoding','utf-8-sig'))
    except (UnicodeError,LookupError): fail('Subtitle encoding is invalid')
    source=Path(names[0]).suffix.lstrip('.')
    entries=_parse(text,source)
    if any(start<0 or end<start for start,end,caption in entries): fail('Subtitle ends before it begins')
    if identifier in ('subtitle-validate','subtitle-inspect'):
        data={'valid':True,'cue_count':len(entries),'start_ms':min(start for start,end,caption in entries),'end_ms':max(end for start,end,caption in entries),'overlap_count':sum(entries[i][0]<entries[i-1][1] for i in range(1,len(entries))),'format':source,'encoding':options.get('encoding','utf-8-sig')}
        Path(dst).write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
        return
    offset=int(options.get('offset_ms',0))
    entries=[(max(0,start+offset),max(0,end+offset),caption) for start,end,caption in entries]
    if output_format=='srt': result='\n\n'.join(f'{index}\n{_stamp(start)} --> {_stamp(end)}\n{caption}' for index,(start,end,caption) in enumerate(entries,1))+'\n'
    elif output_format=='vtt': result='WEBVTT\n\n'+'\n\n'.join(f'{_stamp(start,".")} --> {_stamp(end,".")}\n{caption}' for start,end,caption in entries)+'\n'
    elif output_format=='sbv': result='\n\n'.join(f'{_stamp(start,".")},{_stamp(end,".")}\n{caption}' for start,end,caption in entries)+'\n'
    elif output_format=='ass':
        def stamp(ms): return _stamp(ms,'.')[:-1]
        def caption(value):
            if re.search(r'[{}\\]',value): fail('ASS control characters in source text cannot be preserved safely')
            return value.replace('\n',r'\N')
        if any(start%10 or end%10 for start,end,value in entries) and not options.get('allow_timing_rounding'): fail('ASS has centisecond precision; allow_timing_rounding is required for millisecond loss')
        result='[Script Info]\nScriptType: v4.00+\n\n[V4+ Styles]\nFormat: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\nStyle: Default,Arial,20,&H00FFFFFF,&H000000FF,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,2,0,2,10,10,10,1\n\n[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n'
        result+='\n'.join(f'Dialogue: 0,{stamp(start)},{stamp(end)},Default,,0,0,0,,{caption(value)}' for start,end,value in entries)+'\n'
    else: fail('Unsupported subtitle output')
    try: Path(dst).write_bytes(result.encode(options.get('target_encoding','utf-8'),errors='strict'))
    except (LookupError,UnicodeError): fail('Target encoding cannot represent subtitle text without loss')


def register_tools(register,by_id):
    for key in ('srt-to-vtt','vtt-to-srt','srt-to-sbv','sbv-to-srt','ass-to-srt'):
        by_id[key]['handler']=convert
        by_id[key]['options']=['offset_ms','encoding','target_encoding']
        by_id[key]['max_recommended_input_mb']=10
    for key,name,inputs,outputs in (('ssa-to-srt','SSA to SRT',('ass',),('srt',)),('srt-to-ass','SRT to ASS',('srt',),('ass',)),('ttml-to-srt','TTML to SRT',('ttml',),('srt',)),('srt-offset','SRT timestamp adjustment',('srt',),('srt',)),('subtitle-encoding','Subtitle encoding conversion',('srt',),('srt',)),('subtitle-sync','Subtitle synchronization offset',('srt',),('srt',)),('subtitle-validate','Subtitle format validator',('srt','vtt','ass','sbv','ttml'),('json',)),('subtitle-inspect','Subtitle information inspector',('srt','vtt','ass','sbv','ttml'),('json',))):
        register(key,name,'Subtitles',inputs,outputs,'Preserve cue timing and multilingual text. ASS loses styling in SRT; TTML requires explicit paragraph timing; ASS centisecond rounding requires acknowledgement.',convert,packages=('defusedxml',) if 'ttml' in inputs else (),options=('offset_ms','encoding','target_encoding','allow_timing_rounding'),max_size=10)
