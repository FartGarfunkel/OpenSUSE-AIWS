-- Window and workspace bindings. Ported from Omarchy's default/hypr/bindings/tiling.lua (MIT).
-- Omarchy-only helpers (monitor-workspaces, dock, Quake console, width memory)
-- are replaced by plain Hyprland dispatchers or small Lua functions.

local bind = aiws.bind

bind("SUPER + W", "Close window", hl.dsp.window.close())
bind("SUPER + Q", "Close window", hl.dsp.window.close())
bind("CTRL + ALT + DELETE", "Close all windows", function()
  for _, window in ipairs(hl.get_windows()) do
    hl.dispatch(hl.dsp.window.close({ window = window }))
  end
end)

bind("SUPER + J", "Toggle window split", hl.dsp.layout("togglesplit"))
bind("SUPER + P", "Pseudo window", hl.dsp.window.pseudo())
bind("SUPER + T", "Toggle window floating/tiling", hl.dsp.window.float({ action = "toggle" }))
bind("SUPER + F", "Full screen", hl.dsp.window.fullscreen({ mode = "fullscreen" }))
bind("SUPER + CTRL + F", "Tiled full screen", hl.dsp.window.fullscreen_state({ internal = 0, client = 2 }))
bind("SUPER + ALT + F", "Full width", hl.dsp.window.fullscreen({ mode = "maximized" }))

