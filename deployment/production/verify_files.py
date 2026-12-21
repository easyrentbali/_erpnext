"""Compare all retained regular files and symbolic links with migration archives."""
import argparse,hashlib,json,tarfile,subprocess
from access import Kube,STATE,private_json
CODE=r'''
import json,hashlib,os,sys
from pathlib import Path
root=Path(sys.argv[1]);out={}
for path in root.rglob('*'):
 name=str(path.relative_to(root))
 if path.is_symlink():out[name]={'link':os.readlink(path)}
 elif path.is_file():out[name]={'sha256':hashlib.file_digest(path.open('rb'),'sha256').hexdigest()}
print(json.dumps(out))
'''
def run(app):
 source=json.loads((STATE/'logical-receipt.private.json').read_text())['archives'][app];expected={}
 with tarfile.open(source['path'],'r:gz')as tar:
  for m in tar:
   name=m.name.removeprefix('./')
   if m.isfile():expected[name]={'sha256':hashlib.file_digest(tar.extractfile(m),'sha256').hexdigest()}
   elif m.issym():expected[name]={'link':m.linkname}
 k=Kube()
 try:
  root='/restore/'+('sites'if app=='erpnext'else'filestore');p='python3'
  result=k.kubectl(['-n','accounting-'+app,'exec','deployment/restore','--',p,'-c',CODE,root],capture_output=True,text=True)
  actual=json.loads(result.stdout);allowed={'common_site_config.json','erpnext-trial.easyrentbali.com/site_config.json','full-gdb-20261218/site_config.json'}if app=='erpnext'else set()
  diff=[n for n in expected if n not in allowed and expected[n]!=actual.get(n)]
  receipt={'passed':not diff,'source_archive_sha256':source['sha256'],'verified_files_and_links':len(expected)-len(allowed),'destination_config_exclusions':sorted(allowed),'differences':diff};private_json(STATE/(app+'-file-readback.private.json'),receipt)
  assert not diff,'Retained files differ';print(app,'all retained file/link hashes match',len(expected)-len(allowed))
 finally:k.close()
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('app',choices=['erpnext','odoo']);run(p.parse_args().app)
