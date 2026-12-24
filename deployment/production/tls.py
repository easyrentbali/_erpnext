"""Restrict the existing native ACME workflow to the two approved hostnames."""
import copy,json
from access import Kube,STATE,private_json
from manifests import DOMAINS,obj,labels

def issuer(platform):
 acme=copy.deepcopy(platform['spec']['acme'])
 if acme.get('server')!='https://acme-v02.api.letsencrypt.org/directory' or acme.get('privateKeySecretRef')!={'name':'platform-acme-account'}:raise ValueError('ACME identity changed')
 solvers=[s for s in acme['solvers']if s.get('dns01',{}).get('cloudflare',{}).get('apiTokenSecretRef')=={'name':'platform-cloudflare-dns','key':'api-token'}]
 if len(solvers)!=1:raise ValueError('DNS solver identity changed')
 acme['solvers']=[{'dns01':solvers[0]['dns01'],'selector':{'dnsNames':list(DOMAINS.values())}}]
 return {'apiVersion':'cert-manager.io/v1','kind':'ClusterIssuer','metadata':{'name':'accounting-dns01','labels':labels('erpnext')},'spec':{'acme':acme}}
def run():
 k=Kube();receipt={}
 try:
  r=k.apply(issuer(k.request('/apis/cert-manager.io/v1/clusterissuers/platform-native-dns01')));receipt['issuer_uid']=r['metadata']['uid']
  for app,host in DOMAINS.items():
   r=k.apply(obj(app,'Certificate','accounting-tls',{'spec':{'secretName':'accounting-tls','dnsNames':[host],'issuerRef':{'name':'accounting-dns01','kind':'ClusterIssuer'}}},'cert-manager.io/v1'));receipt[app]={'certificate_uid':r['metadata']['uid'],'domain':host}
  private_json(STATE/'tls.private.json',receipt);print('Restricted certificates requested;no ingress/DNS published')
 finally:k.close()
if __name__=='__main__':run()
