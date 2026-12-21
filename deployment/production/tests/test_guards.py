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
if __name__=='__main__':unittest.main()
