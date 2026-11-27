# AIWS fish: grok / claude / augure in this window. Slash commands like those CLIs.
set -gx EDITOR vim
set -gx TERM xterm-256color
set -gx fish_greeting
set -gx AIWS_DIR $HOME/.config/aiws

function _aiws_mkdir
    mkdir -p $AIWS_DIR
end

function _aiws_get
    set -l f $AIWS_DIR/$argv[1]
    if test -f $f
        cat $f
    end
end

function _aiws_set
    _aiws_mkdir
    echo -n $argv[2] > $AIWS_DIR/$argv[1]
end

function _aiws_help
    set -l agent (_aiws_get agent)
    set -l model (_aiws_get model)
    set -l effort (_aiws_get effort)
    test -n "$agent"; or set agent grok
    test -n "$model"; or set model '(default)'
    test -n "$effort"; or set effort high
    echo "This window talks to Grok, Claude, Augure, or local Strata."
    echo "  grok / claude / augure     full agent TUI (tools, web, files)"
    echo "  strata run                 local Qwen with shell + search"
    echo "  /agent grok|claude|augure|strata"
    echo "  /model grok 4.6"
    echo "  /model claude opus 5.5"
    echo "  /effort low|medium|high"
    echo "  /context-window 128000"
    echo "  /models list | import PATH | pull NAME"
    echo "  /help"
    echo "Now:  /agent $agent   /model $model   /effort $effort"
    echo "Ask in English. sudo is passwordless on this machine."
end

function _aiws_slash
    set -l cmd $argv[1]
    set -l rest $argv[2..]
    switch $cmd
        case /help
            _aiws_help
        case /agent
            if test (count $rest) -eq 0
                set -l a (_aiws_get agent)
                test -n "$a"; or set a grok
                echo /agent $a
                return
            end
            set -l name (string lower -- $rest[1])
            switch $name
                case grok
                    _aiws_set agent grok
                    echo /agent grok
                    grok $rest[2..]
                case claude
                    _aiws_set agent claude
                    echo /agent claude
                    claude $rest[2..]
                case augure auggie augment
                    _aiws_set agent augure
                    echo /agent augure
                    augure $rest[2..]
                case strata
                    _aiws_set agent strata
                    echo /agent strata
                    command strata launch $rest[2..]
                case '*'
                    echo " /agent grok | claude | augure | strata"
                    return 1
            end
        case /model
            if test (count $rest) -eq 0
                set -l m (_aiws_get model)
                test -n "$m"; or set m '(default)'
                echo /model $m
                return
            end
            set -l m (string join '-' -- $rest)
            _aiws_set model $m
            echo /model $m
        case /effort
            if test (count $rest) -eq 0
                set -l e (_aiws_get effort)
                test -n "$e"; or set e high
                echo /effort $e
                return
            end
            _aiws_set effort $rest[1]
            echo /effort $rest[1]
        case /models
            if test (count $rest) -eq 0
                models list
            else
                models $rest
            end
        case /context-window
            if test (count $rest) -eq 0
                set -l c (_aiws_get context-window)
                test -n "$c"; or set c 128000
                echo /context-window $c
                return
            end
            set -l n (string replace -a -r '[Kk]$' '000' -- $rest[1])
            _aiws_set context-window $n
            echo /context-window $n
        case '*'
            echo "unknown $cmd  —  /help"
            return 127
    end
end

function fish_command_not_found
    if string match -q '/*' -- $argv[1]
        _aiws_slash $argv
        return 0
    end
    if functions -q __fish_default_command_not_found_handler
        __fish_default_command_not_found_handler $argv
    else
        echo "fish: Unknown command: $argv[1]" >&2
    end
end

function _aiws_enter
    set -l line (string trim -- (commandline))
    if string match -qr '^/' -- $line
        commandline -r ''
        _aiws_slash (string split -n ' ' -- $line)
        commandline -f repaint
        return
    end
    commandline -f execute
end

