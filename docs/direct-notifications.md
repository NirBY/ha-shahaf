# Refresh a class when a Shahaf notification arrives

The optional receiver connects Home Assistant directly to Firebase Cloud Messaging
using the [firebase-messaging Python client](https://pypi.org/project/firebase-messaging/).
It does not require a phone, Android notification access or a forwarding service.
Each class uses a separate installation ID and receiver token. Polling remains
active even if registration fails or a notification never arrives.

## Set up the receiver

1. Obtain the Firebase **client configuration** for the Shahaf project you
   are authorized to use. An unrelated Firebase project cannot receive
   notifications from Shahaf. The repository contains no project keys.
2. Save the following four fields in `/config/shahaf_firebase.json` alongside
   `configuration.yaml`. Replace all sample values. Keep the sender ID as a
   string. Never include a service account, private key, phone token or school
   password. Keep the file outside the public `www` directory.

   ```json
   {
     "project_id": "example-project",
     "app_id": "1:123456789:android:example",
     "messaging_sender_id": "123456789",
     "api_key": "YOUR_FIREBASE_CLIENT_API_KEY"
   }
   ```

3. Under **Settings → Devices & services → Shahaf Timetable**, select the
   class and open **Configure**. Turn on **Refresh on direct Shahaf
   notifications**. The checkbox is also available when choosing a new class.
   If the file is absent, only classes with an existing subscription show it.
4. Choose the class's check interval under **Configure**. The default is
   **15 minutes**. Values from 5 to 1439 set the interval in minutes.
   Select **1440** for one scheduled check every day at **06:00** in
   Home Assistant's time zone.

Direct notifications still trigger a refresh in daily mode and leave the
06:00 check in place. If a notification is missed, a change may go undetected
until the next daily check. Setup and each reload also fetch data once.
Press **Refresh** for an immediate manual check.

## Verify the connection

Open the class's **Last refresh** sensor.

| Sensor attribute | Meaning |
| --- | --- |
| `push_status: disabled` | Only scheduled and manual checks are active. |
| `push_status: connecting` | Home Assistant is registering or reconnecting. |
| `push_status: connected` | Shahaf accepted the registration and the Firebase connection logged in. |
| `push_status: retrying` | A connection or registration failed. Home Assistant will try again. |
| `last_push_at` | Time of the last notification received since this class loaded. It starts empty. |
| `scan_interval` | Configured interval in minutes. The value `1440` selects the daily check. |
| `refresh_source` | Latest successful refresh trigger. Values are `startup` (setup or reload), `daily` (06:00), `scheduled` (shorter interval), `manual` or `push`. |
| `refresh_push_at` | Receipt time of the notification that triggered the latest successful refresh. Null for every other source. |

To verify actual delivery, listen for `shahaf_notification` in **Developer
tools → Events** and wait for a real school notification. The event contains
`entry_id`, `class_id` and `received_at`. To protect student privacy, the
receiver discards the message body. The official app may receive messages
that the independent client does not. A successful connection alone cannot
confirm delivery.

Home Assistant groups notifications arriving within two seconds, then reads
the affected class's published data. Verify that **Last refresh** advanced
after receipt, `refresh_source` is `push` and `refresh_push_at` matches the
event's `received_at` (the latest receipt in a burst). Check that **Schedule
changes** is available and its `last_update` matches that refresh. The
[WhatsApp blueprint](lesson-change-alerts.md) compares published notices
and skips unchanged data. It never forwards a Firebase message directly.

Turning off the option stops the local listener and requests removal of that
class's subscription. Deleting the class also removes the saved receiver
credentials. Changing schools or classes creates a new subscription.
