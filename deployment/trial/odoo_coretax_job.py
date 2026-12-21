"""Generate a native Coretax attachment from synthetic QA books only."""
from decimal import Decimal
import hashlib
import json
from pathlib import Path
from lxml import etree

ROOT = Path('/var/lib/odoo/.accounting-inputs')
env = env(context={**env.context, 'allowed_company_ids': [2], 'tracking_disable': True,
    'mail_notrack': True, 'mail_create_nolog': True, 'no_vat_validation': True})
company = env['res.company'].browse(2)
assert company.name == 'QA Accounting A'
company.write({'country_id': env.ref('base.id').id, 'vat': '0000000000000000'})
partner = env['res.partner'].search([('ref', '=', 'QA-CORETAX-PARTNER'), ('company_id', '=', 2)])
if not partner:
    partner = env['res.partner'].create({'name': 'Synthetic QA & <Buyer>', 'ref': 'QA-CORETAX-PARTNER', 'company_id': 2,
        'country_id': env.ref('base.id').id, 'vat': '0000000000000000', 'l10n_id_pkp': True, 'l10n_id_buyer_document_type': 'TIN',
        'property_account_receivable_id': env['account.account'].search([('company_ids', 'in', [2]), ('code', '=', 'QA110')]).id,
        'property_account_payable_id': env['account.account'].search([('company_ids', 'in', [2]), ('code', '=', 'QA210')]).id})
group = env['account.tax.group'].search([('name', '=', 'Synthetic QA VAT'), ('company_id', '=', 2)])
if not group:
    group = env['account.tax.group'].create({'name': 'Synthetic QA VAT', 'company_id': 2})
if not env.ref('account.2_default_tax_group', raise_if_not_found=False):
    env['ir.model.data'].create({'module': 'account', 'name': '2_default_tax_group', 'model': 'account.tax.group', 'res_id': group.id})
group = env['account.chart.template'].with_company(company).ref('default_tax_group')
tax = env['account.tax'].search([('name', '=', 'Synthetic QA VAT 12'), ('company_id', '=', 2)])
if not tax:
    tax = env['account.tax'].create({'name': 'Synthetic QA VAT 12', 'company_id': 2, 'amount': 12,
        'amount_type': 'percent', 'type_tax_use': 'sale', 'tax_group_id': group.id})
elif tax.tax_group_id != group:
    tax.tax_group_id = group
product = env['product.product'].search([('default_code', '=', 'QA-CORETAX-SERVICE')])
if not product:
    product = env['product.product'].create({'name': 'Synthetic QA & <Service>', 'default_code': 'QA-CORETAX-SERVICE', 'type': 'service'})
move = env['account.move'].search([('company_id', '=', 2), ('ref', '=', 'QA-CORETAX-001')])
if not move:
    move = env['account.move'].create({'company_id': 2, 'move_type': 'out_invoice', 'ref': 'QA-CORETAX-001',
        'partner_id': partner.id, 'date': '2026-07-10', 'invoice_date': '2026-07-10', 'invoice_date_due': '2026-07-10',
        'journal_id': env['account.journal'].search([('company_id', '=', 2), ('code', '=', 'QAS')]).id, 'l10n_id_kode_transaksi': '01',
        'invoice_line_ids': [(0, 0, {'product_id': product.id, 'quantity': 1, 'price_unit': 1000,
            'account_id': env['account.account'].search([('company_ids', 'in', [2]), ('code', '=', 'QA400')]).id,
            'tax_ids': [(6, 0, tax.ids)]})]})
if move.state == 'draft': move.action_post()
move.download_efaktur()
attachment = move.l10n_id_coretax_document.attachment_id
data = attachment.raw
xml = etree.fromstring(data)
assert xml.tag == 'TaxInvoiceBulk' and len(xml.findall('.//TaxInvoice')) == 1
assert xml.findtext('.//BuyerName') == partner.name and xml.findtext('.//GoodService/Name') == product.name
assert sum(Decimal(x.text) for x in xml.findall('.//TaxBase')) == Decimal('1000')
assert sum(Decimal(x.text) for x in xml.findall('.//VAT')) == Decimal('120')
assert move.amount_total == 1120 and not attachment.public
env.cr.commit()
result = {'offline_generation_passed': True, 'native_posted_invoice': True, 'well_formed': True, 'escaping_verified': True,
    'totals_verified': True, 'private_attachment': True, 'synthetic_only': True, 'sha256': hashlib.sha256(data).hexdigest(),
    'validation': 'XML structure, field roundtrip and decimal totals; no authoritative XSD supplied', 'DJP_submission': False,
    'source_tax_identity_certified': False}
(ROOT / 'coretax-qa.json').write_text(json.dumps(result, indent=2) + '\n')
(ROOT / 'coretax-qa.json').chmod(0o600)
print(json.dumps(result))
