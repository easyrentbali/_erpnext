# Easy Rent accounting on Zeabur OSS

Approved deployment of the retained ERPNext 16.62.0 and Odoo 19 Community images
with original and full GDB datasets. No import or business posting is replayed.

## Guarded operations

`access.py` pins the API server and cluster UID. Mutations are restricted to
`accounting-erpnext`, `accounting-odoo`, the dedicated retained StorageClass and
the restricted accounting certificate issuer. Credentials are data-only private
inputs under `~/.local/state/accounting-trial/zeabur-production/`, never source.

Run the scripts from this checkout using Python 3. Recovery copies are distinct
from the stopped local application volumes. `dump_copies.py` produces fresh
logical backups and scratch-restores every database. `provision.py prepare`
creates private storage/database staging. `provision.py restore` retains exact
operation checkpoints and refuses to overwrite uncertain nonempty databases.
After a disconnect, `readback.py` compares every table and can adopt a matching
checkpoint using `--adopt-exact`. It never reruns a financial import.

`configure_destination.py` changes only destination connection settings, native
DB grants, host URLs and outgoing-email/cron controls. `verify_files.py` verifies
all retained regular files and symlinks; three ERP destination configuration
files are explicit exceptions. `admission.py` checks current CPU reservations
and both actual/reserved memory before application startup. A failure requires
review; do not evict unrelated workloads or buy capacity automatically.

## Dataset selection

Full GDB is the default. Both applications expose `/original-trial` and
`/full-data`. ERP uses a durable HttpOnly selection cookie; Odoo uses explicit
allowlisted database selection with database listing disabled. Native accounts
are preserved. PT AIZE example documents remain unposted; no real-company
intercompany automation is enabled.

## Persistence and recovery limits

Single replicas use dedicated RWO Longhorn volumes with Retain and one storage
replica. This is not high availability. Preserve local cold and logical backups
independently. No recurring backup schedule is installed. Never delete a PVC or
local recovery volume while diagnosing a failed acceptance check.

The operation receipts record immutable image/source IDs, restored table counts,
file hashes, resource identities and actual acceptance results. An image build,
HTTP success or old trial screenshot does not establish hosted acceptance.

## Isolated hosted BCA QA

The stock installed Bank Statement Import permits only System Manager. A
Finance reviewer therefore needs explicit narrow delegation before import.
`bca_finance_access.grant_finance_importer(user)` runs only under native
Administrator in the exact paused full-GDB or isolated QA site. It grants
the dedicated ERB Bank Statement Importer role read/create/write on that
DocType plus read/write access to Bank Reconciliation Tool, checks the user's existing native Bank Transaction rights, and
preserves other role/company permissions. It does not grant System Manager,
post documents or enable a scheduler. Run inside a reviewed transaction,
verify unchanged financial counts, and commit only after exact readback;
capture fresh recovery before using it on the full-GDB site. The hosted QA
assignment does not authorize any live bank sample or genuine import.
Frappe hides the tool's account/date filter inputs without write permission;
the native tool disables Save, while matching separately checks native bank
transaction and voucher rights. No tool create/delete/export/share is granted.

Tooling 1.0.14 prepares a separate BCA QA schema/user, sites PVC, Redis and queue
using the exact deployed image and a checksum-verified recovery point. It never
mounts live site files or enables recurring schedulers. The asset bundle includes
only reviewed static assets and a fresh QA configuration. Sample attachments
remain on a dedicated Retain claim rather than disposable pod storage.

The original 1,920 MiB profile failed admission before creating resources.
The user subsequently approved the temporary serial profile: 1,312 MiB total
requests, one backend worker/two threads and the unchanged 512 MiB reserve.
Admission checks both actual and reserved memory, node health and CPU only
after the matched backup is complete and both live applications are Ready.
No live resource limits or placement are changed. Do not evict unrelated
workloads or buy capacity. The earlier offline restored-copy cases remain
distinct evidence from hosted Finance/queue/browser acceptance.

Run `bca_qa_host.py prepare`, then `finish-site`, `seed`, `certificate` and `publish` in order.
Each action checkpoints its dispatch and refuses an uncertain replay. Sample
fixtures use only the public reconstructed rows and the existing native Finance
login. An isolated certificate/DNS route must pass its exact identity checks;
existing live routes are preserved. Keep private operation receipts and sources
outside Git, and stop the QA deployment after acceptance without deleting its
database or retained sites claim.

