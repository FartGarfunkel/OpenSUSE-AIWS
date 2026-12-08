-- Universal clipboard. Ported from Omarchy 4.6's default/hypr/bindings/clipboard.lua (MIT).
-- Super + C / V / X / A work in every app: terminals (windows tagged "terminal" in
-- windows.lua) get Ctrl + Shift + C / V, everything else Ctrl + C / V.
-- The history is cliphist (started by `aiws-hypr session-start`), shown in fuzzel.

local bind = aiws.bind

-- Explicit key down, then key up 50 ms later: Hyprland's send_shortcut can leave the
-- synthetic key stuck or repeating (https://github.com/hyprwm/Hyprland/discussions/14099).
local function send_shortcut_once(mods, key)
  return function()
    hl.dispatch(hl.dsp.send_key_state({ mods = mods, key = key, state = "down" }))
    hl.timer(function()
      hl.dispatch(hl.dsp.send_key_state({ mods = mods, key = key, state = "up" }))
    end, { timeout = 50, type = "oneshot" })
  end
end

-- Dynamic tags carry a trailing "*".
local function active_window_is_terminal()
  local window = hl.get_active_window()
  if not window then
    return false
  end
  for _, tag in ipairs(window.tags or {}) do
    if tag:gsub("%*$", "") == "terminal" then
      return true
    end
  end
  return false
end

local function universal_clipboard_shortcut(default_mods, default_key, terminal_mods, terminal_key)
  return function()
    if active_window_is_terminal() then
      send_shortcut_once(terminal_mods, terminal_key)()
    else
      send_shortcut_once(default_mods, default_key)()
    end
  end
end

bind("SUPER + A", "Select all", send_shortcut_once("CTRL", "A"))
bind("SUPER + C", "Universal copy", universal_clipboard_shortcut("CTRL", "C", "CTRL SHIFT", "C"))
aiws.universal_paste = universal_clipboard_shortcut("CTRL", "V", "CTRL SHIFT", "V")
bind("SUPER + V", "Universal paste", aiws.universal_paste)
bind("SUPER + X", "Universal cut", send_shortcut_once("CTRL", "X"))
bind("SUPER + CTRL + V", "Clipboard history", "aiws-hypr clipboard")
