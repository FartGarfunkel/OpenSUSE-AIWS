-- Volume, brightness and media keys. Ported from Omarchy's default/hypr/bindings/media.lua (MIT).
-- Omarchy's swayosd OSD is not packaged for Tumbleweed, so `aiws-hypr volume|brightness`
-- changes the level with wpctl/brightnessctl and shows a mako progress notification.

local bind = aiws.bind
local held = { locked = true, repeating = true }
local locked = { locked = true }

bind("XF86AudioRaiseVolume", "Volume up", "aiws-hypr volume +5", held)
bind("XF86AudioLowerVolume", "Volume down", "aiws-hypr volume -5", held)
bind("XF86AudioMute", "Mute", "aiws-hypr volume mute", locked)
bind("XF86AudioMicMute", "Mute microphone", "aiws-hypr volume mic-mute", locked)
bind("XF86MonBrightnessUp", "Brightness up", "aiws-hypr brightness +5%", held)
bind("XF86MonBrightnessDown", "Brightness down", "aiws-hypr brightness 5%-", held)
bind("SHIFT + XF86MonBrightnessUp", "Brightness maximum", "aiws-hypr brightness 100%", held)
bind("SHIFT + XF86MonBrightnessDown", "Brightness minimum", "aiws-hypr brightness 1%", held)
bind("XF86KbdBrightnessUp", "Keyboard brightness up", "brightnessctl -d '*::kbd_backlight' set +33%", held)
bind("XF86KbdBrightnessDown", "Keyboard brightness down", "brightnessctl -d '*::kbd_backlight' set 33%-", held)

-- Precise 1% steps with Alt.
bind("ALT + XF86AudioRaiseVolume", "Volume up precise", "aiws-hypr volume +1", held)
bind("ALT + XF86AudioLowerVolume", "Volume down precise", "aiws-hypr volume -1", held)
bind("ALT + XF86MonBrightnessUp", "Brightness up precise", "aiws-hypr brightness +1%", held)
bind("ALT + XF86MonBrightnessDown", "Brightness down precise", "aiws-hypr brightness 1%-", held)

-- Media (playerctl).
bind("XF86AudioNext", "Next track", "playerctl next", locked)
bind("XF86AudioPause", "Pause", "playerctl play-pause", locked)
bind("XF86AudioPlay", "Play", "playerctl play-pause", locked)
bind("XF86AudioPrev", "Previous track", "playerctl previous", locked)
