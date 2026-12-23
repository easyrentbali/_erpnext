"""Regression guards for interrupted streams, tool identity and safe resume."""
import hashlib,json,os,subprocess,sys,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import access,final_backup
class BackupGuards(unittest.TestCase):
 def test_file_archive_resumes_exact_prefix_in_one_mib_frames(self):
  import base64
  payload=b'A'*(2*1024*1024)+b'archive end'
  class Source:
   def __init__(self,short=False):self.calls=[];self.short=short
   def kubectl(self,args,**kwargs):
    offset,size=map(int,args[-2:]);self.calls.append((offset,size));chunk=payload[offset:offset+size]
    return subprocess.CompletedProcess(args,0,base64.b64encode(chunk[:-1]if self.short else chunk),b'')
  with tempfile.TemporaryDirectory()as tmp:
   file=Path(tmp)/'files.tar.gz';file.write_bytes(payload[:1024*1024]);source=Source()
   result=final_backup.download(source,'accounting-erpnext','restore','/tmp/retained.tar.gz',file,hashlib.sha256(payload).hexdigest(),len(payload))
   self.assertEqual(source.calls,[(1024*1024,1024*1024),(2*1024*1024,len(b'archive end'))]);self.assertEqual(file.read_bytes(),payload);self.assertTrue(result['bounded_chunk_transfer'])
   self.assertEqual(next(Path(tmp).glob('files.tar.gz.checkpoint-*')).read_bytes(),payload[:1024*1024])
   file.write_bytes(payload[:1024*1024])
   with self.assertRaisesRegex(AssertionError,'Incomplete'):final_backup.download(Source(True),'accounting-erpnext','restore','/tmp/retained.tar.gz',file,hashlib.sha256(payload).hexdigest(),len(payload))
   self.assertEqual(file.read_bytes(),payload[:1024*1024])
 def test_database_download_chunks_preserve_failed_file_and_reject_short_or_changed_bytes(self):
  import base64
  payload=b'A'*(1024*1024)+b'last database archive bytes'
  class Source:
   def __init__(self,truncate=False):self.calls=[];self.truncate=truncate
   def kubectl(self,args,**kwargs):
    self.calls.append(args);offset=int(args[-1])*1024*1024;chunk=payload[offset:offset+1024*1024]
    return subprocess.CompletedProcess(args,0,base64.b64encode(chunk[:-1]if self.truncate else chunk),b'')
  with tempfile.TemporaryDirectory()as tmp:
   file=Path(tmp)/'database.sql.gz';file.write_bytes(b'previous truncated archive')
   source=Source();receipt=final_backup.download_database(source,'accounting-erpnext','mariadb','/tmp/retained.sql.gz',file,hashlib.sha256(payload).hexdigest(),len(payload))
   self.assertEqual(len(source.calls),2);self.assertEqual(file.read_bytes(),payload);self.assertEqual(file.stat().st_mode&0o777,0o600)
   old=list(Path(tmp).glob('database.sql.gz.interrupted-*'));self.assertEqual(old[0].read_bytes(),b'previous truncated archive');self.assertTrue(receipt['bounded_chunk_transfer'])
   with self.assertRaisesRegex(ValueError,'Incomplete'):final_backup.download_database(Source(True),'accounting-erpnext','mariadb','/tmp/retained.sql.gz',file,hashlib.sha256(payload).hexdigest(),len(payload))
   with self.assertRaisesRegex(ValueError,'checksum'):final_backup.download_database(Source(),'accounting-erpnext','mariadb','/tmp/retained.sql.gz',file,'0'*64,len(payload))
 def test_verified_exec_uses_stable_stream_transport(self):
  with tempfile.TemporaryDirectory()as tmp:
   root=Path(tmp);(root/'tools').mkdir();tool=root/'tools/kubectl';tool.write_bytes(b'fixture-reviewed-tool');(root/'tools/kubectl-provenance.json').write_text(json.dumps({'sha256':hashlib.sha256(tool.read_bytes()).hexdigest()}))
   with patch.object(access,'STATE',root),patch('subprocess.run')as run:
    k=object.__new__(access.Kube);k.kubectl(['-n','accounting-odoo','exec','deployment/restore','--','true'],env={'KUBECTL_REMOTE_COMMAND_WEBSOCKETS':'true'})
    self.assertEqual(run.call_args.kwargs['env']['KUBECTL_REMOTE_COMMAND_WEBSOCKETS'],'false');self.assertIn('--request-timeout=10m',run.call_args.args[0]);self.assertTrue(run.call_args.kwargs['check'])
 def test_tampered_exec_tool_never_runs(self):
  with tempfile.TemporaryDirectory()as tmp:
   root=Path(tmp);(root/'tools').mkdir();(root/'tools/kubectl').write_bytes(b'tampered');(root/'tools/kubectl-provenance.json').write_text(json.dumps({'sha256':'0'*64}))
   with patch.object(access,'STATE',root),patch('subprocess.run')as run:
    with self.assertRaisesRegex(ValueError,'checksum'):object.__new__(access.Kube).kubectl(['get','pods'])
    run.assert_not_called()
 def test_failed_stream_preserves_previous_bytes_and_cannot_be_adopted(self):
  class Failed:
   def kubectl(self,args,stdout,stderr):
    stdout.write(b'new partial bytes');raise subprocess.CalledProcessError(1,['fixture'],stderr=b'websocket EOF fixture')
  with tempfile.TemporaryDirectory()as tmp:
   file=Path(tmp)/'backup.gz';file.write_bytes(b'previous interrupted bytes')
   with self.assertRaises(subprocess.CalledProcessError):final_backup.save_command(Failed(),['fixture'],file)
   old=list(Path(tmp).glob('backup.gz.interrupted-*'));self.assertEqual(len(old),1);self.assertEqual(old[0].read_bytes(),b'previous interrupted bytes');self.assertEqual(file.stat().st_mode&0o777,0o600)
   failure=json.loads(file.with_suffix('.gz.failure.private.json').read_text());self.assertFalse(failure['complete'])
 def test_resume_rejects_corrupted_member_before_cluster_access(self):
  with tempfile.TemporaryDirectory()as tmp:
   root=Path(tmp);file=root/'member.sql';file.write_bytes(b'changed');(root/'final-backup-current.private.json').write_text(json.dumps({'complete':False,'path':tmp,'databases':{'db':{'scratch_restore_verified':True,'path':str(file),'sha256':'0'*64}},'archives':{}}))
   with patch.object(final_backup,'STATE',root),patch.object(final_backup,'Kube')as kube:
    with self.assertRaises(AssertionError):final_backup.run(True)
    kube.assert_not_called()
 def test_bounded_download_requires_exact_length_and_final_sha(self):
  import base64
  payload=b'matched retained filestore bytes'
  class Source:
   def kubectl(self,args,**kwargs):return subprocess.CompletedProcess(args,0,base64.b64encode(payload)+b'\n',b'')
  with tempfile.TemporaryDirectory()as tmp:
   file=Path(tmp)/'files.gz';r=final_backup.download(Source(),'accounting-odoo','restore','/tmp/fixture',file,hashlib.sha256(payload).hexdigest(),len(payload));self.assertTrue(r['bounded_chunk_transfer']);self.assertEqual(file.read_bytes(),payload);self.assertEqual(file.stat().st_mode&0o777,0o600)
   with self.assertRaisesRegex(AssertionError,'checksum'):
    final_backup.download(Source(),'accounting-odoo','restore','/tmp/fixture',file,'0'*64,len(payload))
 def test_owned_deployment_scaling_reconciles_only_replicas(self):
  old={'metadata':{'labels':{'app.kubernetes.io/managed-by':'accounting-zeabur'}},'spec':{'replicas':0}}
  k=object.__new__(access.Kube);calls=[]
  def request(path,method='GET',body=None,**kwargs):
   calls.append((path,method,body,kwargs));return old if method=='GET'else {'metadata':{'uid':'fixture'}}
  k.request=request;k.apply({'kind':'Deployment','apiVersion':'apps/v1','metadata':{'name':'restore','namespace':'accounting-odoo'},'spec':{'replicas':1}})
  self.assertEqual(calls[1][2],{'spec':{'replicas':1}});self.assertEqual(calls[1][3]['content_type'],'application/merge-patch+json');self.assertEqual(calls[2][3]['content_type'],'application/apply-patch+yaml')
 def test_backup_resumes_exact_live_template_instead_of_new_build(self):
  import copy
  current={'metadata':{'uid':'retained-application','labels':{'app.kubernetes.io/managed-by':'accounting-zeabur'}},'spec':{'replicas':1,'template':{'spec':{'containers':[{'image':'retained@sha256:'+'a'*64}]}}}}
  class Fake:
   def __init__(self):self.changes=[]
   def request(self,path,method='GET',body=None,**kwargs):
    if method=='GET':return copy.deepcopy(current)
    self.changes.append(body)
  k=Fake();receipt={};retained=final_backup.retain_application_runtime(k,'odoo',receipt)
  self.assertEqual(retained['replicas'],1);self.assertEqual(retained['image'],current['spec']['template']['spec']['containers'][0]['image'])
  current['spec']['replicas']=0
  final_backup.resume_application_runtime(k,'odoo',receipt)
  self.assertEqual(k.changes,[{'spec':{'replicas':1}}])
  current['spec']['template']['spec']['containers'][0]['image']='unreviewed-new-build'
  with self.assertRaisesRegex(ValueError,'changed during backup'):final_backup.resume_application_runtime(k,'odoo',receipt)
  self.assertEqual(len(k.changes),1)
  with self.assertRaisesRegex(ValueError,'lacks'):final_backup.resume_application_runtime(k,'erpnext',receipt)
 def test_backup_destination_rejects_symlinks(self):
  class Unused:
   def kubectl(self,*args,**kwargs):raise AssertionError('must not execute')
  with tempfile.TemporaryDirectory()as tmp:
   target=Path(tmp)/'outside';target.write_bytes(b'preserved');link=Path(tmp)/'backup';link.symlink_to(target)
   with self.assertRaisesRegex(ValueError,'symlink'):final_backup.save_command(Unused(),[],link)
   self.assertEqual(target.read_bytes(),b'preserved')
if __name__=='__main__':unittest.main()
