import html
import json
import re
from html.parser import HTMLParser
from pathlib import Path
from xml.etree import ElementTree as ET


def fail(message):
    from .extended import ExtendedError
    raise ExtendedError(message)


class HTMLText(HTMLParser):
    def __init__(self, markdown=False):
        super().__init__(convert_charrefs=True)
        self.parts=[]
        self.hidden=0
        self.links=[]
        self.markdown=markdown
    def handle_starttag(self, tag, attrs):
        if tag in ('script','style','template'): self.hidden+=1
        if self.hidden: return
        attributes=dict(attrs)
        if tag in ('p','div','section','article','br','ul','ol','pre'): self.parts.append('\n')
        if re.fullmatch(r'h[1-6]',tag): self.parts.append('\n'+('#'*int(tag[1])+' ' if self.markdown else ''))
        if tag=='li': self.parts.append('\n- ')
        if self.markdown:
            if tag in ('b','strong'): self.parts.append('**')
            if tag in ('i','em'): self.parts.append('*')
            if tag=='code': self.parts.append('`')
            if tag=='a': self.links.append(attributes.get('href','')); self.parts.append('[')
            if tag=='img': self.parts.append('!['+attributes.get('alt','')+']('+attributes.get('src','')+')')
    def handle_endtag(self, tag):
        if tag in ('script','style','template') and self.hidden: self.hidden-=1; return
        if self.hidden: return
        if self.markdown:
            if tag in ('b','strong'): self.parts.append('**')
            if tag in ('i','em'): self.parts.append('*')
            if tag=='code': self.parts.append('`')
            if tag=='a' and self.links: self.parts.append(']('+self.links.pop()+')')
        if tag in ('p','div','li','pre') or re.fullmatch(r'h[1-6]',tag): self.parts.append('\n')
    def handle_data(self, data):
        if not self.hidden: self.parts.append(data)


def html_text(text, markdown=False):
    parser=HTMLText(markdown)
    parser.feed(text)
    return '\n'.join(line.strip() for line in ''.join(parser.parts).splitlines() if line.strip())+'\n'


def _typescript(value):
    if value is None: return 'null'
    if isinstance(value,bool): return 'boolean'
    if isinstance(value,(int,float)): return 'number'
    if isinstance(value,str): return 'string'
    if isinstance(value,list):
        kinds=list(dict.fromkeys(_typescript(item) for item in value))
        return 'Array<'+' | '.join(kinds or ['unknown'])+'>'
    if isinstance(value,dict):
        return '{ '+ ' '.join(json.dumps(key,ensure_ascii=False)+': '+_typescript(item)+';' for key,item in value.items())+' }'
    return 'unknown'


def _css(text, pretty):
    import tinycss2
    parsed=tinycss2.parse_stylesheet(text,skip_comments=True,skip_whitespace=True)
    if any(node.type=='error' for node in parsed): fail('CSS parser found invalid rules')
    if pretty:
        result=[]
        for node in parsed:
            if node.type=='qualified-rule':
                declarations=tinycss2.parse_declaration_list(node.content,skip_comments=True,skip_whitespace=True)
                if any(value.type=='error' for value in declarations): fail('CSS declarations are invalid')
                result.append(tinycss2.serialize(node.prelude).strip()+' {\n'+''.join('  '+tinycss2.serialize([value]).strip()+'\n' for value in declarations)+'}')
            else: result.append(tinycss2.serialize([node]))
        return '\n\n'.join(result)+'\n'
    return tinycss2.serialize(parsed)


