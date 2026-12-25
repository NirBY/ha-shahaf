# Shahaf Timetable for Home Assistant · שחף מערכת שעות

English · [עברית](https://github.com/NirBY/ha-shahaf/blob/main/README.he.md) · [العربية](https://github.com/NirBY/ha-shahaf/blob/main/README.ar.md) · [Русский](https://github.com/NirBY/ha-shahaf/blob/main/README.ru.md) · [Українська](https://github.com/NirBY/ha-shahaf/blob/main/README.uk.md)

See your child's **school timetable**, **schedule changes** and **exams and events**
in separate Home Assistant calendars. Display only changes on a family dashboard
or use the GreenAPI blueprints for WhatsApp alerts about cancellations and substitutions.

משתמשים באפליקציית שחף מערכת שעות בבית הספר? הציגו ב־Home Assistant יומנים
נפרדים לשיעורים, לשינויים ולאירועים כולל מבחנים. אפשר לקבל התראות על ביטולי שיעורים והחלפות מורים.

This unofficial integration connects directly to Shahaf in Israel with the
student login for [שחף מערכת שעות on Google Play](https://play.google.com/store/apps/details?id=com.shahafsoft.timetableapp&hl=he).
You can leave the phone off. Requires Home Assistant **2026.2 or newer**.

<!-- ha-marketplace:exclude-start -->

[![Open Shahaf in Home Assistant Marketplace](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=NirBY&repository=ha-shahaf&category=integration)

[Installation instructions](#install) · [הוראות התקנה בעברית](README.he.md#התקנה)

<!-- ha-marketplace:exclude-end -->

## Refresh and notifications

Home Assistant checks Shahaf every **15 minutes** by default. Under **Configure**,
choose an interval of 5–1439 minutes per class or set **1440** for one daily
check at **06:00** in Home Assistant's time zone. Each class also refreshes
once on setup or reload. Use **Refresh** to check immediately.

Enable [direct notifications](docs/direct-notifications.md) to fetch the latest
data when a school notification arrives. A WhatsApp automation can send alerts
when the refreshed data shows a change.

## Languages

Setup, preferences, entity names and calendar labels are available in English,
Hebrew, Arabic, Russian and Ukrainian. Home Assistant uses your profile language
for setup forms. Shared calendar titles use the server language. Choose the
WhatsApp alert language separately in each automation. Names, subjects, period
headings and school notices keep their original wording.

<!-- ha-marketplace:exclude-start -->

## Install

[Open Shahaf in Marketplace or HACS](https://my.home-assistant.io/redirect/hacs_repository/?owner=NirBY&repository=ha-shahaf&category=integration).
If search does not show **Shahaf Timetable (שחף מערכת שעות)**, add it by link.

### Marketplace (Home Assistant 2026.11 and newer)

Open **Settings → Marketplace → Add from link** and enter
`https://github.com/NirBY/ha-shahaf`. Select **Add**, then **Install**. Connect
GitHub if prompted. Marketplace opens the integration setup after installation,
or tells you if a restart is required.

Marketplace replaces HACS in Home Assistant 2026.11 and supports the same
repository format. See the [official Marketplace guide](https://www.home-assistant.io/integrations/marketplace/).

### HACS custom repository (older Home Assistant versions)

1. In HACS, open **⋮ → Custom repositories**.
2. Add `https://github.com/NirBY/ha-shahaf`, category **Integration**.
3. Download **Shahaf Timetable (שחף מערכת שעות)** and restart Home Assistant.

### Manual installation

Download [shahaf.zip](https://github.com/NirBY/ha-shahaf/releases/latest/download/shahaf.zip)
from the latest release. Extract its contents into `/config/custom_components/shahaf/`
and restart Home Assistant. Check that `manifest.json` is directly in that folder.
Older versioned archives through v0.4.1 already include `custom_components/shahaf/`
and are extracted into `/config/`.

<!-- ha-marketplace:exclude-end -->

## Connect a class

If setup doesn't open after installation, go to **Settings → Devices & services
→ Add integration** and search for **Shahaf** or **שחף**. Use the school ID
(סמל מוסד), username and password from the student app. Select a campus and
class, then optionally give it a label such as the child's name.

### Preferred schools and classes

Add one entry per class. Select **Mark this school and class as preferred**
when choosing a class. Multiple classes can be preferred. Existing entries
default to preferred. If your preferences identify one school or campus,
Home Assistant suggests it the next time you add a class. Each entity exposes
the `preferred` attribute. These settings are local to Home Assistant and
leave favorites in the phone app unchanged.

Under **Settings → Devices & services → Shahaf Timetable**, select the entry.

- **Configure** lets you mark or clear the preference and set the refresh interval.
  Clearing the preference keeps the timetable and alerts active.
- **⋮ → Reconfigure** changes the school, campus, class or label. Leave both
  login fields blank to reuse saved credentials. Entity IDs stay the same,
  so connected automations follow the new class. Check any fixed dashboard labels.
- **⋮ → Delete** removes that entry and its entities. Remove any automations
  and history helpers you created for that class separately.

## Direct notifications and automatic refresh

The optional Firebase receiver runs in Home Assistant. Each class gets an
independent subscription. It works with the phone off and leaves the phone's
notification settings alone. Direct notifications work with any interval.
In daily mode, they never move the 06:00 check. If a notification is missed,
Home Assistant may only detect the change at the next daily check.

Supply the Shahaf project's Firebase **client** configuration in
`/config/shahaf_firebase.json`. Then turn on **Refresh on direct Shahaf
notifications** during class selection or under **Configure**. This option
defaults to off. See the [setup and verification guide](docs/direct-notifications.md).

On **Last refresh**, check `scan_interval` (minutes), `push_status` (connection)
and `last_push_at` (latest receipt this session). To verify a successful
notification refresh, look for `refresh_source: push` and a `refresh_push_at`
matching the notification's receipt time. Other sources are `startup`, `daily`,
`scheduled` and `manual`. For those, `refresh_push_at` is null.

## Entities

### Calendars

Each class provides separate **Timetable**, **Changes**, and **Events** calendars.
Changes contains only published schedule changes, including cancellations and
substitutions, with period numbers and the full notice text. Events contains exams
and school events. Select Changes alone on a family dashboard to exclude normal
lessons and the separate events feed.

The combined **All data** calendar remains available for existing dashboards.

Calendar labels use the base language for regional variants such as `ar-IL`,
`ru-RU` and `uk-UA`. Missing labels fall back to English.
All data combines timed lessons, exams, events, schedule changes (including the
school's cancellation text), and dated notices. Period numbers and the full
original text are retained in descriptions. Lessons without bell times appear
as all-day entries in All data. Undated notices are included in event descriptions,
without assigning them an invented date. Only published dates are shown.

The calendars appear automatically in Home Assistant's **Calendar** sidebar.
Select the desired calendars there. For a dashboard, edit a Calendar card and
add each class's desired calendar entity; use the entity picker because names depend
on your labels. Choose All data alone to avoid duplicating the separate calendars.

### WhatsApp alerts for lesson changes

[Import the lesson-change blueprint](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fraw.githubusercontent.com%2FNirBY%2Fha-shahaf%2Fmain%2Fblueprints%2Fautomation%2Fshahaf%2Flesson_changes_greenapi.yaml)
to receive a digest of new or edited schedule changes, including
cancellations and substitutions. A withdrawn notice prompts a schedule review.
Choose one **Schedule changes** sensor per automation. The first snapshot is
silent by default. Add a dedicated 255-character Text helper per class for
catch-up after downtime. See [setup and delivery details](docs/lesson-change-alerts.md).
Replace the cancellation-only automation for that recipient to avoid duplicates.
Both blueprints offer an **Alert language** dropdown. Hebrew is the default.
If you already use a blueprint, re-import it to get the new field.

### Cancellation-only alerts

[Import the cancellation blueprint](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fraw.githubusercontent.com%2FNirBY%2Fha-shahaf%2Fmain%2Fblueprints%2Fautomation%2Fshahaf%2Fcancellation_greenapi.yaml).
Create one automation per class, select its **Schedule changes** sensor, enter
a class/child label and an international WhatsApp number (digits only), and use
your existing GreenAPI notification action (default `notify.greenapi`). Credentials
stay in that notifier's configuration. The integration does not configure GreenAPI.

The blueprint sends newly added or changed explicit Hebrew cancellation notices
for today or later. Messages include the date, periods and original school text;
parallel groups are not assumed to apply to every student. Unchanged refreshes
do not resend messages. Startup establishes a baseline, so this example does not
backfill cancellations published while HA was stopped. A changed or removed and
later republished notice can send another alert. Detection runs when the class
data refreshes. Delivery depends on GreenAPI connectivity.

### Entities per class

| Entity | Contents |
| --- | --- |
| Published timetable sensor | Number of published slots; dated `schedule` attribute for the current and following week |
| Today / Tomorrow sensors | Slot counts and complete `lessons`, including teacher, room and change text |
| Schedule changes sensor | Dated replacement, cancellation and other notices as published by the school |
| Exams / Events / Notices sensors | Published entries with dates and original text |
| Lessons calendar | Timed slots, including all parallel subjects and published notes |
| Changes calendar | Published class changes, timed when their periods match the timetable |
| Events calendar | Exams and events; matched timetable times when available, otherwise all-day |
| All data calendar | Lessons, changes, exams, events and dated notices; undated notices in descriptions |
| Last refresh sensor / Refresh button | Data freshness and manual refresh |

Date-dependent values advance every minute
without making additional API calls. All school dates and times use
**Asia/Jerusalem**, including daylight-saving time.

Temporary connection and server errors get one retry. If the current week fails,
entities become unavailable and retain their last successful attributes with
`data_stale: true`. If only the following week fails, the current week stays
available. The timetable's `next_week_status` reports `available`, `unpublished`
or `unavailable`. A missing changes feed pauses change alerts. Invalid credentials
open Home Assistant's reauthentication flow. Unpublished dates have unknown counts.

## What the data means

Shahaf provides a **class timetable**, including parallel teaching groups. The
integration does not know which group a particular student attends. It preserves
the school's displayed subjects and notes, including changes and substitutions.
It does not infer that a notice cancels every parallel group in a time slot.

Only returned dates are exposed: lessons are not repeated into future weeks.
Missing bell times remain missing and are omitted from the timed calendar.
School events and changes use timetable start/end times when one explicit period
range can be matched completely to that class on the same date. Explicitly all-day
events, missing times, and ambiguous ranges stay all-day; no times are invented.
The description includes the original periods. When the school groups several
activities under one date, each clearly identified activity gets its own calendar
entry and time range. An exam may appear under **Events** if published there.

The parser reads the Hebrew timetable format returned by the app. An
unrecognized layout reports an error. The upstream API is unofficial and may change.

## Adding languages

Copy `custom_components/shahaf/calendar_translations/en.json` to `<language>.json`
in the same folder and translate its values, keeping the keys. No calendar logic
changes are needed. Missing translated keys fall back to English. For translated
setup forms and entity names, also copy and translate `translations/en.json`
using Home Assistant's translation format. Restart after adding translation files.
For WhatsApp messages, add the language to the `language` selector and the
`translations` mapping in each blueprint under `blueprints/automation/shahaf`.

## Credentials and development

The school login lives in Home Assistant's config entry. Shahaf session tokens
stay in memory. The optional receiver saves its own registration in Home
Assistant's private storage. Diagnostics exclude credentials, child names
and lesson text. The integration reads timetable data and manages only its
own notification registrations.

```console
pip install -r requirements-dev.txt
pytest -q
ruff check custom_components tests run_tests.py
```

On Windows use `python run_tests.py -q`; it adapts Unix-only test-framework imports
and the local event-loop socket pair. Linux CI runs the unmodified Home Assistant
test framework. Tests use fictional data.

The GitHub workflow also runs Hassfest and HACS validation.

Not affiliated with or endorsed by Shahaf or the Ministry of Education.
