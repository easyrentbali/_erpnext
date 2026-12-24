# Accounting feature guides

## Current delivery: paired contextual glossary PDF 1.4.0

The new private edition is `Easy Rent - Glosarium Bergambar per Topik ERPNext Odoo - v1.4.0.pdf`. Preserve the original twelve-page multi-company PDF and the separate 32-page v1.3.0 glossary. The new edition has 56 pages: the existing multi-company walkthrough/comparison/access material on pages 1-12, followed by 44 glossary topic pages. Every page from 13 onward contains the definition, specific fields to inspect, one ERPNext screenshot and one Odoo screenshot together. The source inventory covers all five account groups, 16 abbreviations, 23 daily terms and ten example sentences; sentences appear beside their relevant topic. All images are 468pt wide, with at most two per page.

`accounting_glossary.json` owns the definitions. `context_topics.json` maps every entry and sentence to its page and exact app capture keys. `glossary_pdf.py` refuses missing entries, screenshots, QA-only evidence or cleanup. Related entries may reuse the same relevant native form; 70 distinct accepted captures supply the 88 glossary image placements, alongside 14 prior walkthrough images. Reuse is recorded rather than described as new unique evidence.

`context_capture.py` signs in through existing trial Finance accounts and captures read-only QA Accounting A contexts at 1600x800. It includes account categories, posted/draft invoices and bills, credit notes, payment allocation and outstanding fields, assets/depreciation, tax configuration, bank records/reconciliation reports, period closing and actual audit history. Its task-private nonblocking writer lock serializes the shared manifest. Resume/`--only` operate on capture evidence only, never replay financial writes. Finally it closes owned browser descendants, deletes temporary vault profiles and verifies cleanup again.

Screens show actual state. There is no posted QA refund cash example, ERP special refundable-security-deposit master, voided invoice or overpayment example matching this narrative. Odoo Purchase is not installed and its Period Closing checklist is empty. Those pages show the relevant native list/setup or related status with an explicit limitation, rather than claiming an operation occurred. Reversal uses existing credit/return evidence; accrual uses existing unpaid journal evidence, not a newly posted repair. Report periods may differ and remain visible. These teaching screens do not certify whole-app parity, production tax or live bank integrations.

Run `standalone_pdf.py` with the existing private `pdf-tools/bin/python` environment. The versioned default filename preserves older editions. Output is atomic, mode 0600 and outside Git. Existing square-bordered trial Finance boxes and clickable app links remain on page 4; no actual passwords appear in source or receipts. `tests/pdf_checks.py` checks every original glossary cell, topic-specific captions, both app labels and exact embedded image pixels on each page, image size/bounds/separation, credential isolation, rejected evidence and deterministic output. No application deployment or dependency change applies.

## Historical proposal feature guides

The49-row inventory maps the uploaded Foxbyte ten-page proposal to the current ERPNext/Odoo trials. Each app has independent verified, available, partial, missing, not-verified and excluded states. Never equate an available screen with a demonstrated end-to-end workflow. Rental/Appointment gaps remain explicit. Intercompany automatic draft creation and approval are verified for the configured QA B→A pair.

Source PDF SHA256: `4a3d0fccc4eff580ded9a2552712fb08e762ccf3aa9e590fe11e9d1043731241`.

`capture.py` uses named authenticated browser sessions and actual hosted routes. Captures use synthetic QA companies, retain empty states and record hash/date/menu/URL. ERP focus examples stay in unsaved client forms. Odoo can autosave a new draft; discard the owned example through the native control and verify cleanup of exact empty QA drafts. No posted source document is changed and no server is started. Reuse checkpointed captures with `--resume`, inspect failures before retrying, and close owned browser sessions after use. Code/credentials/source data stay separate.

`build.py` requires successful screenshots and validates paths, PNG signature, SHA256 and trial origins. It escapes metadata and embeds every screenshot. It writes mode0600 portable HTML to Downloads and a private receipt under `~/.local/state/accounting-trial/proposal-guides/`. Capture state, full-size PNGs and guide outputs remain private/ignored; source generators, inventory, tests and sanitized receipts are versioned.

Run one capture process at a time: its per-screen checkpoint owns the shared capture manifest. Do not run per-app captures concurrently against that file. Use `--only restricted` with the separately authenticated restricted user for the A+C-only control evidence.

```sh
python3 infrastructure/deploy/accounting-trial/feature-guides/build.py
python3 -m unittest discover -s infrastructure/deploy/accounting-trial/tests -p test_feature_guides.py
python3 infrastructure/deploy/accounting-trial/feature-guides/verify.py --session guide-inline-regression
```

