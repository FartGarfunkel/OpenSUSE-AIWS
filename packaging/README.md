# Packaging on the Open Build Service

AIWS ships as RPMs from an OBS project, so updates arrive through `zypper dup` like the
rest of Tumbleweed. Building there is free, and so is a signed repository on
download.opensuse.org.

## One-time setup

1. Create an account at <https://build.opensuse.org> (your home project is `home:<user>`).
2. Install the client and log in: `sudo zypper in osc obs-service-obs_scm obs-service-tar obs-service-recompress obs-service-set_version`, then `osc ls home:<user>`.
3. Create the project **home:FartGarfunkel:AIWS** with these repositories:
   * `openSUSE_Tumbleweed` → path `openSUSE:Factory/snapshot`, arch x86_64 (packages)
   * `images` → paths `home:FartGarfunkel:AIWS/openSUSE_Tumbleweed`,
     `systemsmanagement:Agama:Release/openSUSE_Tumbleweed` and `openSUSE:Factory/snapshot`,
     arch x86_64 (for the ISO)

   The URL in `system/zypp/aiws.repo` and `iso/make-product.py` assumes this name. Change
   both if you pick another.

## Package `aiws`

```bash
osc mkpac aiws        # inside a checkout of home:FartGarfunkel:AIWS
cp packaging/aiws.spec packaging/_service packaging/aiws-rpmlintrc aiws/
cd aiws && osc add * && osc commit -m "aiws 2.0.0"
```

`_service` pulls `main` from GitHub, so a GitHub push followed by `osc service remoterun`
(or a GitHub webhook to OBS) rebuilds the package. Users then get it on their next
`zypper dup`.

Subpackages:

| RPM | Contents |
|---|---|
| `aiws` | CLI, root helper, zypp commit plugin, systemd units, polkit action, shell hooks, launchers, repo file |
| `aiws-tui` | `aiws monitor`, `aiws models ui` (Textual) |
| `aiws-control-center` | `aiws control` (PySide6) |
| `patterns-aiws` | pattern `aiws`: the above + Ollama, btop, nvtop, fastfetch, agent CLI helpers |
| `agama-products-aiws` | the installer product (`agama/aiws.yaml`) |

## Regenerating the installer product

`agama/aiws.yaml` is generated from upstream Agama's Tumbleweed product, so the AIWS
installer offers exactly what the Tumbleweed one does:

```bash
git -C ../upstream/agama pull
iso/make-product.py ../upstream/agama/products.d/tumbleweed.yaml > packaging/agama/aiws.yaml
```

## Local test build

```bash
osc build openSUSE_Tumbleweed x86_64 aiws.spec      # in the osc checkout
# or, without OBS:
rpmbuild -ba --define "_sourcedir $PWD/dist" packaging/aiws.spec
```
