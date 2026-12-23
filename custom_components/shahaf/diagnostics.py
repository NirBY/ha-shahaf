"""Diagnostics deliberately exclude credentials, names, IDs and lesson text."""


async def async_get_config_entry_diagnostics(hass, entry):
    coordinator = entry.runtime_data
    data = coordinator.data or {}
    return {
        "version": entry.version,
        "last_update_success": coordinator.last_update_success,
        "last_failure": coordinator.last_failure,
        "push_status": coordinator.push_status,
        "last_push_at": coordinator.last_push_at,
        "next_week_status": data.get("next_week_status"),
        "changes_available": data.get("changes_available"),
        "refresh_minutes": coordinator.scan_interval,
        "refresh_source": data.get("refresh_source"),
        "refresh_push_at": data.get("refresh_push_at"),
        "fetched_at": data.get("fetched_at"),
        "source_updated_at": data.get("source_updated_at"),
        "published_days": len(data.get("days", [])),
        "lesson_slots": sum(len(d["lessons"]) for d in data.get("days", [])),
        "changes": len(data.get("changes", [])),
    }
