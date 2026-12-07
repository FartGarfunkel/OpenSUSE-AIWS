-- AIWS Desk on Hyprland: the Desktop Shell and the HUD panels tile together on
-- workspace 1, the same arrangement the aiws-desk KWin script makes on Plasma:
--
--   ┌──────── aiws-desktop-shell ────────┐ ┌ aiws-hud-cpu ┐  ~26 %
--   │                                    │ ├ aiws-hud-gpu ┤  ~24 %
--   │  aiws.desk.ratio of the width      │ ├ aiws-hud-mem ┤  rest
--   └────────────────────────────────────┘ └──────────────┘
--
-- The legacy single-column HUD (class aiws-hud) takes the whole right column.
-- Any other window opened on workspace 1 joins the right column.
-- `aiws desk start` writes ~/.config/hypr/aiws/desk.lua (ratio from the
-- desktop.desk_ratio setting, on/off from desktop.desk); this is the fallback.

aiws.desk = aiws.desk or {}
aiws.desk.ratio = aiws.desk.ratio or 0.68
if aiws.desk.enabled == nil then
  aiws.desk.enabled = true
end

local SHELL = "aiws-desktop-shell"
-- Right-column order and relative heights.
local PANELS = {
  ["aiws-hud-cpu"] = { order = 1, weight = 26 },
  ["aiws-hud-gpu"] = { order = 2, weight = 24 },
  ["aiws-hud-mem"] = { order = 3, weight = 50 },
  ["aiws-hud"] = { order = 4, weight = 100 },
}
local OTHER = { order = 5, weight = 50 }

local function class_of(target)
  local window = target.window
  if window then
    return window.class or ""
  end
  return ""
end

hl.layout.register("aiws-desk", {
  recalculate = function(ctx)
    local n = #ctx.targets
    if n == 0 then
      return
    end

    local shell, column = nil, {}
    for i, target in ipairs(ctx.targets) do
      local class = class_of(target)
      if class == SHELL and not shell then
        shell = target
      else
        local spec = PANELS[class] or OTHER
        table.insert(column, { target = target, order = spec.order, weight = spec.weight, index = i })
      end
    end

    -- No Desktop Shell: plain columns, like Hyprland's example layout.
    if not shell then
      for i, target in ipairs(ctx.targets) do
        target:place(ctx:column(i, n))
      end
      return
    end

    if #column == 0 then
      shell:place(ctx.area)
      return
    end

    local ratio = tonumber(aiws.desk.ratio) or 0.68
    ratio = math.max(0.5, math.min(0.9, ratio))
    shell:place(ctx:split(ctx.area, "left", ratio))
    local right = ctx:split(ctx.area, "right", 1 - ratio)

    table.sort(column, function(a, b)
      if a.order ~= b.order then
        return a.order < b.order
      end
      return a.index < b.index
    end)

    local total = 0
    for _, item in ipairs(column) do
      total = total + item.weight
    end
    local y = right.y
    for i, item in ipairs(column) do
      local h = (i == #column) and (right.y + right.h - y) or (right.h * item.weight / total)
      item.target:place({ x = right.x, y = y, w = right.w, h = h })
      y = y + h
    end
  end,
})

-- Desk windows always open tiled on workspace 1, without pulling you there.
aiws.window(SHELL, { workspace = "1 silent", tile = true })
aiws.window("aiws-hud(-cpu|-gpu|-mem)?", { workspace = "1 silent", tile = true, no_initial_focus = true })

-- Called at the end of default/aiws.lua, after ~/.config/hypr/aiws/desk.lua.
function aiws.desk.apply()
  if aiws.desk.enabled then
    hl.workspace_rule({ workspace = "1", layout = "lua:aiws-desk" })
  end
end
