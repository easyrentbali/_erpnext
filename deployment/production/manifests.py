"""Secret-free native Zeabur project manifests and private restore staging."""
import json,hashlib
from access import STATE
DOMAINS={'erpnext':'erpnext.intra.easyrentbali.com','odoo':'odoo.intra.easyrentbali.com'}
SC='accounting-longhorn-retain'
NGINX_IMAGE='docker.io/library/nginx@sha256:5616878291a2eed594aee8db4dade5878cf7edcb475e59193904b198d9b830de'
def labels(app,name=None):return {'app.kubernetes.io/name':name or app,'app.kubernetes.io/part-of':'accounting-'+app,'app.kubernetes.io/managed-by':'accounting-zeabur'}
def obj(app,kind,name,body,api='v1',cluster=False):
 return {'apiVersion':api,'kind':kind,'metadata':{'name':name,**({}if cluster else{'namespace':'accounting-'+app}),'labels':labels(app,name)},**body}
def pvc(app,name,size):return obj(app,'PersistentVolumeClaim',name,{'spec':{'accessModes':['ReadWriteOnce'],'storageClassName':SC,'resources':{'requests':{'storage':size}}}})
def service(app,name,port,target=None):return obj(app,'Service',name,{'spec':{'selector':{'app.kubernetes.io/name':name},'ports':[{'name':'http'if name in ['erpnext','odoo']else'db','port':port,'targetPort':target or port}]}})
def env(name,key=None):return {'name':name,'valueFrom':{'secretKeyRef':{'name':'runtime','key':key or name}}}
def resources(cpu,mem,limit,cpulimit):return {'requests':{'cpu':cpu,'memory':mem},'limits':{'memory':limit,'cpu':cpulimit}}
def deployment(app,name,containers,volumes,node,security=None):
 pod={'automountServiceAccountToken':False,'terminationGracePeriodSeconds':60,'nodeSelector':{'kubernetes.io/hostname':node},'imagePullSecrets':[{'name':'registry'}],'containers':containers,'volumes':volumes}
 if security:pod['securityContext']=security
 return obj(app,'Deployment',name,{'spec':{'replicas':1,'strategy':{'type':'Recreate'},'selector':{'matchLabels':{'app.kubernetes.io/name':name}},'template':{'metadata':{'labels':labels(app,name),'annotations':{'zeabur.com/display-name':{'erpnext':'ERPNext','odoo':'Odoo'}.get(name,name)}},'spec':pod}}},'apps/v1')