The smaller profile passed memory admission with 2,439 MiB available, but the
QA pod was evicted during initial image startup for ephemeral-storage pressure.
It was scaled to zero before site configuration, seeding or sample imports.
Both live applications remained Ready. No other node met the required 1,824 MiB
memory admission. Preserve the QA schema, role, PVC and failed-pod evidence.
Hosted bank acceptance remains blocked; do not retry preparation or silently
reduce the profile again. Disk admission now checks current node/image filesystems
and reserves 6 GiB for image pull/unpack and temporary files above the 10%
eviction threshold. Resume only after fresh admission and exact checkpoint review;
the already approved smaller profile does not authorize resizing, cleanup or
spending. `resume-pod` checks unchanged placement, images, requests and the
dedicated sites claim, then scales only the retained deployment. `finish-site`
uses the original pinned recovery receipt rather than a newer unrelated dump.

## Manual recovery

Keep the entire private `final-backups/<timestamp>/` directory together with its
`receipt.private.json` and each application's `*-runtime.private.json`. Database
members are MariaDB `.sql`/`.sql.gz` and PostgreSQL custom-format `.pgdump`; file
members contain both ERP sites or both Odoo filestores. The receipt records each
member's SHA256 and complete table-count controls. Interrupted files are retained
for diagnosis and are never selected as successful backup members.

For an authorized restore, create new isolated database/file targets with the
recorded engine and application image digests. Verify every receipt checksum
first. Restore MariaDB SQL (`gzip -dc` for `.sql.gz`) with the matching preserved
users, or use `pg_restore --exit-on-error` into each named PostgreSQL database.
Extract the matching file archive with its original ownership. Restore the
private runtime configuration, ERP encryption keys and database credentials;
never generate replacements or replay `bench new-site`, Odoo initialization or
financial import/posting jobs. Compare every table and file hash, then run the
native/full/original and hosted regressions before enabling an ingress. A failed
restore must retain its evidence and must not overwrite the current databases.

`final_backup.py --resume` resumes only completed members whose local checksum
and recorded scratch restore still match. New incomplete SQL streams are not
adopted. MariaDB dumps are compressed beside the source before transfer, checked
against the source checksum and gzip CRC/footer, then independently restored.
No recurring backup service or schedule is installed.

Kubernetes exec transfer may terminate without a complete gzip stream. File
archives are created remotely, then read in bounded 4MiB chunks with exact
length and final SHA256 checks before archive parsing and scratch extraction.
The client uses supported SPDY exec transport; a successful process exit alone
does not certify a complete backup.

Zeabur namespaces use the native `zeabur.com/project=true` model. The platform
dashboard redirects to its existing identity/passkey login. Resource registration
can be verified through the approved Kubernetes admin connection; interactive
owner dashboard visibility requires that login and is reported separately.

Before restoring service, apply the private `destination-safety.private.json`
overlay packaged with the final snapshot, or run `configure_destination.py`
against restored staging. Both ERP site configurations must have
`pause_scheduler=1` and `mute_emails=1`; Odoo cron/mail-server records remain
disabled. The original ERP trial's recurring template is retained with its
original database setting, while the destination file flag pauses execution.
For a running destination, the narrow command
`configure_destination.py erpnext --pause-live-schedulers` changes these two
configuration flags only. Do not enable unattended jobs during recovery.

### Draft connector access

After module installation, run `python3 deployment/production/sync_access.py erpnext` from this fork. It checks the ready immutable image and full-data database, creates only a dedicated PT EBM draft-only account, and leaves company submissions disabled. Existing Finance/admin credentials are never rotated. The private native checkpoint and operator state retain the one-time credential; a retry verifies the existing identity/key instead of issuing another key. An inconsistent checkpoint is a recovery gate. Odoo keys expire after 90 days; renewal is an explicit operator action, not an unattended job. Do not commit or copy the private checkpoints into images.

Cash refunds use `kind=refund, refundMode=cash` and require the exact original incoming payment identity plus its Finance-reviewed native mapping. A credit note uses the existing invoice reversal flow. Both create drafts and require native Finance approval; a cash refund never creates a credit note or silently changes invoice allocations. Previous refunds reserve the original receipt amount, including drafts.

## ERPNext suspended — 24 December 2026

User requested suspension. All Deployments in `accounting-erpnext` have desired replicas zero, including ERPNext, MariaDB, Redis cache/queue and retained QA/restore workloads. No HPA or CronJob exists in that namespace. Zero desired replicas persists across node or cluster restarts. Keep these workloads stopped until an explicit resume request; do not run provisioning start/prepare or restore procedures that scale them up. All four PVCs remain retained. Odoo stays active. Private before/after receipts are under the established Zeabur production state directory.
