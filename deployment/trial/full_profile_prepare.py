"""Select understandable examples from real source identities, never relabel facts."""
from collections import defaultdict
from decimal import Decimal
import json
from common import STATE,private_json


def run():
    root=STATE/'full-gdb-20261218';m=json.loads((root/'masters.json').read_text());parties={p['source_id']:p for p in m['parties']};items={p['source_id']:p for p in m['items']};sales=json.loads((root/'all-sales-native.json').read_text())['invoices'];others=json.loads((root/'all-nonsales-native.json').read_text())['operations'];payments=json.loads((root/'all-exact-native-payments.json').read_text())['events'];allocated=defaultdict(Decimal)
    for event in payments:
        for pair in event['pairs']:allocated[pair['invoice_operation_id']]+=Decimal(pair['amount'])
    budi=[row for row in sales if row['party_id']=='205']
    if len(budi)!=1 or parties['205']['name']!='BUDI':raise ValueError('Source BUDI identity differs')
    budi=budi[0]
    vehicle=items[budi['lines'][0]['item_source_id']]
    paid=[p for p in payments if p['party_id']=='205' and any(pair['invoice_operation_id']==budi['operation_id'] for pair in p['pairs'])]
    if len(paid)!=1 or allocated[budi['operation_id']]!=Decimal(budi['total']):raise ValueError('Source BUDI settlement differs')
    partial=next(r for r in sales if Decimal(0)<allocated[r['operation_id']]<Decimal(r['total']))
    unpaid=next(r for r in sales if not allocated[r['operation_id']])
    bill=next(r for r in others if r['document_kind']=='purchase_bill' and parties[r['document_party_id']]['name']=='BPJS KETENAGAKERJAAN') if any(r['document_kind']=='purchase_bill' and parties[r['document_party_id']]['name']=='BPJS KETENAGAKERJAAN' for r in others) else next(r for r in others if r['document_kind']=='purchase_bill')
    deposit=next(r for r in others if any(l['account_code']=='21011' for l in r['lines']))
    depreciation=next((r for r in others if any(l['account_code']=='71040' for l in r['lines'])),None)
    accrual=next(r for r in others if r.get('party_derivation') and r['source_header_id']=='3684')
    def record(r):
        party=r.get('party_id',r.get('document_party_id'));return {'operation_id':r['operation_id'],'source_header_id':r['source_header_id'],'reference':r.get('number',r.get('source_number')),'date':r['date'][:10],'party_id':party,'party_name':parties[party]['name'] if party else None,'total':r.get('total'),'description':r.get('description'),'allocated':str(allocated[r['operation_id']])}
    profile={'source_company':'PT EBM','legal_name':'PT EASY RENT BALI MOBILINDO','other_entity':'PT AIZE','other_entity_source_status':'Named by user and mentioned in source descriptions; not a separate Company master in this GDB. Separate intercompany scenario is illustration only.','budi':record(budi),'vehicle':{'source_id':vehicle['source_id'],'code':vehicle['code'],'name':vehicle['name']},'budi_payment':{'operation_id':paid[0]['cash_operation_id'],'date':paid[0]['date'],'amount':paid[0]['amount'],'bank_account':paid[0]['bank_account']},'partial_invoice':record(partial),'unpaid_invoice':record(unpaid),'bill':record(bill),'deposit':record(deposit),'depreciation':record(depreciation) if depreciation else None,'accrual':record(accrual),'original_31210':record(next(r for r in sales if r.get('number')=='PI 31210'))}
    private_json(root/'real-profile.private.json',profile)
    print('Source profile selected: BUDI / '+vehicle['name']+' / '+profile['budi']['reference']+' / '+profile['budi']['total'])


if __name__=='__main__':run()
