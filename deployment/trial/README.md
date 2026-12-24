> **Current state — 21 December 2026:** ERPNext, Odoo and Itsaplan are intentionally stopped and automatic restart is disabled. Data and recovery backups are retained. See the shutdown/recovery section below.

# Local accounting trials

Task owner: `.planning/2026-12-09-it03-accounting-trials/`; accepted specification in `docs/plans/2026-12-09-it03-accounting-trials/`.

This package deploys isolated ERPNext16, Odoo Community19 and Itsaplan trials on erb-it03 and produces the separate bank-only2023 extract. It does not manage the existing Zeabur cluster or production books.

## Private state

Credentials: `/home/it03/.env.deployment` mode0600. Runtime, working source copies, operation checkpoints, provider receipts and private backups: `/home/it03/.local/state/accounting-trial/` mode0700. Original uploads remain unchanged. Never commit private inputs, dumps, provider secrets or browser state.

`bin/docker` selects only the task's user-owned Docker daemon/socket/config. It does not initialize global Docker contexts or require a Docker-group grant. Official static binaries and plugin checksums are recorded in the private runtime provenance. Rootless service `accounting-trial-docker.service` uses the already-enabled user linger setting. Host administration was unavailable for distro package installation; no stored sudo password was used.

## Service identity

Application origins are loopback18080(ERPNext),18069(Odoo),18081(Itsaplan). Public hostnames are erpnext-trial,odoo-trial,itsaplan-trial under easyrentbali.com. The dedicated named tunnel contains only those routes and a404catch-all. Cloudflare Access is intentionally disabled for these three trial hosts; native application login remains enabled.

All three applications are public through the dedicated tunnel and retain their native login screens. Use the namespaced accounts in the private credential file. The finance operator and company-restricted QA accounts have their own native permissions.

| Application | URL | Observed version |
|---|---|---|
| ERPNext | https://erpnext-trial.easyrentbali.com | ERPNext16.62.0 / Frappe16.63.1 |
| Odoo Community | https://odoo-trial.easyrentbali.com | 19.0-20261203 |
| Itsaplan | https://itsaplan-trial.easyrentbali.com | 1.15.0, reviewed Responses adapter |

Odoo includes the Odoo Mates `om_account_accountant` Community suite alongside the selected reporting modules. Its native app is **Accounting**. Administrator, finance operator and company-restricted users retain their separate permissions; configuration/asset management menus remain role-dependent. Image-packaged add-ons live in `/opt/accounting-addons`, outside the upstream anonymous `/mnt/extra-addons` volume. External currency-rate updates stay manual.

The actual Frappe version differs from the planning candidate16.65.0. Acceptance applies to the observed pinned image. [Deployment manifest](deployment-manifest.json) records image digests, upstream revisions and maintained-source hashes. These custom images are local builds; their digests are not a claim that a public registry hosts them.

## Verified trial behavior

Both accounting systems independently reconcile2,521source operations and IDR8,430,991,756.11debit/credit, with783sales invoices,137bills,1,244other journals and357native payments. There are479exact allocations and179paid/250partially paid matched invoices. All986sales and178purchase item names are verified. Native GL-line counts differ because the applications group/control payments differently.

Each app passed8native scenarios: invoices/bills, partial payments, refund, statement import/reconciliation, assets/depreciation, budgets, recurrence and closed-period controls. ERPNext's30native company/report/permission cases pass. Seven financial reports run for the source company and A+C QA selection; scalar native company filters remain intact. Odoo's14report/company contexts and3native file formats pass independent checks. Required synthetic scenarios live in explicitly labelled QA companies.

ERPNext's Accounting launcher opens the native Accounts workspace. Empty finance defaults now lead there, with native site-layer links to Company Accounting, bank transactions/import, assets, recurrence, fiscal closing and Coretax. Explicit user preferences and native company/role permissions remain authoritative. The Easy Rent Finance workspace provides Company Accounting and seven reports. The dock selector separates viewing companies from the posting default and isolates preferences by session. Native company permissions remain the authority for direct access and posting. Same-currency company rows retain native subtotals; no unreviewed elimination or account mapping is applied. The source company's historical opening balances are uncertified, so statements are trial movements, not statutory certification.

