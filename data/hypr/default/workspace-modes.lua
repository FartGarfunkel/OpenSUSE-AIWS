-- Workspace modes, like Omarchy 4.6: Super + L cycles the focused workspace through
-- tiling -> floating -> scrolling (Super + Alt + L the other way). On a floating
-- workspace every window floats with a title bar (minimize, tile, maximize, close; drag
-- it to move the window, double-click to maximize, Super + drag anywhere), new windows
-- open centred and stepped down from the last, a maximized window gives the room back
-- when another opens, and going back to tiling tiles exactly the windows the mode
-- floated (a window you floated yourself stays floating).
--
-- Ported from Omarchy's default/hypr/workspace-modes.lua and
-- bin/omarchy-hyprland-workspace-layout-toggle (MIT, (c) David Heinemeier Hansson).
-- What differs here:
--   * the toggle is Lua (aiws.workspace_layout), and a mode is saved as one word in
--     ~/.local/state/aiws/workspace-layouts/<workspace> ("default" for every workspace
--     without its own); `aiws-hypr layout ...` does the same from a shell or the bar
--   * the title bars are titlebars.lua's (Tumbleweed's hyprbars): a bar on every
--     floating window on any workspace, buttons acting on the window you click
--   * windows keep the AIWS Glass see-through look (Omarchy makes them opaque)
--   * workspace 1 is the AIWS Desk while the desk is on, and keeps its own layout
--   * minimized windows wait on special:minimized; Super + Shift + M (or the bar's
--     counter) brings one back to the workspace it came from, in place of Omarchy's dock

local FLOATED_TAG = "aiws-mode-floated"
local WORKSPACE_TAG = "aiws-floating-workspace"
local OPENED_TAG = "aiws-mode-opened"
local MINIMIZED_FROM = "aiws-minimized-from-"
local OPEN_RULE = "aiws-floating-open-"
local LAST_WORKSPACE = 2147483647
local TITLEBAR_HEIGHT = 28                -- titlebars.lua bar_height
local CASCADE_STEP = 36
local CASCADE_SLOTS = 4
local IN_PLACE_INSET = 10
local LONE_SHARE = 0.8
local LAYOUTS = { dwindle = "Tiling", floating = "Floating", scrolling = "Scrolling" }

local home = os.getenv("HOME") or ""
local state_home = os.getenv("XDG_STATE_HOME")
if not state_home or state_home == "" then
  state_home = home .. "/.local/state"
end
local SAVED = state_home .. "/aiws/workspace-layouts"

local M = {}

local modes = {}
local default_mode = nil
local watching = false
local cascade = 0
local open_rules = 0

local function desk_on()
  return aiws.desk ~= nil and aiws.desk.enabled == true
end

-- the workspaces a mode may change: numbered ones, and not the desk
local function own_layout(id)
  id = tonumber(id)
  return id ~= nil and id >= 1 and not (id == 1 and desk_on())
end

local function set_floating(window, floating)
  hl.dispatch(hl.dsp.window.float({ action = floating and "on" or "off", window = window }))
end

local function set_claimed(window, claimed)
  hl.dispatch(hl.dsp.window.tag({ tag = (claimed and "+" or "-") .. FLOATED_TAG, window = window }))
end

local function set_on_floating_workspace(window, on)
  hl.dispatch(hl.dsp.window.tag({ tag = (on and "+" or "-") .. WORKSPACE_TAG, window = window }))
end

local function claimed()
  local addresses = {}
  for _, window in ipairs(hl.get_windows({ tag = FLOATED_TAG })) do
    addresses[window.address] = true
  end
  return addresses
end

local function floating_workspace(id)
  if not own_layout(id) then
    return false
  end
  local mode = modes[tostring(tonumber(id))]
  if mode then
    return mode == "floating"
  end
  return default_mode == "floating"
end

local function anything_floats()
  if default_mode == "floating" then
    return true
  end
  for _, mode in pairs(modes) do
    if mode == "floating" then
      return true
    end
  end
  return false
end

local function usable_area(monitor)
  local width = math.floor(monitor.width / monitor.scale)
  local height = math.floor(monitor.height / monitor.scale)
  if (monitor.transform or 0) % 2 == 1 then
    width, height = height, width
  end
  local reserved = monitor.reserved or {}
  return {
    x = (monitor.x or 0) + (reserved.left or 0),
    y = (monitor.y or 0) + (reserved.top or 0),
    width = width - (reserved.left or 0) - (reserved.right or 0),
    height = height - (reserved.top or 0) - (reserved.bottom or 0),
  }
end

