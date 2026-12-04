import csv
import json
import math
from pathlib import Path


def inspect(files,dst,output_format,options,names,identifier):
    if identifier in ('dataset-schema','column-types','data-sample'):
        with open(files[0],encoding='utf-8-sig',newline='') as handle:
            reader=csv.DictReader(handle)
            if not reader.fieldnames or len(set(reader.fieldnames))!=len(reader.fieldnames):
                from .extended import ExtendedError
                raise ExtendedError('Dataset needs unique nonempty column names')
            sample=[]
            for _,row in zip(range(100),reader): sample.append(row)
            if any(None in row for row in sample):
                from .extended import ExtendedError
                raise ExtendedError('CSV rows do not match the header')
        def kind(value):
            if value is None or value=='': return 'empty'
            if value.lower() in ('true','false'): return 'boolean-text'
            try: int(value); return 'integer-text'
            except ValueError: pass
            try:
                number=float(value)
                if math.isfinite(number): return 'decimal-text'
            except ValueError: pass
            return 'string'
        data={'format':'csv','columns':[{'name':column,'observed_types':sorted({kind(row[column]) for row in sample}),'null_or_empty_count':sum(row[column] in (None,'') for row in sample)} for column in reader.fieldnames],'sample_count':len(sample),'sample_rows':sample[:20],'analysis_scope':'first 100 rows; original cell text is retained; types are observations, not a full-file schema guarantee'}
    else:
        import pyarrow.parquet as parquet
        import pyarrow.feather as feather
        if identifier=='parquet-inspect':
            source=parquet.ParquetFile(files[0]); schema=source.schema_arrow
            batch=next(source.iter_batches(batch_size=20),None)
            rows=batch.to_pylist() if batch else []
            count=source.metadata.num_rows
        else:
            import pyarrow as pa
            with pa.memory_map(str(files[0]),'r') as handle:
                source=pa.ipc.open_file(handle); schema=source.schema
                rows=source.get_batch(0).slice(0,20).to_pylist() if source.num_record_batches else []
                count=None
        data={'columns':[{'name':field.name,'type':str(field.type),'nullable':field.nullable} for field in schema],'metadata':{key.decode('utf-8',errors='replace'):value.decode('utf-8',errors='replace') for key,value in (schema.metadata or {}).items()},'row_count':count,'sample':rows}
    Path(dst).write_text(json.dumps(data,ensure_ascii=False,indent=2,default=str),encoding='utf-8')


def geotiff(files,dst,output_format,options,names,identifier):
    import rasterio
    from .extended import ExtendedError
    with rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN='EMPTY_DIR',PROJ_NETWORK='OFF'):
        with rasterio.open(files[0]) as source:
            if source.driver!='GTiff' or not source.crs: raise ExtendedError('Input must be a GeoTIFF with a declared CRS')
            profile=dict(source.profile,driver='GTiff')
            with rasterio.open(dst,'w',**profile) as output:
                for _,window in source.block_windows(1): output.write(source.read(window=window),window=window)
                output.update_tags(**source.tags())
                for index in source.indexes:
                    output.update_tags(index,**source.tags(index))
                    if source.descriptions[index-1]: output.set_band_description(index,source.descriptions[index-1])


def register_tools(register,by_id):
    for key,name in (('dataset-schema','Dataset schema inspector'),('column-types','Column type analyzer'),('data-sample','Dataset sampling and preview')):
        register(key,name,'Scientific data',('csv',),('json',),'Inspect a bounded sample of CSV records, preserving cell text and clearly reporting the sample scope.',inspect,mode='inspect',max_size=100)
    for source in ('parquet','feather'):
        register(f'{source}-inspect',f'{source.title()} schema and preview','Scientific data',(source,),('json',),'Inspect Arrow schema, embedded metadata and a bounded record sample.',inspect,packages=('pyarrow',),mode='inspect',max_size=100)
    register('geotiff-to-tiff','GeoTIFF to TIFF','GIS',('tiff',),('tiff',),'Rewrite GeoTIFF raster blocks as TIFF while retaining CRS, transform, dtype and bands; geospatial metadata is preserved.',geotiff,packages=('rasterio',),max_size=100,mode='chunked')
