# vendor/

Upstream clones live here. They are **not** in the GitHub tree (too large).

```bash
./scripts/clone-repos.sh
```

| Path | Upstream |
|---|---|
| `vendor/Strata` | https://github.com/Niko1221/Strata |
| `vendor/kernel-source` | https://github.com/SUSE/kernel-source (`stable`) |
| `vendor/kernel` | https://github.com/openSUSE/kernel |
| `vendor/kiwi-descriptions` | https://code.opensuse.org/project/kiwi-descriptions.git |

`./scripts/update-strata.sh` merges Strata upstream and **keeps Mixtral / generic GGUF** on llama.cpp.
