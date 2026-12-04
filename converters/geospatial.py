import csv
import json
import math
import re
import tempfile
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET


def fail(message):
    from .extended import ExtendedError
    raise ExtendedError(message)


def read_xml(path, expected):
    from defusedxml import ElementTree
    try:
        root = ElementTree.parse(path).getroot()
    except Exception:
        fail('Invalid or unsafe geospatial XML')
    if tag(root) != expected: fail('Unexpected geospatial XML root')
    return root


def tag(node):
    return node.tag.rsplit('}', 1)[-1]


def features(path):
    data = json.loads(Path(path).read_text(encoding='utf-8-sig'))
    if not isinstance(data, dict): fail('GeoJSON must be an object')
    if data.get('crs'):
        crs = data['crs'].get('properties', {}).get('name', '').lower()
        if crs not in ('epsg:4326', 'urn:ogc:def:crs:epsg::4326', 'urn:ogc:def:crs:ogc:1.3:crs84'):
            fail('This operation requires WGS84 coordinates; reproject explicitly first')
    kind = data.get('type')
    rows = data.get('features') if kind == 'FeatureCollection' else [data] if kind == 'Feature' else [{'type':'Feature', 'geometry':data, 'properties':{}}]
    if not isinstance(rows, list) or any(not isinstance(row, dict) or row.get('type') != 'Feature' for row in rows):
        fail('Invalid GeoJSON features')
    for row in rows:
        geom = row.get('geometry')
        if geom is None: continue
        if not isinstance(geom, dict) or 'type' not in geom: fail('Invalid feature geometry')
        def coords(value):
            if not isinstance(value, list): fail('Invalid geometry coordinates')
            if value and isinstance(value[0], (float, int)):
                if len(value) not in (2, 3) or any(not isinstance(v,(int,float)) or not math.isfinite(v) for v in value): fail('Coordinates must contain two or three finite numbers')
                if not -180 <= value[0] <= 180 or not -90 <= value[1] <= 90: fail('Coordinates are outside WGS84 longitude/latitude bounds')
            else:
                for child in value: coords(child)
        if geom['type'] == 'GeometryCollection':
            fail('GeometryCollection requires a geometry-aware GIS engine; split features first')
        coords(geom.get('coordinates'))
    return rows


def write_geo(dst, rows):
    Path(dst).write_text(json.dumps({'type':'FeatureCollection','features':rows}, ensure_ascii=False, indent=2, allow_nan=False), encoding='utf-8')


def _gpx(path):
    root = read_xml(path, 'gpx')
    rows = []
    def point(node):
        p = [float(node.attrib['lon']), float(node.attrib['lat'])]
        elevation = next((child.text for child in node if tag(child) == 'ele'), None)
        if elevation is not None: p.append(float(elevation))
        return p
    for node in root:
        if tag(node) == 'wpt':
            props = {tag(child):child.text for child in node if tag(child) in ('name','desc','time','cmt','sym')}
            rows.append({'type':'Feature','geometry':{'type':'Point','coordinates':point(node)},'properties':props})
        elif tag(node) in ('trk','rte'):
            props = {tag(child):child.text for child in node if tag(child) in ('name','desc','cmt')}
            segments = [child for child in node if tag(child) == 'trkseg'] if tag(node) == 'trk' else [node]
            for segment in segments:
                points = [child for child in segment if tag(child) in ('trkpt','rtept')]
                times = [next((c.text for c in p if tag(c) == 'time'), None) for p in points]
                if any(times): fail('Timed GPX tracks need a time-aware workflow; this geometry conversion would lose point timestamps')
                if points:
                    rows.append({'type':'Feature','geometry':{'type':'LineString','coordinates':[point(p) for p in points]},'properties':dict(props)})
    if not rows: fail('GPX contains no supported waypoints or tracks')
    return rows


