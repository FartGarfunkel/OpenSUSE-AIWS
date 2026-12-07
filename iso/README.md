# Building the OpenSUSE AIWS installer ISO

The ISO is **upstream Agama**, the installer behind the official Tumbleweed media, with
one swap: the product list contains only *OpenSUSE AIWS*. That is stock Tumbleweed plus
the mandatory `aiws` pattern and the AIWS repository. Users still choose their desktop,
disks, language and user exactly as on Tumbleweed.

```
upstream agama/live/src  ──iso/prepare.sh──►  iso/build/aiws-installer.kiwi  ──OBS or osc build──►  OpenSUSE-AIWS-*.iso
upstream products.d/tumbleweed.yaml ──iso/make-product.py──► packaging/agama/aiws.yaml (in agama-products-aiws RPM)
```

## On OBS (recommended)

The `aiws` package must already build in `home:FartGarfunkel:AIWS` (see
`packaging/README.md`), because the image needs `agama-products-aiws` and `aiws`.

```bash
iso/prepare.sh ../upstream/agama iso/build
osc mkpac aiws-installer && cp iso/build/* aiws-installer/
cd aiws-installer && osc add * && osc commit -m "AIWS installer"
```

Build it against the `images` repository. OBS publishes the ISO under
`https://download.opensuse.org/repositories/home:/FartGarfunkel:/AIWS/images/iso/`.

## Locally

Needs about 15 GB free in /var/tmp and root:

```bash
sudo zypper in osc build
iso/prepare.sh ../upstream/agama iso/build
cd iso/build
osc build -M openSUSE --alternative-project=home:FartGarfunkel:AIWS images x86_64 aiws-installer.kiwi
```

## Writing the USB stick

```bash
sudo dd if=OpenSUSE-AIWS-*.iso of=/dev/sdX bs=4M status=progress conv=fsync
```

## Testing in a VM

```bash
qemu-img create -f qcow2 /var/tmp/aiws-test.qcow2 40G
qemu-system-x86_64 -enable-kvm -m 8G -smp 4 -cpu host \
  -bios /usr/share/qemu/ovmf-x86_64.bin \
  -cdrom OpenSUSE-AIWS-*.iso -drive file=/var/tmp/aiws-test.qcow2,if=virtio
```
