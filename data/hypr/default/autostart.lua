-- Autostart. Omarchy starts its shell, bar, notifications, idle daemon and polkit
-- agent here with omarchy-* scripts; AIWS does the same with stock Tumbleweed
-- packages through one script, so the start order is fixed (session environment
-- first, then everything that needs it):
--
--   aiws-hypr session-start
--     dbus/systemd activation environment (+ `uwsm finalize` under uwsm),
--     hyprpolkitagent, waybar, mako, hypridle, swaybg with the AIWS wallpaper,
--     cliphist, and (outside uwsm, which runs XDG autostart itself)
--     `aiws setup --once` and the AIWS Desk.
--
-- Add your own programs in ~/.config/hypr/aiws/autostart.lua.

hl.on("hyprland.start", function()
  hl.exec_cmd("aiws-hypr session-start")
end)
