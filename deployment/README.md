# Easy Rent erpnext deployment

This official upstream fork maintains the tested Easy Rent customizations and migration/recovery toolchain. The runtime builds from the pinned official distribution in `image/Dockerfile`; no application-core upgrade is part of the Zeabur migration.

`image/` contains the exact reviewed custom addons, pinned third-party sources/dependencies and reproducible build. `trial/` vendors the source migration/acceptance helpers from the parent commit recorded in `source-provenance.json`. Shared helpers are snapshots; change their owning fork source and rerun the applicable controls before synchronizing them elsewhere. Database snapshots, uploaded source financial files, credentials, runtime auth state and PDFs with credentials are never committed.

Both original and full GDB databases are restored without replaying source imports. Full data becomes default at the new intranet domain. Local source applications stay stopped. Native Finance/admin credentials and encryption keys transfer privately, with no SSO or recurring-backup changes. The deployment requires single-replica retained storage and final independent accounting/attachment/browser/persistence/recovery acceptance.

Build from `deployment/image` using the reviewed dependency lockfiles and an immutable fork commit build argument. Preserve upstream and vendored licenses. See the production operations and acceptance receipts added by the deployment change for exact project/PVC/image/domain identities.

Production operations are maintained under `production/`; use its private runtime receipts and immutable runtime-lock.json. Both datasets and files are restored without replaying imports. Manual recovery instructions are in `production/README.md`. The parent implementation is historical after this source handoff.
