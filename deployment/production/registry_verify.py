"""Verify registry manifest/config/layer availability for exact published digests."""
from pathlib import Path
import base64,json,urllib.request,concurrent.futures
from access import STATE,private_json
ACCEPT='application/vnd.oci.image.index.v1+json, application/vnd.docker.distribution.manifest.list.v2+json, application/vnd.oci.image.manifest.v1+json, application/vnd.docker.distribution.manifest.v2+json'
def run(app):
 receipt=json.loads((STATE/(app+'-image.private.json')).read_text());digest=receipt['image'].split('@',1)[1];config=json.loads((Path.home()/'.local/state/flowplan-production/registry-publisher/config.json').read_text());basic=config['auths']['ghcr.io']['auth'];repo='easyrentbali/'+app
 request=urllib.request.Request('https://ghcr.io/token?service=ghcr.io&scope=repository:'+repo+':pull',headers={'Authorization':'Basic '+basic})
 with urllib.request.urlopen(request,timeout=20)as r:token=json.load(r)['token']
 def manifest(ref):
  request=urllib.request.Request('https://ghcr.io/v2/'+repo+'/manifests/'+ref,headers={'Authorization':'Bearer '+token,'Accept':ACCEPT})
  with urllib.request.urlopen(request,timeout=30)as r:return json.load(r)
 top=manifest(digest);manifests=[manifest(x['digest'])for x in top['manifests']]if'manifests'in top else[top];blobs={x['digest']for m in manifests for x in m.get('layers',[])}|{m['config']['digest']for m in manifests if m.get('config')}
 def check(blob):
  req=urllib.request.Request('https://ghcr.io/v2/'+repo+'/blobs/'+blob,method='HEAD',headers={'Authorization':'Bearer '+token})
  with urllib.request.urlopen(req,timeout=30)as r:
   if r.status!=200:raise ValueError('Registry blob unavailable')
  return blob
 with concurrent.futures.ThreadPoolExecutor(max_workers=4)as pool:verified=list(pool.map(check,sorted(blobs)))
 out={'image':receipt['image'],'manifest_children':len(manifests),'all_layer_and_config_blobs_retrievable':True,'verified_blobs':verified};private_json(STATE/(app+'-registry-proof.private.json'),out);print(app+' registry all '+str(len(blobs))+' blobs verified')
if __name__=='__main__':
 import sys;run(sys.argv[1])
