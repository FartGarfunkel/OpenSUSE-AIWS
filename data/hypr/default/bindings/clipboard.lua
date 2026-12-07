-- Universal clipboard. Ported from Omarchy's default/hypr/bindings/clipboard.lua (MIT).
-- Ctrl+Insert / Shift+Insert copy and paste in terminals and GUI apps alike.
-- The history is cliphist (started by `aiws-hypr session-start`), shown in fuzzel.

local bind = aiws.bind

bind("SUPER + C", "Universal copy", hl.dsp.send_shortcut({ mods = "CTRL", key = "Insert" }))
bind("SUPER + V", "Universal paste", hl.dsp.send_shortcut({ mods = "SHIFT", key = "Insert" }))
bind("SUPER + X", "Universal cut", hl.dsp.send_shortcut({ mods = "CTRL", key = "X" }))
bind("SUPER + CTRL + V", "Clipboard history", "aiws-hypr clipboard")
