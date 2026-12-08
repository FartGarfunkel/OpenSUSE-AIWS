# Your phone: texts and RCS chats (KDE Connect)

OpenSUSE AIWS ships KDE Connect (Plasma installs) with its firewall ports open, plus
**Messages**: one window for your phone's texts (SMS/MMS) *and* chats (RCS).

## Set up once

1. Install **KDE Connect** on the phone (Play Store or F-Droid), same Wi-Fi as the PC.
2. Pair: System Settings > KDE Connect (or accept the request on the phone).
3. On the phone, in KDE Connect > this PC > Plugin settings, keep **Notification sync**
   on and allow **Contacts synchronizer** (names instead of numbers in Messages).

## Why RCS needs extra help

Android shares SMS and MMS with other apps, so KDE Connect's SMS window shows those.
Google Messages keeps RCS chats ("chat messages") to itself; they reach the PC only as
notifications, shown live and then gone. AIWS keeps them:

* `aiws-phone.service` (every login) records each message notification from the phone's
  Messages app in `~/.local/share/aiws/phone/messages.sqlite` (only you can read it; nothing
  leaves the PC).
* **Messages** (app menu, or `aiws phone messages`) shows texts and chats together; a chat
  with someone you also text is one conversation.

## Replying

| Conversation | Sent as | How |
|---|---|---|
| A chat whose notification is still on the phone | **RCS** | the phone's own notification reply (Google Messages sends it) |
| A chat whose notification is gone | SMS | KDE Connect, to the chat's number (needs synced contacts); the box says so first |
| A text conversation | SMS | KDE Connect |

Limits, all from Android: chat messages you type *on the phone* raise no notification, so they
do not show here; chats from before the PC first saw them are not here either. **Google
Messages for Web** (button in Messages, or `aiws phone web`) has the complete RCS history.

## Commands

```
aiws phone            KDE Connect status: firewall, phones, chats kept
aiws phone messages   the Messages window
aiws phone web        Google Messages for Web in an app window
aiws phone firewall   open KDE Connect's ports again
```