-- A floated workspace keeps its arrangement: each window comes loose where it was
-- tiled, drawn in a little and lowered for its title bar. One that had nearly the
-- whole screen, or was not wholly in view, gets a comfortable size in the middle.
local function place(window, spot)
  local monitor = window.monitor
  if not monitor or not monitor.width then
    return
  end
  local area = usable_area(monitor)
  local in_view = spot.x >= area.x and spot.x + spot.width <= area.x + area.width
    and spot.y >= area.y and spot.y + spot.height <= area.y + area.height
  local fills = spot.width > area.width * LONE_SHARE and spot.height > area.height * LONE_SHARE

  if in_view and not fills then
    local titlebar = hl.plugin and hl.plugin.hyprbars and TITLEBAR_HEIGHT or 0
    hl.dispatch(hl.dsp.window.resize({
      x = spot.width - IN_PLACE_INSET * 2,
      y = spot.height - IN_PLACE_INSET * 2 - titlebar,
      relative = false,
      window = window,
    }))
    hl.dispatch(hl.dsp.window.move({
      x = spot.x + IN_PLACE_INSET,
      y = spot.y + IN_PLACE_INSET + titlebar,
      relative = false,
      window = window,
    }))
    return
  end

  hl.dispatch(hl.dsp.window.resize({
    x = math.min(1100, math.floor(area.width * 0.64)),
    y = math.min(760, math.floor(area.height * 0.68)),
    relative = false,
    window = window,
  }))
  hl.dispatch(hl.dsp.window.center({ window = window }))
  local step = cascade * CASCADE_STEP
  hl.dispatch(hl.dsp.window.move({ x = step, y = step, relative = true, window = window }))
  cascade = (cascade + 1) % CASCADE_SLOTS
end

-- Every tiled window is claimed before any is floated (floating one member of a group
-- floats the rest), and its tiled spot is read then. Windows floating on their own
-- account (dialogs, float rules, Super + T) and fullscreen ones are left alone.
local function float_for_mode(windows)
  local claiming = {}
  for _, window in ipairs(windows) do
    set_on_floating_workspace(window, true)
    if not window.floating and (window.fullscreen or 0) == 0 then
      set_claimed(window, true)
      table.insert(claiming, {
        window = window,
        spot = { x = window.at.x, y = window.at.y, width = window.size.x, height = window.size.y },
      })
    end
  end
  for _, claim in ipairs(claiming) do
    set_floating(claim.window, true)
    place(claim.window, claim.spot)
  end
end

-- A pinned window stays pinned (tiling would unpin it).
local function tile_for_mode(window, mine)
  set_on_floating_workspace(window, false)
  if not mine[window.address] or window.pinned then
    return
  end
  set_claimed(window, false)
  set_floating(window, false)
end

-- The floating workspaces as id ranges, for window rules to match.
local function floating_ranges()
  local ranges = {}
  local first = desk_on() and 2 or 1
  if default_mode == "floating" then
    local tiled = {}
    for id, mode in pairs(modes) do
      local n = tonumber(id)
      if n and n >= first and mode ~= "floating" then
        table.insert(tiled, n)
      end
    end
    table.sort(tiled)
    local from = first
    for _, n in ipairs(tiled) do
      if n > from then
        table.insert(ranges, { from, n - 1 })
      end
      from = n + 1
    end
    table.insert(ranges, { from, LAST_WORKSPACE })
  else
    for id, mode in pairs(modes) do
      local n = tonumber(id)
      if n and n >= first and mode == "floating" then
        table.insert(ranges, { n, n })
      end
    end
    table.sort(ranges, function(a, b) return a[1] < b[1] end)
  end
  return ranges
end

local OPEN_WIDTH = "min(1100,monitor_w*0.64)"
local OPEN_HEIGHT = "min(760,monitor_h*0.68)"

local function open_position()
  local step = cascade * CASCADE_STEP
  return string.format("(monitor_w-%s)/2+(%d) (monitor_h-%s)/2+(%d)", OPEN_WIDTH, step, OPEN_HEIGHT, step)
end

-- Every window but those of apps with float rules of their own (aiws.window records them).
local function not_floating_on_their_own(match)
  local floating = aiws.floating_apps or { class = {}, title = {}, tags = {}, tagged = {} }
  local excluded = { class = {}, title = {} }
  for _, key in ipairs({ "class", "title" }) do
    for _, pattern in ipairs(floating[key]) do
      table.insert(excluded[key], pattern)
    end
  end
  for tag in pairs(floating.tags) do
    for _, tagged in ipairs(floating.tagged[tag] or {}) do
      table.insert(excluded[tagged.key], tagged.pattern)
    end
  end
  for _, key in ipairs({ "class", "title" }) do
    local patterns = excluded[key]
    if #patterns > 0 then
      local alternatives = {}
      for _, pattern in ipairs(patterns) do
        table.insert(alternatives, "(?:" .. pattern .. ")")
      end
      match[key] = "negative:" .. table.concat(alternatives, "|")
    end
  end
  return match
