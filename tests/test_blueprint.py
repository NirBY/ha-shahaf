from datetime import timedelta
from pathlib import Path

import pytest
from homeassistant.components.automation.config import AUTOMATION_BLUEPRINT_SCHEMA
from homeassistant.components.blueprint.models import Blueprint, BlueprintInputs
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from homeassistant.util import yaml


@pytest.mark.parametrize(
    ("language", "title", "footer"),
    [
        (None, "שחף — ביטול שיעור", "הודעת בית הספר"),
        ("he", "שחף — ביטול שיעור", "הודעת בית הספר"),
        ("en", "Shahaf — Lesson cancelled", "This school notice"),
        ("ar", "Shahaf — إلغاء حصة", "ينطبق إشعار المدرسة"),
        ("ru", "Shahaf — Отмена урока", "Сообщение школы"),
        ("uk", "Shahaf — Скасування уроку", "Повідомлення школи"),
    ],
)
async def test_cancellation_blueprint_routes_only_new_explicit_notices(
    hass, language, title, footer
):
    path = Path("blueprints/automation/shahaf/cancellation_greenapi.yaml")
    blueprint = Blueprint(
        yaml.load_yaml(str(path)), expected_domain="automation", schema=AUTOMATION_BLUEPRINT_SCHEMA
    )
    inputs = {
        "changes_sensor": "sensor.shahaf_demo_changes",
        "class_label": "Demo child",
        "recipient": "+12345678900",
    }
    if language:
        inputs["language"] = language
    instance = BlueprintInputs(blueprint, {"use_blueprint": {"path": path.name, "input": inputs}})
    instance.validate()
    config = instance.async_substitute()
    calls = []

    async def record(call):
        calls.append(call.data)

    hass.services.async_register("notify", "greenapi", record)
    hass.states.async_set("sensor.shahaf_demo_changes", "0", {"items": []})
    assert await async_setup_component(hass, "automation", {"automation": [config]})
    await hass.async_block_till_done()
    tomorrow = (dt_util.now().date() + timedelta(days=1)).isoformat()
    cancellation = {"date": tomorrow, "heading": "שעור 1", "text": "Math (A) — ג׳\nביטול שיעור"}
    replacement = {"date": tomorrow, "heading": "שעור 2", "text": "ממלא מקום"}
    hass.states.async_set("sensor.shahaf_demo_changes", "2", {"items": [cancellation, replacement]})
    await hass.async_block_till_done()
    assert len(calls) == 1
    assert calls[0]["target"] == ["12345678900@c.us"]
    assert calls[0]["title"] == f"{title} — Demo child"
    assert f"Demo child | {tomorrow} | שעור 1\n{cancellation['text']}\n" in calls[0]["message"]
    assert footer in calls[0]["message"]
    hass.states.async_set(
        "sensor.shahaf_demo_changes",
        "2",
        {
            "items": [cancellation, replacement],
            "fetched_at": "later",
        },
    )
    await hass.async_block_till_done()
    assert len(calls) == 1
    hass.states.async_set(
        "sensor.shahaf_demo_changes",
        "unavailable",
        {
            "items": [cancellation, replacement],
            "data_stale": True,
        },
    )
    await hass.async_block_till_done()
    assert len(calls) == 1