The native Coretax file paths generate well-formed synthetic XML with field escaping and decimal totals. ERPNext's synthetic result-file import succeeds for permitted invoices and rejects a restricted-company invoice. No authoritative DJP XSD or live submission was tested. Migrated tax identities were not invented.

The separate bank report contains1,996rows of BANK PT EASYRENT120-33 only, with all four screenshot fixtures and actual bank credits. It includes no Piutang/counterpart rows, hidden counterpart sheet or fabricated opening balance. [Bank implementation and source rules](bank-report/README.md). Private original artifacts live under `~/.local/state/accounting-trial/bank-2023/deliverables/`; authenticated copies are available in ERPNext Files under “Jurnal BANK PT EASYRENT2023”. CSV native upload adds a UTF-8 BOM; decoded data agrees with the original. XLSX bytes agree exactly.

## Itsaplan AI boundary

The Accounting Trial project contains native work item ACCT-1, application links, a synthetic attachment and a persisted acceptance comment. Public registration is closed. Bot integrations remain unconfigured. The API and worker use the same patched image, exact Sub2API endpoint and `gpt-6-luna` Responses model. Credentials remain encrypted with the private application encryption key. Manual invocation, one concurrent run, eight tool steps and bounded run settings are configured; schedules are disabled and no accounting credentials are supplied to the agent.

The model listing returns200and includes the exact model. Three offline SDK regressions verify Responses routing, output limits, provider-error propagation and runtime compilation. **Live inference is not accepted:** the provider's model response supplies no pricing; included usage/rates remain unconfirmed. No inference was made and no model was substituted. The initial authorized cost limit remains$2.

## Operation and recovery

```sh
systemctl --user status accounting-trial-docker.service accounting-trial-tunnel.service
infrastructure/deploy/accounting-trial/bin/docker ps
infrastructure/deploy/accounting-trial/bin/docker compose --env-file /home/it03/.env.deployment \
  -f infrastructure/deploy/accounting-trial/compose.erpnext.json up -d
```

Use the corresponding Odoo/Itsaplan manifests for those projects. `up` preserves volumes. Never use `down -v` for routine maintenance. Container log files are bounded. Databases/object storage administration are not publicly bound. ERPNext realtime authenticates against the private backend; Itsaplan Nginx refreshes Docker DNS after container replacement. User services start after reboot through the existing linger setting; an actual host reboot was not performed.

Automatic outbound email is disabled: ERPNext `mute_emails=1`, no outgoing Email Accounts, and Odoo's automatic email/follow-up delivery crons disabled with no outgoing server. Keep those controls after rebuild/import. `odoo_safety_job.py` reapplies the isolated Odoo guard via `odoo shell --no-http -d accounting_trial`. The remaining accounting/application schedulers stay enabled. Live bank execution, tax submission and production email were not enabled.

To create and verify a fresh recovery point:

```sh
python3 infrastructure/deploy/accounting-trial/backup_restore.py
```

This briefly stops only owned application/object-storage containers, dumps the three databases, restores them into new scratch databases and compares every table count. It archives ERPNext sites, Odoo filestore/config and Itsaplan objects; scratch-volume restores compare regular-file hashes. The private credential file, ERPNext encryption key and Itsaplan encryption key are retained. Scratch targets are removed after successful comparison; applications restart in a `finally` path. Receipts and archives live under `~/.local/state/accounting-trial/backups/`; `latest.private.json` identifies the current recovery point.

For disaster recovery, preserve the failing live volumes and first reproduce the receipt's scratch restore using the pinned database images. Restore the matching DB dump and file archive pair into **new** volumes/DBs, retain the original environment/encryption keys, then verify native accounting/attachment readback before routing. The restore utility intentionally has no overwrite-live option. Local copies do not protect against host loss; independent off-host backup is still unconfigured.

