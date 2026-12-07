-- Menus, captures, notifications and toggles.
-- Ported from Omarchy's default/hypr/bindings/utilities.lua (MIT). Omarchy's
-- shell panels and omarchy-* scripts become fuzzel menus, makoctl, grim/slurp/
-- swappy, hyprpicker and `aiws-hypr` subcommands. Super + Ctrl + X / L / M belong
-- to AIWS (see bindings/aiws.lua), so locking moves to Super + Ctrl + Alt + L.

local bind = aiws.bind

-- Menus
bind("SUPER + SPACE", "Launch apps", "aiws-hypr launcher")
bind("SUPER + ALT + SPACE", "AIWS menu", "aiws-hypr menu")
bind("SUPER + ESCAPE", "System menu", "aiws-hypr menu system")
bind("XF86PowerOff", "Power menu", "aiws-hypr menu system", { locked = true })
bind("SUPER + CTRL + C", "Capture menu", "aiws-hypr menu capture")
bind("SUPER + K", "Show key bindings", "aiws-hypr keybindings")
bind("XF86Calculator", "Calculator", "aiws-hypr calculator")

-- Aesthetics
bind("SUPER + SHIFT + SPACE", "Toggle top bar", "pkill -SIGUSR1 -x waybar")
bind("SUPER + BACKSPACE", "Toggle window transparency", hl.dsp.window.tag({ tag = "transparent" }))
local gaps_off = false
bind("SUPER + SHIFT + BACKSPACE", "Toggle window gaps", function()
  gaps_off = not gaps_off
  hl.config({ general = { gaps_in = gaps_off and 0 or 5, gaps_out = gaps_off and 0 or 10 } })
end)

-- Notifications (mako)
bind("SUPER + comma", "Dismiss last notification", "makoctl dismiss")
bind("SUPER + SHIFT + comma", "Dismiss all notifications", "makoctl dismiss --all")
bind("SUPER + CTRL + comma", "Toggle silencing notifications", "aiws-hypr dnd")
bind("SUPER + ALT + comma", "Invoke last notification", "makoctl invoke")
bind("SUPER + SHIFT + ALT + comma", "Restore last notification", "makoctl restore")

-- Toggles
bind("SUPER + CTRL + I", "Toggle locking/dimming on idle", "aiws-hypr idle toggle")

-- Captures
bind("PRINT", "Screenshot (region, then annotate)", "aiws-hypr screenshot region")
bind("SHIFT + PRINT", "Screenshot (whole screen)", "aiws-hypr screenshot screen")
bind("SUPER + CTRL + ALT + C", "Screenshot (region, then annotate)", "aiws-hypr screenshot region")
bind("SUPER + PRINT", "Color picker", "pkill -x hyprpicker || hyprpicker -a")

-- Information without the bar
bind("SUPER + CTRL + ALT + T", "Show time", "aiws-hypr notify time")
bind("SUPER + CTRL + ALT + B", "Show battery remaining", "aiws-hypr notify battery")

-- Control panels
bind("SUPER + CTRL + A", "Audio controls", "aiws-hypr audio")
bind("SUPER + CTRL + B", "Bluetooth controls", "aiws-hypr bluetooth")
bind("SUPER + CTRL + W", "Network controls", "aiws-hypr network")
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
bind("SUPER + CTRL + ALT + L", "Lock system", "aiws-hypr lock")
