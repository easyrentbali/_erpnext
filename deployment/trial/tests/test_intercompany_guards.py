"""Financial guard regressions independent of application database setup."""
import importlib.util
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

PATH = Path(__file__).resolve().parents[1] / 'erpnext-app/easyrent_multicompany/intercompany.py'


class IntercompanyGuards(unittest.TestCase):
    def setUp(self):
        self.frappe = SimpleNamespace(throw=Mock(side_effect=ValueError), db=Mock(), get_all=Mock(return_value=[]))
        spec = importlib.util.spec_from_file_location('ic_guard_under_test', PATH)
        self.module = importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules, frappe=self.frappe):spec.loader.exec_module(self.module)

    def test_internal_context_resets_even_on_failure(self):
        self.assertFalse(self.module._internal.get())
        with self.assertRaises(RuntimeError):
            with self.module.internal_update():
                self.assertTrue(self.module._internal.get())
                raise RuntimeError('native insert failed')
        self.assertFalse(self.module._internal.get())

    def test_unconfigured_source_never_creates_counterpart(self):
        doc = SimpleNamespace(company='B',customer='A')
        self.assertIsNone(self.module.create_counterpart(doc))
        self.frappe.db.sql.assert_not_called()

    def test_ambiguous_configuration_fails_closed(self):
        self.frappe.get_all.return_value=['first','second']
        with self.assertRaises(ValueError):self.module.source_rule(SimpleNamespace(company='B',customer='A'))

    def test_unsupported_invoices_fail_before_mapping(self):
        valid = dict(is_return=False,grand_total=100,update_stock=False,currency='IDR',company='B',total_taxes_and_charges=0,taxes=[])
        self.frappe.db.get_value.return_value='IDR'
        rule=SimpleNamespace(target_company='A')
        self.module.supported_source(SimpleNamespace(**valid),rule)
        for override in [dict(is_return=True),dict(grand_total=0),dict(update_stock=True),dict(currency='USD'),dict(total_taxes_and_charges=11),dict(taxes=[SimpleNamespace(tax_amount=11)])]:
            with self.subTest(override=override),self.assertRaises(ValueError):
                self.module.supported_source(SimpleNamespace(**{**valid,**override}),rule)

    def test_client_cannot_forge_automatic_links(self):
        doc=SimpleNamespace(doctype='Purchase Invoice',is_new=lambda:True,get=lambda f:'forged-source')
        with self.assertRaises(ValueError):self.module.protect_links(doc)
        with self.module.internal_update():self.module.protect_links(doc)

    def test_source_cancellation_requires_counterpart_first(self):
        for status in [0,1]:
            self.frappe.db.get_value.side_effect=['target-bill',status]
            with self.assertRaises(ValueError):self.module.before_source_cancel(SimpleNamespace(name='source'))
        self.frappe.db.get_value.side_effect=['target-bill',2]
        self.module.before_source_cancel(SimpleNamespace(name='source'))

    def test_target_refund_cannot_post_one_sided(self):
        self.frappe.db.get_value.return_value='source'
        with self.assertRaises(ValueError):self.module.validate_target(SimpleNamespace(is_return=True,return_against='generated-bill'))

    def test_pair_configuration_rejects_wrong_parties_currency_and_used_rule_retargeting(self):
        def scenario(kind):
            customer=SimpleNamespace(is_internal_customer=True,represents_company='A',companies=[SimpleNamespace(company='B')])
            supplier=SimpleNamespace(is_internal_supplier=True,represents_company='B',companies=[SimpleNamespace(company='A')])
            company=SimpleNamespace(check_permission=Mock())
            self.frappe.get_doc=Mock(side_effect=lambda dt,name:customer if dt=='Customer' else supplier if dt=='Supplier' else company)
            self.frappe.db.get_value.side_effect=lambda dt,name,field=None:('USD' if kind=='currency' and name=='A' else 'IDR') if dt=='Company' else ('other-rule' if kind=='duplicate' else None)
            self.frappe.db.exists.return_value=kind=='retarget'
            doc=SimpleNamespace(name='rule',source_company='B',target_company='A',customer='customer',supplier='supplier',enabled=True,
                is_new=lambda:False,has_value_changed=lambda field:kind=='retarget')
            if kind=='same':doc.target_company='B'
            if kind=='customer':customer.represents_company='wrong'
            if kind=='supplier':supplier.is_internal_supplier=False
            if kind=='allowed':supplier.companies=[]
            return doc
        self.module.validate_rule(scenario('valid'))
        for kind in ['same','currency','customer','supplier','allowed','duplicate','retarget']:
            with self.subTest(kind=kind),self.assertRaises(ValueError):self.module.validate_rule(scenario(kind))


if __name__=='__main__':unittest.main()
