"""Offline guards for scoped migration resources and durable dataset routing."""
import json
from pathlib import Path
import sys,unittest
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from access import Kube
from manifests import applications,bootstrap,nginx_erp,nginx_odoo,restore_pod
from provision import runtime
class Guards(unittest.TestCase):
 def setUp(self):self.placement={'erpnext-app':'one','odoo-app':'two','mariadb':'three','postgres':'four','redis-cache':'three','redis-queue':'three'}
 def test_cluster_mutations_cannot_escape_owned_namespaces(self):
  k=object.__new__(Kube)
  for path in ['/api/v1/namespaces/default/secrets/test','/apis/apps/v1/namespaces/flowplan/deployments/flowplan','https://example.test/a','//example.test/a']:
   with self.assertRaises(ValueError):k.request(path,'PATCH',{})
 def test_resource_collision_is_not_overwritten(self):
  k=object.__new__(Kube);k.request=lambda *a,**kw:{'metadata':{'labels':{'app.kubernetes.io/managed-by':'other'}}}
  with self.assertRaisesRegex(ValueError,'unowned'):k.apply({'kind':'Namespace','apiVersion':'v1','metadata':{'name':'accounting-odoo'}})
 def test_projects_have_native_zeabur_identity_and_retained_pvcs(self):
  for app in ['erpnext','odoo']:
   data=bootstrap(app,self.placement,{'mariadb':'db@sha256:'+'a'*64,'postgres':'db@sha256:'+'b'*64,'redis':'r@sha256:'+'c'*64})
   self.assertEqual(data[0]['metadata']['labels']['zeabur.com/project'],'true')
   for r in data:
    if r['kind']=='PersistentVolumeClaim':self.assertEqual(r['spec']['accessModes'],['ReadWriteOnce']);self.assertEqual(r['spec']['storageClassName'],'accounting-longhorn-retain')
    if r['kind']=='Service':self.assertNotIn('type',r['spec'])
 def test_erp_services_share_one_site_volume_with_durable_router(self):
  data=applications('erpnext','image@sha256:'+'a'*64,self.placement);dep=next(x for x in data if x['kind']=='Deployment');spec=dep['spec']['template']['spec']
  self.assertEqual(dep['spec']['replicas'],1);self.assertEqual(dep['spec']['strategy']['type'],'Recreate');self.assertFalse(spec['automountServiceAccountToken']);self.assertEqual(len(spec['containers']),6)
  for c in spec['containers']:self.assertTrue(any(m['name']=='sites'for m in c['volumeMounts']))
  self.assertIn('default full-gdb-20261218;',nginx_erp());self.assertIn('location = /original-trial',nginx_erp());self.assertIn('absolute_redirect off;',nginx_erp());self.assertIn('Max-Age=0',nginx_erp())
 def test_odoo_keeps_private_config_and_two_allowlisted_databases(self):
  d=runtime('odoo',{'ODOO_DB_USER':'fixture','ODOO_DB_PASSWORD':'fixture<&>','ODOO_MASTER_PASSWORD':'fixture-master'})
  self.assertIn('dbfilter=^(accounting_trial|accounting_full_gdb_20261218)$',d['odoo.conf']);self.assertIn('list_db=False',d['odoo.conf']);self.assertIn('/web/login?db=accounting_full_gdb_20261218',nginx_odoo());self.assertIn('absolute_redirect off;',nginx_odoo());self.assertIn('map "$request_method:$arg_db"',nginx_odoo());self.assertNotIn('if ($arg_db',nginx_odoo())
  manifests=applications('odoo','image',self.placement);self.assertNotIn('fixture',json.dumps(manifests));self.assertNotIn('POSTGRES_PASSWORD',json.dumps(manifests))
 def test_restore_container_does_not_initialize_or_import_financial_history(self):
  for app in ['erpnext','odoo']:
   d=restore_pod(app,'image',self.placement[app+'-app']);s=d['spec']['template']['spec'];self.assertFalse(s['automountServiceAccountToken']);self.assertEqual(s['containers'][0]['command'],['sleep','86400']);self.assertEqual(s['containers'][0]['securityContext']['runAsUser'],0)
 def test_tls_solver_cannot_expand_beyond_approved_accounting_hosts(self):
  from tls import issuer
  platform={'spec':{'acme':{'server':'https://acme-v02.api.letsencrypt.org/directory','privateKeySecretRef':{'name':'platform-acme-account'},'solvers':[{'dns01':{'cloudflare':{'apiTokenSecretRef':{'name':'platform-cloudflare-dns','key':'api-token'}}},'selector':{'dnsZones':['easyrentbali.com']}}]}}}
  original=json.dumps(platform,sort_keys=True);result=issuer(platform);self.assertEqual(json.dumps(platform,sort_keys=True),original)
  solver=result['spec']['acme']['solvers'][0];self.assertEqual(set(solver['selector']['dnsNames']),{'erpnext.intra.easyrentbali.com','odoo.intra.easyrentbali.com'});self.assertNotIn('dnsZones',solver['selector'])
  platform['spec']['acme']['server']='https://other.test'
  with self.assertRaisesRegex(ValueError,'identity'):issuer(platform)
 def test_runtime_application_requests_keep_reviewed_bound_and_pinned_frontend(self):
  from manifests import NGINX_IMAGE
  erp=next(d for d in applications('erpnext','fixture@sha256:'+'a'*64,self.placement)if d['kind']=='Deployment')
  self.assertIn('web-config-sha256',' '.join(erp['spec']['template']['metadata']['annotations']))
  odoo=next(d for d in applications('odoo','fixture@sha256:'+'b'*64,self.placement)if d['kind']=='Deployment')
  containers=odoo['spec']['template']['spec']['containers'];self.assertEqual(containers[0]['command'],['odoo']);self.assertIn('--config=/run/odoo/odoo.conf',containers[0]['args']);self.assertEqual(containers[1]['image'],NGINX_IMAGE);self.assertIn('@sha256:',NGINX_IMAGE)
 def test_destination_pause_preserves_native_config_and_private_permissions(self):
  import tempfile,subprocess
  from unittest.mock import patch
  import configure_destination as destination
  with tempfile.TemporaryDirectory()as tmp:
   for site in ['erpnext-trial.easyrentbali.com','full-gdb-20261218']:
    folder=Path(tmp)/site;folder.mkdir();(folder/'site_config.json').write_text(json.dumps({'db_name':'retained','db_password':'fixture-db-secret','encryption_key':'fixture-encryption-key','custom_setting':'preserved'}))
   class Fake:
    def kubectl(self,args,**kwargs):
     code=args[-1].replace('/home/frappe/frappe-bench/sites',tmp)
     return subprocess.run([sys.executable,'-c',code],check=True,capture_output=True,text=True)
    def close(self):pass
   with patch.object(destination,'Kube',return_value=Fake()),patch.object(destination,'private_json'):
    destination.pause_live_schedulers()
   for site in ['erpnext-trial.easyrentbali.com','full-gdb-20261218']:
    file=Path(tmp)/site/'site_config.json';actual=json.loads(file.read_text());self.assertEqual(actual['db_password'],'fixture-db-secret');self.assertEqual(actual['encryption_key'],'fixture-encryption-key');self.assertEqual(actual['custom_setting'],'preserved');self.assertEqual(actual['pause_scheduler'],1);self.assertEqual(actual['mute_emails'],1);self.assertEqual(file.stat().st_mode&0o777,0o600)
if __name__=='__main__':unittest.main()
