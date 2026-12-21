"""Build and publish exact fork images; no application service is started."""
from pathlib import Path
import argparse,json,subprocess
from access import ROOT,STATE,private_json,TRIAL
D=str(TRIAL/'bin/docker')
def run(app):
 repo=ROOT if (ROOT/'deployment/image/Dockerfile').is_file() else ROOT/'tmp/accounting-forks'/app;
 if repo==ROOT:assert subprocess.check_output(['git','remote','get-url','origin'],cwd=ROOT,text=True).strip().removesuffix('.git')=='https://github.com/easyrentbali/'+app
 sha=subprocess.check_output(['git','-C',str(repo),'rev-parse','HEAD'],text=True).strip()
 if subprocess.check_output(['git','-C',str(repo),'status','--porcelain'],text=True).strip():raise ValueError('Fork source is dirty')
 image='ghcr.io/easyrentbali/'+app+':easyrent-'+sha[:12];log=STATE/(app+'-image-build.log')
 with log.open('w')as stream:subprocess.run([D,'build','--build-arg','EASYRENT_SOURCE_COMMIT='+sha,'--tag',image,str(repo/'deployment/image')],check=True,stdout=stream,stderr=subprocess.STDOUT)
 with (STATE/(app+'-image-push.log')).open('w')as stream:subprocess.run([D,'--config',str(Path.home()/'.local/state/flowplan-production/registry-publisher'),'push',image],check=True,stdout=stream,stderr=subprocess.STDOUT)
 inspect=json.loads(subprocess.check_output([D,'image','inspect',image]))[0];digest=next(x for x in inspect['RepoDigests']if x.startswith('ghcr.io/easyrentbali/'+app+'@'))
 manifest=json.loads(subprocess.check_output([D,'--config',str(Path.home()/'.local/state/flowplan-production/registry-publisher'),'manifest','inspect',digest]));assert manifest.get('layers')or manifest.get('manifests')
 receipt={'repository':'https://github.com/easyrentbali/'+app,'source_commit':sha,'image':digest,'local_image_id':inspect['Id'],'labels':inspect['Config']['Labels'],'registry_manifest_retrievable':True,'built_from_clean_fork':True};private_json(STATE/(app+'-image.private.json'),receipt);print(app+' immutable image '+digest)
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('app',choices=['erpnext','odoo']);run(p.parse_args().app)
