-- AIWS Hyprland defaults: Omarchy's Hyprland setup, ported to openSUSE Tumbleweed.
-- Loaded from ~/.config/hypr/aiws/hyprland.lua. Don't edit these files: they are
-- replaced on package updates. Put overrides in ~/.config/hypr/aiws/*.lua.
--
-- Based on Omarchy (https://github.com/omacom/omarchy), MIT License,
-- Copyright (c) David Heinemeier Hansson. See LICENSE.omarchy next to this directory.

require("default.helpers")
require("default.envs")
require("default.looknfeel")
require("default.input")
require("default.windows")
-- The colours `aiws theme` generates, before the title bars that take theirs from it.
aiws.require_optional("hypr.aiws.theme")
require("default.titlebars")
require("default.desk")
require("default.autostart")

if _G.aiws_default_bindings ~= false then
  require("default.bindings.media")
  require("default.bindings.clipboard")
  require("default.bindings.tiling")
  require("default.bindings.utilities")
  require("default.bindings.applications")
end
-- AIWS hotkeys always load (they can be changed, not dropped, from the Control Center).
require("default.bindings.aiws")

-- Desk settings `aiws desk` generates (the colours loaded above).
aiws.require_optional("hypr.aiws.desk")
aiws.desk.apply()

-- Workspace layouts (Super + L; floating workspaces with title bars), once the desk
-- settings are known: the saved ones come back at every login and reload.
require("default.workspace-modes").load()