def volume(name,pvcname):return {'name':name,'persistentVolumeClaim':{'claimName':pvcname}}
def mount(name,path,read_only=False):return {'name':name,'mountPath':path,**({'readOnly':True}if read_only else{})}
def nginx_erp():
 return '''map $cookie_accounting_site $accounting_site {
 default full-gdb-20261218;
 "erpnext-trial.easyrentbali.com" erpnext-trial.easyrentbali.com;
 "full-gdb-20261218" full-gdb-20261218;
}
server {
 listen 8080; server_name _; absolute_redirect off;
 root /home/frappe/frappe-bench/sites;
 client_max_body_size 100m;
 location = /original-trial {add_header Set-Cookie "accounting_site=erpnext-trial.easyrentbali.com; Path=/; HttpOnly; Secure; SameSite=Lax" always;add_header Set-Cookie "sid=; Path=/; Max-Age=0; HttpOnly; Secure; SameSite=Lax" always;return 302 /login;}
 location = /full-data {add_header Set-Cookie "accounting_site=full-gdb-20261218; Path=/; HttpOnly; Secure; SameSite=Lax" always;add_header Set-Cookie "sid=; Path=/; Max-Age=0; HttpOnly; Secure; SameSite=Lax" always;return 302 /login;}
 location ~ ^/full-data-document/(?<sync_kind>sales-invoice|payment-entry|journal-entry)/(?<sync_name>[A-Za-z0-9_.~-]+)$ {
  if ($cookie_accounting_site = "full-gdb-20261218") {return 302 /desk/$sync_kind/$sync_name;}
  add_header Set-Cookie "accounting_site=full-gdb-20261218; Path=/; HttpOnly; Secure; SameSite=Lax" always;
  add_header Set-Cookie "sid=; Path=/; Max-Age=0; HttpOnly; Secure; SameSite=Lax" always;
  return 302 /login?redirect-to=%2Fdesk%2F$sync_kind%2F$sync_name;
 }
 location /assets {try_files $uri =404;}
 location ~ ^/protected/(.*) {internal;try_files /$accounting_site/$1 =404;}
 location /socket.io {proxy_pass http://127.0.0.1:9000;proxy_http_version 1.1;proxy_set_header Upgrade $http_upgrade;proxy_set_header Connection "upgrade";proxy_set_header X-Frappe-Site-Name $accounting_site;proxy_set_header Origin $scheme://$http_host;proxy_set_header Host $http_host;}
 location / {try_files /$accounting_site/public/$uri @backend;}
 location @backend {proxy_pass http://127.0.0.1:8000;proxy_read_timeout 240s;proxy_set_header Host $host;proxy_set_header X-Frappe-Site-Name $accounting_site;proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;proxy_set_header X-Forwarded-Proto https;}
}
'''
def nginx_odoo():
 return '''map "$request_method:$arg_db" $accounting_default_db {
 default 0;
 "GET:" 1;
}
server {
 listen 8080;server_name _;absolute_redirect off;client_max_body_size 100m;
 location = / {return 302 /web/login?db=accounting_full_gdb_20261218;}
 location = /full-data {return 302 /web/session/logout?redirect=%2Fweb%2Flogin%3Fdb%3Daccounting_full_gdb_20261218;}
 location = /original-trial {return 302 /web/session/logout?redirect=%2Fweb%2Flogin%3Fdb%3Daccounting_trial;}
 location = /web/login {if ($accounting_default_db) {return 302 /web/login?db=accounting_full_gdb_20261218;}proxy_pass http://127.0.0.1:8069;proxy_set_header Host $host;proxy_set_header X-Forwarded-Proto https;proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;}
 location /websocket {proxy_pass http://127.0.0.1:8072;proxy_http_version 1.1;proxy_set_header Upgrade $http_upgrade;proxy_set_header Connection "upgrade";proxy_set_header Host $host;proxy_set_header X-Forwarded-Proto https;}
 location / {proxy_pass http://127.0.0.1:8069;proxy_read_timeout 240s;proxy_set_header Host $host;proxy_set_header X-Forwarded-Proto https;proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;}
}
'''
def bootstrap(app,placement,baseimages):
 ns=obj(app,'Namespace','accounting-'+app,{},cluster=True);ns['metadata']['labels']['zeabur.com/project']='true';ns['metadata']['annotations']={'zeabur.com/display-name':{'erpnext':'ERPNext','odoo':'Odoo Community'}[app],'zeabur.com/description':'Easy Rent native accounting;original and full GDB datasets'}
 out=[ns]
 for name,size in ({'database':'5Gi','sites':'5Gi','queue':'1Gi'}if app=='erpnext'else{'database':'5Gi','filestore':'5Gi'}).items():out.append(pvc(app,name,size))
 if app=='erpnext':
  db={'name':'mariadb','image':baseimages['mariadb'],'args':['--character-set-server=utf8mb4','--collation-server=utf8mb4_unicode_ci','--innodb-buffer-pool-size=384M','--max-connections=100'],'env':[env('MARIADB_ROOT_PASSWORD')],'ports':[{'containerPort':3306}],'volumeMounts':[mount('database','/var/lib/mysql')],'resources':resources('250m','768Mi','1500Mi','1'),'readinessProbe':{'exec':{'command':['healthcheck.sh','--connect','--innodb_initialized']},'periodSeconds':5,'failureThreshold':30}}
  out +=[deployment(app,'mariadb',[db],[volume('database','database')],placement['mariadb']),service(app,'mariadb',3306)]
  for name,mem,limit in [('redis-cache','128Mi','256Mi'),('redis-queue','192Mi','384Mi')]:
   c={'name':name,'image':baseimages['redis'],'ports':[{'containerPort':6379}],'resources':resources('50m'if name=='redis-cache'else'100m',mem,limit,'500m'),'readinessProbe':{'exec':{'command':['redis-cli','ping']},'periodSeconds':5}}
   vols=[]
   if name=='redis-queue':c.update(args=['redis-server','--appendonly','yes'],volumeMounts=[mount('queue','/data')]);vols=[volume('queue','queue')]
   out +=[deployment(app,name,[c],vols,placement[name]),service(app,name,6379)]
 else:
  c={'name':'postgres','image':baseimages['postgres'],'env':[env('POSTGRES_USER'),env('POSTGRES_PASSWORD'),{'name':'PGDATA','value':'/var/lib/postgresql/data/pgdata'},{'name':'POSTGRES_DB','value':'postgres'}],'ports':[{'containerPort':5432}],'volumeMounts':[mount('database','/var/lib/postgresql/data')],'resources':resources('250m','512Mi','1Gi','1'),'readinessProbe':{'exec':{'command':['sh','-c','pg_isready -U "$POSTGRES_USER" -d postgres']},'periodSeconds':5,'failureThreshold':30}}
  out +=[deployment(app,'postgres',[c],[volume('database','database')],placement['postgres']),service(app,'postgres',5432)]
 return out

