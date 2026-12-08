#!/usr/bin/python3
"""Installer tweak: the first user may have NO password (AIWS passwordless mode).

YaST's "Local User" screen refuses an empty password. AIWS is passwordless by
default (login, lock screen, sudo and admin dialogs never ask), so leaving both
password fields empty now means "no password": the account gets none, root
gets none (locked; administration goes through AIWS's passwordless sudo), and
the separate root password step is skipped. A password can be set any time
later in AIWS Control Center > Account & Security (or `aiws security password on`).

usage: installer-nopass.py SRC_ROOT DEST_ROOT
  reads the two YaST files below from SRC_ROOT (an unpacked installer image) and
  writes patched copies under DEST_ROOT (an --instsys overlay). All or nothing:
  if YaST changed and an anchor is missing, nothing is written (exit 3).
"""
import sys
from pathlib import Path

USER = "usr/share/YaST2/lib/users/dialogs/inst_user_first.rb"
ROOT = "usr/share/YaST2/lib/y2users/clients/inst_root_first.rb"

EDITS = {
    USER: [
        ('''      pw1 = UI.QueryWidget(Id(:pw1), :Value)
      pw2 = UI.QueryWidget(Id(:pw2), :Value)
''', '''      pw1 = UI.QueryWidget(Id(:pw1), :Value)
      pw2 = UI.QueryWidget(Id(:pw2), :Value)

      # AIWS: both fields empty = no password (passwordless mode); root is locked
      # and the root password step is skipped. Set one later in AIWS Control Center.
      if pw1.empty? && pw2.empty?
        ENV["AIWS_NO_PASSWORD"] = "1"
        user.password = nil
        return true
      end
      ENV.delete("AIWS_NO_PASSWORD")
'''),
        ('''        root_user.password = user.password.copy''',
         '''        root_user.password = user.password&.copy'''),
    ],
    ROOT: [
        ('''        force? || !root_password_from_user?''',
         '''        return false if ENV["AIWS_NO_PASSWORD"] == "1" && !force?   # AIWS passwordless install

        force? || !root_password_from_user?'''),
    ],
}


def main(src: Path, dest: Path) -> int:
    out = {}
    for rel, edits in EDITS.items():
        f = src / rel
        if not f.is_file():
            print(f"installer-nopass: {rel} not found; installer left unchanged", file=sys.stderr)
            return 3
        text = f.read_text()
        for old, new in edits:
            if text.count(old) != 1:
                print(f"installer-nopass: YaST changed ({rel}); installer left unchanged", file=sys.stderr)
                return 3
            text = text.replace(old, new, 1)
        out[rel] = text
    for rel, text in out.items():
        d = dest / rel
        d.parent.mkdir(parents=True, exist_ok=True)
        d.write_text(text)
    print("installer-nopass: the first user may have no password")
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    sys.exit(main(Path(sys.argv[1]), Path(sys.argv[2])))
