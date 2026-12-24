# Booking sync changes

## Easy Rent Finance 0.3.0 — unreleased

Added the transactional booking draft API, company admission, Finance-reviewed mappings, immutable source/attempt identity and native permissions. Added explicit bot posting denial, exact readback, legacy-source provenance checks and deposit release reservations. Native Finance identities retain posting rights; Frappe Administrator must be distinguished from a bot because its role resolver includes every role.

Native restored-copy acceptance covers23 cases with over80% executable-line coverage. The deployed image and production runtime lock remain unchanged. Live installation, API credentials, hosted acceptance, actual booking demonstrations and bank-statement workflows remain release gates.

## Full-data document routing — unreleased, 23 December 2026

Pin connector links to a validated full-data selector before opening the native record. ERPNext preserves full-data sessions and switches original-trial sessions; Odoo selects the full database/company through its native login redirect. Native restored-copy readback and nginx configuration checks pass; authenticated hosted checks from both prior-session contexts remain required. ERPNext also adds permission-filtered native sidebar entries for installed sync/review DocTypes.
