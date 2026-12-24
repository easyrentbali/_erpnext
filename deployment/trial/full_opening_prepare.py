"""Stage exact source opening balances; never invent balancing money or parties."""
from collections import defaultdict
from decimal import Decimal,ROUND_HALF_UP
import gzip
import json
from common import STATE,private_json
from importers.financial_pilot_export import scalar


def run():
    root=STATE/'full-gdb-20261218';masters=json.loads((root/'masters.json').read_text());accounts={r['code']:r for r in masters['accounts']};opening=[]
    for raw in gzip.open(root/'archive/KIRAAN.jsonl.gz','rt'):
        row=json.loads(raw);code=scalar(row,'KODE');amount=Decimal(scalar(row,'SALDOAWAL') or 0).quantize(Decimal('.01'),ROUND_HALF_UP)
        if not amount:continue
        source_base=Decimal(scalar(row,'SALDOAWAL_A') or 0).quantize(Decimal('.01'),ROUND_HALF_UP)
        if amount!=source_base:raise ValueError('Opening foreign/base amount requires explicit mapping')
        signed=amount if accounts[code]['root_type'] in ['Asset','Expense'] else -amount
        opening.append({'account_code':code,'account_name':accounts[code]['name'],'account_type':accounts[code]['account_type'],'root_type':accounts[code]['root_type'],'debit':str(max(signed,0)),'credit':str(max(-signed,0)),'exact_source_opening':scalar(row,'SALDOAWAL'),'source_field':'KIRAAN.SALDOAWAL','date':'2025-12-31'})
    if sum(Decimal(r['debit'])-Decimal(r['credit']) for r in opening)!=0:raise ValueError('Source opening balances do not balance; never plug difference')
    histories={}
    for raw in gzip.open(root/'archive/HISTORY.jsonl.gz','rt'):
        row=json.loads(raw)
        if scalar(row,'TAHUN')=='2025' and scalar(row,'BULAN')=='12':histories[scalar(row,'KODE')]=Decimal(scalar(row,'SALDOAKHIR') or 0).quantize(Decimal('.01'),ROUND_HALF_UP)
    for row in opening:
        if row['account_code'] not in histories or histories[row['account_code']]!=Decimal(row['debit'])+Decimal(row['credit']):raise ValueError('Opening differs from independent December source history')
    headers={scalar(r,'NOINDEX'):r for r in map(json.loads,gzip.open(root/'archive/G_JURNAL.jsonl.gz','rt'))};parties={r['source_id']:r for r in masters['parties']};ap=[]
    for raw in gzip.open(root/'archive/SUBSIDER.jsonl.gz','rt'):
        row=json.loads(raw);header=headers.get(scalar(row,'INDEXJURNALUMUM'))
        if header and scalar(header,'TANGGAL')[:7]=='2025-12':
            party=scalar(row,'ID');amount=Decimal(scalar(row,'TOTAL') or 0)
            if not amount:continue
            if party not in parties or amount<=0 or parties[party]['role']!='supplier':raise ValueError('Invalid source opening supplier detail')
            ap.append({'source_subsidiary_id':scalar(row,'NOINDEX'),'source_header_id':scalar(row,'INDEXJURNALUMUM'),'party_id':party,'party_name':parties[party]['name'],'reference':scalar(header,'NOJURNAL'),'amount':str(amount.quantize(Decimal('.01'),ROUND_HALF_UP)),'source_account':'21010'})
    ap_total=sum(Decimal(r['amount']) for r in ap)
    if ap_total!=next(Decimal(r['credit']) for r in opening if r['account_code']=='21010'):raise ValueError('Opening supplier detail does not reconcile')
    unknown=[r for r in opening if r['account_type'] in ['Receivable','Payable'] and r['account_code']!='21010']
    private_json(root/'opening-review.private.json',{'source_sha256':json.loads((root/'full-native-manifest.private.json').read_text())['source_sha256'],'source_date':'2025-12-31','all_account_totals_balance':True,'independent_december_history_matches':True,'accounts':opening,'exact_opening_ap_bills':ap,'unresolved_party_breakdowns':unknown,'native_posting_performed':False,'required_decision':'Use explicitly labelled migration holding contacts for unknown breakdowns, or leave openings staged for Finance; no amount or real party invented.'})
    print('Opening review prepared',len(opening),'accounts;',len(ap),'exact supplier bills;',len(unknown),'control balances need party-breakdown decision')


if __name__=='__main__':run()
