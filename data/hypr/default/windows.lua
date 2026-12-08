-- Window rules. Adapted from Omarchy's default/hypr/windows.lua and apps/*.lua (MIT).
-- https://wiki.hypr.land/Configuring/Basics/Window-Rules/

aiws.window(".*", { suppress_event = "maximize" })

-- Fix some dragging issues with XWayland.
aiws.window({
  class = "^$",
  title = "^$",
  xwayland = true,
  float = true,
  fullscreen = false,
  pin = false,
}, { no_focus = true })

-- Terminals, including every AIWS terminal window (aiws-agent, aiws-monitor, ...).
aiws.window("(Alacritty|kitty|com.mitchellh.ghostty|foot|org\\.codeberg\\.dnkl\\.foot|wezterm|aiws-.*)", { tag = "+terminal" })
aiws.transparent_window({ tag = "terminal" })
-- The Super + Backspace hotkey opts any other window in.
aiws.window({ tag = "transparent" }, { opacity = "0.9 0.8" })

-- Floating dialogs and small utilities (Omarchy's floating-window tag).
aiws.window({ tag = "floating-window" }, { float = true, center = true, size = { 875, 600 } })
aiws.window(
  "(org.pulseaudio.pavucontrol|blueman-manager|nm-connection-editor|org.kde.kdeconnect.app|hyprland-share-picker|xdg-desktop-portal-gtk|xdg-desktop-portal-kde|swappy|aiws-update|aiws-doctor|About)",
  { tag = "+floating-window" }
)
aiws.window({
  class = "(org.gnome.Nautilus|org.kde.dolphin|thunar|org.kde.kate|org.gnome.TextEditor)",
  title = "^(Open.*Files?|Open [Ff]older.*|Save.*Files?|Save.*As|Save|All Files|.*wants to (open|save).*|[Cc]hoose.*)",
}, { tag = "+floating-window" })
aiws.window("polkit-kde-authentication-agent-1|hyprpolkitagent", { float = true, center = true, pin = true })

-- AIWS: the agent console drops in over everything, like Omarchy's Quake console: it
-- lives on the special workspace "qconsole", which Super + ` shows and hides
-- (`aiws console` toggles it, or starts the default agent there the first time).
aiws.window("aiws-console", {
  workspace = "special:qconsole",
  float = true,
  center = true,
  size = { "(monitor_w*0.8)", "(monitor_h*0.6)" },
})
aiws.window("aiws-control-center", { float = true, center = true, size = { 1200, 800 } })

-- Browsers tile; picture-in-picture floats in the corner.
aiws.window("((google-)?[cC]hrom(e|ium)|[bB]rave-browser|[mM]icrosoft-edge|Vivaldi-stable)", { tile = true })
aiws.window({ title = "(Picture.?in.?[Pp]icture)" }, {
  float = true,
  pin = true,
  size = { 600, 338 },
  keep_aspect_ratio = true,
  border_size = 0,
  move = { "(monitor_w-window_w-40)", "(monitor_h*0.04)" },
})

-- KDE's Xwayland screen-share helper (started by XDG autostart when Plasma is also
-- installed) is never a visible tile.
aiws.window("xwaylandvideobridge", { workspace = "special:xwaylandvideobridge silent", float = true }, { no_focus = true })

-- Hide screen-sharing indicator windows.
aiws.window({ title = ".*is sharing.*" }, { workspace = "special silent" })

-- No idle dimming while something plays fullscreen.
aiws.window(".*", { idle_inhibit = "fullscreen" })

-- Blur behind the bar, the launcher and notifications.
hl.layer_rule({ match = { namespace = "waybar" }, blur = true, ignore_alpha = 0.2 })
hl.layer_rule({ match = { namespace = "launcher" }, blur = true, ignore_alpha = 0.2 })
hl.layer_rule({ match = { namespace = "notifications" }, blur = true, ignore_alpha = 0.2 })
