"""Explicit native Finance import delegation; no System Manager or bypass.

Run inside the selected Frappe bench after reviewing its exact site/database.
The live-site operation also requires a fresh recovery point in its caller.
"""
import frappe

ROLE = 'ERB Bank Statement Importer'
DOCTYPE = 'Bank Statement Import'
RECONCILIATION = 'Bank Reconciliation Tool'
TARGETS = {'bca-qa-20261223-hosted': 'accounting_bca_qa_20261223',
           'full-gdb-20261218': 'accounting_full_gdb_20261218'}
RIGHTS = ('read', 'write', 'create', 'delete', 'submit', 'cancel', 'amend',
          'report', 'export', 'import', 'share', 'print', 'email')


def grant_finance_importer(user):
    if (TARGETS.get(frappe.local.site) != frappe.conf.db_name
            or frappe.session.user != 'Administrator'
            or not frappe.conf.pause_scheduler or not frappe.conf.mute_emails):
        raise ValueError('Exact paused accounting target and native administrator required')
    roles = set(frappe.get_roles(user))
    if (user in ('Administrator', 'Guest') or 'Accounts Manager' not in roles
            or roles.intersection({'System Manager', 'ERB Sync Bot'})
            or not frappe.db.get_value('User', user, 'enabled')):
        raise ValueError('Select an existing enabled Finance manager, not a bot or administrator')

    def permissions(doctype):
        return sorted((row.role, row.permlevel or 0, row.if_owner or 0,
                       tuple(int(row.get(right) or 0) for right in RIGHTS))
                      for row in frappe.get_meta(doctype).permissions if row.role != ROLE)

    if not frappe.db.exists('Role', ROLE):
        frappe.get_doc({'doctype': 'Role', 'role_name': ROLE, 'desk_access': 0}).insert()
    from frappe.permissions import add_permission, update_permission_property
    for doctype, allowed in ((DOCTYPE, ('read', 'write', 'create')), (RECONCILIATION, ('read', 'write'))):
        before = permissions(doctype)
        filters = {'parent': doctype, 'role': ROLE, 'permlevel': 0, 'if_owner': 0}
        existing = frappe.db.get_value('Custom DocPerm', filters, ['name', *RIGHTS], as_dict=True)
        if existing and any(existing.get(right) for right in RIGHTS if right not in allowed):
            raise ValueError('Existing importer role has unreviewed rights; preserve it for review')
        if not existing:
            add_permission(doctype, ROLE, ptype='read')
        # Native DocPerm defaults include print/email/export. Explicitly clear
        # those defaults instead of granting them silently.
        for right in RIGHTS:
            update_permission_property(doctype, ROLE, 0, right, int(right in allowed))
        frappe.clear_cache(doctype=doctype)
        if permissions(doctype) != before:
            raise ValueError('Unrelated native role permissions changed')
    if ROLE not in roles:
        doc = frappe.get_doc('User', user)
        doc.append('roles', {'role': ROLE}); doc.save()
    frappe.clear_cache(user=user)
    previous = frappe.session.user
    try:
        frappe.set_user(user)
        if not all(frappe.has_permission(DOCTYPE, right) for right in ('read', 'write', 'create')):
            raise ValueError('Native importer permission verification failed')
        if not all(frappe.has_permission(RECONCILIATION, right) for right in ('read', 'write')):
            raise ValueError('Native reconciliation view permission verification failed')
        if not all(frappe.has_permission('Bank Transaction', right) for right in ('read', 'write', 'create', 'submit')):
            raise ValueError('Existing native bank-transaction permissions required')
    finally:
        frappe.set_user(previous)
    return {'site': frappe.local.site, 'database': frappe.conf.db_name, 'user': user,
            'role': ROLE, 'doctype': DOCTYPE, 'rights': ['read', 'write', 'create'],
            'reconciliation_tool_rights': ['read', 'write'],
            'system_manager_granted': False, 'native_permissions_preserved': True}