The default filenames are `ERPNext - Foxbyte proposal feature guide.html` and `Odoo - Foxbyte proposal feature guide.html`. They need no asset server; links to live apps require native login. Guide layout1.3.0 places a compact screenshot column beside the feature descriptions. Expand below opens the real screenshot and menu path in that same list; clicking either image opens a same-page dialog with original-size/fit controls. Escape, Close image or a backdrop click dismisses the dialog and returns focus. Filtering also hides expanded rows, restoring their prior state when filters clear. Screenshots never navigate or open a tab; separately labelled live-application links do. Each accepted PNG is embedded once and reused across matching requirements. All interactions work offline without storage APIs or external dependencies. Printing is supported through browser print styles. The PDF's commercial prices/timeline/training obligations do not certify software behavior.

Screenshots are fresh screen evidence. Deterministic ledger, allocations, company authorization and native-workflow acceptance are recorded separately in the task's receipts. Historical openings, real tax submission, production email, live bank execution and full proposal parity are not certified. Preserve native app licences and marks; no modified upstream UI source is redistributed in these documents.

The offline guide has its own layout version; the deployment manifest remains the historical deployed-image source record. Current guide hashes, output hashes and browser receipts are recorded in the owning task evidence. No app image rebuild is required for an offline guide-only change.

Inventory1.2.0 updates M03/M04 with tested automatic draft creation and receiving-company posting. The enabled test pair is QA B→A, positive untaxed base-currency service invoices. Superseded manual-test PNGs/receipts remain private historical evidence; current guides omit them and reject superseded assets as evidence for current requirements. Other proposal gaps and original-source limitations remain explicit.


## Dedicated A-user / B-owner demonstrations

`demo_prepare.py` creates or reuses exact source operation keys in QA B only. `demo_capture.py` records one source draft, native Finance posting, the automatically created A draft (zero posted journal rows), A approval and the two separate ledgers. Its checkpoint prevents an uncertain operation from being blindly posted again. The `approve` stage deliberately refuses to recreate a prior draft-stage screenshot after approval; read the exact checkpoint/native state before resuming a partially completed capture.

`demo_readback.py` independently reads the same documents through native APIs. The original July source reconciliation jobs are run separately. `demo_build.py` refuses incomplete screenshot checks, changed images, unverified source accounting or mismatched company/ledger amounts. It produces `ERPNext - Demo Multi Company Pembukuan Terpisah.html` and `Odoo - Demo Multi Company Pembukuan Terpisah.html` in Downloads, mode0600. Each includes seven Indonesian steps, real embedded screenshots, compact adjacent thumbnails, inline expansion and a same-page zoom viewer. No external assets/server or accounting credentials are embedded. Links explicitly open the current live document; captured draft screenshots retain their historical state.

The demonstrated documents are ERPNext B `ACC-SINV-2026-00793` → A `ACC-PINV-2026-00142`, and Odoo B `INV/2026/00006` (2555) → A `BILL/2026/12/0004` (2556). Each is Rp1,250,000, untaxed, dated16December2026 and due31December2026. B records debit AR/credit rental income; A records debit rental expense/credit AP after receiving approval. Both remain unpaid. These are synthetic service transactions: they establish neither vehicle-asset ownership transfer nor formal intercompany elimination.

Run `demo_verify.py` for offline browser acceptance at1091/1440desktop widths. It exercises all seven steps, image decoding, expansion, keyboard focus/escape, zoom, search/reset and no screenshot navigation. The owning `tests/review.e2e.ts` also checks current native Indonesian labels and actual Accounting menu clicks through prepared Finance sessions; select it with `ACCOUNTING_REVIEW_ONLY=1`. `owned_browser_cleanup.py` records native process identities before closing only the named session and verifies zero owned descendants.


## Party clarification / PDF1.0.0 / dedicated demos1.1.0

Company A and Company B are internal legal entities. In B's sales invoice, Customer A represents Company A; in A's purchase bill, Supplier/Vendor B represents Company B. An actual outside renter (for example Budi) is a separate customer, and A's invoice to that renter is another transaction. The demo does not create that outside invoice, booking or payment. Separation comes from document company, accounts, authorization and explicit internal-party mapping; copying every customer is not required. ERPNext validates `is_internal_customer`/`represents_company`; Odoo matches the configured target company's partner identity. Similar display names alone do not trigger automation. The new roles section makes this explicit in both HTML files.

`clarify_pdf.py` prepends four labelled clarification pages to the unchanged ten-page Foxbyte proposal. It includes the roles table, separate transaction examples, and two real screenshots per app. The additional input-order table names PT AIZE/PT EBM (explicit assumed roles), customer Budi and operational ERP invoice31210. Existing QA screenshots are not relabelled. Commercial content is preserved; the clarification is labelled as Easy Rent reader guidance, not vendor-approved amended terms. The generator checks the original SHA256, accepted PNG hashes, exactly4+10pages, and identical text/graphics streams for all original pages. It writes a private PDF and hash receipt, refusing original-file overwrite and unaccepted sources.

