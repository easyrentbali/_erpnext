"""Native ORM import for the isolated ERPNext trial; never touches production."""
from collections import Counter, defaultdict
from decimal import Decimal, ROUND_HALF_UP
import json
import os
from pathlib import Path

import frappe

ROOT = Path("/home/frappe/frappe-bench/sites/.accounting-inputs")
SITE = "erpnext-trial.easyrentbali.com"
COMPANY = "Zahir Trial - PT EASY RENT BALI MOBILINDO"
SHA = "7891b475853bfba86dad22e4f4d45fe2707e5301de8a9d6e0febe50bd90c966a"


def money(value):
    return Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def source_id(kind, value):
    return "zahir:" + SHA + ":" + kind + ":" + str(value)


class ImportJob:
    def __init__(self):
        self.master = json.loads((ROOT / "masters.json").read_text())
        self.sales = json.loads((ROOT / "july-sales-native.json").read_text())["invoices"]
        self.others = json.loads((ROOT / "july-nonsales-native.json").read_text())["operations"]
        bundle = json.loads((ROOT / "july-exact-native-payments.json").read_text())
        self.events = {row["cash_operation_id"]: row for row in bundle["events"]}
        self.items = {row["source_id"]: row for row in self.master["items"]}
        if self.master["source_sha256"] != SHA or (len(self.sales), len(self.others)) != (783, 1738):
            raise ValueError("Source identity/count mismatch")
        if bundle["counts"] != {"events": 357, "allocations": 479}:
            raise ValueError("Exact source allocation inventory mismatch")
        self.path = ROOT / "erpnext-checkpoint.json"
        self.receipt = json.loads(self.path.read_text()) if self.path.exists() else {"source_sha256": SHA, "operations": {}}
        self.accounts, self.parties = {}, {}
        self.role_parties = {"Customer": {}, "Supplier": {}}

    def save(self):
        temp = self.path.with_suffix(".partial")
        temp.write_text(json.dumps(self.receipt, indent=2) + "\n")
        temp.chmod(0o600)
        temp.replace(self.path)

    def bootstrap(self,create_qa=True,company_abbr='ZTR'):
        from frappe.custom.doctype.custom_field.custom_field import create_custom_fields
        if not frappe.db.exists("Warehouse Type", "Transit"):
            from erpnext.setup.setup_wizard.operations.install_fixtures import install
            install("Indonesia")
        for name, kind in [("Zahir Selling", "selling"), ("Zahir Buying", "buying")]:
            if not frappe.db.exists("Price List", name):
                frappe.get_doc({"doctype": "Price List", "price_list_name": name, "currency": "IDR", "enabled": 1,
                    "selling": int(kind == "selling"), "buying": int(kind == "buying")}).insert()
        doctypes = ["Account", "Customer", "Supplier", "Contact", "Item", "Sales Invoice", "Purchase Invoice", "Journal Entry", "Payment Entry"]
        create_custom_fields({doctype: [{"fieldname": "custom_zahir_source_id", "label": "Zahir Source ID",
            "fieldtype": "Data", "read_only": 1, "unique": 1, "no_copy": 1, "hidden": 1}] for doctype in doctypes})
        if not frappe.db.exists("Fiscal Year", "2026"):
            frappe.get_doc({"doctype": "Fiscal Year", "year": "2026", "year_start_date": "2026-01-01", "year_end_date": "2026-12-31"}).insert()
        if not frappe.db.exists("Company", COMPANY):
            frappe.get_doc({"doctype": "Company", "company_name": COMPANY, "abbr": company_abbr, "country": "Indonesia", "default_currency": "IDR"}).insert()
        for label, abbr in ([("A", "QAA"), ("B", "QAB"), ("C", "QAC")] if create_qa else []):
            name = "QA Accounting " + label
            if not frappe.db.exists("Company", name):
                frappe.get_doc({"doctype": "Company", "company_name": name, "abbr": abbr, "country": "Indonesia", "default_currency": "IDR"}).insert()
        self.cost_center = frappe.get_cached_value("Company", COMPANY, "cost_center") or frappe.db.get_value("Cost Center", {"company": COMPANY, "is_group": 0})
        if not self.cost_center:
            raise ValueError("Company cost center missing")
        defaults = frappe.get_single("Global Defaults")
        defaults.update({"default_company": COMPANY, "default_currency": "IDR", "current_fiscal_year": "2026"})
        defaults.save()
        settings = frappe.get_single("System Settings")
        settings.update({"country": "Indonesia", "language": "en", "time_zone": "Asia/Makassar", "setup_complete": 1})
        settings.update({"float_precision": "9", "currency_precision": "2"})
        settings.save()
        from frappe.custom.doctype.property_setter.property_setter import make_property_setter
        for item_doctype in ["Sales Invoice Item", "Purchase Invoice Item"]:
            for field in ["rate", "base_rate", "price_list_rate", "base_price_list_rate"]:
                make_property_setter(item_doctype, field, "precision", "9", "Int", for_doctype=False)
        from frappe.desk.page.setup_wizard.setup_wizard import enable_setup_wizard_complete
        for application in frappe.get_installed_apps():
            enable_setup_wizard_complete(application)
        frappe.db.set_single_value("System Settings", "enable_telemetry", 0)
        bootstrap = globals().get("BOOTSTRAP", {})
        if bootstrap:
            from frappe.utils.password import update_password
            users = [(bootstrap["email"], "Finance", ["Accounts Manager", "Accounts User", "Stock User"])]
            if create_qa:users.append(("qa-finance-limited@team.easyrentbali.com", "QA Limited Finance", ["Accounts User"]))
            for email, name, roles in users:
                if not frappe.db.exists("User", email):
                    frappe.get_doc({"doctype": "User", "email": email, "first_name": name, "enabled": 1,
                        "send_welcome_email": 0, "user_type": "System User", "roles": [{"role": role} for role in roles]}).insert()
                    update_password(email, bootstrap["password"])
                frappe.defaults.set_user_default("Company", COMPANY if email == bootstrap["email"] else "QA Accounting A", user=email)
            for company in (["QA Accounting A", "QA Accounting C"] if create_qa else []):
                if not frappe.db.exists("User Permission", {"user": users[1][0], "allow": "Company", "for_value": company}):
                    frappe.get_doc({"doctype": "User Permission", "user": users[1][0], "allow": "Company", "for_value": company,
                        "apply_to_all_doctypes": 1}).insert()
        frappe.defaults.set_user_default("Company", COMPANY)
        frappe.db.commit()

    def masters(self):
        counts = Counter(row["name"] for row in self.master["accounts"])
        for row in self.master["accounts"]:
            key = source_id("account", row["code"])
            name = frappe.db.get_value("Account", {"custom_zahir_source_id": key})
            if not name:
                roots = frappe.get_all("Account", filters={"company": COMPANY, "root_type": row["root_type"], "is_group": 1,
                    "parent_account": ["is", "not set"]}, pluck="name")
                if len(roots) != 1:
                    raise ValueError("Ambiguous company chart root")
                account_name = row["name"] if counts[row["name"]] == 1 else row["name"] + " [" + row["code"] + "]"
                record = frappe.get_doc({"doctype": "Account", "account_name": account_name, "account_number": row["code"],
                    "parent_account": roots[0], "root_type": row["root_type"], "report_type": "Profit and Loss" if row["root_type"] in ["Income", "Expense"] else "Balance Sheet",
                    "account_type": row["account_type"], "company": COMPANY, "account_currency": "IDR", "is_group": 0,
                    "custom_zahir_source_id": key}).insert()
                name = record.name
            self.accounts[row["code"]] = name
        for doctype, field, label, parent in [("Customer Group", "customer_group_name", "Zahir Customers", "All Customer Groups"),
                ("Supplier Group", "supplier_group_name", "Zahir Suppliers", "All Supplier Groups")]:
            if not frappe.db.exists(doctype, label):
                frappe.get_doc({"doctype": doctype, field: label, "parent_" + doctype.lower().replace(" ", "_"): parent, "is_group": 0}).insert()
        for row in self.master["parties"]:
            doctype = "Customer" if row["role"] == "customer" else "Supplier" if row["role"] == "supplier" else "Contact"
            key = source_id("party", row["source_id"])
            name = frappe.db.get_value(doctype, {"custom_zahir_source_id": key})
            if not name:
                values = {"doctype": doctype, "custom_zahir_source_id": key}
                if doctype == "Customer":
                    values.update({"customer_name": row["erpnext_name"], "customer_type": "Company" if row["company_type"] == "company" else "Individual",
                        "customer_group": "Zahir Customers", "territory": "All Territories"})
                elif doctype == "Supplier":
                    values.update({"supplier_name": row["erpnext_name"], "supplier_group": "Zahir Suppliers",
                        "supplier_type": "Company" if row["company_type"] == "company" else "Individual"})
                else:
                    values.update({"first_name": row["name"]})
                record = frappe.get_doc(values).insert()
                name = record.name
            self.parties[row["source_id"]] = {"doctype": doctype, "name": name}
            if doctype in self.role_parties:
                self.role_parties[doctype][row["source_id"]] = name
        originals = {row["source_id"]: row for row in self.master["parties"]}
        needed = {(line["party_id"], "Customer" if line["party_type"] == "Receivable" else "Supplier")
                  for operation in self.others for line in operation["lines"] if line["party_type"]}
        for identifier, doctype in sorted(needed):
            if identifier in self.role_parties[doctype]:
                continue
            source = originals[identifier]
            key = source_id("party-" + doctype, identifier)
            name = frappe.db.get_value(doctype, {"custom_zahir_source_id": key})
            if not name:
                label = source["name"] + " [Zahir " + doctype + " " + identifier + "]"
                values = {"doctype": doctype, "custom_zahir_source_id": key}
                if doctype == "Customer":
                    values.update({"customer_name": label, "customer_type": "Company" if source["company_type"] == "company" else "Individual",
                        "customer_group": "Zahir Customers", "territory": "All Territories"})
                else:
                    values.update({"supplier_name": label, "supplier_group": "Zahir Suppliers",
                        "supplier_type": "Company" if source["company_type"] == "company" else "Individual"})
                name = frappe.get_doc(values).insert().name
            self.role_parties[doctype][identifier] = name
        for row in self.master["items"]:
            key = source_id("item", row["source_id"])
            if not frappe.db.exists("UOM", row["uom"]):
                frappe.get_doc({"doctype": "UOM", "uom_name": row["uom"], "must_be_whole_number": 0}).insert()
            if not frappe.db.exists("Item", {"custom_zahir_source_id": key}):
                if frappe.db.exists("Item", row["code"]):
                    raise ValueError("Unmapped existing item code")
                frappe.get_doc({"doctype": "Item", "item_code": row["code"], "item_name": row["name"],
                    "item_group": "All Item Groups", "stock_uom": row["uom"], "is_stock_item": int(row["stock"]),
                    "disabled": int(not row["active"]), "custom_zahir_source_id": key}).insert()
        types = {label: next((self.accounts[row["code"]] for row in self.master["accounts"] if row["account_type"] == label), None)
                 for label in ["Receivable", "Payable", "Cash", "Bank"]}
        company = frappe.get_doc("Company", COMPANY)
        company.update({"default_receivable_account": types["Receivable"], "default_payable_account": types["Payable"],
            "default_cash_account": types["Cash"], "default_bank_account": types["Bank"]})
        company.save()
        frappe.db.commit()
        self.receipt["masters"] = {"accounts": len(self.accounts), "parties": len(self.parties), "items": len(self.master["items"])}
        self.receipt["mapping"] = {"accounts": self.accounts, "parties": self.parties, "role_parties": self.role_parties, "company": COMPANY, "cost_center": self.cost_center}
        self.save()

    def expected(self, row):
        result = defaultdict(lambda: [Decimal(0), Decimal(0)])
        for line in row.get("expected_lines", row.get("lines")):
            result[line["account_code"]][0] += money(line["debit"])
            result[line["account_code"]][1] += money(line["credit"])
        return {code: tuple(values) for code, values in result.items()}

    def check(self, document, row):
        if document.docstatus != 1:
            raise ValueError("Expected submitted native document")
        entries = frappe.get_all("GL Entry", filters={"voucher_type": document.doctype, "voucher_no": document.name, "is_cancelled": 0},
            fields=["account", "debit", "credit", "company", "posting_date"])
        reverse = {name: code for code, name in self.accounts.items()}
        actual = defaultdict(lambda: [Decimal(0), Decimal(0)])
        for entry in entries:
            if entry.company != COMPANY or str(entry.posting_date) != row["date"][:10] or entry.account not in reverse:
                diagnostic = ROOT / "last-gl-mismatch.private.json"
                diagnostic.write_text(json.dumps({"operation": row["operation_id"], "doctype": document.doctype, "name": document.name,
                    "entries": [dict(value) for value in entries], "expected": {code: list(map(str, values)) for code, values in self.expected(row).items()}}, default=str, indent=2))
                diagnostic.chmod(0o600)
                raise ValueError("Unexpected native GL identity/date/account")
            actual[reverse[entry.account]][0] += money(entry.debit)
            actual[reverse[entry.account]][1] += money(entry.credit)
        if {code: tuple(values) for code, values in actual.items()} != self.expected(row):
            raise ValueError("Native account debit/credit differs from source")

    def existing(self, doctype, operation):
        names = frappe.get_all(doctype, filters={"custom_zahir_source_id": operation}, pluck="name", limit_page_length=2)
        if len(names) > 1:
            raise ValueError("Duplicate target source operation")
        return frappe.get_doc(doctype, names[0]) if names else None

    def commit(self, document, row):
        if document.docstatus == 0:
            document.submit()
        self.check(document, row)
        frappe.db.commit()
        self.receipt["operations"][row["operation_id"]] = {"doctype": document.doctype, "name": document.name}
        self.save()

    def invoice(self, row, purchase=False):
        doctype = "Purchase Invoice" if purchase else "Sales Invoice"
        document = self.existing(doctype, row["operation_id"])
        if document:
            return self.commit(document, row)
        party = self.parties[row["document_party_id"] if purchase else row["party_id"]]
        items = []
        for line in row["items"] if purchase else row["lines"]:
            description = line["description"] or self.items[line.get("source_item_id", line.get("item_source_id"))]["name"]
            item = {"item_name": description, "description": line["description"] or description, "qty": float(line["quantity"]),
                "rate": float(line["rate"]), "uom": line.get("uom", "Nos"), "stock_uom": line.get("uom", "Nos"),
                "conversion_factor": 1, "cost_center": self.cost_center,
                "expense_account" if purchase else "income_account": self.accounts[line["account_code"]]}
            items.append(item)
        values = {"doctype": doctype, "company": COMPANY, "supplier" if purchase else "customer": party["name"],
            "posting_date": row["date"][:10], "set_posting_time": 1, "posting_time": "00:00:00",
            "due_date": row.get("due_date", row["date"])[:10], "currency": "IDR", "conversion_rate": 1,
            "buying_price_list" if purchase else "selling_price_list": "Zahir Buying" if purchase else "Zahir Selling",
            "price_list_currency": "IDR", "plc_conversion_rate": 1,
            "items": items, "update_stock": 0, "taxes": [], "custom_zahir_source_id": row["operation_id"],
            "credit_to" if purchase else "debit_to": self.accounts[row["payable_account_code"] if purchase else row["receivable_account"]],
            "remarks": "Zahir source " + str(row.get("number", row.get("source_number")) or "")}
        if purchase:
            values.update({"bill_no": row.get("source_number") or row["operation_id"], "bill_date": row["date"][:10]})
        document = frappe.get_doc(values).insert()
        self.commit(document, row)

    def journal(self, row):
        document = self.existing("Journal Entry", row["operation_id"])
        if not document:
            lines = []
            for line in row["lines"]:
                values = {"account": self.accounts[line["account_code"]], "debit_in_account_currency": float(line["debit"]),
                    "credit_in_account_currency": float(line["credit"]), "exchange_rate": 1, "cost_center": self.cost_center}
                if line["party_type"]:
                    role = "Customer" if line["party_type"] == "Receivable" else "Supplier"
                    values.update({"party_type": role, "party": self.role_parties[role][line["party_id"]]})
                lines.append(values)
            document = frappe.get_doc({"doctype": "Journal Entry", "company": COMPANY, "posting_date": row["date"][:10],
                "voucher_type": "Journal Entry", "user_remark": row["description"] or row["source_number"] or row["operation_id"],
                "accounts": lines, "custom_zahir_source_id": row["operation_id"]}).insert()
        self.commit(document, row)

    def payment(self, row, event):
        document = self.existing("Payment Entry", row["operation_id"])
        if not document:
            if self.existing("Journal Entry", row["operation_id"]):
                raise ValueError("Source cash already posted as journal; refuse duplicate")
            inbound = event["source_group"] == "CR"
            references = []
            for pair in event["pairs"]:
                target = self.receipt["operations"].get(pair["invoice_operation_id"])
                if not target:
                    raise ValueError("Referenced source invoice missing")
                references.append({"reference_doctype": target["doctype"], "reference_name": target["name"], "allocated_amount": float(pair["amount"])})
            role = "Customer" if inbound else "Supplier"
            party_name = self.role_parties[role][event["party_id"]]
            bank, control = self.accounts[event["bank_account"]], self.accounts[event["control_account"]]
            document = frappe.get_doc({"doctype": "Payment Entry", "company": COMPANY, "payment_type": "Receive" if inbound else "Pay",
                "posting_date": event["date"][:10], "party_type": role, "party": party_name,
                "paid_from": control if inbound else bank, "paid_to": bank if inbound else control,
                "paid_amount": float(event["amount"]), "received_amount": float(event["amount"]),
                "source_exchange_rate": 1, "target_exchange_rate": 1, "reference_no": row["source_number"] or row["operation_id"],
                "reference_date": event["date"][:10], "references": references,
                "custom_zahir_source_id": row["operation_id"]}).insert()
        self.commit(document, row)

    def verify_allocations(self):
        allocations = defaultdict(Decimal)
        for event in self.events.values():
            document = self.existing("Payment Entry", event["cash_operation_id"])
            actual = {(ref.reference_doctype, ref.reference_name): money(ref.allocated_amount) for ref in document.references}
            expected = {}
            for pair in event["pairs"]:
                invoice = self.receipt["operations"][pair["invoice_operation_id"]]
                expected[(invoice["doctype"], invoice["name"])] = money(pair["amount"])
                allocations[pair["invoice_operation_id"]] += money(pair["amount"])
            if actual != expected:
                raise ValueError("Native payment references differ from source")
        originals = {row["operation_id"]: row for row in self.sales + self.others}
        counts = Counter()
        for operation, allocated in allocations.items():
            target = self.receipt["operations"][operation]
            invoice = frappe.get_doc(target["doctype"], target["name"])
            expected = money(originals[operation]["total"]) - allocated
            if money(invoice.outstanding_amount) != expected or expected < 0:
                raise ValueError("Invoice outstanding differs from exact source allocations")
            counts["paid" if expected == 0 else "partial"] += 1
        if dict(counts) != {"paid": 179, "partial": 250}:
            raise ValueError("Paid/partial reference population differs")
        self.receipt["settlements"] = {"events": 357, "allocations": 479, **counts}
        self.save()

    def run(self):
        self.bootstrap()
        self.masters()
        if os.environ.get("ACCOUNTING_JOB_MODE") == "masters":
            return
        for row in self.sales:
            self.invoice(row)
        for row in self.others:
            if row["document_kind"] == "purchase_bill": self.invoice(row, purchase=True)
        for row in self.others:
            if row["document_kind"] == "purchase_bill": continue
            event = self.events.get(row["operation_id"])
            self.payment(row, event) if event else self.journal(row)
        self.verify_allocations()
        if len(self.receipt["operations"]) != 2521:
            raise ValueError("Source operation coverage incomplete")
        for row in self.master["accounts"]:
            if not row["active"]: frappe.db.set_value("Account", self.accounts[row["code"]], "disabled", 1)
        for row in self.master["parties"]:
            target = self.parties[row["source_id"]]
            if not row["active"] and target["doctype"] in ["Customer", "Supplier"]:
                frappe.db.set_value(target["doctype"], target["name"], "disabled", 1)
        frappe.db.commit()
        self.receipt["verified_operation_count"] = 2521
        self.save()


def main():
    frappe.init(site=SITE, sites_path="/home/frappe/frappe-bench/sites")
    frappe.connect()
    frappe.set_user("Administrator")
    try:
        job = ImportJob()
        job.run()
        print("ACCOUNTING_IMPORT_RECEIPT=" + json.dumps({key: value for key, value in job.receipt.items() if key not in ["operations", "mapping"]}))
    finally:
        frappe.db.rollback()
        frappe.destroy()


if __name__=='__main__':main()
