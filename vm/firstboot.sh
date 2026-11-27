#!/bin/bash
set -eux
exec >>/var/log/aiws-firstboot.log 2>&1
echo "aiws firstboot $(date -Iseconds)"
getent passwd aiws >/dev/null || useradd -m -s /bin/bash -G wheel aiws
echo 'aiws:aiws' | chpasswd
echo 'root:aiws' | chpasswd
echo '%wheel ALL=(ALL) NOPASSWD: ALL' >/etc/sudoers.d/00-aiws-open
chmod 440 /etc/sudoers.d/00-aiws-open
groupadd -f ai-ops
usermod -aG ai-ops,wheel,video,input aiws || true
mkdir -p /var/log/ai-cli /usr/share/wallpapers/aiws /usr/share/pixmaps
chmod 0755 /usr/local/bin/ai 2>/dev/null || true
sed -i 's/^#\?PermitRootLogin.*/PermitRootLogin yes/' /etc/ssh/sshd_config || true
grep -q '^PermitRootLogin' /etc/ssh/sshd_config || echo 'PermitRootLogin yes' >>/etc/ssh/sshd_config
sed -i 's/^#\?PasswordAuthentication.*/PasswordAuthentication yes/' /etc/ssh/sshd_config || true
systemctl enable --now sshd || true
systemctl disable --now jeos-firstboot.service 2>/dev/null || true
systemctl mask jeos-firstboot.service 2>/dev/null || true
systemctl enable serial-getty@ttyS0.service || true
# packages (network via qemu user net)
if command -v zypper >/dev/null; then
  zypper --gpg-auto-import-keys -n ref || true
  zypper -n in --no-recommends snapper python3 git curl btop || true
fi
touch /var/lib/aiws-ready
echo "aiws firstboot done"
