-- Application bindings. Ported from Omarchy's default/hypr/bindings/applications.lua (MIT).
-- `aiws-hypr browser|files|editor` open your desktop's default apps (xdg-settings / xdg-mime),
-- so the same keys work whether Tumbleweed came with KDE, GNOME or Xfce apps.

local bind = aiws.bind

-- New terminal in the directory of the terminal you are in.
bind("SUPER + RETURN", "Terminal", aiws.with_active_pid("aiws-hypr terminal"))
bind("SUPER + SHIFT + RETURN", "Browser", "aiws-hypr browser")
bind("SUPER + SHIFT + B", "Browser", "aiws-hypr browser")
bind("SUPER + SHIFT + ALT + B", "Browser (private)", "aiws-hypr browser --private")
bind("SUPER + SHIFT + F", "File manager", "aiws-hypr files")
bind("SUPER + ALT + SHIFT + F", "File manager (cwd)", aiws.with_active_pid("aiws-hypr files --pid"))
bind("SUPER + SHIFT + N", "Editor", "aiws-hypr editor")
-- Omarchy's own apps (packaging/omarchy-apps), when installed
if aiws.file_exists("/usr/bin/omawrite") then
  bind("SUPER + SHIFT + W", "Omawrite (writing)", aiws.launch("omawrite"))
end
