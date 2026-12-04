import json
import re
import sqlite3
from pathlib import Path


def fail(message):
    from .extended import ExtendedError
    raise ExtendedError(message)


def quote(value):
    if not isinstance(value,str) or not value or '\x00' in value or len(value)>255: fail('Column/table name is invalid')
    return '"'+value.replace('"','""')+'"'


def parquet_convert(files,dst,output_format,options,names,identifier):
    import pyarrow as pa
    import pyarrow.parquet as pq
    if identifier=='parquet-to-sqlite':
        source=pq.ParquetFile(files[0])
        columns=list(source.schema_arrow.names)
        if len({key.casefold() for key in columns})!=len(columns): fail('Column names conflict in SQLite')
        def sql_type(kind):
            if pa.types.is_integer(kind) or pa.types.is_boolean(kind): return 'INTEGER'
            if pa.types.is_floating(kind): return 'REAL'
            if pa.types.is_string(kind) or pa.types.is_large_string(kind): return 'TEXT'
            if pa.types.is_binary(kind) or pa.types.is_large_binary(kind): return 'BLOB'
            if pa.types.is_null(kind): return ''
            fail('Parquet nested, decimal, timestamp and unsupported column types cannot be retained in SQLite')
        schema=[quote(field.name)+' '+sql_type(field.type) for field in source.schema_arrow]
        table=quote(options.get('table','data'))
        with sqlite3.connect(dst) as db:
            db.execute(f'CREATE TABLE {table} ('+','.join(schema)+')')
            for batch in source.iter_batches(batch_size=1000):
                rows=batch.to_pylist()
                db.executemany(f'INSERT INTO {table} VALUES ('+','.join('?' for _ in columns)+')',([row[column] for column in columns] for row in rows))
    else:
        db=sqlite3.connect(f'file:{Path(files[0]).resolve().as_posix()}?mode=ro',uri=True)
        writer=None
        try:
            db.execute('PRAGMA trusted_schema=OFF')
            db.enable_load_extension(False)
            table=options.get('table')
            tables=[row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")]
            if table is None and len(tables)==1: table=tables[0]
            if table not in tables: fail('Choose a database table to export')
            cursor=db.execute('SELECT * FROM '+quote(table))
            columns=[column[0] for column in cursor.description]
            while True:
                batch=cursor.fetchmany(1000)
                if not batch: break
                value=pa.table({column:[row[index] for row in batch] for index,column in enumerate(columns)})
                if writer is None: writer=pq.ParquetWriter(dst,value.schema)
                elif value.schema!=writer.schema:
                    try: value=value.cast(writer.schema,safe=True)
                    except (ValueError,pa.ArrowException): fail('SQLite column types vary between batches; select consistent typed data first')
                writer.write_table(value)
            if writer is None: fail('Empty table has no inferable Parquet schema')
        finally:
            if writer: writer.close()
            db.close()


def inspect_sql(files,dst,output_format,options,names,identifier):
    text=Path(files[0]).read_text(encoding='utf-8-sig')
    forbidden=re.findall(r'(?i)\b(?:attach|detach|pragma|vacuum|load_extension|create\s+virtual\s+table|create\s+trigger|create\s+view)\b',text)
    data={'dialect':'SQLite-compatible subset','bytes':Path(files[0]).stat().st_size,'supported_subset':not forbidden,'unsupported_operations':sorted(set(word.upper() for word in forbidden)),'table_definitions':re.findall(r'(?i)\bCREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?([^\s(]+)',text),'insert_count':len(re.findall(r'(?i)\bINSERT\s+INTO\b',text)),'executed':False}
    if not data['table_definitions'] and not data['insert_count']: fail('No supported SQL dump statements found')
    Path(dst).write_text(json.dumps(data,indent=2),encoding='utf-8')


def register_tools(register,by_id):
    for source,target in (('sqlite','parquet'),('parquet','sqlite')):
        register(f'{source}-to-{target}',f'{source.upper()} to {target.upper()}','Databases',(source,),(target,),'Stream one table in row batches; primitive types and NULL are retained. Mixed SQLite types and unsupported Parquet types are rejected.',parquet_convert,packages=('pyarrow',),options=('table',),max_size=100,mode='chunked')
    register('sql-inspect','SQL dump inspector','Databases',('sql',),('json',),'Inspect SQLite dump statements and identify disallowed operations without executing SQL.',inspect_sql,max_size=25,mode='inspect')