Image preparation scripts require the reviewed public-source trees beneath `~/.local/state/accounting-trial/sources/`. Their source commits are in the manifest. Build sequentially, then run `pin_images.py` to replace generated mutable references with installed digests. The Itsaplan runtime lock includes only reviewed security overrides. An unavailable recorded digest is a restoration gate; do not silently pull a new tag. Retain the private source/runtime provenance and unchanged uploads.

## Acceptance and limitations

[Aggregate receipts](../../../.planning/2026-12-09-it03-accounting-trials/evidence/) record native ledger checks, workflow cases, hosted boundaries and restore evidence. Custom ERP runtime module line coverage is90.4%,94.4%and100%; bank scope measures89.1%. Coverage does not claim upstream applications or every deployment utility are covered.

Run the focused Python suites in `tests/`, `importers/` and `bank-report/`. The hosted TesterArmy adapter in `tests/e2e.config.ts` connects to the already-owned agent-browser CDP endpoint and starts no server. Prepare native logins, ERP source-company scope and Odoo A+C/July report controls before running. Its eight checks cover native unauthenticated login boundaries, complete item labels, seven ERP reports, bank download hashes, websocket connection, Odoo company filtering and Itsaplan persisted readback. Close the named sessions and verify owned-process cleanup afterward. Run the installed runner from `infrastructure/deploy/accounting-trial/tests` with `--config e2e.config.ts`; e2e0.16.0 does not accept `--project-root`.

Frappe `pip check` passes after pinned dateutil/holidays repair; Odoo `pip check` passes after hash-pinned setuptools84.2.1, with its inherited charset-normalizer metadata warning. Itsaplan production audit reports no advisories after three pinned upstream fixes; its full API typecheck still has1,063diagnostics identical to the inspected upstream image, with no new adapter diagnostics. The repository layout check still fails on191inherited retired paths and adds zero owned violations; the skip-auth guard passes. The design detector found no deterministic finding but JS checks are regex-only; synthetic hosted screenshots were also inspected.

This is one real migrated company plus three synthetic QA companies. Other company histories were not supplied. Historical openings, authoritative tax certification, live AI inference, formal intercompany eliminations, real bank connections and independent off-host recovery remain outside verified acceptance. The trial does not establish complete Enterprise parity.

The navigation-only TesterArmy suite (`ACCOUNTING_NAVIGATION_ONLY=1`) uses the prepared ERP/Odoo finance browser sessions to click Accounting from the native launchers and open invoice, bill, payment, journal, banking, asset, dashboard and reporting menus. Native navigation jobs audit administrator/operator/restricted roles and compile Odoo model forms without posting source transactions.

## Form focus and proposal guides

Custom ERP app0.1.2 opens native filtered Link suggestions for populated fields without clearing their current values. Empty Links retain the native search; Dynamic Links require a selected target. Native mouse Select behavior and keyboard focus pickers are preserved. Sidebar group buttons expose names, expanded state and controlled regions, and the company utility uses the native icon rail without text overflow. Read-only/disabled fields remain unchanged.

The [proposal feature guides](feature-guides/README.md) map49 PDF requirements per app to real screenshots, routes and honest implementation states. Local standalone HTML outputs live in `/home/it03/Downloads/`, with private capture receipts outside Git. Rental/Appointment and automatic intercompany bill gaps are documented rather than treated as accounting parity. Run the focus-only hosted suite with `ACCOUNTING_FOCUS_ONLY=1` and the prepared named ERP session/CDP endpoint; it saves no financial documents.

## Vehicle intercompany test

[Native QA test and exact limitations](intercompany-test.md): one B invoice / A bill for IDR1,000,000 verified with separate ledgers and Finance approval. ERPNext provides an explicit native counterpart mapping action; posting alone does not create the draft. Odoo uses a separately entered manual bill. Automatic one-input creation remains absent in both trials. The latest guides include real draft and posted screenshots under M03/M04.


