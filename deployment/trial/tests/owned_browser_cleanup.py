"""Close named acceptance sessions and verify only their recorded descendants."""
import json
import os
from pathlib import Path
import subprocess
import time


def process_identity(pid):
    try:
        p=Path('/proc',str(pid));stat=(p/'stat').read_text().rsplit(')',1)[1].split()
        return {'parent':int(stat[1]),'start':stat[19],'exe':os.readlink(p/'exe')}
    except (OSError,ValueError):return None


def close_owned(session):
    command=['agent-browser','--session',session]
    info=json.loads(subprocess.check_output([*command,'session','info','--json']))['data']
    if not info.get('active'):return {'session':session,'active':False,'survivors':[]}
    processes={int(p.name):process_identity(int(p.name)) for p in Path('/proc').iterdir() if p.name.isdigit()}
    owned={info['pid']}
    while True:
        children={pid for pid,value in processes.items() if value and value['parent'] in owned}
        if children<=owned:break
        owned|=children
    recorded={pid:processes[pid] for pid in owned if processes.get(pid)}
    subprocess.run([*command,'close','--json'],capture_output=True,check=True,timeout=30)
    survivors=[]
    for attempt in range(10):
        survivors=[pid for pid,old in recorded.items() if (now:=process_identity(pid)) and now['start']==old['start'] and now['exe']==old['exe']]
        if not survivors:break
        time.sleep(.2)
    if survivors:raise RuntimeError(f'Owned browser processes remain for {session}: {survivors}')
    return {'session':session,'tracked':len(recorded),'survivors':[]}

if __name__=='__main__':
    import sys
    print(json.dumps([close_owned(s) for s in sys.argv[1:]]))
