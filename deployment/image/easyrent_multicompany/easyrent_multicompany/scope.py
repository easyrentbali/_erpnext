"""Pure validation shared by the authenticated company-selection endpoints."""
def validate_selection(allowed, selected, posting):
    if not isinstance(selected, list) or not selected or len(selected) > 100:
        raise ValueError("Choose between one and100 viewing companies")
    if any(not isinstance(value, str) for value in selected):
        raise ValueError("Company values must be names")
    if len(set(selected)) != len(selected):
        raise ValueError("Duplicate company selection")
    if not set(selected).issubset(set(allowed)) or posting not in allowed:
        raise PermissionError("A selected company is not permitted")
    return {"selected": list(selected), "posting": posting}


def append_company_filter(doctype, filters, selected):
    if isinstance(filters, dict):
        normalized = []
        for field, value in filters.items():
            if isinstance(value, (list, tuple)) and len(value) == 2:
                normalized.append([doctype, field, value[0], value[1]])
            else:
                normalized.append([doctype, field, "=", value])
        filters = normalized
    if not isinstance(filters, list):
        raise ValueError("Unsupported list filter shape")
    return [*filters, [doctype, "company", "in", list(selected)]]
