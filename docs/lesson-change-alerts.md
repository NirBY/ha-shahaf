# WhatsApp alerts for Shahaf lesson changes

[Import the lesson-change blueprint](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fraw.githubusercontent.com%2FNirBY%2Fha-shahaf%2Fmain%2Fblueprints%2Fautomation%2Fshahaf%2Flesson_changes_greenapi.yaml)
or [view its YAML](../blueprints/automation/shahaf/lesson_changes_greenapi.yaml).

Each automation watches one class's **Schedule changes** sensor and sends a
WhatsApp summary through an existing GreenAPI notification action. Changes
include cancellations, substitutions and other dated notices published under
school schedule changes. The blueprint can't infer a cancellation from a missing
timetable entry. A notice may apply to only some teaching groups.

1. Import the blueprint and create an automation. Select the **Schedule changes**
   sensor for the class.
2. Enter the destination number with its country code. The default notifier is
   `notify.greenapi`. It must support WhatsApp chat IDs as a list of targets.
   Keep GreenAPI credentials in the notifier's configuration.
3. Choose **Alert language** for this automation. Hebrew is the default.
   English, Arabic, Russian and Ukrainian are also available. The original
   school text and period headings are preserved. Re-import the blueprint
   if the language selector is missing.
4. Leave the label blank to use the current device name and class. Enter a label
   if you prefer a fixed name.
5. For catch-up after restarts, create a **Text** helper under **Settings →
   Devices & services → Helpers**. Set the minimum length to 0 and maximum to 255.
   Leave it empty, without a fixed initial value, and choose it as the history
   helper. Use a separate helper per automation.
6. Save the automation. The first fresh snapshot establishes a baseline. With a
   helper, **Run actions** initializes it immediately. Turn on **Send current
   notices once** before initialization only if you want a real WhatsApp digest
   of current and upcoming notices. Clearing the helper resets that choice.

Existing cancellation-only automations remain supported. To switch to all
changes, replace the cancellation automation with this one, or point its
`use_blueprint.path` to `shahaf/lesson_changes_greenapi.yaml` if installed at
that path. Running both automations for one recipient can send duplicate
cancellation alerts.

## Delivery and catch-up

Home Assistant checks Shahaf every 15 minutes by default. In **Configure**,
choose 5–1439 minutes or set **1440** for one daily check at **06:00** in
Home Assistant's time zone. The optional [direct receiver](direct-notifications.md)
still refreshes the class when a notification arrives. In daily mode, a missed
notification can delay detection until the next daily check.

On **Last refresh**, `refresh_source: push` and a matching `refresh_push_at`
confirm that a notification triggered a successful refresh. The automation
checks **Schedule changes** when that sensor updates. A notification alone
doesn't generate a WhatsApp digest.

One digest covers changes in the latest refresh. It includes the date, period,
class and original notice text. An edited or withdrawn notice may trigger a
request to check the latest schedule. A withdrawal alone does not establish
that a lesson has been reinstated. Reordering, duplicate entries, past dates and
unavailable feeds do not trigger a digest. Changing school, campus or class
starts a new baseline.

Without a helper the automation compares consecutive live snapshots. With a
helper it remembers the last processed dates and hashed identifiers. A
255-character helper stores up to 13 active notices individually. Above that,
it stores one fingerprint of the entire list. Live updates still use individual
differences. After downtime, a changed large list can prompt a single request
to review the calendar. A notice that appeared and disappeared entirely while
offline cannot be recovered.

A successful notification action means Home Assistant handed off the message
to the notifier. It does not confirm receipt by WhatsApp. Check the automation
trace and GreenAPI delivery logs when diagnosing a missing message.
