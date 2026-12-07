# AIWS interactive shell integration (bash/zsh). Sourced from
# /etc/bash.bashrc.local. Two things:
#  1. In passwordless mode, admin commands just work without typing sudo.
#  2. Short agent aliases, like Omarchy: a = default agent, c = OpenCode,
#     cx = Claude Code, cy = Codex, cg = Gemini.
[ -n "$PS1" ] || return 0
[ -n "${AIWS_SHELL_LOADED:-}" ] && return 0
AIWS_SHELL_LOADED=1

case ":$PATH:" in *":$HOME/.local/bin:"*) ;; *) PATH="$HOME/.local/bin:$PATH" ;; esac

if [ "$(id -u)" -ne 0 ] && id -nG 2>/dev/null | tr ' ' '\n' | grep -qx aiws-nopass \
   && sudo -n true 2>/dev/null; then
  for _aiws_cmd in zypper snapper rpm transactional-update firewall-cmd mount umount \
                   fdisk parted mkfs dmesg useradd usermod groupadd passwd visudo \
                   update-alternatives grub2-mkconfig dracut modprobe; do
    eval "$_aiws_cmd() { sudo $_aiws_cmd \"\$@\"; }"
  done
  unset _aiws_cmd
  # systemctl/journalctl: root unless talking to the user manager
  systemctl() { case " $* " in *" --user "*) command systemctl "$@" ;; *) sudo systemctl "$@" ;; esac; }
  journalctl() { case " $* " in *" --user "*) command journalctl "$@" ;; *) sudo journalctl "$@" ;; esac; }
fi

a()  { aiws agent run "$@"; }
c()  { aiws agent run opencode "$@"; }
cx() { aiws agent run claude "$@"; }
cy() { aiws agent run codex "$@"; }
cg() { aiws agent run gemini "$@"; }
alias up='aiws update'
alias top-ai='aiws monitor'