def _write_gpx(dst, rows):
    root = ET.Element('gpx', {'xmlns':'http://www.topografix.com/GPX/1/1','version':'1.1','creator':'KAKAROT CONVERTER'})
    for feature in rows:
        geom = feature.get('geometry') or {}
        props = feature.get('properties') or {}
        kind = geom.get('type')
        if kind == 'Point':
            group = root
            points = [geom['coordinates']]
            point_tag = 'wpt'
        elif kind == 'LineString':
            track = ET.SubElement(root, 'trk')
            if props.get('name'): ET.SubElement(track, 'name').text = str(props['name'])
            group = ET.SubElement(track, 'trkseg')
            points = geom['coordinates']
            point_tag = 'trkpt'
        else:
            fail('GPX supports only Point waypoints and LineString tracks here; polygons are rejected')
        for point in points:
            node = ET.SubElement(group, point_tag, lat=str(point[1]), lon=str(point[0]))
            if len(point) > 2: ET.SubElement(node, 'ele').text = str(point[2])
            if kind == 'Point':
                for key in ('time','name','cmt','desc','sym'):
                    if props.get(key) is not None: ET.SubElement(node, key).text = str(props[key])
    ET.ElementTree(root).write(dst, encoding='utf-8', xml_declaration=True)


def convert(files, dst, output_format, options, names, identifier):
    path = files[0]
    source = identifier.split('-to-', 1)[0]
    if identifier == 'csv-to-geojson':
        x, y = options.get('x_column','longitude'), options.get('y_column','latitude')
        if options.get('crs','EPSG:4326').upper() != 'EPSG:4326': fail('CSV to GeoJSON requires explicit EPSG:4326 longitude/latitude coordinates')
        rows = []
        with open(path, newline='', encoding='utf-8-sig') as handle:
            reader = csv.DictReader(handle)
            if x not in (reader.fieldnames or []) or y not in reader.fieldnames or x == y: fail('Choose distinct longitude and latitude columns')
            for row in reader:
                lon, lat = float(row[x]), float(row[y])
                if not math.isfinite(lon) or not math.isfinite(lat) or not -180 <= lon <= 180 or not -90 <= lat <= 90: fail('CSV coordinate is outside WGS84 bounds')
                rows.append({'type':'Feature','properties':{k:v for k,v in row.items() if k not in (x,y)},'geometry':{'type':'Point','coordinates':[lon,lat]}})
        write_geo(dst, rows)
    elif identifier == 'geojson-to-csv':
        rows = features(path)
        properties = list(dict.fromkeys(key for row in rows for key in (row.get('properties') or {})))
        if any(key in properties for key in ('longitude','latitude','altitude')): fail('Properties collide with coordinate columns; rename them first')
        with open(dst, 'w', newline='', encoding='utf-8') as output:
            writer = csv.DictWriter(output, fieldnames=properties+['longitude','latitude','altitude'])
            writer.writeheader()
            for row in rows:
                geom = row.get('geometry') or {}
                if geom.get('type') != 'Point': fail('CSV coordinate export accepts Point features only')
                point = geom['coordinates']
                props = {k:json.dumps(v,ensure_ascii=False) if isinstance(v,(dict,list)) else v for k,v in (row.get('properties') or {}).items()}
                writer.writerow(dict(props, longitude=point[0], latitude=point[1], altitude=point[2] if len(point)>2 else ''))
    elif identifier in ('gpx-to-geojson','gpx-to-kml','geojson-to-gpx','kml-to-gpx'):
        if source == 'gpx': rows = _gpx(path)
        elif source == 'kml':
            from .extended import _geojson
            with tempfile.TemporaryDirectory() as folder:
                intermediate = Path(folder)/'geo.json'
                _geojson(files,intermediate,'geojson',options,names,'kml-to-geojson')
                rows = features(intermediate)
        else: rows = features(path)
        if output_format == 'geojson': write_geo(dst, rows)
        elif output_format == 'gpx': _write_gpx(dst, rows)
        else:
            from .extended import _geojson
            with tempfile.TemporaryDirectory() as folder:
                intermediate = Path(folder)/'geo.json'
                write_geo(intermediate, rows)
                _geojson([intermediate],dst,'kml',options,['input.geojson'],'geojson-to-kml')
    elif identifier in ('geojson-to-wkt','wkt-to-geojson','geometry-validate'):
        from shapely.geometry import shape, mapping
        from shapely.validation import explain_validity
        from shapely import wkt
        if identifier == 'wkt-to-geojson':
            geometry = wkt.loads(Path(path).read_text(encoding='utf-8-sig'))
            if options.get('crs','EPSG:4326').upper() != 'EPSG:4326': fail('WKT input CRS must be explicitly EPSG:4326')
            write_geo(dst,[{'type':'Feature','geometry':mapping(geometry),'properties':{}}])
        else:
            rows = features(path)
            geometries = [shape(row['geometry']) for row in rows if row.get('geometry') is not None]
            if identifier == 'geometry-validate':
                Path(dst).write_text(json.dumps({'crs':'EPSG:4326','geometries':[{'valid':g.is_valid,'reason':explain_validity(g),'type':g.geom_type} for g in geometries]},indent=2),encoding='utf-8')
            else:
                if len(geometries) != 1: fail('WKT output requires one feature; WKT does not preserve feature properties')
                if any(row.get('properties') for row in rows) and not options.get('allow_property_loss'): fail('WKT cannot retain properties; set allow_property_loss explicitly')
                Path(dst).write_text(wkt.dumps(geometries[0], rounding_precision=-1),encoding='utf-8')
    elif identifier == 'gis-inspect':
        rows = features(path)
        data = {'crs':'EPSG:4326','coordinate_order':'longitude, latitude','feature_count':len(rows),'geometry_types':sorted({str((row.get('geometry') or {}).get('type')) for row in rows}),'property_names':sorted({key for row in rows for key in (row.get('properties') or {})})}
        Path(dst).write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
    elif identifier == 'coordinate-format':
        raw = json.loads(Path(path).read_text(encoding='utf-8-sig'))
        def decimal(value):
            if isinstance(value,(int,float)):
                if not math.isfinite(value) or abs(value)>180: fail('Coordinate exceeds 180 degrees')
                return float(value)
            match = re.fullmatch(r'\s*(\d{1,3})[° ]+(\d{1,2})[\x27 ]+(\d{1,2}(?:\.\d+)?)[" ]*([NSEW])\s*',str(value),re.I)
            if not match: fail('Use decimal degrees or DMS such as 48°51\x2729.6"N')
            d,m,s,hemisphere = match.groups()
            if int(m)>=60 or float(s)>=60: fail('DMS minutes and seconds must be less than 60')
            result = int(d)+int(m)/60+float(s)/3600
            return -result if hemisphere.upper() in ('S','W') else result
        values = {key:decimal(raw[key]) for key in ('longitude','latitude')}
        if abs(values['latitude'])>90 or abs(values['longitude'])>180: fail('Coordinates are out of range')
        def dms(value,key):
            d = int(abs(value)); minutes = (abs(value)-d)*60; m = int(minutes); s = round((minutes-m)*60,6)
            if s>=60: s=0; m+=1
            if m>=60: m=0; d+=1
            hemisphere = ('W' if value<0 else 'E') if key=='longitude' else ('S' if value<0 else 'N')
            return f'{d}°{m}\x27{s}"{hemisphere}'
        Path(dst).write_text(json.dumps({'decimal':values,'dms':{key:dms(value,key) for key,value in values.items()},'crs':'EPSG:4326'},ensure_ascii=False,indent=2),encoding='utf-8')
    else:
        fail('Unsupported geospatial operation')


