"""Exercise the actual HA blueprint schema, templates and actions with a mock notifier."""

from datetime import timedelta
from pathlib import Path

import pytest
from homeassistant.components.automation.config import AUTOMATION_BLUEPRINT_SCHEMA
from homeassistant.components.blueprint.models import Blueprint, BlueprintInputs
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from homeassistant.util import yaml

SENSOR = "sensor.shahaf_demo_changes"
HELPER = "input_text.lesson_history"
FILE = Path("blueprints/automation/shahaf/lesson_changes_greenapi.yaml")


def notice(heading, text, *, offset=1):
    day = dt_util.now().date() + timedelta(days=offset)
    return {"date": day.isoformat(), "heading": heading, "text": text}


async def update(hass, items, *, stale=False, **extra):
    hass.states.async_set(
        SENSOR,
        "unavailable" if stale else str(len(items)),
        {"class_name": "ז - 6", "items": items, "data_stale": stale, **extra},
    )
    await hass.async_block_till_done()


async def install(hass, *, stored=None, **options):
    """Load the published YAML with HA's own blueprint and automation code."""
    blueprint = Blueprint(
        yaml.load_yaml(str(FILE)), expected_domain="automation", schema=AUTOMATION_BLUEPRINT_SCHEMA
    )
    inputs = {"changes_sensor": SENSOR, "recipient": "+1 (202) 555-0123", **options}
    if stored is not None:
        assert await async_setup_component(
            hass, "input_text", {"input_text": {"lesson_history": {"max": 255}}}
        )
        if stored:
            await hass.services.async_call(
                "input_text", "set_value", {"entity_id": HELPER, "value": stored}, blocking=True
            )
        inputs["history_helper"] = HELPER
    config = BlueprintInputs(blueprint, {"use_blueprint": {"path": FILE.name, "input": inputs}})
    config.validate()
    calls = []

    async def record(call):
        calls.append(call.data)

    hass.services.async_register("notify", "greenapi", record)
    assert await async_setup_component(
        hass, "automation", {"automation": [config.async_substitute()]}
    )
    await hass.async_block_till_done()
    assert len(hass.states.async_all("automation")) == 1
    return calls


async def test_daily_changes_digest_with_edits_and_withdrawals(hass):
    calls = await install(hass, class_label="Demo child")
    old = notice("שעור 2", "old notice")
    tomorrow = notice("שעור 1", "Math\nביטול שיעור")
    replacement = notice("שעורים 3 - 4", "Teacher A\nממלא מקום של\nTeacher B")
    expired = notice("שעור 5", "expired", offset=-1)
    await update(hass, [old])
    assert not calls
    await update(hass, [old, tomorrow, replacement, expired, tomorrow])
    assert len(calls) == 1
    assert calls[0]["target"] == ["12025550123@c.us"]
    message = calls[0]["message"]
    assert "Demo child" in message and "ז - 6" in message
    assert tomorrow["date"] in message and tomorrow["heading"] in message
    assert message.count("Math") == 1 and "החלפת מורה" in message
    assert "old notice" not in message and "expired" not in message
    await update(hass, [old, replacement, tomorrow], timestamp="later")
    assert len(calls) == 1
    edited = {**tomorrow, "text": "room changed"}
    await update(hass, [old, edited, replacement])
    assert len(calls) == 2 and "room changed" in calls[-1]["message"]
    assert "Teacher A" not in calls[-1]["message"]
    await update(hass, [old, replacement])
    assert len(calls) == 3 and "הוסרו" in calls[-1]["message"]


@pytest.mark.parametrize(
    ("language", "title", "grade", "cancel", "substitute", "change", "withdrawn"),
    [
        (
            None,
            "שחף — שינויים במערכת",
            "כיתה",
            "ביטול שיעור",
            "החלפת מורה",
            "שינוי במערכת",
            "הוסרו",
        ),
        (
            "he",
            "שחף — שינויים במערכת",
            "כיתה",
            "ביטול שיעור",
            "החלפת מורה",
            "שינוי במערכת",
            "הוסרו",
        ),
        (
            "en",
            "Shahaf — Schedule changes",
            "Class",
            "Lesson cancelled",
            "Substitute teacher",
            "Schedule change",
            "removed",
        ),
        (
            "ar",
            "Shahaf — تغييرات الجدول الدراسي",
            "الصف",
            "إلغاء حصة",
            "معلم بديل",
            "تغيير في الجدول",
            "حُذفت",
        ),
        (
            "ru",
            "Shahaf — Изменения в расписании",
            "Класс",
            "Отмена урока",
            "Замена учителя",
            "Изменение в расписании",
            "удалено",
        ),
        (
            "uk",
            "Shahaf — Зміни в розкладі",
            "Клас",
            "Скасування уроку",
            "Заміна вчителя",
            "Зміна в розкладі",
            "видалено",
        ),
    ],
)
async def test_digest_language_and_school_punctuation(
    hass, language, title, grade, cancel, substitute, change, withdrawn
):
    calls = await install(
        hass, class_label="Student", **({"language": language} if language else {})
    )
    await update(hass, [])
    items = [
        notice("שעור 1", "Math (A) — ג׳\nביטול שיעור"),
        notice("שעור 2", "ממלא מקום של\nTeacher B"),
        notice("", "Room 3"),
    ]
    await update(hass, items)
    assert len(calls) == 1
    assert calls[0]["title"] == f"{title} — Student · {grade} ז - 6"
    message, day = calls[0]["message"], items[0]["date"]
    assert f"❌ {cancel} · {day} · שעור 1\n{items[0]['text']}\n" in message
    assert f"🔄 {substitute} · {day} · שעור 2\n{items[1]['text']}\n" in message
    assert f"📅 {change} · {day}\nRoom 3\n" in message
    await update(hass, list(reversed(items)), timestamp="later")
    assert len(calls) == 1
    await update(hass, items[:2])
    assert len(calls) == 2 and withdrawn in calls[1]["message"]
    assert f"• {day}\n" in calls[1]["message"]


