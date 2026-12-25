# Shahaf Timetable validation

## Release packaging from 0.4.2

Run `python script/build_release.py` from a checkout of the validated commit.
It uses the committed integration directory as the archive root and verifies
the Marketplace filename, integration name, domain and essential files.
Attach `dist/shahaf.zip` to the matching GitHub release before publishing it.
Marketplace and HACS extract the ZIP directly into `custom_components/shahaf/`.

GitHub counts downloads of each release asset separately. These counts include
repeat downloads and updates. They cannot identify unique installations or
recover previous installs from source archives.

## Version 0.4.1

The offline tests use locally generated, authenticated Web Push messages to
check padded and unpadded headers, additional header parameters and rejection
of corrupted contents. The Home Assistant tests cover a notification before
the daily check, a manual refresh between checks, the next day's check, and
timer cleanup on unload. They also verify that a later interval refresh
cannot inherit a previous notification's timestamp.

## Version 0.4.0

Home Assistant's translation loader resolves the setup, preferences and entity
strings for Arabic, English, Hebrew, Russian and Ukrainian. Calendar tests check
regional language codes, and both GreenAPI blueprints run with simulated
notifiers for each language.

Receiver tests cover two classes, reconnects, duplicate messages, notification
bursts, class reassignment, removal and scheduled polling during an outage.
These tests inject notifications into a local client. A live Firebase connection
and a successful Shahaf registration are separate from delivery of a real
school message.

## Version 0.3.0

47 automated tests passed locally. Coverage includes first install, saving
multiple preferences, reconfiguring a class while keeping entity IDs, clearing
a preference and removing an entry. Notification tests use a simulated notifier
to check additions, edits, withdrawals, duplicate suppression and recovery after
downtime. They do not establish WhatsApp delivery.

Additional checks cover a missing changes tab, temporary connection failures,
partial timetable availability and multiple events grouped under one date.
The parser was also checked against the Android app for two classes.

## Original installation on 22 November 2026

### First install and initialization

- Passed the complete Home Assistant setup flow: credentials → campus → class.
- Created two distinct class entries on Home Assistant 2026.11.2.
- Both entries reached `loaded`, with 22 registered entities in total.
- Verified configuration before the initial Home Assistant restart.
- Verified the options flow, reload and unchanged entity IDs.
- Retrieved the lesson calendars through Home Assistant's calendar API.
- Verified manual refresh and fresh state attributes.

### Original automated checks

16 tests passed against Home Assistant 2026.2.3 with the Windows test launcher.
Coverage includes the full setup and reload lifecycle, duplicate classes,
credential recovery, transport failure handling, session renewal, exact API
routes, calendar boundaries, parallel groups, missing times, year boundaries,
and Israel daylight-saving offsets. Ruff and Python compilation passed.

Linux tests, Hassfest and the nine enabled HACS checks passed for version 0.1.0.
That release skipped the Brands check. Version 0.1.1 bundles the original app
icon in the integration's `brand` directory and enables the Brands check too.
The GitHub workflow validates each published revision. Default HACS catalog
inclusion is a separate review and is not claimed by these checks.

## Data and privacy checks

The live client independently authenticated two class sessions and retrieved
the current and following week's data. No phone is required at runtime.
Public files were checked for the supplied credentials, access token, private
server address, and live school identifier; none are included. Tests contain
fictional data. APKs, analysis output, access tokens and live responses remain
in the ignored local research directory and are excluded from release ZIPs.
