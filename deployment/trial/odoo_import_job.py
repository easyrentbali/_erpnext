"""Executed by Odoo shell against the isolated accounting_trial database only.

Inputs and checkpoints stay in the container's private import directory. Native
ORM operations retain source identities; every posted move is checked before a
transaction is committed. Source cash operations selected as payments are never
also imported as journal entries.
"""
from collections import defaultdict, Counter
from decimal import Decimal, ROUND_HALF_UP
import hashlib
import json
import os
from pathlib import Path

ROOT = Path("/var/lib/odoo/.accounting-inputs")
SHA = "7891b475853bfba86dad22e4f4d45fe2707e5301de8a9d6e0febe50bd90c966a"


def money(value):
    return Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


class ImportJob:
    def __init__(self, environment):
        if environment.cr.dbname != "accounting_trial":
            raise ValueError("Unexpected physical target database")
        self.env = environment(context={**environment.context, "allowed_company_ids": [1],
            "tracking_disable": True, "mail_notrack": True, "mail_create_nolog": True})
        self.company = self.env["res.company"].browse(1)
        if self.company.name != "Zahir Trial - PT EASY RENT BALI MOBILINDO":
            raise ValueError("Unexpected company identity")
        self.masters = json.loads((ROOT / "masters.json").read_text())
        self.sales = json.loads((ROOT / "july-sales-native.json").read_text())["invoices"]
        self.others = json.loads((ROOT / "july-nonsales-native.json").read_text())["operations"]
        self.payment_bundle = json.loads((ROOT / "july-exact-native-payments.json").read_text())
        self.events = {row["cash_operation_id"]: row for row in self.payment_bundle["events"]}
        if self.masters["source_sha256"] != SHA or len(self.sales) != 783 or len(self.others) != 1738:
            raise ValueError("Source identity/population mismatch")
        if self.payment_bundle["counts"] != {"events": 357, "allocations": 479}:
            raise ValueError("Exact allocation inventory mismatch")
        self.checkpoint = ROOT / "odoo-checkpoint.json"
        self.receipt = json.loads(self.checkpoint.read_text()) if self.checkpoint.exists() else {"source_sha256": SHA, "operations": {}}
        self.accounts, self.parties, self.journals = {}, {}, {}

    def save(self):
        temporary = self.checkpoint.with_suffix(".partial")
        temporary.write_text(json.dumps(self.receipt, indent=2) + "\n")
        temporary.chmod(0o600)
        temporary.replace(self.checkpoint)

    def xmlname(self, kind, key):
        return "z" + SHA[:12] + "_" + kind + "_" + hashlib.sha256(str(key).encode()).hexdigest()[:24]

    def lookup(self, kind, key):
        return self.env.ref("zahir_trial." + self.xmlname(kind, key), raise_if_not_found=False)

    def remember(self, kind, key, record):
        existing = self.lookup(kind, key)
        if existing:
            if existing._name != record._name or existing.id != record.id:
                raise ValueError("Source mapping identity differs")
            return
        self.env["ir.model.data"].create({"module": "zahir_trial", "name": self.xmlname(kind, key),
            "model": record._name, "res_id": record.id, "noupdate": True})

    def company_domain(self, model):
        return [("company_ids", "in", [1])] if "company_ids" in self.env[model]._fields else [("company_id", "=", 1)]

    def bootstrap_masters(self):
        for row in self.masters["accounts"]:
            record = self.lookup("account", row["code"])
            if not record:
                existing = self.env["account.account"].with_context(active_test=False).search(self.company_domain("account.account") + [("code", "=", row["code"])])
                if existing:
                    raise ValueError("Unmapped existing chart code requires review")
                values = {"code": row["code"], "name": row["name"], "account_type": row["odoo_type"],
                          "reconcile": row["account_type"] in ["Receivable", "Payable"]}
                values.update({"company_ids": [(6, 0, [1])]} if "company_ids" in self.env["account.account"]._fields else {"company_id": 1})
                record = self.env["account.account"].create(values)
                self.remember("account", row["code"], record)
            if record.code != row["code"] or record.name != row["name"]:
                raise ValueError("Source chart readback mismatch")
            self.accounts[row["code"]] = record
        for row in self.masters["parties"]:
            record = self.lookup("party", row["source_id"])
            if not record:
                record = self.env["res.partner"].create({"name": row["name"], "ref": row["external_id"],
                    "company_id": 1, "customer_rank": int(row["role"] == "customer"),
                    "supplier_rank": int(row["role"] == "supplier")})
                self.remember("party", row["source_id"], record)
            self.parties[row["source_id"]] = record
        for row in self.masters["items"]:
            record = self.lookup("item", row["source_id"])
            if not record:
                record = self.env["product.template"].create({"name": row["name"], "default_code": row["code"],
                    "type": "consu" if row["stock"] else "service", "active": row["active"], "company_id": 1})
                self.remember("item", row["source_id"], record)
        for kind, label, code in [("sale", "Zahir Trial Sales", "ZSL"), ("purchase", "Zahir Trial Purchases", "ZPU"), ("general", "Zahir Trial Journal", "ZGJ")]:
            journal = self.lookup("journal", kind)
            if not journal:
                journal = self.env["account.journal"].create({"name": label, "code": code, "type": kind, "company_id": 1})
                self.remember("journal", kind, journal)
            self.journals[kind] = journal
        self.env.cr.commit()
        self.receipt["masters"] = {"accounts": len(self.accounts), "parties": len(self.parties), "items": len(self.masters["items"])}
        self.save()

    def expected(self, row):
        source = row.get("expected_lines", row.get("lines"))
        result = defaultdict(lambda: [Decimal(0), Decimal(0)])
        for line in source:
            values = result[line["account_code"]]
            values[0] += money(line["debit"])
            values[1] += money(line["credit"])
        return {key: tuple(value) for key, value in result.items()}

    def check_move(self, move, row):
        actual = defaultdict(lambda: [Decimal(0), Decimal(0)])
        reverse = {record.id: code for code, record in self.accounts.items()}
        for line in move.line_ids:
            if not line.account_id:
                continue
            code = reverse.get(line.account_id.id)
            if not code:
                raise ValueError("Native move introduced an unmapped account")
            actual[code][0] += money(line.debit)
            actual[code][1] += money(line.credit)
        if {key: tuple(value) for key, value in actual.items()} != self.expected(row):
            raise ValueError("Native account debit/credit differs from source")
        if move.company_id.id != 1 or str(move.date) != row["date"][:10]:
            raise ValueError("Native company/date differs from source")

    def get_move(self, operation):
        records = self.env["account.move"].search([("company_id", "=", 1), ("ref", "=", operation)])
        if len(records) > 1:
            raise ValueError("Duplicate target source operation")
        return records

    def commit_move(self, move, row, kind):
        self.check_move(move, row)
        if move.state == "draft":
            move.action_post()
        if move.state != "posted":
            raise ValueError("Expected a posted native move")
        self.check_move(move, row)
        self.env.cr.commit()
        self.receipt["operations"][row["operation_id"]] = {"move_id": move.id, "kind": kind, "state": move.state}
        self.save()

    def invoice(self, row, purchase=False):
        move = self.get_move(row["operation_id"])
        if move:
            return self.commit_move(move, row, "purchase_bill" if purchase else "sales_invoice")
        party = self.parties[row["document_party_id"] if purchase else row["party_id"]]
        account_code = row["payable_account_code"] if purchase else row["receivable_account"]
        party.write({"property_account_payable_id" if purchase else "property_account_receivable_id": self.accounts[account_code].id})
        items = row["items"] if purchase else row["lines"]
        source_items = {item["source_id"]: item for item in self.masters["items"]}
        lines = [(0, 0, {"name": item["description"] or source_items[item.get("source_item_id", item.get("item_source_id"))]["name"], "account_id": self.accounts[item["account_code"]].id,
            "quantity": float(item["quantity"]), "price_unit": float(item["rate"]), "tax_ids": [(6, 0, [])]}) for item in items]
        values = {"move_type": "in_invoice" if purchase else "out_invoice", "company_id": 1,
            "journal_id": self.journals["purchase" if purchase else "sale"].id, "currency_id": self.company.currency_id.id,
            "partner_id": party.id, "date": row["date"][:10], "invoice_date": row["date"][:10],
            "invoice_date_due": row.get("due_date", row["date"])[:10], "invoice_payment_term_id": False,
            "ref": row["operation_id"], "invoice_origin": str(row.get("number", row.get("source_number")) or ""),
            "invoice_line_ids": lines}
        move = self.env["account.move"].create(values)
        self.commit_move(move, row, "purchase_bill" if purchase else "sales_invoice")

    def journal(self, row):
        move = self.get_move(row["operation_id"])
        if not move:
            lines = []
            for line in row["lines"]:
                values = {"account_id": self.accounts[line["account_code"]].id, "name": row["description"] or row["source_number"] or row["operation_id"],
                    "debit": float(line["debit"]), "credit": float(line["credit"])}
                if line["party_id"]:
                    values["partner_id"] = self.parties[line["party_id"]].id
                lines.append((0, 0, values))
            move = self.env["account.move"].create({"move_type": "entry", "company_id": 1,
                "journal_id": self.journals["general"].id, "date": row["date"][:10],
                "ref": row["operation_id"], "line_ids": lines})
        self.commit_move(move, row, "journal")

    def native_payment(self, row, event):
        payment = self.lookup("payment", row["operation_id"])
        if not payment:
            if self.get_move(row["operation_id"]):
                raise ValueError("Source payment already has a journal; refuse duplicate accounting")
            account = self.accounts[event["bank_account"]]
            journal = self.lookup("bank_journal", event["bank_account"])
            if not journal:
                journal = self.env["account.journal"].create({"name": "Zahir " + account.name, "code": "Z" + str(account.id),
                    "type": "bank", "company_id": 1, "default_account_id": account.id})
                self.remember("bank_journal", event["bank_account"], journal)
            inbound = event["source_group"] == "CR"
            methods = journal.inbound_payment_method_line_ids if inbound else journal.outbound_payment_method_line_ids
            method = methods.filtered(lambda record: record.payment_method_id.code == "manual")[:1]
            if not method:
                method_id = self.env.ref("account.account_payment_method_manual_in" if inbound else "account.account_payment_method_manual_out")
                method = self.env["account.payment.method.line"].create({"name": "Manual", "journal_id": journal.id, "payment_method_id": method_id.id})
            method.payment_account_id = account
            partner = self.parties[event["party_id"]]
            partner.write({"property_account_receivable_id" if inbound else "property_account_payable_id": self.accounts[event["control_account"]].id})
            values = {"company_id": 1, "journal_id": journal.id, "payment_type": "inbound" if inbound else "outbound",
                "partner_type": "customer" if inbound else "supplier", "partner_id": partner.id,
                "amount": float(event["amount"]), "date": event["date"][:10], "currency_id": self.company.currency_id.id,
                "payment_method_line_id": method.id}
            if "memo" in self.env["account.payment"]._fields:
                values["memo"] = row["source_number"] or row["operation_id"]
            payment = self.env["account.payment"].create(values)
            self.remember("payment", row["operation_id"], payment)
            self.env.cr.commit()
        if payment.state == "draft":
            payment.action_post()
        if not payment.move_id:
            raise ValueError("Native payment did not create its accounting move")
        payment.move_id.ref = row["operation_id"]
        self.commit_move(payment.move_id, row, "native_payment")
        self.receipt["operations"][row["operation_id"]]["payment_id"] = payment.id
        self.save()

    def reconcile(self):
        for event in self.events.values():
            payment = self.lookup("payment", event["cash_operation_id"])
            if not payment or not payment.move_id:
                raise ValueError("Native payment missing before exact reconciliation")
            control = self.accounts[event["control_account"]]
            payment_lines = payment.move_id.line_ids.filtered(lambda line: line.account_id == control)
            if len(payment_lines) != 1:
                raise ValueError("Ambiguous payment control line")
            for pair in event["pairs"]:
                invoice = self.get_move(pair["invoice_operation_id"])
                invoice_lines = invoice.line_ids.filtered(lambda line: line.account_id == control)
                if len(invoice_lines) != 1:
                    raise ValueError("Ambiguous invoice control line")
                left, right = invoice_lines, payment_lines
                debit_line = left if left.balance > 0 else right
                credit_line = right if left.balance > 0 else left
                partials = self.env["account.partial.reconcile"].search([("debit_move_id", "=", debit_line.id), ("credit_move_id", "=", credit_line.id)])
                existing = sum((money(partial.amount) for partial in partials), Decimal(0))
                expected = money(pair["amount"])
                if existing not in [Decimal(0), expected]:
                    raise ValueError("Unexpected prior partial allocation")
                if not existing:
                    self.env["account.partial.reconcile"].create({"debit_move_id": debit_line.id, "credit_move_id": credit_line.id,
                        "amount": float(expected), "debit_amount_currency": float(expected), "credit_amount_currency": float(expected)})
            self.env.cr.commit()
        allocated = defaultdict(Decimal)
        for event in self.events.values():
            for pair in event["pairs"]:
                allocated[pair["invoice_operation_id"]] += money(pair["amount"])
        originals = {row["operation_id"]: row for row in self.sales + self.others}
        counts = Counter()
        for operation, amount in allocated.items():
            invoice = self.get_move(operation)
            expected = money(originals[operation]["total"]) - amount
            if money(invoice.amount_residual) != expected or expected < 0:
                raise ValueError("Invoice residual differs from exact source allocations")
            counts["paid" if expected == 0 else "partial"] += 1
        if dict(counts) != {"paid": 179, "partial": 250}:
            raise ValueError("Paid/partial reference population differs")
        self.receipt["settlements"] = {"events": len(self.events), "allocations": sum(len(row["pairs"]) for row in self.events.values()), **counts}
        self.save()

    def run(self):
        self.bootstrap_masters()
        mode = os.environ.get("ACCOUNTING_JOB_MODE", "all")
        if mode == "masters":
            return
        for row in self.sales:
            self.invoice(row)
        for row in self.others:
            if row["document_kind"] == "purchase_bill":
                self.invoice(row, purchase=True)
        for row in self.others:
            if row["document_kind"] == "purchase_bill":
                continue
            event = self.events.get(row["operation_id"])
            if event:
                self.native_payment(row, event)
            else:
                self.journal(row)
        self.reconcile()
        if len(self.receipt["operations"]) != 2521:
            raise ValueError("Source operation coverage incomplete")
        self.receipt["verified_operation_count"] = len(self.receipt["operations"])
        self.save()


if 'env' in globals():
    job = ImportJob(env)
    job.run()
    print("ACCOUNTING_IMPORT_RECEIPT=" + json.dumps({key: value for key, value in job.receipt.items() if key != "operations"}))
