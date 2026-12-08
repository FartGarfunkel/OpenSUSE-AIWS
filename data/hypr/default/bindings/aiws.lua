-- AIWS hotkeys. The real list comes from your settings (desktop.hotkey_*):
-- start-aiws-hyprland and the Control Center run `aiws desktop hotkeys`, which
-- writes ~/.config/hypr/aiws/hotkeys.lua, and that file replaces the fallback
-- below. Each AIWS hotkey takes its chord over from any default above
-- (Omarchy had Super + Shift + T = btop and Super + Ctrl + X = agents).

if aiws.require_optional("hypr.aiws.hotkeys") == nil then
  aiws.rebind("SUPER + CTRL + SHIFT + A", "AIWS: Default agent", "aiws agent --window")
  aiws.rebind("SUPER + code:49", "AIWS: Agent console", "aiws console")   -- the key above Tab, any layout
  aiws.rebind("SUPER + SHIFT + T", "AIWS: Monitor", "aiws monitor --window")   -- replaces btop
  aiws.rebind("SUPER + SHIFT + L", "AIWS: Local models", "aiws models ui --window")
  aiws.rebind("SUPER + CTRL + X", "AIWS: Control Center", "aiws control")
  aiws.rebind("SUPER + SHIFT + A", "AIWS: Ask AI about a screen area", "aiws look")
  aiws.rebind("SUPER + SHIFT + O", "AIWS: Copy text from a screen area", "aiws look --ocr")
  aiws.rebind("SUPER + SHIFT + D", "AIWS: Dictation", "aiws dictate")
  aiws.rebind("SUPER + CTRL + ESCAPE", "AIWS: Stop the AI (kill switch)", "aiws hands stop")
end

-- Bring the AIWS Desk (Desktop Shell + HUD on workspace 1) back.
aiws.bind("SUPER + CTRL + D", "AIWS: Desk", "aiws desk start")
