"""Independent native/source ledger and allocation readback; emits only aggregates."""
from collections import defaultdict, Counter
from decimal import Decimal, ROUND_HALF_UP
import json
from pathlib import Path
import frappe

ROOT = Path("/home/frappe/frappe-bench/sites/.accounting-inputs")


def money(value):
    return Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


frappe.init(site="erpnext-trial.easyrentbali.com", sites_path="/home/frappe/frappe-bench/sites")
frappe.connect()
frappe.set_user("Administrator")
try:
    mapping = json.loads((ROOT / "erpnext-checkpoint.json").read_text())
    pilot = json.loads((ROOT / "july-pilot.json").read_text())
    accounts = mapping["mapping"]["accounts"]
    reverse = {value: key for key, value in accounts.items()}
    expected = defaultdict(lambda: [Decimal(0), Decimal(0)])
    expected_operations = {}
    for operation in pilot["journals"]:
        totals = defaultdict(lambda: [Decimal(0), Decimal(0)])
        for line in operation["lines"]:
            debit, credit = money(line["financial"]["DEBIT"]), money(line["financial"]["KREDIT"])
            totals[line["account_code"]][0] += debit
            totals[line["account_code"]][1] += credit
            expected[line["account_code"]][0] += debit
            expected[line["account_code"]][1] += credit
        expected_operations[operation["operation_id"]] = {code: tuple(value) for code, value in totals.items()}
    if set(expected_operations) != set(mapping["operations"]):
        raise ValueError("Source-operation coverage mismatch")
    voucher_map = {(value["doctype"], value["name"]): key for key, value in mapping["operations"].items()}
    actual, native_operations = defaultdict(lambda: [Decimal(0), Decimal(0)]), defaultdict(lambda: defaultdict(lambda: [Decimal(0), Decimal(0)]))
    entries = frappe.get_all("GL Entry", filters={"company": mapping["mapping"]["company"], "is_cancelled": 0,
        "posting_date": ["between", ["2026-07-01", "2026-07-31"]]},
        fields=["account", "debit", "credit", "voucher_type", "voucher_no", "party_type", "party", "posting_date"], limit_page_length=20000)
    for entry in entries:
        code = reverse.get(entry.account)
        operation = voucher_map.get((entry.voucher_type, entry.voucher_no))
        if code is None or operation is None:
            raise ValueError("Unexpected account/voucher in isolated source company")
        for target in [actual[code], native_operations[operation][code]]:
            target[0] += money(entry.debit)
            target[1] += money(entry.credit)
    if {code: tuple(values) for code, values in actual.items()} != {code: tuple(values) for code, values in expected.items()}:
        raise ValueError("Independent account movement totals differ")
    for operation, wanted in expected_operations.items():
        if {code: tuple(values) for code, values in native_operations[operation].items()} != wanted:
            raise ValueError("Independent per-operation ledger differs")
    payments = json.loads((ROOT / "july-exact-native-payments.json").read_text())
    allocations, allocation_count = defaultdict(Decimal), 0
    for event in payments["events"]:
        target = mapping["operations"][event["cash_operation_id"]]
        if target["doctype"] != "Payment Entry":
            raise ValueError("Expected a native payment document")
        document = frappe.get_doc(target["doctype"], target["name"])
        expected_refs = {}
        for pair in event["pairs"]:
            invoice = mapping["operations"][pair["invoice_operation_id"]]
            expected_refs[(invoice["doctype"], invoice["name"])] = money(pair["amount"])
            allocations[pair["invoice_operation_id"]] += money(pair["amount"])
            allocation_count += 1
        if {(ref.reference_doctype, ref.reference_name): money(ref.allocated_amount) for ref in document.references} != expected_refs:
            raise ValueError("Independent allocation references differ")
    originals = {row["operation_id"]: row for row in json.loads((ROOT / "july-sales-native.json").read_text())["invoices"] +
                 json.loads((ROOT / "july-nonsales-native.json").read_text())["operations"]}
    status = Counter()
    for operation, allocated in allocations.items():
        target = mapping["operations"][operation]
        invoice = frappe.get_doc(target["doctype"], target["name"])
        expected_balance = money(originals[operation]["total"]) - allocated
        if money(invoice.outstanding_amount) != expected_balance:
            raise ValueError("Independent invoice balance differs")
        status["paid" if expected_balance == 0 else "partial"] += 1
    if dict(status) != {"paid": 179, "partial": 250} or allocation_count != 479:
        raise ValueError("Allocation status counts differ")
    receipt = {"source_sha256": pilot["source_sha256"], "verified_operations": len(expected_operations), "native_gl_lines": len(entries),
        "account_totals_match": True, "per_operation_totals_match": True, "source_accounts_with_movements": len(expected),
        "native_document_types": dict(Counter(value["doctype"] for value in mapping["operations"].values())),
        "allocation_count": allocation_count, "invoice_balances": dict(status),
        "debit": str(sum((value[0] for value in actual.values()), Decimal(0))),
        "credit": str(sum((value[1] for value in actual.values()), Decimal(0))), "historical_openings_certified": False}
    path = ROOT / "independent-ledger-readback.json"
    path.write_text(json.dumps(receipt, indent=2) + "\n")
    path.chmod(0o600)
    print("INDEPENDENT_LEDGER=" + json.dumps(receipt))
finally:
    frappe.db.rollback()
    frappe.destroy()
