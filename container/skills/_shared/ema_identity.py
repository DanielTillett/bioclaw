"""Match complete EMA names, including combination products."""


def matches_ema_substance(medicine: dict, name: str) -> bool:
    query = name.strip().casefold()
    fields = ('international_non_proprietary_name_common_name', 'active_substance')
    names = [(medicine.get(field) or '').strip().casefold() for field in fields]
    if not query or query not in names:
        return False
    return ';' in query or all(';' not in value for value in names)