def fiona_convert(files,dst,output_format,options,names,identifier):
    import fiona
    from fiona.crs import CRS
    from .extended import ExtendedError
    with tempfile.TemporaryDirectory() as folder:
        if identifier == 'shp-to-geojson':
            with zipfile.ZipFile(files[0]) as archive:
                entries = archive.infolist()
                if len(entries)>100 or sum(e.file_size for e in entries)>100*1024*1024: fail('Shapefile archive exceeds limits')
                for entry in entries:
                    if Path(entry.filename).name != entry.filename or entry.filename.startswith('.') or entry.is_dir(): fail('Upload a flat ZIP of shapefile components')
                    if Path(entry.filename).suffix.lower() not in ('.shp','.shx','.dbf','.prj','.cpg'): fail('Unsupported shapefile archive component')
                    Path(folder,entry.filename).write_bytes(archive.read(entry))
            shapes = list(Path(folder).glob('*.shp'))
            if len(shapes)!=1 or not shapes[0].with_suffix('.prj').is_file(): fail('ZIP needs exactly one shapefile with .prj, .shx and .dbf components')
            source = str(shapes[0])
        else: source = str(files[0])
        with fiona.Env(GDAL_DISABLE_READDIR_ON_OPEN='EMPTY_DIR', PROJ_NETWORK='OFF'):
            layers = fiona.listlayers(source)
            layer = options.get('layer') or (layers[0] if len(layers)==1 else None)
            if layer not in layers: fail('Choose a layer explicitly for a multi-layer dataset')
            with fiona.open(source,layer=layer) as collection:
                if not collection.crs or collection.crs != CRS.from_epsg(4326): fail('This adapter preserves WGS84 only; other CRS inputs require explicit reprojection')
                driver = {'geojson':'GeoJSON','gpkg':'GPKG','zip':'ESRI Shapefile'}[output_format]
                if output_format=='zip' and any(len(name)>10 or not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]*',name) for name in collection.schema['properties']): fail('Shapefile field names would be truncated; use names of at most 10 ASCII identifier characters')
                target = Path(folder)/'output.shp' if output_format=='zip' else Path(dst)
                with fiona.open(target,'w',driver=driver,crs=collection.crs,schema=collection.schema,encoding='UTF-8') as output:
                    for batch in _batches(iter(collection)):
                        output.writerecords(batch)
                if output_format=='zip':
                    with zipfile.ZipFile(dst,'w',zipfile.ZIP_DEFLATED) as archive:
                        for component in Path(folder).glob('output.*'): archive.write(component,component.name)


