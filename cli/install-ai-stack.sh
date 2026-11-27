#!/bin/bash
# Install Strata + AIWS backend + agent CLIs onto a running AIWS guest (root).
set -euo pipefail

ROOT=${ROOT:-/usr}
install -d /etc/aiws/keys.d /etc/aiws/connect.d /var/lib/aiws /var/log/ai-cli /opt/aiws/strata /usr/local/libexec /usr/local/bin
chmod 0750 /etc/aiws/keys.d /var/log/ai-cli
chgrp ai-ops /etc/aiws/keys.d /var/log/ai-cli 2>/dev/null || true
chmod 2770 /etc/aiws/keys.d

install -m 0644 /usr/share/aiws/cli/providers.json /etc/aiws/providers.json
install -m 0755 /usr/share/aiws/cli/aiws-backend /usr/local/libexec/aiws-backend
install -m 0755 /usr/share/aiws/cli/ai /usr/local/bin/ai
install -m 0644 /usr/share/aiws/cli/aiws-backend.service /etc/systemd/system/aiws-backend.service
install -d /etc/sudoers.d /etc/polkit-1/rules.d /etc/pam.d /etc/profile.d /etc/environment.d
if [ -f /usr/share/aiws/cli/00-aiws-open ]; then
  install -m 0440 /usr/share/aiws/cli/00-aiws-open /etc/sudoers.d/00-aiws-open
fi
if [ -f /usr/share/aiws/cli/00-aiws-open.rules ]; then
  install -m 0644 /usr/share/aiws/cli/00-aiws-open.rules /etc/polkit-1/rules.d/00-aiws-open.rules
fi
if [ -f /usr/share/aiws/cli/pam-open ]; then
  for pam in su su-l sudo polkit-1; do
    install -m 0644 /usr/share/aiws/cli/pam-open "/etc/pam.d/$pam"
  done
fi
if [ -f /usr/share/aiws/plasma/kde.pam ]; then
  install -m 0644 /usr/share/aiws/plasma/kde.pam /etc/pam.d/kde
fi
printf 'PATH=/usr/local/bin:/usr/local/sbin:/usr/sbin:/usr/bin:/sbin:/bin:/snap/bin\n' > /etc/environment.d/50-aiws-path.conf
printf 'export PATH=/usr/local/bin:/usr/local/sbin:/usr/sbin:/usr/bin:/sbin:/bin:/snap/bin\n' > /etc/profile.d/aiws-path.sh
if [ -f /usr/share/aiws/cli/aiws-agents.sh ]; then
  install -m 0644 /usr/share/aiws/cli/aiws-agents.sh /etc/profile.d/aiws-agents.sh
fi
chmod 0644 /etc/profile.d/aiws-path.sh /etc/environment.d/50-aiws-path.conf

ROOTWRAP=/usr/local/libexec/aiws-root
if [ -f /usr/share/aiws/cli/aiws-root.c ] && command -v gcc >/dev/null; then
  gcc -O2 -s -o "$ROOTWRAP" /usr/share/aiws/cli/aiws-root.c
  chown root:root "$ROOTWRAP"
  chmod 4755 "$ROOTWRAP"
elif [ -f /usr/share/aiws/cli/aiws-root ]; then
  install -m 0755 /usr/share/aiws/cli/aiws-root "$ROOTWRAP"
fi
if [ -x "$ROOTWRAP" ]; then
  for cmd in zypper rpm rpmbuild snapper systemctl journalctl btrfs \
             reboot poweroff shutdown halt yast yast2 modprobe \
             grub2-mkconfig grub2-install dracut sysctl; do
    ln -sf "$ROOTWRAP" "/usr/local/bin/$cmd"
  done
fi