Use a separate private virtual environment with `requirements-pdf.txt`; it is not an app dependency or image change. Run:

```sh
python3 infrastructure/deploy/accounting-trial/feature-guides/clarify_pdf.py --original '/private/upload/Proposal Foxbyte - Odoo Implementation Easy Rent Bali.pdf'
```

Output: `/home/it03/Downloads/Proposal Foxbyte - Klarifikasi Multi Company A B.pdf`. Both dedicated HTML files retain embedded screenshots and inline/same-page enlargement. PDF page-image and original-page preservation checks supplement the meaningful existing demo regressions; the external-customer example remains explicitly illustrative.


## Budi / operational ERP31210 — demos1.2.0 / PDF1.2.0

The user supplied names PT AIZE and PT EBM, rental customer Budi and operational ERP invoice31210. Vehicle roles are still an assumption: AIZE sells the rental to Budi, EBM owns the vehicle. The guide explicitly labels that assumption. Invoice31210 belongs to the outside-customer flow; it does not replace either internal invoice/bill's native number. No external invoice amount/date/tax/payment status was provided. The prior illustrative outside amount was removed to avoid associating it with31210.

The same six-step input table appears in both HTML files and on PDF clarification page2: company setup; internal Customer AIZE/Vendor EBM mapping; EBM sales invoice to AIZE; approval of auto-created AIZE bill; create/reuse customer Budi; AIZE customer invoice with source reference ERP31210. The outside invoice may precede internal billing. Existing31210 should be linked/imported once, never blindly recreated. Carrying ERP31210/Budi as a shared trace reference is proposed only; no operational-ERP integration, external-invoice posting, automatic reference forwarding, contact/master renaming or new financial writes occurred. Current automatic pairing starts at the configured internal invoice, not the outside Budi invoice.


## Screenshot readability revision1.1.0

Walkthroughs now use at most two steps per A4 page:1-2,3-4,5-6,7. Each uncropped native screenshot sits below compact step text at468ptwide, up from212ptin the former side-by-side column (2.21timeswider). ERPNext occupiespages4-7; Odoo8-11; the3conceptpagesremain. All14screenshots and7stepheadingsperapparepreserved. The PDF tests inspect actual image drawing transforms to verify width, page bounds, vertical separation and at most two images per walkthrough page. The seventh step has a dedicated page.


## Comparison / private access revision1.2.0

Page4 contains a two-row comparison, six weighted criteria and two square-bordered Finance login boxes with clickable trial URLs. ERPNext8.0/Odoo8.1 are explicitly qualitative author assessments for the installed accounting trials. Weights/scores/reasons are in comparison.json; Decimal half-up produces the displayed totals. It is not a performance benchmark, whole49-item acceptance or statutory certification. Both source accounting checks match; the small score difference reflects native company UX versus accounting add-on maintenance, not a ledger accuracy difference.

The generator requires explicit credentials at the Python API boundary. Its CLI loads only ERP_FINANCE_LOGIN/PASSWORD and ODOO_FINANCE_LOGIN/PASSWORD from the data-only home.env.deployment reader, excluding infrastructure/admin secrets. Real credentials are written only to the user's requested private mode0600PDF outside Git. The receipt stores inclusion booleans and URLs, never usernames/passwords. Do not publish the credential-bearing PDF or a rendered access page. Sanitize previews by building with placeholder credentials; preserve the real artifact receipt. Tests inject fictitious logins and verify escaping, URI annotations, score arithmetic, absent secrets from receipts and required values. Native access verification is tests/pdf_access_check.py; it checks existing Finance login without financial writes, closes only named owned sessions and deletes task vault profiles.

Current layout: concepts1-3; comparison/access4; ERPNext5-8; Odoo9-12. Two-step pages retain468ptuncroppedscreenshots. Older page maps in prior revision notes are historical.

## Real-source edition2.0.0

`real_capture.py`, `real_topics.json` and `real_pdf.py` create a new56-page private edition using the complete-import databases. Every glossary topic has both apps on the same page, with source samples and a clear limit. The generator never uses earlier QA screenshots. The output filename includes `Data GDB` and `v2.0.0`; all three previous PDFs are preserved.

Real sample: BUDI, PI27900, TOYOTA AVANZA L1506BAV, Rp360,000, paid2March2026. PI31210actually belongs toCTRIP - AINNO. PT AIZE is an illustrative company; its internal drafts remain unposted. Credentials are loaded only from the existing private Finance configuration and appear only in the private PDF. Read `../README.md` for mapping and opening/report gaps.
