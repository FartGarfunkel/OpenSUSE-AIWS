
# My rules for coding agents

- This machine runs OpenSUSE AIWS (openSUSE Tumbleweed + the AIWS layer). Use the
  `aiws` skill for anything about the OS itself.
- Packages come from `zypper`, never `apt`, `dnf` or `pacman`. Search with `zypper se`.
- Before risky system changes, take a snapshot: `sudo snapper create -d "before <change>"`.
- Prefer editing files under ~/.config over /etc when a per-user setting exists.

<!-- Add your own rules below. They apply to every agent. -->
