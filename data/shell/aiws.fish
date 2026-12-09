# AIWS fish integration (installed to /usr/share/fish/vendor_conf.d/aiws.fish)
#
# fish is the AIWS Shell: Wave Terminal's best ideas, built into kitty + fish.
#   Alt+A        ask AI about the command line; on an empty line, explain/fix the
#                last command (exit status + kitty's captured output)
#   Alt+Shift+A  turn the English on the line into a command (never runs it)
#   right prompt: ● while a local model is loaded (the default agent too with shell.prompt_agent)
#   abbreviations a c cx cy cg up top-ai ai (expand as you type)
#   autosave     the kitty layout is saved every few minutes and when a shell exits
# Opt out per user in ~/.config/fish/config.fish:
#   set -g aiws_prompt 0      no right-prompt segment
#   set -g aiws_keys 0        no Alt+A / Alt+Shift+A
#   set -g aiws_autosave 0    no workspace autosave (or: aiws settings set shell.ws_autosave false)
status is-interactive; or exit 0
# the coding agents' own folders, even before they exist: a shell opened before an agent is
# installed (the desk's, at first boot) finds it afterwards (fish_add_path skips missing ones)
for d in $HOME/.local/bin $HOME/.opencode/bin $HOME/.grok/bin
    contains -- $d $PATH; or set -gx PATH $d $PATH
end
set -gx AIWS_SHELL fish

if test (id -u) -ne 0; and id -nG | string split ' ' | string match -q aiws-nopass; and sudo -n true 2>/dev/null
    for cmd in zypper snapper rpm transactional-update firewall-cmd mount umount fdisk parted mkfs dmesg \
               useradd usermod groupadd passwd visudo update-alternatives grub2-mkconfig dracut modprobe
        eval "function $cmd --wraps $cmd; sudo $cmd \$argv; end"
    end
    function systemctl --wraps systemctl
        if contains -- --user $argv; command systemctl $argv; else; sudo systemctl $argv; end
    end
    function journalctl --wraps journalctl
        if contains -- --user $argv; command journalctl $argv; else; sudo journalctl $argv; end
    end
end

# ---- agents: functions (work in scripts) + abbreviations (expand as you type) ----------
function a;  aiws agent run $argv; end
function c;  aiws agent run opencode $argv; end
function cx; aiws agent run claude $argv; end
function cy; aiws agent run codex $argv; end
function cg; aiws agent run gemini $argv; end
alias up 'aiws update'
abbr -a -g a 'aiws agent run'
abbr -a -g c 'aiws agent run opencode'
abbr -a -g cx 'aiws agent run claude'
abbr -a -g cy 'aiws agent run codex'
abbr -a -g cg 'aiws agent run gemini'
abbr -a -g up 'aiws update'
abbr -a -g top-ai 'aiws monitor'
abbr -a -g ai 'aiws ai'

set -g __aiws_cache (set -q XDG_CACHE_HOME; and echo $XDG_CACHE_HOME; or echo $HOME/.cache)/aiws
set -g __aiws_data (set -q XDG_DATA_HOME; and echo $XDG_DATA_HOME; or echo $HOME/.local/share)/aiws
set -g __aiws_run (set -q XDG_RUNTIME_DIR; and echo $XDG_RUNTIME_DIR; or echo $HOME/.local/state/aiws/run)/aiws

# Run aiws detached from this shell: no job notices, never blocks the prompt.
function __aiws_bg
    if command -q setsid
        command setsid -f aiws $argv </dev/null >/dev/null 2>&1
    else
        command aiws $argv </dev/null >/dev/null 2>&1 &
        disown 2>/dev/null
    end
end

# ---- right prompt: ● when a local model is loaded (+ the default agent: shell.prompt_agent) --
# Reads ~/.cache/aiws/prompt (agent<TAB>●<TAB>model), written by `aiws status` and by a
# background `aiws shell prompt-refresh` when the file is older than 20 s. Builtins only.
set -g __aiws_prompt_pending ''
function __aiws_prompt_segment
    test "$aiws_prompt" = 0; and return
    set -l f $__aiws_cache/prompt
    set -l age (path mtime --relative $f 2>/dev/null)
    if test -z "$age"; or test "$age" -gt 20
        # one refresh at a time: wait until the file changes (age drops) or 60 s pass
        if test -z "$__aiws_prompt_pending"; or test -z "$age"; or test "$age" -lt "$__aiws_prompt_pending"; or test "$age" -gt (math "$__aiws_prompt_pending + 60")
            set -g __aiws_prompt_pending (test -n "$age"; and echo $age; or echo 0)
            __aiws_bg shell prompt-refresh
        end
    else
        set -g __aiws_prompt_pending ''
    end
    test -r $f; or return
    read -l -d \t agent dot model <$f
    if test -n "$agent"
        set_color brblack
        printf '%s' $agent
    end
    if test -n "$dot"
        set_color green
        printf ' ●'
    end
    set_color normal
end
# Only when you have no right prompt of your own (yours wins; call __aiws_prompt_segment from it).
if not functions -q fish_right_prompt
    function fish_right_prompt
        __aiws_prompt_segment
    end
end

