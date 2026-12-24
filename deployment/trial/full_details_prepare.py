"""Prepare exact per-master and per-document source details for native readback."""
import gzip
import json
from pathlib import Path
from common import STATE,private_json
from importers.financial_pilot_export import scalar


def run():
    root=STATE/'full-gdb-20261218';archive=root/'archive';result={}
    for relation in ['CARDFILE','INVENTOR','KIRAAN','SALES','BELI','KASIN','KASOUT','G_JURNAL']:
        records={}
        for raw in gzip.open(archive/(relation+'.jsonl.gz'),'rt'):
            row=json.loads(raw);key=scalar(row,'ID' if relation=='CARDFILE' else 'KODE' if relation=='KIRAAN' else 'NOINDEX')
            if key in records:raise ValueError('Duplicate source detail identity')
            records[key]={'typed_source':row,'values':{k:scalar(row,k) for k,v in row.items() if v[0]!='bytes'}}
        result[relation]=records
    private_json(root/'source-details.private.json',result)
    print('Per-record source details prepared', {k:len(v) for k,v in result.items()})


if __name__=='__main__':run()
