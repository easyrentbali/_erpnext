"""Generate independent per-operation/account/month expectations for full imports."""
from collections import defaultdict,Counter
from decimal import Decimal,ROUND_HALF_UP
import json
from pathlib import Path
from common import STATE,private_json


def run():
    root=STATE/'full-gdb-20261218';sales=json.loads((root/'all-sales-native.json').read_text())['invoices'];other=json.loads((root/'all-nonsales-native.json').read_text())['operations']
    by_account=defaultdict(lambda:[Decimal(0),Decimal(0)]);by_month=defaultdict(lambda:[Decimal(0),Decimal(0)]);ops={}
    for row in sales+other:
        amounts=defaultdict(lambda:[Decimal(0),Decimal(0)])
        for line in row.get('expected_lines',row['lines']):
            d=Decimal(line['debit']).quantize(Decimal('.01'),ROUND_HALF_UP);c=Decimal(line['credit']).quantize(Decimal('.01'),ROUND_HALF_UP)
            amounts[line['account_code']][0]+=d;amounts[line['account_code']][1]+=c;by_account[line['account_code']][0]+=d;by_account[line['account_code']][1]+=c;by_month[row['date'][:7]][0]+=d;by_month[row['date'][:7]][1]+=c
        if sum(d-c for d,c in amounts.values())!=0:raise ValueError('Unbalanced normalized source')
        ops[row['operation_id']]={'date':row['date'][:10],'accounts':{k:list(map(str,v)) for k,v in amounts.items()}}
    private_json(root/'independent-expectations.private.json',{'operations':ops,'accounts':{k:list(map(str,v)) for k,v in by_account.items()},'months':{k:list(map(str,v)) for k,v in by_month.items()}})
    print('Independent expected operations',len(ops),'accounts',len(by_account),'months',len(by_month))


if __name__=='__main__':run()