# ---- the last command, for Alt+A and `aiws ai fix` ------------------------------------------
function __aiws_json_str
    string replace -a '\\' '\\\\' -- $argv | string replace -a '"' '\\"' | string replace -a \t '\\t' \
        | string replace -ra '[\x00-\x1f]' ' ' | string join '\\n'
end
function __aiws_postexec --on-event fish_postexec
    set -l st $status
    string match -qr '^\s*(aiws ai|ai )' -- $argv[1]; and return
    test -d $__aiws_run; or mkdir -p -m 700 $__aiws_run 2>/dev/null; or return
    printf '{"cmd":"%s","status":%d,"cwd":"%s","shell":"fish"}\n' (__aiws_json_str $argv[1]) $st \
        (__aiws_json_str $PWD) >$__aiws_run/last-cmd-$fish_pid 2>/dev/null
end
function __aiws_cleanup --on-event fish_exit
    command rm -f $__aiws_run/last-cmd-$fish_pid 2>/dev/null
end

# ---- Alt+A / Alt+Shift+A -----------------------------------------------------------------------
function __aiws_ask_line --description 'AIWS: ask AI about this command line, or fix the last command'
    set -l line (commandline | string collect)
    echo
    if test -n "$line"
        aiws ai --no-stdin "Explain this $AIWS_SHELL command line briefly and point out any problems or risks: $line"
    else
        set -l tmp (command mktemp -t aiws-fix.XXXXXX)
        aiws ai fix --no-stdin --emit-fix $tmp
        set -l fix
        test -s $tmp; and read -l fix <$tmp
        command rm -f $tmp
        if test -n "$fix"
            commandline -r -- $fix    # on the line for you to check and run: never executed here
        end
    end
    commandline -f repaint
end

function __aiws_english_to_cmd --description 'AIWS: turn English on the line into a command'
    set -l line (commandline | string collect)
    if test -z "$line"
        echo
        set_color brblack; echo 'Alt+Shift+A: type what you want in plain English first'; set_color normal
        commandline -f repaint
        return
    end
    echo
    set_color brblack; echo "→ $line"; set_color normal
    set -l cmd (aiws ai cmd --no-stdin -- $line)
    if test -n "$cmd[1]"
        commandline -r -- $cmd[1]     # put it on the line; Enter runs it, Ctrl+Z (undo) brings the English back
    end
    commandline -f repaint
end

if test "$aiws_keys" != 0
    if test (string split . -- $version)[1] -ge 4
        for mode in default insert
            bind -M $mode alt-a __aiws_ask_line 2>/dev/null
            bind -M $mode alt-A __aiws_english_to_cmd 2>/dev/null
            bind -M $mode alt-shift-a __aiws_english_to_cmd 2>/dev/null
        end
    else
        bind \ea __aiws_ask_line
        bind \eA __aiws_english_to_cmd
        bind -M insert \ea __aiws_ask_line 2>/dev/null
        bind -M insert \eA __aiws_english_to_cmd 2>/dev/null
    end
end

# ---- workspaces: autosave the kitty layout (every $aiws_autosave_minutes, and on exit) ----------
set -q aiws_autosave_minutes; or set -g aiws_autosave_minutes 5
set -g __aiws_ws_pending ''
function __aiws_ws_autosave --on-event fish_prompt
    set -q KITTY_LISTEN_ON; or return
    test "$aiws_autosave" = 0; and return
    set -l age (path mtime --relative $__aiws_data/workspaces/.autosave-stamp 2>/dev/null)
    if test -z "$age"; or test "$age" -ge (math "$aiws_autosave_minutes * 60")
        # the stamp is touched by the save itself; don't stack saves while one runs
        test -n "$__aiws_ws_pending"; and test "$__aiws_ws_pending" = "$age"; and return
        set -g __aiws_ws_pending "$age"
        __aiws_bg ws autosave --quiet
    end
end
function __aiws_ws_on_exit --on-event fish_exit
    set -q KITTY_LISTEN_ON; or return
    test "$aiws_autosave" = 0; and return
    __aiws_bg ws autosave --quiet
end

# Desktop Shell greeting: when the desk window is resized (panel or screen changes) before
# anything was typed, redraw the greeting at the new width instead of leaving the
# terminal's re-wrapped pieces of it. The first command ends this.
if set -q AIWS_GREETING; and status is-interactive
    set -e AIWS_GREETING
    set -g __aiws_pristine 1
    function __aiws_greeting_resize --on-signal WINCH
        set -q __aiws_pristine; or return
        printf '\e[H\e[2J\e[3J'
        command aiws banner
        commandline -f repaint
    end
    function __aiws_greeting_done --on-event fish_preexec
        set -e __aiws_pristine
        functions -e __aiws_greeting_resize __aiws_greeting_done
    end
end

# Shared terminals (the Desktop Shell / agent console on both desktops, aiws session):
# apps you start here open on the desktop you are typing on.
if set -q TMUX; and string match -q -- '*/aiws,*' $TMUX; and status is-interactive
    function __aiws_shared_env --on-event fish_preexec
        set -l f $XDG_RUNTIME_DIR/aiws-shared/current
        test -r $f; or return
        while read -l line
            set -l kv (string split -m1 = -- $line)
            test (count $kv) -eq 2; and set -gx $kv[1] $kv[2]
        end <$f
    end
end