def _batches(iterator):
    from .extended import _batches as batches
    return batches(iterator,1000)


def register_tools(register, by_id):
    for source,target in (('gpx','geojson'),('geojson','gpx'),('kml','gpx'),('gpx','kml'),('geojson','csv'),('csv','geojson')):
        register(f'{source}-to-{target}',f'{source.upper()} to {target.upper()}','GIS',(source,),(target,),'Convert WGS84 geometry without reprojection. GPX supports points and untimed lines; CSV supports points. Other geometry is rejected.',convert,packages=('defusedxml',),options=('x_column','y_column','crs'),max_size=25)
    for source,target in (('wkt','geojson'),('geojson','wkt')):
        register(f'{source}-to-{target}',f'{source.upper()} to {target.upper()}','GIS',(source,),(target,),'Convert geometry with Shapely; WKT has no feature properties or CRS. Explicitly acknowledge property loss.',convert,packages=('shapely',),options=('crs','allow_property_loss'),max_size=25)
    register('geometry-validate','Geometry validator','GIS',('geojson',),('json',),'Validate actual geometry topology and report invalid geometry reasons.',convert,packages=('shapely',),mode='inspect',max_size=25)
    register('gis-inspect','GIS metadata and CRS inspector','GIS',('geojson',),('json',),'Inspect feature count, geometry types, properties and WGS84 CRS; non-WGS84 inputs are rejected.',convert,mode='inspect',max_size=25)
    register('coordinate-format','Coordinate format converter','GIS',('json',),('json',),'Convert longitude/latitude between decimal degrees and DMS without changing CRS.',convert,max_size=1)
    for source,target,inputs,outputs in (('shp','geojson',('shpzip',),('geojson',)),('geojson','shp',('geojson',),('zip',)),('gpkg','geojson',('gpkg',),('geojson',)),('geojson','gpkg',('geojson',),('gpkg',))):
        register(f'{source}-to-{target}',f'{source.upper()} to {target.upper()}','GIS',inputs,outputs,'Stream WGS84 vector data through Fiona/GDAL. Shapefile input/output is a component ZIP. Field restrictions of Shapefile apply.',fiona_convert,packages=('fiona',),options=('layer',),max_size=100,mode='chunked')
