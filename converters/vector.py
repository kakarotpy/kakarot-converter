import json
import math
import re
from pathlib import Path


def fail(message):
    from .extended import ExtendedError
    raise ExtendedError(message)


def svg_dxf(files,dst,output_format,options,names,identifier):
    from .extended import _svg_bytes
    root,_=_svg_bytes(files[0])
    if not options.get('allow_style_loss'): fail('DXF export discards SVG fills, colors and stroke styling; set allow_style_loss explicitly')
    entities=[]
    allowed={'svg','g','title','desc','metadata','line','polyline','polygon','rect','circle'}
    def number(value):
        if value is None: return 0.
        try: result=float(value)
        except (ValueError,TypeError): fail('DXF export requires numeric SVG user units without CSS lengths')
        if not math.isfinite(result): fail('SVG coordinates must be finite')
        return result
    def entity(kind,fields):
        entities.extend(['0',kind,'8','0'])
        for code,value in fields: entities.extend([str(code),str(value)])
    def line(a,b): entity('LINE',[(10,a[0]),(20,-a[1]),(30,0),(11,b[0]),(21,-b[1]),(31,0)])
    count=0
    for node in root.iter():
        tag=node.tag.rsplit('}',1)[-1]
        if tag not in allowed: fail('SVG to DXF supports only lines, polylines, polygons, rectangles and circles; paths/text/transforms require a CAD engine')
        if any(key in node.attrib for key in ('transform','clip-path','mask','filter')) or tag=='svg' and node is not root: fail('SVG transforms and clipped geometry are unsupported by this DXF adapter')
        a=node.attrib
        if tag=='line': line((number(a.get('x1')),number(a.get('y1'))),(number(a.get('x2')),number(a.get('y2')))); count+=1
        elif tag=='rect':
            if number(a.get('rx')) or number(a.get('ry')): fail('Rounded rectangles require a path-aware CAD exporter')
            x,y,w,h=[number(a.get(key)) for key in ('x','y','width','height')]
            if w<=0 or h<=0: fail('Rectangle must have positive dimensions')
            points=[(x,y),(x+w,y),(x+w,y+h),(x,y+h)]
            for start,end in zip(points,points[1:]+points[:1]): line(start,end)
            count+=1
        elif tag in ('polyline','polygon'):
            raw=a.get('points','')
            tokens=re.split(r'[\s,]+',raw.strip())
            if len(tokens)<4 or len(tokens)%2: fail('Invalid polyline points')
            coords=[number(value) for value in tokens]
            points=list(zip(coords[::2],coords[1::2]))
            if tag=='polygon': points.append(points[0])
            for start,end in zip(points,points[1:]): line(start,end)
            count+=1
        elif tag=='circle':
            radius=number(a.get('r'))
            if radius<=0: fail('Circle radius must be positive')
            entity('CIRCLE',[(10,number(a.get('cx'))),(20,-number(a.get('cy'))),(30,0),(40,radius)]); count+=1
    if not count: fail('SVG contains no supported CAD geometry')
    records=['0','SECTION','2','HEADER','9','$ACADVER','1','AC1009','0','ENDSEC','0','SECTION','2','ENTITIES']+entities+['0','ENDSEC','0','EOF']
    Path(dst).write_text('\n'.join(records)+'\n',encoding='ascii')


def register_tools(register,by_id):
    register('svg-to-dxf','SVG to DXF','Vector graphics',('svg',),('dxf',),'Export basic SVG lines, polylines, polygons, rectangles and circles as DXF R12. SVG Y coordinates are inverted for CAD. Paths/text/transforms are rejected. Explicit styling loss acknowledgement is required.',svg_dxf,packages=('defusedxml',),options=('allow_style_loss',),max_size=10)
