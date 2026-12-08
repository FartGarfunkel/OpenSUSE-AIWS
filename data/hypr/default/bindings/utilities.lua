-- Menus, captures, notifications and toggles.
-- Ported from Omarchy's default/hypr/bindings/utilities.lua (MIT). Omarchy's
-- shell panels and omarchy-* scripts become fuzzel menus, makoctl, grim/slurp/
-- swappy, hyprpicker and `aiws-hypr` subcommands. Keys follow Omarchy 4.6 (Super + Ctrl
-- + N network, Super + Ctrl + L lock, the Super + comma notification family); Super +
-- Ctrl + X is the AIWS Control Center (Omarchy's agents panel, see bindings/aiws.lua).

local bind = aiws.bind

-- Menus
bind("SUPER + SPACE", "Launch apps", "aiws-hypr launcher")
bind("SUPER + ALT + SPACE", "AIWS menu", "aiws-hypr menu")
bind("SUPER + ESCAPE", "System menu", "aiws-hypr menu system")
bind("XF86PowerOff", "Power menu", "aiws-hypr menu system", { locked = true })
bind("SUPER + CTRL + C", "Capture menu", "aiws-hypr menu capture")
bind("SUPER + K", "Show key bindings", "aiws-hypr keybindings")
bind("XF86Calculator", "Calculator", "aiws-hypr calculator")
bind("SUPER + SHIFT + Q", "Calculator", "aiws-hypr calculator")
-- Omarchy 4.6: input language, and dictation on Alt + Space (also Super + Shift + D)
bind("SUPER + I", "Switch input language", "hyprctl switchxkblayout all next")
bind("SUPER + SHIFT + I", "Switch input language back", "hyprctl switchxkblayout all prev")
bind("ALT + SPACE", "Toggle dictation", "aiws dictate")
-- Omarchy's theme menu keys: AIWS Geeko and Omarchy's themes, everywhere at once
bind("SUPER + SHIFT + CTRL + SPACE", "Theme menu", aiws.launch("aiws theme pick"))
bind("SUPER + CTRL + T", "Theme menu", aiws.launch("aiws theme pick"))

-- Aesthetics
bind("SUPER + SHIFT + SPACE", "Toggle top bar", "pkill -SIGUSR1 -x waybar")
bind("SUPER + BACKSPACE", "Toggle window transparency", hl.dsp.window.tag({ tag = "transparent" }))
local gaps_off = false
bind("SUPER + SHIFT + BACKSPACE", "Toggle window gaps", function()
  gaps_off = not gaps_off
  hl.config({ general = { gaps_in = gaps_off and 0 or 5, gaps_out = gaps_off and 0 or 10 } })
end)

-- Notifications (mako)
bind("SUPER + comma", "Act on (or dismiss) the last notification", "makoctl invoke || makoctl dismiss")
bind("SUPER + SHIFT + comma", "Dismiss all notifications", "makoctl dismiss --all")
bind("SUPER + CTRL + comma", "Pick a notification action", "makoctl menu fuzzel --dmenu --prompt 'Action: '")
bind("SUPER + ALT + comma", "Dismiss last notification", "makoctl dismiss")
bind("SUPER + SHIFT + ALT + comma", "Bring back the last notification", "makoctl restore")
bind("SUPER + CTRL + ALT + comma", "Toggle silencing notifications", "aiws-hypr dnd")

-- Toggles
bind("SUPER + CTRL + I", "Toggle locking/dimming on idle", "aiws-hypr idle toggle")

-- Captures
bind("PRINT", "Screenshot (region, then annotate)", "aiws-hypr screenshot region")
bind("SUPER + CTRL + PRINT", "Copy the text in a region (OCR)", "aiws-hypr screenshot text")
bind("SHIFT + PRINT", "Screenshot (whole screen)", "aiws-hypr screenshot screen")
bind("SUPER + CTRL + ALT + C", "Screenshot (region, then annotate)", "aiws-hypr screenshot region")
bind("SUPER + PRINT", "Color picker", "pkill -x hyprpicker || hyprpicker -a")

-- Information without the bar
bind("SUPER + CTRL + ALT + T", "Show time", "aiws-hypr notify time")
bind("SUPER + CTRL + ALT + B", "Show battery remaining", "aiws-hypr notify battery")

-- Control panels
bind("SUPER + CTRL + A", "Audio controls", "aiws-hypr audio")
bind("SUPER + CTRL + B", "Bluetooth controls", "aiws-hypr bluetooth")
bind("SUPER + CTRL + N", "Network controls", "aiws-hypr network")
bind("SUPER + SHIFT + T", "Activity (btop)", aiws.launch("kitty --class aiws-btop btop"))

-- Zoom
bind("SUPER + CTRL + Z", "Zoom in", function()
  local zoom = hl.get_config("cursor.zoom_factor") or 1
  hl.config({ cursor = { zoom_factor = zoom + 1 } })
end)
bind("SUPER + CTRL + ALT + Z", "Reset zoom", function()
  hl.config({ cursor = { zoom_factor = 1 } })
end)

-- Lock (in passwordless mode this only turns the screens off; see aiws-hypr lock)
bind("SUPER + CTRL + L", "Lock system", "aiws-hypr lock")
