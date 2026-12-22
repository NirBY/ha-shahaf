"""The app can publish multiple activities in one dated events row."""

from datetime import date

from custom_components.shahaf.model import notice_time_range, parse_week
from tests.conftest import week_payload

WEEK = date(2026, 11, 22)
TITLE = ":7::::bold::17::1:0"
TEACHER_HEADING = "3:7::::bold::::1:0"


def part(text, style=":7::::::::1:0"):
    return {"t": text, "s": {"s": style}}


def grouped_payload(parts):
    payload = week_payload(WEEK)
    views = {view["t"]: view for view in payload["views"]}
    views["מערכת"]["d"][0]["r"] = [
        {"h": [part(str(i)), part(f"{i + 7:02}:00"), part(f"{i + 7:02}:45")], "i": [part("Class")]}
        for i in range(1, 7)
    ]
    views["אירועים"]["d"] = [{"r": [{"h": [part("יום א 22 נובמבר")], "i": parts}]}]
    return payload


def test_three_timed_events_on_one_date_keep_separate_periods_and_teachers():
    parts = []
    for index, title in enumerate(("Workshop", "Debate", "Concert")):
        first = 1 + index * 2
        parts.extend(
            [
                part(title, TITLE),
                part(f"שעורים {first} - {first + 1}"),
                part("מורים מלווים", TEACHER_HEADING),
                part(f"שעור {first}   Teacher {index}"),
                part(""),
            ]
        )
    data = parse_week(grouped_payload(parts), WEEK)
    events = data["events"]
    assert [event["text"].splitlines()[0] for event in events] == ["Workshop", "Debate", "Concert"]
    assert all(event["date"] == WEEK.isoformat() for event in events)
    assert all(event["heading"] == "יום א 22 נובמבר" for event in events)
    for index, event in enumerate(events):
        assert event["text"].count("Teacher") == 1
        assert event["text"].endswith(f"Teacher {index}")
        start, end = notice_time_range(event, data["days"])
        assert (start.hour, start.minute, end.hour, end.minute) == (
            8 + index * 2,
            0,
            9 + index * 2,
            45,
        )


def test_concurrent_and_all_day_events_do_not_change_the_changes_feed():
    parts = [
        part("School day", TITLE),
        part("במשך כל היום"),
        part("Workshop", TITLE),
        part("שעור 1"),
        part("Concert", TITLE),
        part("שעור 1"),
    ]
    payload = grouped_payload(parts)
    changes = next(v for v in payload["views"] if v["t"] == "שינויים")
    changes["d"][0]["r"][1]["i"] = parts
    data = parse_week(payload, WEEK)
    all_day, workshop, concert = data["events"]
    assert notice_time_range(all_day, data["days"]) is None
    assert notice_time_range(workshop, data["days"]) == notice_time_range(concert, data["days"])
    assert notice_time_range(workshop, data["days"]) is not None
    assert len(data["changes"]) == 1
    assert data["changes"][0]["text"] == "\n".join(part["t"] for part in parts)


def test_uncertain_format_keeps_original_group_and_does_not_guess_time():
    parts = [
        part("Unknown header"),
        part("Workshop", TITLE),
        part("שעור 1"),
        part("Concert", TITLE),
        part("שעור 2"),
    ]
    data = parse_week(grouped_payload(parts), WEEK)
    (event,) = data["events"]
    assert event["text"] == "\n".join(part["t"] for part in parts)
    assert notice_time_range(event, data["days"]) is None
