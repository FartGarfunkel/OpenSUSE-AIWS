-- Title bars on floating windows, with minimize / tile / maximize / close buttons; drag the
-- bar to move the window, double-click to maximize. Like Omarchy 4.6, whose bars come
-- from its own hyprbars fork (omarchy-hyprland-titlebars): tiled windows stay bare
-- (tiling takes the bar away, Super + T floats a window and brings it back).
-- This uses Tumbleweed's hyprland-plugin-hyprbars, which openSUSE rebuilds with every
-- Hyprland update. Without it (or if it does not load) windows simply have no bar.

local PLUGIN = "/usr/lib64/hyprland/plugins/hyprbars.so"

local function installed()
  local f = io.open(PLUGIN, "r")
  if f then
    f:close()
    return true
  end
  return false
end

-- The first config pass loads the plugin; it reloads the config once it is in, and
-- that pass finds hl.plugin.hyprbars and configures it.
if installed() and hl.plugin and hl.plugin.load and not hl.plugin.hyprbars then
  pcall(hl.plugin.load, PLUGIN)
end

if hl.plugin and hl.plugin.hyprbars then
  -- the theme's (hypr/aiws/theme.lua, `aiws theme`), AIWS Geeko's without one
  local colors = aiws.titlebar or {}
  local BAR = colors.bar or "rgb(1b2620)"
  local TEXT = colors.text or "rgb(e2ebe5)"
  hl.config({
    plugin = {
      hyprbars = {
        enabled = true,
        bar_height = 28,
        bar_color = BAR,
        col = { text = TEXT },
        bar_text_font = colors.font or "JetBrains Mono",
        bar_text_size = 11,
        bar_text_align = "left",
        bar_title_enabled = true,
        bar_buttons_alignment = "right",
        bar_part_of_window = true,
        bar_precedence_over_border = true,
        bar_padding = 10,
        bar_button_padding = 8,
        icon_on_hover = false,
        on_double_click = "hyprctl dispatch 'hl.dsp.window.fullscreen({ mode = \"maximized\", action = \"toggle\" })'",
      },
    },
  })

  -- Floating windows only: a tiled window gets its bar back when it is floated again.
  hl.window_rule({ match = { float = false }, ["hyprbars:no_bar"] = true })
  -- The desk and overlays never get one.
  hl.window_rule({ match = { class = "^(aiws-desktop-shell|aiws-hud|aiws-console|xwaylandvideobridge)$" }, ["hyprbars:no_bar"] = true })
  hl.window_rule({ match = { title = "(Picture.?in.?[Pp]icture)" }, ["hyprbars:no_bar"] = true })

  -- Browsers draw their own tab strip with window buttons: a second header would stack on it.
  hl.window_rule({ match = { class = "((google-)?[cC]hrom(e|ium)|[bB]rave-(browser|origin)|[mM]icrosoft-edge|Vivaldi-stable|vivaldi-stable|helium)" },
    ["hyprbars:no_bar"] = true })

  -- Right to left, as in Omarchy 4.6: close, tile, maximize, minimize. Tiling takes the
  -- bar away (Super + T floats the window again); minimized windows come back with
  -- Super + Shift + M or the bar's counter (workspace-modes.lua).
  for _, b in ipairs({
    { icon = "×", action = "hyprctl dispatch 'hl.dsp.window.close()'" },
    { icon = "◫", action = "hyprctl dispatch 'hl.dsp.window.float({ action = \"off\" })'" },
    { icon = "□", action = "hyprctl dispatch 'hl.dsp.window.fullscreen({ mode = \"maximized\", action = \"toggle\" })'" },
    { icon = "−", action = "hyprctl eval 'aiws.minimize()'" },
  }) do
    hl.plugin.hyprbars.add_button({ bg_color = "rgba(00000000)", fg_color = TEXT, size = 18, icon = b.icon, action = b.action })
  end
end
