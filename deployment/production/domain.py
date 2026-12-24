"""Publish only the two approved accounting hosts after private acceptance."""
import argparse,json,urllib.request,urllib.parse
from pathlib import Path
from access import Kube,STATE,private_json
from common import read_env
from manifests import DOMAINS,obj
IP='185.99.135.57'
def request(values,path,method='GET',body=None):
 req=urllib.request.Request('https://api.cloudflare.com/client/v4'+path,data=json.dumps(body).encode()if body else None,method=method,headers={'Authorization':'Bearer '+values['CLOUDFLARE_API_TOKEN'],'Content-Type':'application/json'})
 with urllib.request.urlopen(req,timeout=25)as r:d=json.loads(r.read(2*1024*1024))
 if not d.get('success'):raise ValueError('DNS provider rejected operation;readback required')
 return d['result']
def run():
 k=Kube();v=read_env(Path.home()/'.env');zone=v['CLOUDFLARE_ZONE_ID'];assert request(v,'/zones/'+zone)['name']=='easyrentbali.com';receipt={}
 try:
  for app,host in DOMAINS.items():
   for file in [app+'-private-http.private.json',app+'-file-readback.private.json']:assert json.loads((STATE/file).read_text())['passed']
   assert all(row['passed']for row in json.loads((STATE/(app+'-native-verification.private.json')).read_text()).values())
   cert=k.request('/apis/cert-manager.io/v1/namespaces/accounting-'+app+'/certificates/accounting-tls');assert any(c['type']=='Ready'and c['status']=='True'for c in cert['status']['conditions'])
   records=request(v,'/zones/'+zone+'/dns_records?name='+urllib.parse.quote(host,safe=''))
   if records and (len(records)!=1 or records[0]['type']!='A'or records[0]['content']!=IP):raise ValueError('Conflicting DNS;preserve existing record')
   ing=obj(app,'Ingress',app,{'spec':{'ingressClassName':'erb-traefik','tls':[{'hosts':[host],'secretName':'accounting-tls'}],'rules':[{'host':host,'http':{'paths':[{'path':'/','pathType':'Prefix','backend':{'service':{'name':app,'port':{'number':8080}}}}]}}]}},'networking.k8s.io/v1')
   ing['metadata']['annotations']={'traefik.ingress.kubernetes.io/router.entrypoints':'websecure','traefik.ingress.kubernetes.io/router.tls':'true'};result=k.apply(ing)
   if not records:records=[request(v,'/zones/'+zone+'/dns_records','POST',{'type':'A','name':host,'content':IP,'ttl':300,'proxied':False,'comment':'Easy Rent accounting;native Zeabur OSS project accounting-'+app})]
   check=request(v,'/zones/'+zone+'/dns_records?name='+host);assert len(check)==1 and check[0]['content']==IP and not check[0]['proxied']
   receipt[app]={'domain':host,'record_id':check[0]['id'],'ingress_uid':result['metadata']['uid'],'target':IP,'private_acceptance_passed':True};private_json(STATE/'domains.private.json',receipt);print(app+' approved HTTPS hostname published',flush=True)
 finally:k.close()
if __name__=='__main__':run()
