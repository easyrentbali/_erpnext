# Branch and source policy

Version: 1.0.0, 23 December 2026.

`main` is the maintained Easy Rent default, based on upstream `version-16`.
`easyrent-16` remains available as the compatibility/review branch.
Do not merge another major release or upstream develop/master to clear a fork banner.
GitHub may compare our main with the parent default instead of the compatible release.
Use an explicit `version-16` comparison for maintenance.

Original Easy Rent source is retained at `recovery/pre-main-20261223`.
Supported-release integration commit: `3093a9cbb05239a023754cd877792348ddc53e92`.
Reviewed upstream snapshot: `d22758970c61af330a666f1e2720eb8ed78750c4`.
All prior custom source remains reachable and deployment overlays were byte-identical
after the upstream merge. This is source synchronization, not a runtime upgrade:
the image Dockerfile and runtime locks remain authoritative for deployed versions.
The newly synchronized application core has not had fresh full hosted qualification.

Open future feature and supported-release update PRs against `main`.
Use a separate explicit version-evaluation branch for major-version migration.
Keep credentials, databases, private exports, screenshots and PDFs outside Git.
No branch synchronization triggers database migration or financial posting.