def convert(files,dst,output_format,options,names,identifier):
    raw=Path(files[0]).read_bytes()
    if identifier=='encoding-inspector':
        try: decoded=raw.decode('utf-8'); valid=True; error=None
        except UnicodeDecodeError as exc: decoded=''; valid=False; error={'offset':exc.start,'reason':exc.reason}
        data={'valid_utf8':valid,'encoding':'utf-8' if valid else 'unknown','bytes':len(raw),'characters':len(decoded) if valid else None,'bom':raw.startswith(b'\xef\xbb\xbf'),'error':error}
        Path(dst).write_text(json.dumps(data,indent=2),encoding='utf-8')
        return
    try: text=raw.decode(options.get('encoding','utf-8-sig'))
    except (UnicodeError,LookupError): fail('Source text does not match the selected encoding')
    if identifier=='text-encoding':
        encoding=options.get('target_encoding','utf-8')
        try: Path(dst).write_bytes(text.encode(encoding,errors='strict'))
        except (UnicodeError,LookupError): fail('Target encoding cannot represent this text without loss')
        return
    if identifier=='html-to-markdown': result=html_text(text,True)
    elif identifier in ('xml-format','xml-minify'):
        from defusedxml import ElementTree
        try: root=ElementTree.fromstring(text)
        except Exception: fail('XML is invalid or has unsafe declarations')
        if identifier=='xml-format':
            if any(node.text and node.text.strip() and len(node) for node in root.iter()): fail('Mixed-content XML cannot be indented without changing whitespace semantics')
            ET.indent(root,space='  ')
        result=ET.tostring(root,encoding='unicode')
    elif identifier=='json-to-typescript':
        name=options.get('name','Root')
        if not re.fullmatch(r'[A-Za-z_$][A-Za-z0-9_$]*',name): fail('Type name is invalid')
        result='export type '+name+' = '+_typescript(json.loads(text))+';\n'
    elif identifier in ('css-minify','css-beautify'): result=_css(text,identifier.endswith('beautify'))
    elif identifier=='js-minify':
        import rjsmin
        result=rjsmin.jsmin(text)
    elif identifier=='js-beautify':
        import jsbeautifier
        result=jsbeautifier.beautify(text)
    elif identifier in ('sql-format','sql-minify'):
        import sqlparse
        result=sqlparse.format(text,reindent=identifier=='sql-format',keyword_case='upper',strip_comments=identifier=='sql-minify')
    elif identifier in ('html-to-pdf','markdown-to-pdf'):
        if identifier=='markdown-to-pdf':
            import markdown
            text=markdown.markdown(text)
        from .engines import text_pdf
        text_pdf(html_text(text),dst)
        return
    else: fail('Unsupported source operation')
    Path(dst).write_text(result,encoding='utf-8',newline='')


def register_tools(register,by_id):
    for key in ('html-to-markdown','encoding-inspector','css-minify','css-beautify'):
        by_id[key]['handler']=convert
    for key in ('css-minify','css-beautify'):
        by_id[key]['packages']=('tinycss2',)
        by_id[key]['required_dependencies']=['tinycss2']
        by_id[key]['engine']='tinycss2'
        by_id[key]['description']='Parse and serialize CSS with tinycss2, preserving strings, token boundaries and calc expressions.'
    for key in ('json-to-yaml','yaml-to-json'):
        by_id[key]['packages']=('yaml',)
        by_id[key]['required_dependencies']=['yaml']
    for key,name,inputs,outputs,packages,opts in (
        ('json-to-typescript','JSON to TypeScript definitions',('json',),('ts',),(),('name',)),
        ('xml-format','XML formatter',('xml',),('xml',),('defusedxml',),()),
        ('xml-minify','XML minifier',('xml',),('xml',),('defusedxml',),()),
        ('text-encoding','Text encoding converter',('txt','csv','md','html','xml','json','lua','unknown'),('txt',),(),('encoding','target_encoding')),
        ('js-minify','JavaScript minifier',('txt','js'),('js',),('rjsmin',),()),
        ('js-beautify','JavaScript beautifier',('txt','js'),('js',),('jsbeautifier',),()),
        ('sql-format','SQL formatter',('sql','txt'),('sql',),('sqlparse',),()),
        ('sql-minify','SQL minifier',('sql','txt'),('sql',),('sqlparse',),()),
        ('html-to-pdf','HTML text to PDF',('html',),('pdf',),('reportlab',),()),
        ('markdown-to-pdf','Markdown text to PDF',('md',),('pdf',),('reportlab','markdown'),())
    ):
        description='Transform source as untrusted text; uploaded code is never executed.'
        if key.endswith('-to-pdf'): description='Export text content to PDF; CSS layout, images and interactive content are omitted. ReportLab text font coverage applies.'
        register(key,name,'Developer tools',inputs,outputs,description,convert,packages=packages,options=opts,max_size=10)
    by_id['encoding-inspector']['input_formats'].append('unknown')
    for key in ('encoding-inspector', 'line-endings'):
        by_id[key]['input_formats'].append('lua')
