"""Bounded cluster access, pinned to the approved accounting deployment target."""
from pathlib import Path
import json
import os
import re
import ssl
import sys
import urllib.error
import urllib.request
HERE=Path(__file__).resolve()
ROOT=HERE.parents[2] if (HERE.parents[2]/'deployment/trial/common.py').is_file() else HERE.parents[3]
TRIAL=ROOT/'deployment/trial' if (ROOT/'deployment/trial/common.py').is_file() else ROOT/'infrastructure/deploy/accounting-trial'
sys.path.insert(0,str(TRIAL))
from common import STATE,private_json
CLUSTER='6cd6b775-d0e3-4f6f-ad4c-1b76aac68fa3'
SERVER='https://185.99.135.57:6443'
STATE=STATE/'zeabur-production'
NAMESPACES={'accounting-erpnext','accounting-odoo'}
class NoRedirect(urllib.request.HTTPRedirectHandler):
 def redirect_request(self,*args,**kwargs):return None
class Kube:
 def __init__(self):
  raw=(STATE/'kubeconfig.private.yaml').read_text()
  if re.search(r'^\s*(exec|auth-provider|insecure-skip-tls-verify):',raw,re.M):raise ValueError('Unsupported kube authentication/TLS')
  import base64
  def field(key):
   matches=re.findall(r'^\s*'+re.escape(key)+r':\s*(.+)$',raw,re.M)
   if len(matches)!=1:raise ValueError('Expected one cluster identity')
   return matches[0].strip().strip('\"\'')
  if field('server')!=SERVER:raise ValueError('Cluster API differs')
  self.fds=[];context=ssl.create_default_context(cadata=base64.b64decode(field('certificate-authority-data')).decode())
  for name in ['client-certificate-data','client-key-data']:
   fd=os.memfd_create('accounting-tls',0);os.write(fd,base64.b64decode(field(name),validate=True));self.fds.append(fd)
  context.load_cert_chain('/proc/self/fd/'+str(self.fds[0]),'/proc/self/fd/'+str(self.fds[1]));self.opener=urllib.request.build_opener(urllib.request.HTTPSHandler(context=context),NoRedirect())
  if self.request('/api/v1/namespaces/kube-system')['metadata']['uid']!=CLUSTER:raise ValueError('Cluster UID differs')
 def close(self):
  for fd in self.fds:os.close(fd)
  self.fds=[]
 def request(self,path,method='GET',body=None,*,missing=False,content_type='application/json',timeout=25):
  if not path.startswith('/') or path.startswith('//') or '#' in path:raise ValueError('Invalid API path')
  if method!='GET' and not any('/namespaces/'+ns+'/' in path or path.split('?')[0]=='/api/v1/namespaces/'+ns for ns in NAMESPACES) and path.split('?')[0] not in ['/apis/storage.k8s.io/v1/storageclasses/accounting-longhorn-retain','/apis/cert-manager.io/v1/clusterissuers/accounting-dns01']:raise ValueError('Mutation outside owned accounting scope')
  req=urllib.request.Request(SERVER+path,method=method,data=json.dumps(body).encode() if body is not None else None,headers={'Accept':'application/json','Content-Type':content_type})
  try:
   with self.opener.open(req,timeout=timeout) as r:
    raw=r.read(24*1024*1024+1)
    if len(raw)>24*1024*1024:raise ValueError('Cluster response bound exceeded')
    return json.loads(raw) if raw else {}
  except urllib.error.HTTPError as e:
   if e.code==404 and missing:return None
   raise RuntimeError('Cluster '+method+' HTTP'+str(e.code)+';inspect exact operation before retry') from None
 def list(self,path,max_pages=8):
  from urllib.parse import quote
  items=[];token=''
  for _ in range(max_pages):
   d=self.request(path+('&' if '?' in path else '?')+'limit=250'+('&continue='+quote(token,safe='') if token else ''));items+=d['items'];token=d.get('metadata',{}).get('continue')
   if not token:return items
  raise ValueError('Cluster list pagination bound exceeded')
 def kubectl(self,args,**kwargs):
  import subprocess,hashlib
  tool=STATE/'tools/kubectl';proof=json.loads((STATE/'tools/kubectl-provenance.json').read_text())
  with tool.open('rb')as stream:actual_sha=hashlib.file_digest(stream,'sha256').hexdigest()
  if actual_sha!=proof['sha256']:raise ValueError('kubectl checksum differs')
  environment={**os.environ,**kwargs.pop('env',{}),'KUBECTL_REMOTE_COMMAND_WEBSOCKETS':'false'}
  return subprocess.run([str(tool),'--kubeconfig',str(STATE/'kubeconfig.private.yaml'),'--request-timeout='+('10m' if 'exec' in args else '45s'),*args],check=True,env=environment,**kwargs)
 def apply(self,obj):
  name=obj['metadata']['name'];ns=obj['metadata'].get('namespace');kind=obj['kind'];api=obj['apiVersion'];plural={'Namespace':'namespaces','StorageClass':'storageclasses','Deployment':'deployments','Service':'services','Secret':'secrets','ConfigMap':'configmaps','PersistentVolumeClaim':'persistentvolumeclaims','Ingress':'ingresses','Job':'jobs','Certificate':'certificates','ClusterIssuer':'clusterissuers'}[kind]
  prefix='/api/'+api if '/'not in api else '/apis/'+api;path=prefix+('/namespaces/'+ns if ns else '')+'/'+plural+'/'+name
  old=self.request(path,missing=True)
  if old and old['metadata'].get('labels',{}).get('app.kubernetes.io/managed-by')!='accounting-zeabur':raise ValueError('Refusing unowned resource collision')
  # A reviewed scale operation may own replicas through a merge patch. Reconcile
  # only that field on this already-owned Deployment before applying templates.
  if old and kind=='Deployment' and old['spec'].get('replicas')!=obj['spec'].get('replicas'):
   self.request(path+'?fieldManager=accounting-zeabur','PATCH',{'spec':{'replicas':obj['spec']['replicas']}},content_type='application/merge-patch+json')
  return self.request(path+'?fieldManager=accounting-zeabur','PATCH',obj,content_type='application/apply-patch+yaml')
