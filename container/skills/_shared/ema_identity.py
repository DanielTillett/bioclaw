"""Match EMA product identities across BioClaw skills."""


def matches_ema_substance(medicine: dict, name: str) -> bool:
    """Match a full INN or substance, never a single component of a combination."""
    query = name.strip().casefold()
    if not query:
        return False
    inn = (medicine.get('international_non_proprietary_name_common_name') or '').strip().casefold()
    substance = (medicine.get('active_substance') or '').strip().casefold()
    if ';' in inn or ';' in substance:
        return ';' in query and query in (inn, substance)
    return query in (inn, substance)
