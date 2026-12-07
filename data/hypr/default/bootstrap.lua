-- AIWS Hyprland bootstrap: module search path for the AIWS session.
-- Adapted from Omarchy's default/hypr/bootstrap.lua (MIT, (c) David Heinemeier Hansson).
--
--   default.*   -> /usr/share/aiws/hypr/default/*.lua   (package defaults, updated by zypper)
--   hypr.aiws.* -> ~/.config/hypr/aiws/*.lua            (your overrides + files `aiws` generates)

local home = os.getenv("HOME")
local share = os.getenv("AIWS_HYPR_PATH")
if share == nil or share == "" then
  share = "/usr/share/aiws/hypr"
end
local config_home = os.getenv("XDG_CONFIG_HOME")
if config_home == nil or config_home == "" then
  config_home = home .. "/.config"
end

-- Drop cached modules so `hyprctl reload` picks up edited files.
for module in pairs(package.loaded) do
  if module == "default" or module:sub(1, 8) == "default." or module:sub(1, 5) == "hypr." then
    package.loaded[module] = nil
  end
end

package.path = share .. "/?.lua;" .. config_home .. "/?.lua;" .. package.path

aiws = aiws or {}
aiws.share = share
aiws.config_home = config_home
aiws.dir = config_home .. "/hypr/aiws"