end

-- A window opening on a floating workspace floats from its first frame, at the mode's
-- size, instead of opening tiled and shrinking into place.
local function sync_open_rules()
  local ranges = floating_ranges()
  for i, range in ipairs(ranges) do
    hl.window_rule({
      name = OPEN_RULE .. i,
      enabled = true,
      match = not_floating_on_their_own({ workspace = string.format("r[%d-%d]", range[1], range[2]), modal = false }),
      float = true,
      size = OPEN_WIDTH .. " " .. OPEN_HEIGHT,
      move = open_position(),
      tag = "+" .. OPENED_TAG,
    })
  end
  for i = #ranges + 1, open_rules do
    hl.window_rule({ name = OPEN_RULE .. i, enabled = false })
  end
  open_rules = math.max(open_rules, #ranges)
end

aiws.floating_apps_changed = sync_open_rules

local function claim_opened(window)
  if aiws.has_tag(window, OPENED_TAG) then
    set_claimed(window, true)
    cascade = (cascade + 1) % CASCADE_SLOTS
    sync_open_rules()
  end
end

-- A maximized window has a floating workspace to itself until another one opens.
local function unmaximize_others(window)
  local id = window.workspace and window.workspace.id
  if not floating_workspace(id) then
    return
  end
  for _, other in ipairs(hl.get_workspace_windows(tostring(id))) do
    if other.address ~= window.address and (other.fullscreen or 0) == 1 then
      hl.dispatch(hl.dsp.window.fullscreen({ mode = "maximized", action = "unset", window = other }))
    end
  end
end

local function arrange(windows, workspace)
  local floating = {}
  local mine = claimed()
  for _, window in ipairs(windows) do
    local id = tonumber(workspace and workspace.id or (window.workspace and window.workspace.id))
    if id and id >= 1 then
      if floating_workspace(id) then
        table.insert(floating, window)
      else
        tile_for_mode(window, mine)
      end
    end
  end
  float_for_mode(floating)
end

local function waybar_refresh()
  hl.exec_cmd("pkill -RTMIN+9 -x waybar")
end

local function watch()
  if watching then
    return
  end
  watching = true
  hl.on("window.open", function(window)
    claim_opened(window)
    unmaximize_others(window)
    arrange({ window })
  end)
  -- a move is still being committed when this fires: let it land first
  hl.on("window.move_to_workspace", function(window, workspace)
    hl.timer(function()
      arrange({ window }, workspace)
      waybar_refresh()
    end, { type = "oneshot", timeout = 1 })
  end)
  hl.on("window.fullscreen", function(window)
    hl.timer(function()
      arrange({ window })
    end, { type = "oneshot", timeout = 1 })
  end)
end

-- aiws.workspace_mode({ workspace = "3", mode = "floating" }) or ({ default = "floating" })
function aiws.workspace_mode(spec)
  watch()
  if spec.default then
    default_mode = LAYOUTS[spec.default] and spec.default or "dwindle"
    if default_mode ~= "floating" then
      hl.config({ general = { layout = default_mode } })
    end
    sync_open_rules()
    arrange(hl.get_windows())
    return
  end
  local workspace = tostring(spec.workspace)
  if not own_layout(workspace) or not LAYOUTS[spec.mode] then
    return
  end
  -- floating keeps whatever tiled layout the workspace had
  if spec.mode ~= "floating" then
    hl.workspace_rule({ workspace = workspace, layout = spec.mode })
  end
  modes[workspace] = spec.mode
  arrange(hl.get_workspace_windows(workspace))
  sync_open_rules()
end

local function default_layout()
  return default_mode or hl.get_config("general.layout") or "dwindle"
end

function M.current(id)
  return modes[tostring(id)] or default_layout()
end

local function read_saved(name)
  local f = io.open(SAVED .. "/" .. name, "r")
  if not f then
    return nil
  end
  local word = (f:read("*l") or ""):match("^%s*(%a+)%s*$")
  f:close()
  return LAYOUTS[word] and word or nil
end

local function save(name, mode)
  local path = SAVED .. "/" .. name
  if mode == nil then
    os.remove(path)
    return true
  end
  os.execute("mkdir -p " .. aiws.shell_quote(SAVED))
  local f = io.open(path, "w")
  if not f then
    return false
  end
  f:write(mode .. "\n")
  f:close()
  return true
end

local function say(title, body)
  hl.exec_cmd("notify-send -a AIWS -u low -t 2500 -h string:x-canonical-private-synchronous:aiws-layout "
    .. aiws.shell_quote(title) .. " " .. aiws.shell_quote(body))
end

-- Super + L / Super + Alt + L / `aiws-hypr layout ...`: target is "next", "back" or a layout.
function aiws.workspace_layout(target)
  target = target or "next"
  local ws = hl.get_active_workspace()
  local id = ws and tonumber(ws.id)
  if not id or id < 1 then
    return
  end
  if not own_layout(id) then
    say("Workspace 1 is the AIWS Desk", "It keeps its own layout. Super + 2…9 for the others.")
    return
  end
  local current = M.current(id)
  local new
  if target == "next" then
    new = ({ dwindle = "floating", floating = "scrolling" })[current] or "dwindle"
  elseif target == "back" then
    new = ({ dwindle = "scrolling", scrolling = "floating" })[current] or "dwindle"
  elseif LAYOUTS[target] then
    new = target
  else
    return
  end
  if new == current then
    return
  end
  aiws.workspace_mode({ workspace = tostring(id), mode = new })
  -- a workspace cycled onto the default follows the default again
  local ok = save(tostring(id), new ~= default_layout() and new or nil)
  local hint = ({
    dwindle = "Windows tile side by side.",
    floating = "Windows float with title bars: drag them anywhere, minimize, maximize, close.",
    scrolling = "Windows sit in a row you scroll through.",
  })[new]
  say("Workspace " .. id .. ": " .. LAYOUTS[new], hint .. (ok and "" or " (not saved: the state folder is not writable)")
    .. "  Super + L: next layout")
  waybar_refresh()
end

-- `aiws-hypr layout default floating`: every workspace without a layout of its own
function aiws.workspace_layout_default(mode)
  if not LAYOUTS[mode] then
    return
  end
  save("default", mode ~= "dwindle" and mode or nil)
  aiws.workspace_mode({ default = mode })
  say("Every workspace: " .. LAYOUTS[mode], "Workspaces you set with Super + L keep their own.")
end

-- Minimize: to special:minimized, remembering where from (Super + M, the title bar's −).
function aiws.minimize(window)
  window = window or hl.get_active_window()
  if not window then
    return
  end
  local id = window.workspace and tonumber(window.workspace.id)
  if not id or id < 1 then
    return
  end
  for _, tag in ipairs(window.tags or {}) do
    if tag:sub(1, #MINIMIZED_FROM) == MINIMIZED_FROM then
      hl.dispatch(hl.dsp.window.tag({ tag = "-" .. tag:gsub("%*$", ""), window = window }))
    end
  end
  hl.dispatch(hl.dsp.window.tag({ tag = "+" .. MINIMIZED_FROM .. id, window = window }))
  hl.dispatch(hl.dsp.window.move({ workspace = "special:minimized", follow = false, window = window }))
  -- focus would otherwise stay with the hidden window
  hl.dispatch(hl.dsp.focus({ workspace = tostring(id) }))
  waybar_refresh()
end

-- Back to the workspace it was minimized from (or the current one), focused.
function aiws.restore_minimized(address)
  for _, window in ipairs(hl.get_windows()) do
    if window.address == address then
      local to
      for _, tag in ipairs(window.tags or {}) do
        local plain = tag:gsub("%*$", "")
        local n = plain:match("^" .. MINIMIZED_FROM .. "(%d+)$")
        if n then
          to = n
          hl.dispatch(hl.dsp.window.tag({ tag = "-" .. plain, window = window }))
        end
      end
      if not to then
        local ws = hl.get_active_workspace()
        to = ws and tostring(ws.id) or "1"
      end
      hl.dispatch(hl.dsp.window.move({ workspace = to, follow = true, window = window }))
      hl.dispatch(hl.dsp.focus({ window = window }))
      waybar_refresh()
      return
    end
  end
end

-- Saved layouts (`default`, then each numbered workspace), applied at every config load.
function M.load()
  local default = read_saved("default")
  if default then
    default_mode = default
    if default ~= "floating" then
      hl.config({ general = { layout = default } })
    end
  end
  for id = 1, 10 do
    local mode = read_saved(tostring(id))
    if mode and own_layout(id) then
      modes[tostring(id)] = mode
      if mode ~= "floating" then
        hl.workspace_rule({ workspace = tostring(id), layout = mode })
      end
    end
  end
  -- windows a previous config floated still carry the tags: bring them in line
  local leftovers = #hl.get_windows({ tag = FLOATED_TAG }) > 0 or #hl.get_windows({ tag = WORKSPACE_TAG }) > 0
  if anything_floats() or leftovers then
    watch()
  end
  hl.on("window.close", waybar_refresh)
  if watching then
    arrange(hl.get_windows())
  end
  sync_open_rules()
end

return M
