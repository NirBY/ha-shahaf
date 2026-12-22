import json
from pathlib import Path

import pytest
from homeassistant.helpers.translation import async_get_translations

from custom_components.shahaf.localization import calendar_labels, load_calendar_translations

COMPONENT = Path(__file__).resolve().parents[1] / "custom_components" / "shahaf"
LANGUAGES = ("ar", "en", "he", "ru", "uk")


def test_new_language_files_and_per_key_fallback(tmp_path):
    (tmp_path / "en.json").write_text(json.dumps({"events": "Events", "changes": "Changes"}))
    (tmp_path / "fr.json").write_text(json.dumps({"events": "Événements"}))
    (tmp_path / "fr-CA.json").write_text(json.dumps({"changes": "Modifications"}))
    translations = load_calendar_translations(tmp_path)
    assert calendar_labels(translations, "fr") == {"events": "Événements", "changes": "Changes"}
    assert calendar_labels(translations, "fr_CA") == {
        "events": "Événements",
        "changes": "Modifications",
    }
    assert calendar_labels(translations, "unknown") == translations["en"]


def test_bundled_calendar_translations_have_all_english_keys():
    translations = load_calendar_translations()
    assert set(LANGUAGES) <= translations.keys()
    for labels in translations.values():
        assert labels.keys() == translations["en"].keys()


def _flatten(strings, prefix):
    if isinstance(strings, str):
        assert strings.strip(), prefix
        return {prefix: strings}
    flat = {}
    for key, value in strings.items():
        flat.update(_flatten(value, f"{prefix}.{key}"))
    return flat


@pytest.mark.parametrize("language", LANGUAGES)
async def test_ha_serves_complete_setup_options_and_entity_translations(hass, language):
    """Check the actual HA loader so silent fallback cannot hide a missing translation."""

    def read_strings():
        source = json.loads((COMPONENT / "strings.json").read_text(encoding="utf-8"))
        localized = json.loads(
            (COMPONENT / "translations" / f"{language}.json").read_text(encoding="utf-8")
        )
        return source, localized

    source, localized = await hass.async_add_executor_job(read_strings)
    english = _flatten(source, "component.shahaf")
    expected = _flatten(localized, "component.shahaf")
    assert expected.keys() == english.keys()
    if language == "en":
        assert expected == english
    else:
        assert (
            localized["config"]["step"]["user"]["title"]
            != source["config"]["step"]["user"]["title"]
        )
    actual = {}
    for category in source:
        actual.update(await async_get_translations(hass, language, category, {"shahaf"}))
    assert {key: actual[key] for key in expected} == expected
