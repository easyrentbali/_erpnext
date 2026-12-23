"""Recheck remaining app reservations at their pinned nodes before startup."""
from access import Kube,STATE,private_json
import json
from urllib.parse import urlencode

def active_node_pods(k,node):
 return k.list('/api/v1/pods?'+urlencode({'fieldSelector':'spec.nodeName='+node+',status.phase!=Failed,status.phase!=Succeeded'}))

def quantity(s):
 s=str(s)
 for u,f in [('Gi',1024**3),('Mi',1024**2),('Ki',1024),('n',1e-9),('m',.001)]:
  if s.endswith(u):return float(s[:-len(u)])*f
 return float(s)
def run():
 k=Kube()
 try:
  admission=json.loads((STATE/'admission.private.json').read_text());selected={admission['candidate_placement'][app+'-app']for app in ['erpnext','odoo']};pods=[pod for name in sorted(selected)for pod in active_node_pods(k,name)]
  nodes=k.list('/api/v1/nodes');metrics=k.request('/apis/metrics.k8s.io/v1beta1/nodes')['items'];usage={n['metadata']['name']:quantity(n['usage']['memory'])for n in metrics};out={}
  for app,cpu,mem in [('erpnext',.85,2048),('odoo',.5,1536)]:
   name=admission['candidate_placement'][app+'-app'];node=next(n for n in nodes if n['metadata']['name']==name);a=node['status']['allocatable'];reserved={'cpu':0,'memory':0};exists=False
   for pod in pods:
    if pod['status']['phase']in['Succeeded','Failed']or pod['spec'].get('nodeName')!=name:continue
    if pod['metadata']['namespace']=='accounting-'+app and pod['metadata'].get('labels',{}).get('app.kubernetes.io/name')==app:exists=True
    for key in reserved:
     reserved[key]+=max(sum(quantity(c.get('resources',{}).get('requests',{}).get(key,0))for c in pod['spec']['containers']),max([quantity(c.get('resources',{}).get('requests',{}).get(key,0))for c in pod['spec'].get('initContainers',[])]+[0]))
   need=0 if exists else mem*1024**2;conditions={r['type']:r['status']for r in node['status']['conditions']};assert conditions['Ready']=='True'and all(conditions[t]=='False'for t in ['MemoryPressure','DiskPressure','PIDPressure'])
   assert quantity(a['cpu'])-reserved['cpu']>=(0 if exists else cpu),'CPU reservation failed'
   free=quantity(a['memory'])-max(reserved['memory'],usage[name]);assert free>=need+512*1024**2,'Memory admission failed for '+app+': free='+str(round(free/1024**2))+'Mi; required='+str(round(need/1024**2)+512)+'Mi'
   out[app]={'node':name,'admitted':True,'already_running':exists,'free_after_reservation_mi':round((free-need)/1024**2)}
  private_json(STATE/'startup-admission.private.json',out);print('Both pinned app nodes passed current CPU/RAM admission')
 finally:k.close()
if __name__=='__main__':run()
