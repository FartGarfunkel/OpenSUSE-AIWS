-- Shared helpers for the AIWS Hyprland Lua configuration.
-- Adapted from Omarchy's default/hypr/helpers.lua (MIT, (c) David Heinemeier Hansson):
-- same bind/window/launch shape, with omarchy-* scripts replaced by `aiws` and `aiws-hypr`.

aiws = aiws or {}

local function shell_quote(value)
  return "'" .. tostring(value):gsub("'", "'\\''") .. "'"
end
aiws.shell_quote = shell_quote

local function file_exists(path)
  local file = io.open(path, "r")
  if file then
    file:close()
    return true
  end
  return false
end
aiws.file_exists = file_exists

-- Load a module if it exists on package.path; errors inside it still surface.
function aiws.require_optional(module)
  if package.searchpath(module, package.path) then
    return require(module)
  end
  return nil
end

-- Under uwsm, apps run in their own systemd scopes (like Omarchy's o.launch).
function aiws.under_uwsm()
  return os.getenv("AIWS_UWSM") == "1"
end

function aiws.launch(command)
  if aiws.under_uwsm() then
    return "uwsm-app -- " .. command
  end
  return command
end

-- aiws.bind("SUPER + RETURN", "Terminal", "kitty")
-- The dispatcher may be a shell command, an hl.dsp.* dispatcher or a Lua function.
function aiws.bind(keys, description, dispatcher, options)
  local opts = options or {}
  if description then
    opts.description = description
  end
  if type(dispatcher) == "string" then
    dispatcher = hl.dsp.exec_cmd(dispatcher)
  end
  return hl.bind(keys, dispatcher, opts)
end

-- Replace whatever is bound to `keys` (Omarchy's o.rebind).
function aiws.rebind(keys, description, dispatcher, options)
  hl.unbind(keys)
  return aiws.bind(keys, description, dispatcher, options)
end

-- Apps with float rules of their own (recorded by aiws.window): floating workspaces
-- (workspace-modes.lua) leave them at their own size. Reset at every config load.
aiws.floating_apps = { class = {}, title = {}, tags = {}, tagged = {} }
aiws.floating_apps_changed = nil

-- aiws.window("kitty", { tag = "+terminal" }) or aiws.window({ title = "..." }, { float = true })
function aiws.window(match, rules)
  local floating_changed = false
  rules.match = rules.match or {}
  if type(match) == "string" then
    rules.match.class = match
  else
    for key, value in pairs(match) do
      rules.match[key] = value
    end
  end
  if rules.float == true then
    -- a rule floating a tag alone floats everything with that tag
    if type(rules.match.tag) == "string" and rules.match.class == nil and rules.match.title == nil then
      aiws.floating_apps.tags[rules.match.tag] = true
      floating_changed = true
    end
    for _, key in ipairs({ "class", "title" }) do
      if type(rules.match[key]) == "string" then
        table.insert(aiws.floating_apps[key], rules.match[key])
        floating_changed = true
      end
    end
  end
  if type(rules.tag) == "string" and rules.tag:sub(1, 1) == "+" then
    local tag = rules.tag:sub(2)
    aiws.floating_apps.tagged[tag] = aiws.floating_apps.tagged[tag] or {}
    for _, key in ipairs({ "class", "title" }) do
      if type(rules.match[key]) == "string" then
        table.insert(aiws.floating_apps.tagged[tag], { key = key, pattern = rules.match[key] })
        floating_changed = true
      end
    end
  end
  local r = hl.window_rule(rules)
  if floating_changed and aiws.floating_apps_changed then
    aiws.floating_apps_changed()
  end
  return r
end

-- Opt a window in to the standard active/inactive transparency.
function aiws.transparent_window(match, opacity)
  return aiws.window(match, { opacity = opacity or "0.97 0.9" })
end

-- Rule-applied tags carry a trailing "*".
function aiws.has_tag(window, name)
  for _, tag in ipairs(window.tags or {}) do
    if tag == name or tag == name .. "*" then
      return true
    end
  end
  return false
end

-- A function bind that runs a shell command with the focused window's pid,
-- so the terminal opens in the directory of the terminal you are in.
function aiws.with_active_pid(command)
  return function()
    local window = hl.get_active_window()
    if window and window.pid then
      hl.exec_cmd(command .. " " .. tostring(window.pid))
    else
      hl.exec_cmd(command)
    end
  end
end

function aiws.notify(message)
  return "notify-send -u low -a AIWS " .. shell_quote(message)
end