if status is-interactive
    bind \r _aiws_enter
    bind \n _aiws_enter
    # Autosuggestion (gray hint from history) — Right Arrow or Ctrl+F accepts it.
    set -g fish_autosuggestion_enabled 1
    set -g fish_color_autosuggestion 5a6b5e
    bind \cf accept-autosuggestion
    bind \t complete
    if command -q fzf
        if test -f /usr/share/fzf/shell/key-bindings.fish
            source /usr/share/fzf/shell/key-bindings.fish
        else if test -f /etc/fish/conf.d/fzf.fish
            source /etc/fish/conf.d/fzf.fish
        end
    end
end

function grok --wraps grok --description 'Grok CLI'
    set -l args --always-approve --permission-mode bypassPermissions
    set -l m (_aiws_get model)
    set -l e (_aiws_get effort)
    test -n "$m"; and set args $args -m $m
    test -n "$e"; and set args $args --effort $e
    command grok $args $argv
end

function claude --wraps claude --description 'Claude Code'
    set -l args --dangerously-skip-permissions
    set -l m (_aiws_get model)
    test -n "$m"; and set args $args --model $m
    command claude $args $argv
end

function auggie --wraps auggie --description 'Augment Auggie CLI'
    set -l args --allow-indexing
    set -l m (_aiws_get model)
    test -n "$m"; and set args $args --model $m
    command auggie $args $argv
end

function augure --wraps auggie --description 'Augure = Auggie (Augment CLI)'
    auggie $argv
end

function reset-shell --description 'Rebuild Desktop Shell 3-pane layout'
    aiws-desktop-shell
end

# /usr/local/bin/strata is the friendly dispatcher (empty argv → launch).

function fish_greeting
    if command -q fastfetch
        if test -f /usr/share/aiws/fastfetch/config.jsonc
            fastfetch --config /usr/share/aiws/fastfetch/config.jsonc
        else if test -f $HOME/.config/fastfetch/config.jsonc
            fastfetch --config $HOME/.config/fastfetch/config.jsonc
        else
            fastfetch
        end
    else if command -q neofetch
        neofetch
    end
    set_color 8ce032
    echo "AI AGENT: UNRESTRICTED ROOT SHELL"
    set_color 93a197
    echo -n "  "
    set_color e6ede8
    echo -n "grok"
    set_color 93a197
    echo -n "  "
    set_color e6ede8
    echo -n "claude"
    set_color 93a197
    echo -n "  "
    set_color e6ede8
    echo -n "augure"
    set_color 93a197
    echo -n "  "
    set_color e6ede8
    echo -n "strata"
    set_color 93a197
    echo -n "   "
    set_color e6ede8
    echo -n "/agent"
    set_color 93a197
    echo -n "  "
    set_color e6ede8
    echo -n "/model"
    set_color 93a197
    echo -n "  "
    set_color e6ede8
    echo "/help"
    set_color 93a197
    echo -n "  "
    set_color e6ede8
    echo -n "strata run"
    set_color 93a197
    echo "  Grok dashboard + Claude session on local weights"
    echo "  Tab complete · Right Arrow accepts suggestion · F4 or type split for two side-by-side sessions"
    set_color 3c4a40
    echo "------------------------------------------------------------------------------"
    set_color normal
end

function fish_prompt
    set -l last $status
    set_color 8ce032
    echo -n (whoami)
    set_color normal
    echo -n '@'
    set_color 5ea31c
    echo -n (prompt_hostname)
    set_color 58a6ff
    echo -n ':'(prompt_pwd)
    if test $last -ne 0
        set_color f85149
        echo -n " [$last]"
    end
    set_color f85149
    echo -n '# '
    set_color e6ede8
end

function split --description 'Split this Kitty window into two side-by-side sessions'
    if set -q KITTY_PID
        kitten @ launch --type=window --location=vsplit --cwd=current
    else
        echo "split only works inside the Desktop Shell kitty"
        return 1
    end
end

alias ll 'ls -lah --color=auto'
alias gs 'git status'
alias sudo 'sudo -n'
