# Fork branch policy

Version1.1.0 /23December2026.

The default is `develop`, matching upstream. It includes the fetched upstream
develop history and all Easy Rent commits through main as a merge parent.
Application core follows upstream develop; deployment/ retains the complete
Easy Rent overlay. This source combination is not runtime-qualified.
`main` and `easyrent-16` retain the supported16 baseline; recovery tags preserve
original tips. Runtime image/lock pins remain unchanged. No deployed upgrade
or financial data change is implied. Future default-branch PRs target develop.
Qualification/ports must precede using addons against the newer application core.