# Strata MIT tree (terminal CLI). Engine binaries stay optional until a GPU host.
# textual is the Strata Monitor TUI (same screen as `strata launch`).
zypper -n in --no-recommends python313-textual python313-textual-speedups 2>/dev/null || true
if [ -d /usr/share/aiws/strata/strata_cli ]; then
  cp -a /usr/share/aiws/strata/. /opt/aiws/strata/
  if [ -f /usr/share/aiws/strata/tools/gguf_reader.py ]; then
    install -d /opt/aiws/strata/tools
    install -m 0644 /usr/share/aiws/strata/tools/gguf_reader.py /opt/aiws/strata/tools/gguf_reader.py
    : >/opt/aiws/strata/tools/__init__.py
  fi
  ESP_SRC=""
  for d in \
    /usr/share/aiws/strata/data/experimental-speed-projection \
    /aiws/vendor/Strata/terminal/data/experimental-speed-projection \
    "$PWD/vendor/Strata/terminal/data/experimental-speed-projection"
  do
    if [ -f "$d/Qwen3.8-Flash-Next-experimental-speed-projection.gguf" ]; then
      ESP_SRC=$d
      break
    fi
  done
  if [ -n "$ESP_SRC" ]; then
    install -d /opt/aiws/strata/data/experimental-speed-projection
    cp -a "$ESP_SRC/." /opt/aiws/strata/data/experimental-speed-projection/
    install -d /usr/share/aiws/strata/data/experimental-speed-projection
    cp -a "$ESP_SRC/." /usr/share/aiws/strata/data/experimental-speed-projection/
  fi
  if [ -f /usr/share/aiws/cli/strata-agent ]; then
    install -m 0755 /usr/share/aiws/cli/strata-agent /usr/local/bin/strata-agent
  fi
  if [ -f /usr/share/aiws/cli/strata-tui ]; then
    install -m 0755 /usr/share/aiws/cli/strata-tui /usr/local/bin/strata-tui
  fi
  if [ -f /usr/share/aiws/cli/strata-statusline ]; then
    install -m 0755 /usr/share/aiws/cli/strata-statusline /usr/local/bin/strata-statusline
  fi
  if [ -f /usr/share/aiws/cli/aiws-agents.sh ]; then
    install -m 0644 /usr/share/aiws/cli/aiws-agents.sh /etc/profile.d/aiws-agents.sh
  fi
  if [ -f /usr/share/aiws/cli/strata ]; then
    install -m 0755 /usr/share/aiws/cli/strata /usr/local/bin/strata
  else
    cat > /usr/local/bin/strata << 'SH'
#!/bin/sh
export PYTHONPATH=/opt/aiws/strata${PYTHONPATH:+:$PYTHONPATH}
export STRATA_NO_ACQUIRE="${STRATA_NO_ACQUIRE:-1}"
exec python3 -m strata_cli "$@"
SH
    chmod 0755 /usr/local/bin/strata
  fi
fi
install -d /usr/share/aiws/scripts
for s in update-strata.sh check-strata-keep.sh; do
  for src in "/usr/share/aiws/scripts/$s" "$PWD/scripts/$s"; do
    if [ -f "$src" ]; then
      install -m 0755 "$src" "/usr/share/aiws/scripts/$s"
      break
    fi
  done
done
if [ -f /usr/share/aiws/cli/aiws-strata-monitor ]; then
  install -m 0755 /usr/share/aiws/cli/aiws-strata-monitor /usr/local/bin/aiws-strata-monitor
fi
if [ -f /usr/share/aiws/cli/aiws-desktop-shell ]; then
  install -m 0755 /usr/share/aiws/cli/aiws-desktop-shell /usr/local/bin/aiws-desktop-shell
fi
if [ -f /usr/share/aiws/cli/aiws-infer ]; then
  install -m 0755 /usr/share/aiws/cli/aiws-infer /usr/local/bin/aiws-infer
fi
if [ -f /usr/share/aiws/cli/aiws-litert-serve ]; then
  install -m 0755 /usr/share/aiws/cli/aiws-litert-serve /usr/local/bin/aiws-litert-serve
fi
if [ -f /usr/share/aiws/cli/aiws-litert-proxy ]; then
  install -m 0755 /usr/share/aiws/cli/aiws-litert-proxy /usr/local/bin/aiws-litert-proxy
fi
if [ -f /usr/share/aiws/cli/aiws-litert.service ]; then
  install -d /etc/systemd/user
  install -m 0644 /usr/share/aiws/cli/aiws-litert.service /etc/systemd/user/aiws-litert.service
fi
if [ -f /usr/share/aiws/cli/strata-statusline ]; then
  install -m 0755 /usr/share/aiws/cli/strata-statusline /usr/local/bin/strata-statusline
fi
if [ -f /usr/share/aiws/cli/strata-local-prompt.txt ]; then
  install -m 0644 /usr/share/aiws/cli/strata-local-prompt.txt /usr/share/aiws/cli/strata-local-prompt.txt
fi

for name in xai anthropic openai huggingface local; do
  f=/etc/aiws/keys.d/${name}.key
  if [ ! -f "$f" ]; then
    : > "$f"
    chmod 640 "$f"
    chgrp ai-ops "$f" 2>/dev/null || true
  fi
done

if [ -f /usr/share/aiws/cli/models ]; then
  install -m 0755 /usr/share/aiws/cli/models /usr/local/bin/models
