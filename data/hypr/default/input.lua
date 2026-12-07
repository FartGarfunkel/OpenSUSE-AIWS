-- Input. Adapted from Omarchy's default/hypr/input.lua (MIT).
-- Omarchy reads the keyboard layout from Arch's vconsole; openSUSE's installer
-- (YaST/Agama) stores it with localectl, so read the X11 keymap from there.
-- https://wiki.hypr.land/Configuring/Basics/Variables/#input

local function system_keymap()
  local keymap = { layout = "us", variant = "", options = "" }
  local pipe = io.popen("localectl status 2>/dev/null")
  if not pipe then
    return keymap
  end
  for line in pipe:lines() do
    local key, value = line:match("^%s*X11 (%a+):%s*(.-)%s*$")
    if key == "Layout" and value ~= "" and value ~= "n/a" then
      keymap.layout = value
    elseif key == "Variant" and value ~= "n/a" then
      keymap.variant = value
    elseif key == "Options" and value ~= "n/a" then
      keymap.options = value
    end
  end
  pipe:close()
  return keymap
end

local keymap = system_keymap()

-- Hyprland resolves bindings against the first layout. A non-Latin first layout
-- would leave SUPER + W and friends dead, so put us first and toggle with both Alts
-- (Omarchy does the same).
local non_latin = " am ara bg by ge gr il in ir kz mk mn ru rs th ua "
local first = keymap.layout:match("^[^,]*")
if non_latin:find(" " .. first .. " ", 1, true) then
  keymap.layout = "us," .. keymap.layout
  keymap.variant = "," .. keymap.variant
  keymap.options = (keymap.options ~= "" and keymap.options .. "," or "") .. "grp:alts_toggle"
end

hl.config({
  input = {
    kb_layout = keymap.layout,
    kb_variant = keymap.variant,
    kb_model = "",
    kb_options = keymap.options,
    kb_rules = "",
    follow_mouse = 1,
    sensitivity = 0,

    repeat_rate = 40,
    repeat_delay = 250,
    numlock_by_default = true,

    touchpad = {
      natural_scroll = false,
      clickfinger_behavior = true,
      scroll_factor = 0.4,
    },
  },

  misc = {
    key_press_enables_dpms = true,
    mouse_move_enables_dpms = true,
  },
})

-- Three-finger swipe changes workspace.
hl.gesture({ fingers = 3, direction = "horizontal", action = "workspace" })

-- Scroll nicely in terminals.
aiws.window("(Alacritty|kitty|foot|aiws.*)", { scroll_touchpad = 1.5 })
aiws.window("com.mitchellh.ghostty", { scroll_touchpad = 0.2 })
