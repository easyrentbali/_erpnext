"""Prepare all dated source financial operations; exact native and archive mapping."""
from collections import Counter,defaultdict
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT),str(Path(__file__).parent)]
from common import STATE,private_json
from financial_pilot_export import normalize as pilot_normalize,scalar,NEEDED
from july_sales_prepare import build as sales_build
from july_activity_prepare import normalize as activity_normalize,journal_lines,bill_items
from prepare_payments import prepare as payment_prepare


def run():
    source=STATE/'source1';out=STATE/'full-gdb-20261218';manifest=json.loads((source/'extract/manifest.json').read_text())
    records=[];tables=defaultdict(dict);activity=defaultdict(list);hashcheck=hashlib.sha256()
    needed=NEEDED|{'ITEMSALE','ITEMBELI'}
    for raw in (source/'extract/records.jsonl').open('rb'):
        hashcheck.update(raw);record=json.loads(raw);relation=record['source_relation']
        if relation not in needed:continue
        if relation in NEEDED:records.append(record)
        row={key:scalar(record['payload'],key) for key in record['payload']}
        key=row.get('NOINDEX') or row.get('ID') or row.get('KODE')
        if relation in ['SALES','ITEMSALE','G_JURNAL']:tables[relation][key]=row
        if relation in ['KASIN','KASOUT','BELI','ITEMBELI','G_JURNAL']:activity[relation].append(row)
    if hashcheck.hexdigest()!=manifest['records_sha256']:raise ValueError('Prior extraction changed')
    masters=json.loads((source/'masters.json').read_text());pilot=pilot_normalize(records,manifest['source_sha256'],None);pilot['records_sha256']=manifest['records_sha256']
    sales=sales_build(pilot,tables,masters,month=None);other=activity_normalize(pilot,masters,activity,month=None)
    sales.update(month=None,scope='All dated source sales activity; original pre-source openings are not invented')
    other.update(month=None,scope='All dated source financial activity; full raw history retained independently')
    mapped={row['operation_id'] for row in sales['invoices']+other['operations']}
    accounts={r['code']:r for r in masters['accounts']};parties={r['source_id']:r for r in masters['parties']};headers=tables['G_JURNAL'];fallback=[];blocked=[]
    rejected={r['operation_id']:r['reason'] for r in sales['rejected']+other['rejected']}
    for journal in pilot['journals']:
        if journal['operation_id'] in mapped:continue
        docs=journal['source_documents'];party_ids={d['party_id'] for d in docs if d['party_id']};party_ids|={r['party_id'] for r in journal['subsidiary_references'] if r['party_id']}
        try:
            if len(party_ids)>1:raise ValueError('Multiple source parties require per-line mapping')
            party=next(iter(party_ids),None)
            header=headers[journal['source_header_id']]
            inferred=None
            if party is None and any(accounts[r['account_code']]['account_type'] in ['Receivable','Payable'] for r in journal['lines']):
                # These five legacy GJ accruals omit subsidiary keys but name
                # one exact existing counterparty in the source description.
                # Keep that derivation explicit; never invent a party.
                description=' '.join((header.get('KETERANGAN') or '').upper().split())
                matches=[r for r in masters['parties'] if len(r['name'])>=8 and ' '.join(r['name'].upper().split()) in description]
                if len(matches)==1:
                    party=matches[0]['source_id'];inferred={'method':'unique exact existing master name in source journal description','source_party_id':party,'source_party_name':matches[0]['name']}
            if party and party not in parties:raise ValueError('Unknown source party')
            # Pure zero-value slots have no target financial effect, but remain
            # fully preserved in source archives and per-header inventory.
            candidate={**journal,'lines':[r for r in journal['lines'] if Decimal(r['financial']['DEBIT']) or Decimal(r['financial']['KREDIT'])]}
            if not candidate['lines']:raise ValueError('Zero monetary operation')
            lines=journal_lines(candidate,accounts,party)
            fallback.append({'operation_id':journal['operation_id'],'source_header_id':journal['source_header_id'],'date':journal['date'][:10],'source_group':journal['source_group_label'],'document_kind':'journal','source_number':header['NOJURNAL'],'description':header['KETERANGAN'],'document_party_id':party,'lines':lines,'subsidiary_references':journal['subsidiary_references'],'mapping_note':rejected.get(journal['operation_id'],'Unclassified legacy source group'),'party_derivation':inferred})
        except (ValueError,KeyError,ArithmeticError) as error:blocked.append({'operation_id':journal['operation_id'],'source_header_id':journal['source_header_id'],'date':journal['date'],'reason':str(error),'native_rejection':rejected.get(journal['operation_id'])})
    others=other['operations']+fallback
    payments=payment_prepare(pilot,others,accounts,month=None)
    # Native payment reconciliation can only reference real imported invoices,
    # never a journal substituted for unsupported invoice presentation.
    invoice_ids={r['operation_id'] for r in sales['invoices']+[r for r in others if r['document_kind']=='purchase_bill']}
    payments['events']=[e for e in payments['events'] if all(p['invoice_operation_id'] in invoice_ids for p in e['pairs'])]
    payments['counts']={'events':len(payments['events']),'allocations':sum(len(e['pairs']) for e in payments['events'])}
    totals=defaultdict(lambda:[Decimal(0),Decimal(0)])
    for journal in pilot['journals']:
        for line in journal['lines']:
            totals[line['account_code']][0]+=Decimal(line['financial']['DEBIT']);totals[line['account_code']][1]+=Decimal(line['financial']['KREDIT'])
    private_json(out/'masters.json',masters);private_json(out/'all-sales-native.json',sales);private_json(out/'all-nonsales-native.json',{'operations':others,'rejected':blocked});private_json(out/'all-exact-native-payments.json',payments)
    summary={'source_sha256':manifest['source_sha256'],'source_record_hash':manifest['records_sha256'],'dated_monetary_headers':len(pilot['journals']),'native_sales_invoices':len(sales['invoices']),'native_purchase_bills':sum(r['document_kind']=='purchase_bill' for r in others),'native_other_operations':sum(r['document_kind']!='purchase_bill' for r in others),'ledger_journal_fallbacks':len(fallback),'fallback_reasons':dict(Counter(r['mapping_note'] for r in fallback)),'blocked_native':blocked,'payment_counts':payments['counts'],'months':dict(Counter(j['date'][:7] for j in pilot['journals'])),'account_totals':{k:list(map(str,v)) for k,v in totals.items()},'native_operation_count':len(sales['invoices'])+len(others),'journal_archive_without_native_presentation':'Derived/raw journal tables retained once; native ledger uses G_JURNAL/JURNALVC date relationship; no invented pre-source openings'}
    private_json(out/'full-native-manifest.private.json',summary)
    print(json.dumps({k:v for k,v in summary.items() if k not in ['account_totals','blocked_native']}));print('blocked',len(blocked))


if __name__=='__main__':run()
