-- Monitors. Hyprland picks the preferred mode and a sensible scale by default.
-- List outputs and modes with: hyprctl monitors all
-- See https://wiki.hypr.land/Configuring/Basics/Monitors/

hl.monitor({ output = "", mode = "preferred", position = "auto", scale = "auto" })

-- Examples:
-- hl.monitor({ output = "DP-2", mode = "2560x1440@144", position = "auto", scale = 1 })
-- hl.monitor({ output = "eDP-1", mode = "preferred", position = "auto", scale = 1.5 })
-- hl.monitor({ output = "HDMI-A-1", disabled = true })
