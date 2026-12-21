"""Complete private inert source archives; opens only a disposable GDB copy."""
import argparse
from collections import defaultdict
from datetime import date,datetime,time
from decimal import Decimal
import gzip
import hashlib
import json
import os
from pathlib import Path
import resource
import shutil

SHA='7891b475853bfba86dad22e4f4d45fe2707e5301de8a9d6e0febe50bd90c966a'


def digest(path):
    with Path(path).open('rb') as stream:return hashlib.file_digest(stream,'sha256').hexdigest()


def encode(value):
    if hasattr(value,'read'):value=value.read()
    if isinstance(value,float):return ['float',value.hex()]
    if isinstance(value,Decimal):return ['decimal',str(value)]
    if isinstance(value,(date,datetime,time)):return [type(value).__name__,value.isoformat()]
    if isinstance(value,bytes):return ['bytes',value.hex()]
    if value is None or isinstance(value,(str,int,bool)):return [type(value).__name__,value]
    raise ValueError('Unsupported source field type')


def quote(value):return '"'+value.replace('"','""')+'"'


def run(args):
    import fdb
    resource.setrlimit(resource.RLIMIT_AS,(768*1024**2,768*1024**2))
    if digest(args.source)!=SHA:raise ValueError('Wrong upload source')
    args.output.mkdir(parents=True,exist_ok=True,mode=0o700)
    work=args.output/'engine-working-copy.GDB'
    if work.resolve()==args.source.resolve():raise ValueError('Original must not be attached')
    if not work.exists():shutil.copyfile(args.source,work);work.chmod(0o600)
    identity=json.loads((args.runtime/'sandbox-identity.private.json').read_text())
    fdb.load_api(str(args.runtime/'opt/firebird/lib/libfbembed.so.2.5.9'))
    con=fdb.connect(dsn=str(work),user=identity['user'],password=identity['password'],charset='NONE')
    con.default_tpb=fdb.ISOLATION_LEVEL_READ_COMMITED_RO
    target=args.output/'manifest.private.json'
    manifest=json.loads(target.read_text()) if target.exists() else {'source_sha256':SHA,'parser':'full-typed-v1','relations':{},'security_policy':'All fields retained privately and inert. Legacy credentials/scripts are never activated.'}
    try:
        cursor=con.cursor();cursor.execute('SELECT TRIM(RDB$RELATION_NAME),RDB$VIEW_BLR,RDB$VIEW_SOURCE FROM RDB$RELATIONS WHERE COALESCE(RDB$SYSTEM_FLAG,0)=0 ORDER BY RDB$RELATION_NAME')
        tables=cursor.fetchall()
        for relation,view,view_sql in tables:
            relation=relation.strip();filename=relation+'.jsonl.gz';file=args.output/filename
            if relation in manifest['relations']:
                old=manifest['relations'][relation]
                if digest(file)!=old['archive_sha256']:raise ValueError('Previously extracted table differs')
                continue
            cursor.execute('SELECT TRIM(RF.RDB$FIELD_NAME),F.RDB$FIELD_TYPE,F.RDB$FIELD_SUB_TYPE,F.RDB$FIELD_LENGTH,F.RDB$FIELD_SCALE,RF.RDB$NULL_FLAG FROM RDB$RELATION_FIELDS RF JOIN RDB$FIELDS F ON F.RDB$FIELD_NAME=RF.RDB$FIELD_SOURCE WHERE RF.RDB$RELATION_NAME=? ORDER BY RF.RDB$FIELD_POSITION',(relation,))
            fields=[{'name':r[0].strip(),'type':r[1],'subtype':r[2],'length':r[3],'scale':r[4],'not_null':bool(r[5])} for r in cursor.fetchall()]
            cursor.execute('SELECT '+','.join(quote(f['name']) for f in fields)+' FROM '+quote(relation))
            temp=file.with_suffix('.partial');count=0;hashsum=0;blobs=0
            fd=os.open(temp,os.O_WRONLY|os.O_CREAT|os.O_TRUNC,0o600)
            with os.fdopen(fd,'wb') as raw,gzip.GzipFile(filename='',mode='wb',fileobj=raw,mtime=0,compresslevel=6) as output:
                while rows:=cursor.fetchmany(128):
                    for values in rows:
                        payload={f['name']:encode(v) for f,v in zip(fields,values)}
                        blobs+=sum(f['type']==261 and v is not None for f,v in zip(fields,values))
                        line=json.dumps(payload,ensure_ascii=True,separators=(',',':'),allow_nan=False).encode()
                        hashsum=(hashsum+int.from_bytes(hashlib.sha256(line).digest(),'big'))%(1<<256)
                        output.write(line+b'\n');count+=1
            os.replace(temp,file)
            manifest['relations'][relation]={'file':filename,'rows':count,'fields':fields,'field_count':len(fields),'is_view':view is not None,'view_sql':view_sql.read() if hasattr(view_sql,'read') else view_sql,'non_null_blob_cells':blobs,'row_multiset_sha256_sum':f'{hashsum:064x}','archive_sha256':digest(file),'bytes':file.stat().st_size}
            part=target.with_suffix('.partial');part.write_text(json.dumps(manifest,indent=2));part.chmod(0o600);os.replace(part,target)
            print(relation+': '+str(count)+' rows, '+str(blobs)+' BLOB cells',flush=True)
        cursor.close()
    finally:con.rollback();con.close()
    if digest(args.source)!=SHA:raise ValueError('Upload changed')
    manifest.update(original_unchanged=True,base_tables=sum(not x['is_view'] for x in manifest['relations'].values()),derived_views=sum(x['is_view'] for x in manifest['relations'].values()),rows=sum(x['rows'] for x in manifest['relations'].values()),all_source_fields_retained=True)
    target.write_text(json.dumps(manifest,indent=2));target.chmod(0o600)
    print(json.dumps({k:manifest[k] for k in ['base_tables','derived_views','rows','original_unchanged','all_source_fields_retained']}))


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--source',type=Path,required=True);p.add_argument('--runtime',type=Path,required=True);p.add_argument('--output',type=Path,required=True);run(p.parse_args())