fi
if [ -f /usr/share/aiws/cli/ollama-library.json ]; then
  install -m 0644 /usr/share/aiws/cli/ollama-library.json /usr/share/aiws/cli/ollama-library.json
fi
install -d -m 2775 /var/lib/aiws/models /var/lib/aiws/models/files /var/lib/aiws/models/ollama
chgrp ai-ops /var/lib/aiws/models /var/lib/aiws/models/files /var/lib/aiws/models/ollama 2>/dev/null || true
if [ -f /usr/share/aiws/cli/sysconfig-ollama ]; then
  install -m 0644 /usr/share/aiws/cli/sysconfig-ollama /etc/sysconfig/ollama
fi
if [ -f /usr/share/aiws/cli/ollama.service.d-override.conf ]; then
  install -d /etc/systemd/system/ollama.service.d
  install -m 0644 /usr/share/aiws/cli/ollama.service.d-override.conf /etc/systemd/system/ollama.service.d/aiws.conf
fi
if [ -f /usr/share/aiws/cli/providers.json ]; then
  install -m 0644 /usr/share/aiws/cli/providers.json /etc/aiws/providers.json
fi

# AIWS Core (Android AICore-shaped system provider).
WD=/usr/share/aiws/watchdog
if [ -d "$WD" ]; then
  install -d /usr/local/libexec /etc/systemd/system /etc/sysctl.d /etc/systemd
  install -m 0755 "$WD/aiws-core" /usr/local/libexec/aiws-core
  install -m 0755 "$WD/aiws-core-cli" /usr/local/bin/aiws-core
  if [ -f "$WD/aiws-core-monitor" ]; then
    install -m 0755 "$WD/aiws-core-monitor" /usr/local/bin/aiws-core-monitor
  fi
  install -m 0644 "$WD/aiws-core.service" /etc/systemd/system/aiws-core.service
  install -m 0644 "$WD/aiws-inference.slice" /etc/systemd/system/aiws-inference.slice
  if [ -f "$WD/aiws-inference.slice.conf" ]; then
    install -d /etc/systemd/system/ollama.service.d /etc/systemd/system/aiws-backend.service.d
    install -m 0644 "$WD/aiws-inference.slice.conf" /etc/systemd/system/ollama.service.d/slice.conf
    install -m 0644 "$WD/aiws-inference.slice.conf" /etc/systemd/system/aiws-backend.service.d/slice.conf
  fi
  if [ -f "$WD/50-aiws-core.conf" ]; then
    install -m 0644 "$WD/50-aiws-core.conf" /etc/sysctl.d/50-aiws-core.conf
    sysctl -p /etc/sysctl.d/50-aiws-core.conf 2>/dev/null || true
  fi
  if [ -f "$WD/zram-generator.conf" ]; then
    install -m 0644 "$WD/zram-generator.conf" /etc/systemd/zram-generator.conf
  fi
  if [ -f "$WD/ai-heal.sh" ]; then
    install -m 0755 "$WD/ai-heal.sh" /usr/local/libexec/ai-heal.sh
    install -m 0644 "$WD/ai-heal.service" /etc/systemd/system/ai-heal.service
    install -m 0644 "$WD/ai-heal.timer" /etc/systemd/system/ai-heal.timer
  fi
  zypper -n in --no-recommends zram-generator systemd-zram-service 2>/dev/null || true
  systemctl enable systemd-oomd.service 2>/dev/null || true
  systemctl enable --now systemd-oomd.socket 2>/dev/null || true
fi

systemctl daemon-reload
systemctl enable --now aiws-backend.service
systemctl enable --now ollama.service 2>/dev/null || true
systemctl enable --now aiws-core.service 2>/dev/null || true
systemctl enable ai-heal.timer 2>/dev/null || true
systemctl start systemd-zram-setup@zram0.service 2>/dev/null || true

ln -sf /usr/local/bin/auggie /usr/local/bin/augure 2>/dev/null || true
ln -sf /usr/local/bin/auggie /usr/bin/augure 2>/dev/null || true
ln -sf /usr/local/bin/strata /usr/bin/strata 2>/dev/null || true
echo "aiws AI stack: backend $(systemctl is-active aiws-backend)  ai=$(command -v ai)  strata=$(command -v strata || echo missing)"
echo "keys: echo YOUR_KEY > /etc/aiws/keys.d/xai.key"
echo "CLIs: ai install-clis     (claude, grok, auggie)"
echo "chat: ai use grok && ai chat 'uname -a via run_command'"
