# Repositories to pull

Tumbleweed **binaries** come from OBS. GitHub holds **kernel trees, KIWI descriptions, and Strata**. You need both.

## On this machine

Run from the project root:

```bash
./scripts/bootstrap.sh    # zypper packages (needs sudo)
./scripts/clone-repos.sh  # git clones into vendor/
```

`clone-repos.sh` creates:

| Path | Upstream | Why |
|---|---|---|
| `vendor/kernel-source` | https://github.com/SUSE/kernel-source branch `stable` | Spec files, configs, patch series. **This is where kernel RPM work happens.** |
| `vendor/kernel` | https://github.com/openSUSE/kernel `--depth 1` | Patched kernel tree (your link). Shallow on purpose. |
| `vendor/kiwi-descriptions` | https://code.opensuse.org/project/kiwi-descriptions.git | Official Tumbleweed/Leap KIWI images (Pagure). |
| `vendor/kiwi-examples` | https://github.com/OSInside/kiwi-descriptions | Extra KIWI samples including a `suse/` tree. |
| `vendor/Strata` | https://github.com/Niko1221/Strata | Inference engine to fork. |

Disk: expect **several GB** for kernel-source, **~1–2 GB** for a shallow kernel, small for KIWI and Strata. Keep **50 GB+** free before a kernel *build*.

## OBS (package sources, not GitHub)

Tumbleweed package recipes are in the Open Build Service.

1. Account: https://build.opensuse.org
2. `osc config` (user + password / token)
3. Checkout only what you patch:

```bash
osc co openSUSE:Factory/kiwi
osc co openSUSE:Factory/kernel-default
```

Do not `osc co openSUSE:Factory` (the whole factory).

## What not to clone yet

- Every repo under https://github.com/orgs/openSUSE/repositories — hundreds of projects. Clone by need.
- A full unshallow `openSUSE/kernel` history until you are patching.
- Downstream NVIDIA proprietary git; use Tumbleweed packages first.

## After clones

Phase 1 is QEMU + stock kernel. You can read `vendor/kiwi-descriptions` immediately. You do **not** need a kernel build to make the first ISO.
