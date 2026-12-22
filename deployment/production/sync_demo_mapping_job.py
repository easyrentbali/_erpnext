"""Explicit no-tax native demonstration mapping; creates no invoice/payment."""
import json
import frappe

assert REQUEST['tax_policy'] == 'explicit_no_tax' and REQUEST['authorization_id']
assert REQUEST['company'] in ('PT EBM', 'PT AIZE') and REQUEST['billed_party']
assert 1 <= len(REQUEST['documents']) <= 10
frappe.init(site='full-gdb-20261218', sites_path='/home/frappe/frappe-bench/sites'); frappe.connect(); frappe.set_user('Administrator')
try:
    assert frappe.conf.db_name == 'accounting_full_gdb_20261218' and frappe.conf.pause_scheduler and frappe.conf.mute_emails
    company = REQUEST['company']; assert frappe.db.get_value('Company', company, 'default_currency') == REQUEST['currency']
    candidates = frappe.get_all('Customer', filters={'customer_name': REQUEST['billed_party']}, fields=['name', 'disabled'], limit_page_length=2)
    assert len(candidates) <= 1, 'Ambiguous billed party;never merge or guess'
    customer = frappe.get_doc('Customer', candidates[0].name) if candidates else frappe.get_doc({'doctype': 'Customer',
        'customer_name': REQUEST['billed_party'], 'customer_type': 'Individual', 'customer_group': 'Zahir Customers',
        'territory': 'All Territories', 'customer_details': REQUEST['billing_note']}).insert()
    assert not customer.disabled
    def account(code, kind):
        rows = frappe.get_all('Account', filters={'company': company, 'account_number': code, 'is_group': 0}, fields=['name', 'root_type'], limit_page_length=2)
        assert len(rows) == 1 and rows[0].root_type == kind
        return rows[0].name
    receivable = account('13010', 'Asset')
    costs = frappe.get_all('Cost Center', filters={'company': company, 'is_group': 0}, pluck='name', limit_page_length=2)
    assert len(costs) == 1, 'Select an explicit cost center when native configuration is ambiguous'
    price = frappe.get_doc('Price List', REQUEST['price_list'])
    assert price.selling and price.enabled and price.currency == REQUEST['currency']
    assert frappe.db.exists('UOM', REQUEST['uom'])
    result = {'database': frappe.conf.db_name, 'company': company, 'customer': customer.name, 'mappings': [], 'invoices_created': 0}
    for document in REQUEST['documents']:
        assert document['kind'] == 'invoice' and document['source_id'].startswith('line:')
        assert not frappe.db.exists('ERB Booking Sync', {'company': company, 'source_id': document['source_id']}), 'Existing operation requires exact readback'
        income = account(document['account_code'], 'Income')
        names = frappe.get_all('ERB Sync Mapping', filters={'company': company, 'source_id': document['source_id'], 'kind': 'invoice'}, pluck='name', limit_page_length=2)
        values = {'company': company, 'source_id': document['source_id'], 'kind': 'invoice', 'reviewed': 1,
            'evidence_reference': REQUEST['authorization_id'] + ' / ' + document['reference'], 'customer': customer.name,
            'currency': REQUEST['currency'], 'income_account': income, 'receivable_account': receivable,
            'cost_center': costs[0], 'price_list': price.name, 'uom': REQUEST['uom'], 'tax_policy': 'explicit_no_tax'}
        if names:
            assert len(names) == 1
            mapping = frappe.get_doc('ERB Sync Mapping', names[0]); assert all(mapping.get(field) == value for field, value in values.items()), 'Existing mapping differs;do not overwrite'
        else:
            mapping = frappe.get_doc({'doctype': 'ERB Sync Mapping', **values}).insert()
        result['mappings'].append({'name': mapping.name, 'source_id': mapping.source_id, 'income_account': income})
    if frappe.db.exists('ERB Sync Company', company):
        admission = frappe.get_doc('ERB Sync Company', company); admission.enabled = 1; admission.save()
    else:
        admission = frappe.get_doc({'doctype': 'ERB Sync Company', 'company': company, 'enabled': 1}).insert()
    result['admission'] = admission.name
    frappe.db.commit(); print('DEMO_MAPPING=' + json.dumps(result))
finally:
    frappe.destroy()
