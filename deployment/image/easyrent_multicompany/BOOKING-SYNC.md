# Booking draft connector

The maintained API is `easyrent_multicompany.booking_sync`: `companies`, `readback` and `create_draft`, all authenticated POST methods. Expected site: `full-gdb-20261218`; physical database: `accounting_full_gdb_20261218`. Original-trial requests fail closed. The ERP server retains Frappe token credentials and intersects explicit ERP actor/company grants with native Company user permissions.

Setup runs only through the native migration lifecycle, under `booking_sync_install.setup`; handlers never create schema. It adds company admission, source mapping and immutable operation DocTypes plus source-reference fields. The bot receives native accounting permissions and read-only Price List permission, with no System Manager role. Used mappings cannot be retargeted. Sync evidence cannot be changed or removed through ordinary document APIs.

One HTTP transaction serializes a company operation, checks immutable source scope, native permissions, mappings and existing imports, then creates a draft and its operation ledger. Retries read back by operation key first. Existing posted financial records are never overwritten, cancelled or recreated. GDB reuse requires the retained source checksum/operation checkpoint and explicit native document selection, not a displayed invoice number match.

Current qualification covers base-currency, explicitly reviewed untaxed invoices, separate native bank payment drafts, credit notes and deposit liability journals. Other tax/FX mappings remain explicit review gates. Credit notes do not prove cash refunds. Payment allocations and posting remain separate native Finance steps; neither a manual paid flag nor a bank-check status creates them. Deposit releases retain their posted original and reserve earlier releases to prevent over-release.

The `ERB Sync Bot` role is denied submission even when standard accounting roles grant it. Native Administrator remains a Finance identity: Frappe resolves all roles for that account, so a simple role-membership test would incorrectly block it. The existing Finance/company controls and private archive permissions remain in force.

Native test source is `deployment/production/tests/booking_sync_native.py`. It requires its named offline restored database host, starts no HTTP server and rolls back labelled financial fixtures. These tests do not establish hosted token authentication, production-source lineage or live Finance acceptance. Preserve paused recurring schedulers and muted email during installation and user-triggered operations.