async def test_helper_baselines_silently_and_recovers_after_unavailability(hass):
    calls = await install(hass, stored="")
    existing = notice("שעור 1", "English")
    new = notice("שעור 4", "Room change")
    await update(hass, [existing])
    assert not calls
    snapshot = hass.states.get(HELPER).state
    assert snapshot.startswith("v1:") and "English" not in snapshot
    await update(hass, [], stale=True)
    assert not calls and hass.states.get(HELPER).state == snapshot
    await update(hass, [existing, new])
    assert len(calls) == 1 and "Room change" in calls[0]["message"]
    assert "English" not in calls[0]["message"]
    assert "ז - 6" in calls[0]["title"]
    await update(hass, [new, existing], timestamp="later")
    assert len(calls) == 1
    hass.states.async_remove(SENSOR)
    await hass.async_block_till_done()
    await update(hass, [new, existing])
    assert len(calls) == 1
    hass.states.async_remove(SENSOR)
    await hass.async_block_till_done()
    await update(hass, [new, existing, notice("שעור 6", "New while offline")])
    assert len(calls) == 2 and "New while offline" in calls[-1]["message"]
    assert "Room change" not in calls[-1]["message"]


async def test_optional_initial_digest_and_large_list_dedup(hass):
    calls = await install(hass, stored="", send_initial=True)
    items = [notice(f"שעור {i}", f"Change #{i}") for i in range(15)]
    await update(hass, items)
    assert len(calls) == 1 and "Change #14" in calls[0]["message"]
    assert hass.states.get(HELPER).state.startswith("bulk:")
    await update(hass, list(reversed(items)))
    assert len(calls) == 1
    await update(hass, [*items, notice("שעור 6", "New addition")])
    assert len(calls) == 2 and "New addition" in calls[-1]["message"]
    assert "Change #" not in calls[-1]["message"]


async def test_unchanged_startup_then_offline_change(hass):
    await update(hass, [notice("שעור 3", "Already published")])
    calls = await install(hass, stored="")
    automation = hass.states.async_all("automation")[0].entity_id
    await hass.services.async_call(
        "automation", "trigger", {"entity_id": automation}, blocking=True
    )
    await hass.async_block_till_done()
    assert hass.states.get(HELPER).state.startswith("v1:c")
    assert not calls
    hass.states.async_remove(SENSOR)
    await hass.async_block_till_done()
    await update(hass, [notice("שעור 3", "Already published"), notice("שעור 1", "First change")])
    assert len(calls) == 1
    assert "Already published" not in calls[0]["message"]
    assert "First change" in calls[0]["message"]


async def test_missing_feed_keeps_history_and_reconfigure_starts_new_baseline(hass):
    calls = await install(hass, stored="")
    scope = {"school_id": "123456", "campus_code": 1, "class_id": 6}
    old = notice("שעור 1", "old class")
    await update(hass, [old], **scope)
    original = hass.states.get(HELPER).state
    await update(hass, [], changes_available=False, **scope)
    assert hass.states.get(HELPER).state == original
    hass.states.async_set(SENSOR, "0", scope)
    await hass.async_block_till_done()
    assert hass.states.get(HELPER).state == original
    await update(hass, [old], **scope)
    assert not calls
    for key, value in (("school_id", "123457"), ("campus_code", 2), ("class_id", 7)):
        scope[key] = value
        new = notice("שעור 3", f"New class {key}")
        await update(hass, [new], **scope)
        assert not calls
        assert hass.states.get(HELPER).state != original
        original = hass.states.get(HELPER).state
    await update(hass, [new, notice("שעור 4", "Substitution")], **scope)
    assert len(calls) == 1 and "Substitution" in calls[0]["message"]
    assert "old class" not in calls[0]["message"]
