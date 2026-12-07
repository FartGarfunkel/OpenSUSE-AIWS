# AIWS fish integration (installed to /usr/share/fish/vendor_conf.d/aiws.fish)
status is-interactive; or exit 0
fish_add_path -g $HOME/.local/bin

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

function a;  aiws agent run $argv; end
function c;  aiws agent run opencode $argv; end
function cx; aiws agent run claude $argv; end
function cy; aiws agent run codex $argv; end
function cg; aiws agent run gemini $argv; end
alias up 'aiws update'
