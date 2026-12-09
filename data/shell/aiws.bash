# AIWS interactive shell integration (bash/zsh). Sourced from
# /etc/bash.bashrc.local. Two things:
#  1. In passwordless mode, admin commands just work without typing sudo.
#  2. Short agent aliases, like Omarchy: a = default agent, c = OpenCode,
#     cx = Claude Code, cy = Codex, cg = Gemini.
[ -n "$PS1" ] || return 0
[ -n "${AIWS_SHELL_LOADED:-}" ] && return 0
AIWS_SHELL_LOADED=1

# the coding agents' own folders, even before they exist: a shell opened before an agent is
# installed (the desk's, at first boot) finds it afterwards
for _d in "$HOME/.grok/bin" "$HOME/.opencode/bin" "$HOME/.local/bin"; do
  case ":$PATH:" in *":$_d:"*) ;; *) PATH="$_d:$PATH" ;; esac
done
unset _d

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

# ---- AIWS Shell for bash users (fish gets more: data/shell/aiws.fish) -------------------
#   Alt+A        ask AI about the line; on an empty line, explain/fix the last command
#   Alt+Shift+A  turn the English on the line into a command (never runs it)
export AIWS_SHELL=bash
__aiws_run=${XDG_RUNTIME_DIR:-$HOME/.local/state/aiws/run}/aiws
__aiws_json() {  # escape $1 into the variable __aiws_j (no subshell)
  local s=${1//\\/\\\\}; s=${s//\"/\\\"}; s=${s//$'\t'/\\t}; s=${s//$'\n'/\\n}; __aiws_j=${s//[$'\001'-$'\037']/ }
}
__aiws_postcmd() {  # record the last command for `aiws ai fix` (status first!)
  local st=$? h c
  h=$(HISTTIMEFORMAT= builtin history 1); h=${h#"${h%%[![:space:]]*}"}; h=${h#*[0-9]}; h=${h#"${h%%[![:space:]]*}"}
  if [[ -n $h && $h != "${__aiws_lasth-}" && $h != "aiws ai"* ]] && { [[ -d $__aiws_run ]] || mkdir -p -m 700 "$__aiws_run" 2>/dev/null; }; then
    __aiws_lasth=$h
    __aiws_json "$h"; c=$__aiws_j; __aiws_json "$PWD"
    printf '{"cmd":"%s","status":%d,"cwd":"%s","shell":"bash"}\n' "$c" "$st" "$__aiws_j" >"$__aiws_run/last-cmd-$$" 2>/dev/null
  fi
  return $st
}
case ";${PROMPT_COMMAND:-};" in *";__aiws_postcmd;"*) ;; *) PROMPT_COMMAND="__aiws_postcmd${PROMPT_COMMAND:+;$PROMPT_COMMAND}" ;; esac
__aiws_ask_line() {
  if [[ -n $READLINE_LINE ]]; then
    aiws ai --no-stdin "Explain this bash command line briefly and point out any problems or risks: $READLINE_LINE"
  else
    local tmp fix=""; tmp=$(mktemp -t aiws-fix.XXXXXX) || return
    aiws ai fix --no-stdin --emit-fix "$tmp"
    [[ -s $tmp ]] && fix=$(<"$tmp"); rm -f "$tmp"
    if [[ -n $fix ]]; then READLINE_LINE=$fix; READLINE_POINT=${#fix}; fi
  fi
}
__aiws_english_to_cmd() {
  [[ -n $READLINE_LINE ]] || return 0
  local c; c=$(aiws ai cmd --no-stdin -- "$READLINE_LINE") || return 0
  c=${c%%$'\n'*}
  if [[ -n $c ]]; then READLINE_LINE=$c; READLINE_POINT=${#c}; fi
}
if [[ $- == *i* ]]; then
  bind -x '"\ea": __aiws_ask_line' 2>/dev/null
  bind -x '"\eA": __aiws_english_to_cmd' 2>/dev/null
fi
alias ai='aiws ai'