def applications(app,image,placement):
 nginx=nginx_erp()if app=='erpnext'else nginx_odoo();out=[obj(app,'ConfigMap','web-config',{'data':{'nginx.conf':nginx}})]
 configvol={'name':'web-config','configMap':{'name':'web-config'}}
 webmount={'name':'web-config','mountPath':'/etc/nginx/conf.d/frappe.conf'if app=='erpnext'else'/etc/nginx/conf.d/default.conf','subPath':'nginx.conf','readOnly':True}
 if app=='erpnext':
  site='/home/frappe/frappe-bench/sites';containers=[]
  commands={'backend':['/home/frappe/frappe-bench/env/bin/gunicorn','--chdir=/home/frappe/frappe-bench/sites','--bind=0.0.0.0:8000','--threads=4','--workers=2','--worker-class=gthread','--worker-tmp-dir=/dev/shm','--timeout=120','--preload','frappe.app:application'],'frontend':['nginx','-g','daemon off;'],'websocket':['node','/home/frappe/frappe-bench/apps/frappe/socketio.js'],'queue-short':['bench','worker','--queue','short,default'],'queue-long':['bench','worker','--queue','long,default,short'],'scheduler':['bench','schedule']}
  requests={'backend':('500m','1Gi','2Gi','2'),'frontend':('50m','128Mi','256Mi','1'),'websocket':('50m','128Mi','384Mi','1'),'queue-short':('100m','320Mi','1Gi','1'),'queue-long':('100m','320Mi','1Gi','1'),'scheduler':('50m','128Mi','512Mi','500m')}
  for name,command in commands.items():
   c={'name':name,'image':image,'command':command,'workingDir':'/home/frappe/frappe-bench','volumeMounts':[mount('sites',site)],'resources':resources(*requests[name])}
   if name=='frontend':c['volumeMounts']+=[webmount,mount('nginx-body','/var/lib/nginx'),mount('nginx-log','/var/log/nginx'),mount('nginx-run','/run')];c['ports']=[{'name':'http','containerPort':8080}];c['readinessProbe']={'httpGet':{'path':'/login','port':'http'},'periodSeconds':10,'failureThreshold':12};c['startupProbe']={'httpGet':{'path':'/login','port':'http'},'periodSeconds':5,'failureThreshold':60}
   containers.append(c)
  out+=[deployment(app,'erpnext',containers,[volume('sites','sites'),configvol,*[{'name':n,'emptyDir':{'sizeLimit':'128Mi'}}for n in ['nginx-body','nginx-log','nginx-run']]],placement['erpnext-app'],{'runAsUser':1000,'runAsGroup':1000,'fsGroup':1000}),service(app,'erpnext',8080)]
 else:
  c={'name':'odoo','image':image,'command':['odoo'],'args':['--config=/run/odoo/odoo.conf'],'ports':[{'containerPort':8069}],'volumeMounts':[mount('filestore','/var/lib/odoo'),mount('runtime','/run/odoo',True)],'resources':resources('450m','1440Mi','3Gi','2'),'readinessProbe':{'httpGet':{'path':'/web/health','port':8069},'periodSeconds':10,'failureThreshold':12},'startupProbe':{'httpGet':{'path':'/web/health','port':8069},'periodSeconds':5,'failureThreshold':60}}
  proxy={'name':'frontend','image':NGINX_IMAGE,'ports':[{'name':'http','containerPort':8080}],'volumeMounts':[webmount],'resources':resources('50m','96Mi','96Mi','500m'),'readinessProbe':{'httpGet':{'path':'/web/health','port':'http'},'periodSeconds':10}}
  out+=[deployment(app,'odoo',[c,proxy],[volume('filestore','filestore'),configvol,{'name':'runtime','secret':{'secretName':'runtime','items':[{'key':'odoo.conf','path':'odoo.conf'}],'defaultMode':0o444}}],placement['odoo-app']),service(app,'odoo',8080)]
 for item in out:
  if item['kind']=='Deployment':item['spec']['template']['metadata']['annotations']['accounting.easyrentbali.com/web-config-sha256']=hashlib.sha256(nginx.encode()).hexdigest()
 return out

def restore_pod(app,image,node):
 vols=[volume(name,name)for name in (['sites']if app=='erpnext'else['filestore'])];mounts=[mount(name,'/restore/'+name)for name in (['sites']if app=='erpnext'else['filestore'])]
 return obj(app,'Deployment','restore',{'spec':{'replicas':1,'strategy':{'type':'Recreate'},'selector':{'matchLabels':{'app.kubernetes.io/name':'restore'}},'template':{'metadata':{'labels':labels(app,'restore')},'spec':{'automountServiceAccountToken':False,'nodeSelector':{'kubernetes.io/hostname':node},'imagePullSecrets':[{'name':'registry'}],'containers':[{'name':'restore','image':image,'command':['sleep','86400'],'resources':resources('100m','256Mi','512Mi','1'),'securityContext':{'runAsUser':0},'volumeMounts':mounts}],'volumes':vols}}}},'apps/v1')