## Automatic intercompany drafts

ERP custom app0.2.0 and Odoo addon `erb_intercompany`19.0.1.0.2 implement **post B invoice → one linked A draft bill**, in the same transaction. No second bill entry or Create action is required. A-company Finance approves/post its bill separately and can remain denied access to B's private invoice/ledger. Both directions are configurable as separate explicit rules; the accepted trial direction is QA B→A only.

Configure ERP through **Accounting → Automatic Intercompany Pairs** (System Manager enables a pair; finance users can read it). Configure Odoo through **Accounting → Configuration → Automatic Intercompany Pairs** (native Accounting Manager). All rules default disabled. Source invoicing requires native rights to create the target bill; the initial paired invoice creator must be authorized for both companies. Receiving-company approval uses its own native rights and immutable source identity/details.

The enabled profile accepts positive, untaxed services in the companies' shared base currency. Stock transfers, taxed/cross-currency invoices and linked refunds fail explicitly until separately mapped/tested. The original migrated company has no enabled rule; imports/history are never replayed. Source reset/cancellation is blocked while an active counterpart exists; resolve the counterpart first. This protects the initial workflow but does not certify automated refunds, payments, reversals or formal eliminations.

Native source-row locks and stable links prevent duplicate automatic creation; Odoo also enforces a unique source constraint. A failed target creation rolls back source posting. Read-only application-managed links resist client edits. Target approval checks copied invoice item quantities/prices, totals, company/party and source state. Target-side tax variants, rounding/discount edge cases, linked refunds and cross-currency scenarios require separate mapping/acceptance. Native Finance browser tests, rollback fault injection, restricted-company denial, replay and A-only approval passed; see the task's automatic-intercompany receipt.

Rollback: disable the pair to stop future automatic generation while preserving linked documents and the installed schema/guards. Keep the addon installed while its financial records exist. Preserve current data/images and use the verified DB-plus-file recovery point in disposable targets for a full rollback rehearsal; do not remove volumes or downgrade a live database blindly. Native source totals must still reconcile before routing. No live bank/tax execution, outbound email, Cloudflare Access or external AI configuration was changed.

For the reusable hosted test, prepare the documented named Finance sessions and CDP endpoint, set `ACCOUNTING_INTERCOMPANY_ONLY=1`, `ACCOUNTING_ERP_SESSION` and `ACCOUNTING_ODOO_SESSION`, and run from the tests folder. It uses exact QA operation keys and reads back already completed operations before retrying. It never reposts an uncertain source invoice.

The pending Odoo demo may show its native possible-duplicate warning because distinct synthetic cases deliberately reuse the same vendor, date and IDR1,000,000 amount. Source IDs and invoice references differ; the unique automatic-source check proves one generated bill per source. The warning is preserved and no native duplicate-delete action was used.


## Default Bahasa Indonesia

Indonesian is active and selected for all existing internal trial users in both applications. ERP System Settings uses `id`; Odoo uses `id_ID` and the native partner/user language default. English remains active. These native settings do not rename the source chart of accounts, companies, item names, currencies or financial references.

- **ERPNext16:** avatar at bottom left → **My Settings → Preferences → Change Language** → select **Indonesia (`id`)** or **English (`en`)** → **Simpan / Save**, then reload the page. The Indonesian Language record must be enabled for the self-service chooser to offer it; merely assigning the user code can render translations while leaving the option unavailable.
- **Odoo19:** avatar at top right → **Preferensi Saya / My Preferences** → **Bahasa / Language** → **Indonesian / Bahasa Indonesia** or **English (US)** → **Update Preferensi / Update Preferences**. The client reloads after saving. If a previously open tab still uses English, reload or sign out/in.

The native language jobs use shipped translation files with no external translation request. Odoo's offline shell installation refreshes/signals registry caches; an owned app restart was used so already-running workers discover the newly active language and translations. No financial records or existing customer/vendor language preferences were rewritten. ERP runtime ships16,446Indonesian entries; some core/add-on labels remain untranslated, so this is a native language setting rather than a complete editorial translation of every module.

