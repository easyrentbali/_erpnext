"""Native authentication and asset checks over private ClusterIP services."""
import argparse,json,subprocess
from access import Kube,STATE,private_json
from common import read_env,DEPLOYMENT_ENV
ERP=r'''
import json,sys,urllib.request,urllib.parse,http.cookiejar,re
v=json.load(sys.stdin);base='http://erpnext:8080';results={}
for dataset,site in [('full','full-gdb-20261218'),('original','erpnext-trial.easyrentbali.com')]:
 jar=http.cookiejar.CookieJar();op=urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
 def req(path,data=None):
  headers={'Cookie':'accounting_site='+site+'; '+ '; '.join(c.name+'='+c.value for c in jar if c.name!='accounting_site')}
  return op.open(urllib.request.Request(base+path,data=data,headers=headers),timeout=60)
 with req('/login')as r:
  assert r.status==200;html=r.read().decode()
 assets=re.findall(r'(?:href|src)="(/assets/[^"?]+)',html);assert assets
 for path in assets[:8]:
  with req(path)as r:assert r.status==200
 with req('/api/method/login',urllib.parse.urlencode({'usr':v['login'],'pwd':v['password']}).encode())as r:assert json.load(r)['message']=='Logged In'
 with req('/api/method/frappe.auth.get_logged_user')as r:assert json.load(r)['message']==v['login']
 with req('/api/resource/GDB%20Source%20Archive')as r:raise AssertionError('Finance archive unexpectedly accessible')
'''
# The protected archive intentionally returns 403; keep auth denial explicit.
ERP=ERP[:ERP.index(" with req('/api/resource")]+r'''
 try:req('/api/resource/GDB%20Source%20Archive');raise AssertionError('Archive accessible')
 except urllib.error.HTTPError as e:assert e.code in [403,404]
 results[dataset]={'native_finance_login':True,'assets_verified':min(len(assets),8),'archive_denied':True}
print(json.dumps(results))
'''
ODOO=r'''
import json,sys,urllib.request,urllib.parse,http.cookiejar,re
v=json.load(sys.stdin);base='http://odoo:8080';results={}
for dataset,db in [('full','accounting_full_gdb_20261218'),('original','accounting_trial')]:
 op=urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
 with op.open(base+'/web/login?db='+db,timeout=60)as r:assert r.status==200;html=r.read().decode()
 assets=re.findall(r'(?:href|src)="(/web/assets/[^"?]+)',html);assert assets
 for path in assets[:5]:
  with op.open(base+path,timeout=60)as r:assert r.status==200
 csrf=re.search(r'name="csrf_token"[^>]*value="([^"]+)"',html)
 assert csrf,'Login CSRF field missing'
 form=urllib.parse.urlencode({'csrf_token':csrf.group(1),'login':v['login'],'password':v['password']}).encode()
 with op.open(urllib.request.Request(base+'/web/login',data=form),timeout=60)as r:assert '/web/login'not in r.url,'HTML form login did not complete'
 def rpc(path,params):
  req=urllib.request.Request(base+path,data=json.dumps({'jsonrpc':'2.0','method':'call','params':params,'id':1}).encode(),headers={'Content-Type':'application/json'})
  with op.open(req,timeout=60)as r:return json.load(r)
 r=rpc('/web/session/authenticate',{'db':db,'login':v['login'],'password':v['password']});assert r.get('result',{}).get('uid') and r['result']['db']==db
 assert r['result']['user_context']['lang']=='id_ID'
 r=rpc('/web/database/list',{});assert r.get('error') or not r.get('result')
 results[dataset]={'native_finance_login':True,'assets_verified':min(len(assets),5),'database_list_disabled':True,'indonesian':True}
print(json.dumps(results))
'''
def run(app,admin=False):
 v=read_env(DEPLOYMENT_ENV,deployment=True);prefix=('ERP_'if app=='erpnext'else'ODOO_')+('ADMIN'if admin else'FINANCE');data={'login':v[prefix+'_LOGIN'],'password':v[prefix+'_PASSWORD'],'admin':admin};k=Kube()
 try:
  code=ERP if app=='erpnext'else ODOO
  if admin and app=='erpnext':code=code[:code.index(' try:req')]+" results[dataset]={'native_admin_login':True,'assets_verified':min(len(assets),8)}\nprint(json.dumps(results))\n"
  python='/home/frappe/frappe-bench/env/bin/python'if app=='erpnext'else'python3'
  try:r=k.kubectl(['-n','accounting-'+app,'exec','-i','deployment/'+app,'-c','backend'if app=='erpnext'else'odoo','--',python,'-c',code],input=json.dumps(data),capture_output=True,text=True)
  except subprocess.CalledProcessError as e:
   log=STATE/(app+'-private-http.log');log.write_text(e.stdout+e.stderr);log.chmod(0o600);raise RuntimeError('Private HTTP acceptance failed;inspect private log')from None
  receipt=json.loads(r.stdout);private_json(STATE/(app+('-admin-http.private.json'if admin else'-private-http.private.json')),{'passed':True,'datasets':receipt});print(app+' private HTTP/native Finance/asset checks passed')
 finally:k.close()
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('app',choices=['erpnext','odoo']);p.add_argument('--admin',action='store_true');a=p.parse_args();run(a.app,a.admin)
