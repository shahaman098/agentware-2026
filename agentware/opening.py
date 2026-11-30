from datetime import date, datetime, timezone


def opening_scope(value: object) -> dict[str, str]:
    if not isinstance(value, dict):
        raise ValueError("opening_scope must identify a service, date and commitment")

    service_id = value.get("service_id")
    service_date = value.get("service_date")
    commitment = value.get("commitment")
    if not isinstance(service_id, str) or not service_id.strip():
        raise ValueError("opening_scope requires a service_id")
    if not isinstance(service_date, str) or date.fromisoformat(service_date).isoformat() != service_date:
        raise ValueError("opening_scope requires a service_date in YYYY-MM-DD format")
    if commitment not in ("commissioned", "voluntary"):
        raise ValueError("opening_scope commitment must be commissioned or voluntary")
    return {"service_id": service_id.strip(), "service_date": service_date, "commitment": commitment}


def opening_window(start: str, end: object, service_date: str) -> tuple[str, str]:
    if not isinstance(end, str):
        raise ValueError("an opening window requires active_until")
    opens, closes = datetime.fromisoformat(start), datetime.fromisoformat(end)
    if opens.utcoffset() is None or closes.utcoffset() is None:
        raise ValueError("opening and closing times require a timezone offset")
    if opens.date().isoformat() != service_date:
        raise ValueError("the opening time falls outside the declared service date")
    if closes <= opens:
        raise ValueError("the closing time must follow the opening time")
    return opens.astimezone(timezone.utc).isoformat(), closes.astimezone(timezone.utc).isoformat()