The reusable `ACCOUNTING_LANGUAGE_ONLY=1` hosted suite checks Indonesian rendering, native self-service controls, both choices and persisted defaults without posting financial data. Manual native UI roundtrips English→Indonesian were also verified and test users were left Indonesian. Both HTML guides include **Bahasa / Language** instructions and a real Indonesian-interface screenshot.


## Indonesian label review and dedicated intercompany demos

ERPNext upstream `erpnext/locale/id.po` translated Payments as `2. Payment (Pembayaran)`. The app0.2.1 locale CSV overrides this as `Pembayaran`, with reviewed accounting/navigation terms and preserved formatting placeholders; no core source edits. Odoo addon19.0.1.1.0 includes native Indonesian custom field/view/action translations. Its root Accounting menu now displays `Akuntansi` in Indonesian. Some third-party terms remain English; this is not a certification of complete upstream translation.

Native label audits cover13ERP DocTypes and9Odoo accounting models. The review also exercises normal launcher/sidebar/menu entrypoints as Finance, compiles native forms for administrator/Finance/restricted roles and rechecks source ledgers and all seven report/export adapters. Screen availability and complete proposal workflow acceptance remain distinct in the49-row inventory.

See [dedicated demos](feature-guides/README.md#dedicated-a-user--b-owner-demonstrations) for the two portable Indonesian files, exact QA source/bill identities, native ledger facts and repeatable browser checks. One source invoice creates one receiving draft; Finance approval is the separate receiving-company control. Automatic production rollout, taxes/refunds/FX/vehicle-asset transfer and formal eliminations require their own agreed acceptance.


After a fresh database bootstrap or locale upgrade, run `label_review_job.py` in the ERP backend's Frappe Python and `label_review_odoo_job.py` through the isolated Odoo database shell. The latter persists the reviewed Indonesian root-menu metadata, refreshes native caches and audits labels. Both scripts are pinned in the deployment source manifest. Existing site/database volumes preserve these settings across restart. Do not run the QA demo posting stage against production companies.

Local custom images use immutable content IDs in Compose. They are not published registries: moving a local tag can remove its old name@digest alias while the content ID remains available. Upstream images retain their pullable registry digests. Preserve old image IDs and backup receipts for rollback; do not prune them implicitly.

## Complete GDB migration, 18 December 2026

The uploaded file has the same SHA256 as the prior source. The new scope uses separate physical targets: Frappe site `full-gdb-20261218` and ERP/Odoo databases `accounting_full_gdb_20261218` on their existing separate database servers. The old ERP site and Odoo `accounting_trial` are preserved. Task-private source/targets/checkpoints are in `~/.local/state/accounting-trial/full-gdb-20261218/`. The current ledger import is an in-progress migration until the owning independent verification and hosted acceptance receipts pass; source archive completeness is not proof of completed native import.

`importers/full_extract.py` uses the reviewed embedded runtime, a distinct private working copy and task-scoped Firebird config with the existing reviewed UDF directory. It retains all typed fields and BLOB content in per-table compressed JSONL archives:140tables,100views,441496rows and9570non-null BLOB cells. Legacy scripts/password/security rows remain private and inert; they never provision live users or execute. Original upload bytes are checked before/after. Archives are hash-checked and resume only at exact table boundaries.

`importers/full_prepare.py` broadens the reviewed source date-ledger relationship across all available dates. It does not filter legacy `POSTING=F`, append raw `JURNAL`, or duplicate view rows as financial operations. All19675monetary headers have mapped financial entries. Native presentations include6188sales invoices,753bills and3279nativepayments with4412exact allocations; other operations are journals. Twenty-two source presentation exceptions become native ledger journals matched at native cent precision with original rows/reasons retained. Five BPJS accruals omit subsidiary IDs but uniquely name the existing BPJS KETENAGAKERJAAN master172; that source-derived link is recorded rather than presented as a source foreign key. Nonmonetary headers and legacy-only workflows remain in the complete source archive, distinct from native workflow conversion. Missing pre-source openings, stock movements and tax filings are not invented.

`full_database_setup.py` initializes only the exact named new databases/site, with native Indonesian defaults, disabled emails/external cron and existing trial Finance identity. `full_import_run.py` stages private inputs and invokes physical-target-guarded native ORM adapters. Checkpoints save every25operations; each financial operation commits only after per-operation debit/credit readback. Resume uses native source-identity readback and never blindly replays an uncertain operation. Neither old trial is an allowed write target for these full adapters. Run the read-only `full_verify_*` scripts against the new targets after imports; they independently compare every operation/account/date plus account/month totals.

`full_archive_*` retain all240raw sources as native private attachments with administrator-only archive metadata. ERP uses the GDB Source Archive DocType. Odoo attaches them to system-only configuration records; Hosted Finance archive-list and direct-file access denials passed in both apps. This preserves unsupported legacy material but is not a claim that payroll, booking, stock, history and security semantics all become native operational workflows. `full_details_*` preserve original master fields and readable document references without altering financial amounts. Unrecognized/invalid address/email fields remain in typed source details rather than being guessed.

`full_site_access.py` adds explicit `/full-data` and `/original-trial` selectors to the existing ERP trial host. The cookie selects only two fixed allowlisted sites; the original remains default. It changes only the reviewed existing frontend config, validates nginx and preserves rollback bytes. No DNS change. Reapply after frontend recreation; the normal pinned frontend entrypoint restores its original single-site config on recreation until this maintained selector is reapplied. `full_odoo_access.py` updates the existing read-only config volume through a guarded one-shot writer; restart only the named Odoo app. The native login accepts `?db=accounting_full_gdb_20261218` or `?db=accounting_trial`, with database listing still disabled. Both new/original Finance logins passed.

Real guide samples come from `full_profile_prepare.py`: BUDI customer205, source PI27900, Toyota Avanza L1506BAV,1March2026,Rp360000, paid2March2026. Source PI31210 is CTRIP-AINNO69,Rp1400000,17September2026. PT AIZE is user-provided and mentioned in descriptions, not a separate legal-company master in this GDB; any separate AIZE/EBM intercompany scenario must be clearly labelled illustration and excluded from source reconciliation. Never relabel imported history or older QA screenshots as real source evidence. New PDFs require distinct filenames and older-file hash preservation.

### Full-source acceptance / real guide 2.0.0

Both new databases completed 19,675 monetary operations. Independent native checks match every operation/account/date, 99 active accounts and 14 months, plus 4,412 exact allocations and 4,015 invoice residuals. All 27 opening account balances match the source; 19 supplier subsidiary balances are retained. Three unavailable subsidiary breakdowns use explicit technical holding contacts: Piutang Usaha Rp604,132,056; Utang Deposit Rp49,000,000; Utang Mobil Titipan Rp6,750,000. These labels are not real customers or vendors. Later cachedHISTORY report balances may differ from the recomputed ledger; no plug was added.

`full_backup.py` dumps only the new physical databases and file scopes, scratch-restores them, checks all table counts/file hashes, then removes only its scratch targets. Existing trial ledgers and 479 allocations still reconcile. Backups are private local recovery copies; no off-host destination is configured.

The separately named private guide `Easy Rent - Data GDB PT EBM PT AIZE BUDI Avanza - ERPNext Odoo - v2.0.0.pdf` has 56 pages. Pages 1–4 explain real identities, mappings, limitations, comparison and private Finance access. Pages 5–12 show named source/draft records; pages 13–56 pair both apps for all 44 glossary topics. PT AIZE internal documents are unposted illustrations at Rp250,000, with automation disabled in the new databases. Imported BUDI PI27900 is Rp360,000; PI31210 belongs to CTRIP - AINNO. Three previous PDFs remain byte-identical. Source/screenshots/archives/PDF credentials stay outside Git.

Run `tests/full_data_hosted.py` with the existing private PDF tool environment, or select `ACCOUNTING_FULL_DATA_ONLY=1` in the owning TesterArmy config with a named loopback CDP session. `tests/real_pdf_checks.py` checks every topic's exact embedded images, large image bounds, real reference correction, credentials/page 4 links and prior-file hashes. No local server is started.

## Accounting stacks intentionally stopped — 21 December 2026

ERPNext and Odoo are stopped at the user's request. All 15 containers in the `accounting-erpnext` and `accounting-odoo` projects have runtime restart policy `no`; both maintained Compose files and their preparation scripts use the same policy. The shared rootless Docker daemon and Cloudflare tunnel remain enabled because other apps use them. No database, site, filestore or persistent volume was removed. The public accounting URLs intentionally have no running application origin.

Starting them again is an explicit operator action. To preserve the dual-dataset configuration, start the existing PostgreSQL/MariaDB/Redis containers first, then the existing app/workers/frontend containers; do not rerun initialization or recreate the config volumes. Use `docker start` on the reviewed existing container names, rather than a blanket `compose up` that reruns configurators. Both applications retain restart policy `no` after manual start. Re-enable automatic startup only when the user requests it.

The full-data logical backup at `~/.local/state/accounting-trial/full-gdb-20261218/backups/20261218T053858Z/` contains the two database dumps and matching site/filestore archives. All four hashes were rechecked on 21 December; the 18 December scratch restore verified 494 PostgreSQL tables, 814 MariaDB tables and every restored file hash. Keep the original private deployment configuration/encryption keys and pinned images. Local backups do not protect against loss of this machine.

A fresh 21 December cold snapshot covers six named persistent volumes (both original and full datasets, native database files, sites, queue, Odoo filestore/config). Its private receipt is `~/.local/state/accounting-trial/cold-backup-latest.private.json`. Cold files require isolated restoration with matching database images; the new cold snapshot is archive-integrity checked, distinct from the earlier logical backup's database restore proof. Nothing has been uploaded off-host or scheduled automatically.

### Hosting choice

ERPNext/Frappe and Odoo remain Linux/Python applications with native SQL databases and persistent files; ERPNext also uses Redis, queue workers, scheduler and websocket services. They cannot run unchanged on Workers/Pages/D1. Cloudflare Containers can run Linux images, but their disk is ephemeral by default: durable SQL storage and file handling need separate design, and snapshots do not replace application-consistent backups. R2 is useful for private backup objects, not as a drop-in MariaDB/PostgreSQL data directory.

Our Zeabur OSS/Kubernetes is the more direct fit for these existing images: preserve MariaDB/PostgreSQL, Redis, native background services and persistent volumes. ERPNext's sites must be consistently available to frontend/backend/workers; assess shared-volume topology, capacity and backups before any deployment. Odoo needs matched PostgreSQL plus filestore recovery. Cloudflare can still provide DNS/TLS/Access/proxy and private backup storage around that origin. This is a recommendation only; no new cloud deployment, routing, paid resources or remote backup configuration was authorized or performed.

References: [Cloudflare Container storage](https://developers.cloudflare.com/containers/concepts/), [Zeabur OSS volumes and backups](https://oss.zeabur.com/docs/zeabur/configure/volumes/), [Frappe background services](https://docs.frappe.io/framework/user/en/bench/resources/background-services), [Odoo19deployment](https://www.odoo.com/documentation/19.0/administration/on_premise/deploy.html).

### Itsaplan shutdown — 21 December 2026

Itsaplan is also intentionally stopped, with `restart: no` on all nine containers, the maintained Compose definition and its generator. PostgreSQL, object storage and all mounted volumes remain retained. Start existing database/object-storage containers before existing application containers when explicitly requested; avoid rerunning migration/init jobs for a routine manual resume. The shared Docker daemon and tunnel were not disabled or restarted. The Itsaplan public origin is intentionally offline.