-- Pop a window out: float, pin and centre it (Omarchy's omarchy-hyprland-window-pop).
bind("SUPER + O", "Pop window out (float & pin)", function()
  local window = hl.get_active_window()
  if not window then
    return
  end
  if window.floating then
    if window.pinned then
      hl.dispatch(hl.dsp.window.pin({ action = "toggle" }))
    end
    hl.dispatch(hl.dsp.window.float({ action = "toggle" }))
  else
    hl.dispatch(hl.dsp.window.float({ action = "toggle" }))
    hl.dispatch(hl.dsp.window.center())
    hl.dispatch(hl.dsp.window.pin({ action = "toggle" }))
  end
end)

-- Cycle the tiling layout (Omarchy's workspace-layout toggle, session-wide here).
local layouts = { "dwindle", "master", "scrolling" }
bind("SUPER + L", "Cycle tiling layout", function()
  local current = hl.get_config("general.layout")
  local next_layout = layouts[1]
  for i, name in ipairs(layouts) do
    if name == current then
      next_layout = layouts[(i % #layouts) + 1]
    end
  end
  hl.config({ general = { layout = next_layout } })
  hl.exec_cmd(aiws.notify("Layout: " .. next_layout))
end)

bind("SUPER + LEFT", "Focus on left window", hl.dsp.focus({ direction = "l" }))
bind("SUPER + RIGHT", "Focus on right window", hl.dsp.focus({ direction = "r" }))
bind("SUPER + UP", "Focus on above window", hl.dsp.focus({ direction = "u" }))
bind("SUPER + DOWN", "Focus on below window", hl.dsp.focus({ direction = "d" }))

-- SUPER + 1..0 switch, + SHIFT move, + SHIFT + ALT move silently.
for workspace = 1, 10 do
  local key = "code:" .. tostring(workspace + 9)
  bind("SUPER + " .. key, "Switch to workspace " .. workspace, hl.dsp.focus({ workspace = workspace }))
  bind("SUPER + SHIFT + " .. key, "Move window to workspace " .. workspace, hl.dsp.window.move({ workspace = workspace }))
  bind("SUPER + SHIFT + ALT + " .. key, "Move window silently to workspace " .. workspace,
    hl.dsp.window.move({ workspace = workspace, follow = false }))
end

bind("SUPER + SHIFT + code:49", "Move window to the agent console",
  hl.dsp.window.move({ workspace = "special:qconsole", follow = false }))
bind("SUPER + S", "Toggle scratchpad", hl.dsp.workspace.toggle_special("scratchpad"))
bind("SUPER + ALT + S", "Move window to scratchpad", hl.dsp.window.move({ workspace = "special:scratchpad", follow = false }))
bind("SUPER + M", "Minimize window", hl.dsp.window.move({ workspace = "special:minimized", follow = false }))
bind("SUPER + SHIFT + M", "Show minimized windows", hl.dsp.workspace.toggle_special("minimized"))

bind("SUPER + TAB", "Next workspace", hl.dsp.focus({ workspace = "m+1" }))
bind("SUPER + SHIFT + TAB", "Previous workspace", hl.dsp.focus({ workspace = "m-1" }))
bind("SUPER + CTRL + TAB", "Former workspace", hl.dsp.focus({ workspace = "previous" }))

bind("SUPER + SHIFT + ALT + LEFT", "Move workspace to left monitor", hl.dsp.workspace.move({ monitor = "l" }))
bind("SUPER + SHIFT + ALT + RIGHT", "Move workspace to right monitor", hl.dsp.workspace.move({ monitor = "r" }))
bind("SUPER + SHIFT + ALT + UP", "Move workspace to up monitor", hl.dsp.workspace.move({ monitor = "u" }))
bind("SUPER + SHIFT + ALT + DOWN", "Move workspace to down monitor", hl.dsp.workspace.move({ monitor = "d" }))

bind("SUPER + SHIFT + CTRL + LEFT", "Move window to left monitor", hl.dsp.window.move({ monitor = "l" }))
bind("SUPER + SHIFT + CTRL + RIGHT", "Move window to right monitor", hl.dsp.window.move({ monitor = "r" }))
bind("SUPER + SHIFT + CTRL + UP", "Move window to up monitor", hl.dsp.window.move({ monitor = "u" }))
bind("SUPER + SHIFT + CTRL + DOWN", "Move window to down monitor", hl.dsp.window.move({ monitor = "d" }))

bind("SUPER + SHIFT + LEFT", "Swap window to the left", hl.dsp.window.swap({ direction = "l" }))
bind("SUPER + SHIFT + RIGHT", "Swap window to the right", hl.dsp.window.swap({ direction = "r" }))
bind("SUPER + SHIFT + UP", "Swap window up", hl.dsp.window.swap({ direction = "u" }))
bind("SUPER + SHIFT + DOWN", "Swap window down", hl.dsp.window.swap({ direction = "d" }))

bind("ALT + TAB", "Focus on next window", hl.dsp.window.cycle_next())
bind("ALT + SHIFT + TAB", "Focus on previous window", hl.dsp.window.cycle_next({ next = false }))
bind("ALT + TAB", "Reveal active window on top", hl.dsp.window.bring_to_top())
bind("ALT + SHIFT + TAB", "Reveal active window on top", hl.dsp.window.alter_zorder({ mode = "bottom" }))

bind("CTRL + ALT + TAB", "Focus on next monitor", hl.dsp.focus({ monitor = "+1" }))
bind("CTRL + ALT + SHIFT + TAB", "Focus on previous monitor", hl.dsp.focus({ monitor = "-1" }))

-- SUPER + - / = resize (code:20 / code:21), + ALT a little, + CTRL a lot.
for _, step in ipairs({ { "", 100, "" }, { "ALT + ", 25, " a little" }, { "CTRL + ", 300, " a lot" } }) do
  local mod, px, note = step[1], step[2], step[3]
  bind("SUPER + " .. mod .. "code:20", "Expand window left" .. note, hl.dsp.window.resize({ x = -px, y = 0, relative = true }))
  bind("SUPER + " .. mod .. "code:21", "Shrink window left" .. note, hl.dsp.window.resize({ x = px, y = 0, relative = true }))
  bind("SUPER + SHIFT + " .. mod .. "code:20", "Shrink window up" .. note, hl.dsp.window.resize({ x = 0, y = -px, relative = true }))
  bind("SUPER + SHIFT + " .. mod .. "code:21", "Expand window down" .. note, hl.dsp.window.resize({ x = 0, y = px, relative = true }))
end

bind("SUPER + mouse_down", "Scroll active workspace forward", hl.dsp.focus({ workspace = "m+1" }))
bind("SUPER + mouse_up", "Scroll active workspace backward", hl.dsp.focus({ workspace = "m-1" }))

bind("SUPER + mouse:272", "Move window", hl.dsp.window.drag(), { mouse = true })
bind("SUPER + mouse:273", "Resize window", hl.dsp.window.resize(), { mouse = true })

bind("SUPER + G", "Toggle window grouping", hl.dsp.group.toggle())
bind("SUPER + ALT + G", "Move active window out of group", hl.dsp.window.move({ out_of_group = true }))
bind("SUPER + ALT + LEFT", "Move window to group on left", hl.dsp.window.move({ into_group = "l" }))
bind("SUPER + ALT + RIGHT", "Move window to group on right", hl.dsp.window.move({ into_group = "r" }))
bind("SUPER + ALT + UP", "Move window to group on top", hl.dsp.window.move({ into_group = "u" }))
bind("SUPER + ALT + DOWN", "Move window to group on bottom", hl.dsp.window.move({ into_group = "d" }))
bind("SUPER + ALT + TAB", "Next window in group", hl.dsp.group.next())
bind("SUPER + ALT + SHIFT + TAB", "Previous window in group", hl.dsp.group.prev())
bind("SUPER + CTRL + LEFT", "Move grouped window focus left", hl.dsp.group.prev())
bind("SUPER + CTRL + RIGHT", "Move grouped window focus right", hl.dsp.group.next())
bind("SUPER + ALT + mouse_down", "Next window in group", hl.dsp.group.next())
bind("SUPER + ALT + mouse_up", "Previous window in group", hl.dsp.group.prev())
for index = 1, 5 do
  bind("SUPER + ALT + code:" .. tostring(index + 9), "Switch to group window " .. index, hl.dsp.group.active({ index = index }))
end
