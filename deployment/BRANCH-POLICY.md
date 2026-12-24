# Fork branch policy

Version 1.2.0 / 23 December 2026.

The GitHub default branch is `develop`, matching the official ERPNext upstream
default. This fork's candidate branch is based directly on upstream commit
`fc7d31b2946d8ea1de6681c01f6b3935e05abdf3` and contains 40 Easy Rent-authored
commits. The matching upstream tip is an ancestor, so the branch is zero behind
and its ahead count represents only Easy Rent commits. This PR targets
`develop`; after merge, `develop` remains the maintained default.

The prior `easyrentbali/erpnext` repository is preserved unchanged as the
history and supported ERPNext 16 runtime baseline. Its `easyrent-16` branch,
recovery tag, and deployed image/database remain separate. This clean source
branch is not a runtime upgrade: image/runtime locks remain authoritative, and
the newly synchronized ERPNext core has not had fresh full hosted qualification.

Open future feature and supported-release update PRs against `develop`.
Keep deployed image and database migration qualification separate from branch
sync. Keep credentials, databases, private exports, screenshots and PDFs outside
Git. No branch synchronization triggers database migration or financial posting.
