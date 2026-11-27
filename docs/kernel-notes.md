# Kernel notes (AIWS)

The running image uses the **stock Tumbleweed kernel**. AI does not run in kernel space. You still own the kernel: this tree is how Tumbleweed’s kernel is patched and rebuilt.

## Trees

| Path | What |
|---|---|
| `vendor/kernel-source` | SUSE packaging: configs, `series.conf`, patches, RPM spec |
| `vendor/kernel` | Expanded kernel git (depth-1 clone of openSUSE/kernel) |

Start from Tumbleweed’s `vendor/kernel-source/config/x86_64/default`.

## Change a source file

On the host (or in the `aiws-tw` Tumbleweed container):

```
cd vendor/kernel-source
./scripts/sequence-patch
cd tmp/linux-*-default
quilt new patches.suse/aiws-foo.patch
quilt edit some/file.c
./refresh_patch   # from kernel-source/scripts if needed
```

Then add the patch to `series.conf` and build RPMs:

```
cd vendor/kernel-source
./scripts/tar-up
./scripts/kernel-build.sh --rpm    # wrapper in this repo
```

Install the RPM in the VM with `ai zypper in --oldpackage ./kernel-default-*.rpm`. Grub keeps the previous stock kernel as a fallback.

## In the live VM

```
ai kernel                 # running version
ai zypper in kernel-default-devel gcc make
```

Out-of-tree modules against the running kernel go in `/usr/src/` after `kernel-default-devel` is installed.

## Hard rule

No LLM weights in kernel space. Scheduler/THP/GPU flags are fine. The healer stays a systemd timer (`ai-heal.timer`).
