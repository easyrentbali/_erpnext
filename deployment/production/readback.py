"""Read-only complete table-count comparison for restored destination databases."""
import argparse,json,subprocess
from access import Kube,STATE,ROOT,private_json
from common import read_env,DEPLOYMENT_ENV

def counts(k,app,database):
 ns='accounting-'+app
 if app=='erpnext':
  prefix=['-n',ns,'exec','deployment/mariadb','--','sh','-c','MYSQL_PWD="$MARIADB_ROOT_PASSWORD" exec mariadb -u root -N "$1" -e "$2"','sh',database];query='SHOW TABLES';separator='\t';quote=lambda s:'`'+s+'`'
 else:
  v=read_env(DEPLOYMENT_ENV,deployment=True);prefix=['-n',ns,'exec','deployment/postgres','--','psql','-U',v['ODOO_DB_USER'],'-d',database,'-Atc'];query="SELECT tablename FROM pg_tables WHERE schemaname='public' ORDER BY tablename";separator='|';quote=lambda s:'"'+s+'"'
 def run(q):return k.kubectl(prefix+[q],stdout=subprocess.PIPE,stderr=subprocess.PIPE).stdout.decode().splitlines()
 tables=run(query)
 if any("'"in t or '`'in t or '"'in t for t in tables):raise ValueError('Unexpected identifier')
 out={}
 for offset in range(0,len(tables),100):
  q=' UNION ALL '.join("SELECT '"+t+"',COUNT(*) FROM "+quote(t)for t in tables[offset:offset+100])
  for line in run(q):
   name,count=line.rsplit(separator,1);out[name]=int(count)
 return out

def run(app,adopt=False):
 k=Kube();source=json.loads((STATE/'logical-receipt.private.json').read_text());report={}
 try:
  for row in source['databases'].values():
   if row['app']!=app:continue
   actual=counts(k,app,row['database']);expected=row['tables'];diff={t:{'expected':expected.get(t),'actual':actual.get(t)}for t in expected.keys()|actual.keys()if expected.get(t)!=actual.get(t)}
   report[row['database']]={'matches':not diff,'table_count':len(actual),'differences':diff};private_json(STATE/(app+'-table-readback.private.json'),report);print(app,row['database'],len(actual),'tables','match'if not diff else str(len(diff))+' differences',flush=True)
   if adopt and not diff:
    path=STATE/(app+'-restore.private.json');receipt=json.loads(path.read_text());checkpoint=receipt['databases'][row['database']];assert checkpoint['source_sha256']==row['sha256'];checkpoint.update(restored=True,state='restored',reconciled_after_disconnect=True);private_json(path,receipt)
 finally:k.close()
 return all(r['matches']for r in report.values())
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('app',choices=['erpnext','odoo']);p.add_argument('--adopt-exact',action='store_true');a=p.parse_args();raise SystemExit(0 if run(a.app,a.adopt_exact)else 1)
