# Your phone: texts and RCS chats (KDE Connect)

OpenSUSE AIWS ships KDE Connect (Plasma installs) with its firewall ports open, plus
**Messages**: one window for your phone's texts (SMS/MMS) *and* chats (RCS).

## Set up once

1. Install **KDE Connect** on the phone (Play Store or F-Droid), same Wi-Fi as the PC.
2. Pair: System Settings > KDE Connect (or accept the request on the phone).
3. On the phone, in KDE Connect > this PC > Plugin settings, keep **Notification sync**
   on and allow **Contacts synchronizer** (names instead of numbers in Messages).

## Messages: Google Messages as an app

**Messages** (app menu, taskbar, `aiws phone messages`) is Google Messages for Web in your
browser's app window (Vivaldi by default, or any Chromium-based browser): no tabs or address
bar, its own taskbar entry with the Messages icon. Everything Google Messages does works:
live conversations, photos, GIFs, videos and voice messages, sending pictures (attach,
paste, drag and drop), reactions, group chats, the full history, RCS and SMS.

* Sign in once with the Google account your phone's Messages app uses.
* Opening Messages again brings the same window forward (never a second one).
* Once you have used it, it starts **minimized at login**, so messages arrive live.
* Why a browser and not a window of its own: Google refuses sign-in inside embedded web
  engines ("This browser or app may not be secure"); a real browser is what Google accepts.

## KDE Connect and RCS

KDE Connect gets what Android shares with other apps: SMS/MMS and the phone's notifications.
RCS chats reach it only as notifications, text only (no pictures), with a Reply field that
answers as RCS. AIWS keeps those notifications (`aiws-phone.service`), and **Phone texts
(KDE Connect)** (right-click Messages, or `aiws phone kdeconnect`) shows them next to the SMS
conversations, for phones without Google Messages.

Both on at once means two notifications per message (Messages' own, with pictures, and KDE
Connect's, with a Reply field). To keep one: in the KDE Connect app on the phone, Plugin
settings > Notification sync > untick Messages; or don't allow notifications in Messages.

## Commands

```
aiws phone            KDE Connect status: firewall, phones, chats kept
aiws phone messages   Messages (Google Messages app window)
aiws phone kdeconnect the phone's texts through KDE Connect
aiws phone firewall   open KDE Connect's ports again
```
