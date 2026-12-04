from .extended import executable_available, _import_ok


def outputs_for(tool, source):
    operation=tool['operation']
    if not tool['available']: return []
    if operation=='document_convert':
        basic={'txt':['docx','pdf'],'docx':['txt'],'html':['txt'],'md':['html'] if _import_ok('markdown') else []}
        targets=list(basic.get(source,[]))
        if source in ('docx','odt','rtf') and (executable_available('libreoffice') or executable_available('soffice')):
            targets=list(dict.fromkeys(targets+['docx','odt','pdf','txt']))
        return targets
    if operation=='spreadsheet_convert':
        pairs={'csv':['csv','tsv','json'],'tsv':['csv','tsv','json'],'json':['csv']}
        if _import_ok('openpyxl'): pairs['csv'].append('xlsx'); pairs['xlsx']=['csv']
        return pairs.get(source,[])
    if operation=='media_convert':
        audio=['mp3','wav','flac','ogg','opus']
        if source in ('mp3','wav','flac','ogg','opus','aac','m4a','aiff'): return audio
        return audio+['mp4','mkv','mov','webm','gif']
    return list(tool['outputs']) if source in tool['inputs'] or 'any' in tool['inputs'] else []


def enrich(tools):
    for tool in tools:
        tool.setdefault('documentation','docs/conversion-capabilities.md')
        tool.setdefault('processing_mode','worker')
        tool.setdefault('max_recommended_input_mb',250)
        tool.setdefault('required_dependencies',[])
        tool.setdefault('missing_dependencies',[])
        tool.setdefault('options',[])
        tool.setdefault('engine',tool['operation'].split('_')[0])
        tool['status']='available' if tool['available'] else 'unavailable'
        tool['supported_pairs']={source:outputs_for(tool,source) for source in tool['inputs']}
    return tools
