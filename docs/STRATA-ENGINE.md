# How Strata loads models (AIWS fork notes)

Strata is MIT. We keep their tree under `vendor/Strata` and extend dispatch, we do not pretend their CUDA kernels run Mixtral.

## Two stacks in one repo

**1. Native engine** (`engine/src`, CUDA / HIP / Metal / SYCL)

Hand-written kernels compiled for **one geometry at a time** (`-DSTRATA_GEOMETRY=flash_next` in `engine/cmake/strata_geometry.cmake`). That is why it is fast: MoE experts, Gated-DeltaNet, PLE tables, speculative decode are fused for a known shape.

The GGUF gate is `engine/include/strata/artifact/model_family.hpp`:

| `general.architecture` | Family | Native path |
| --- | --- | --- |
| `qwen4exp` | Qwen3.8-Flash-Next / Coder / Swift | CUDA/HIP Flash-Next kernels |
| `qwen35moe` | Qwen3.6-35B-A3B | `src/qwen35` (CUDA/HIP only) |
| `hy_v4_flash` | Tencent Hy4-Flash | `src/hy4flash` |
| `inkling2_loop` | Inkling 2 Mini | `src/inkling2` |
| anything else | `Unknown` | **refused** — `check_engine_architecture` |

`model_family_runs()` currently returns true only for `Qwen4Exp` on the Flash-Next binary. Other known families need the matching build.

Weights: GGUF shards (`*-0000N-of-0000M.gguf`), `.strata` packs, some `.safetensors` after their converter. Reader: `engine/src/artifact/gguf_reader.cpp`. Experts load through a pinned arena (`load_experts`). That is the speed path: mmap, pin, GPU-resident experts, SSD for overflow.

**2. Vendored llama.cpp** (`engine/third_party/strata-llama`, MIT, pin in `UPSTREAM.md`)

Copied **byte-identical** from llama.cpp for the vision reader today. It already has Mixtral, Qwen2-MoE, DeepSeek, Gemma, Llama, … (`src/models/*.cpp`). Phase-3 of *their* plan deletes this tree; **our fork keeps it** as the generic runner.

## What “run any model” means in this fork

Native kernels cannot take an arbitrary GGUF. The shape is compiled in. Adding a family means a geometry header, layout tables, and kernels — weeks per architecture.

Generic GGUF (including MoE) goes through **their llama.cpp**, not a third-party Ollama-only story:

1. Read `general.architecture`.
2. If it is a Strata family **and** a native engine is installed → `strata launch --model-path`.
3. Else if it is GGUF → llama.cpp (today: Ollama on `:11435`, which is llama.cpp; next: `strata-llama-server` built from `third_party/strata-llama` with CUDA/HIP on the real GPU).
4. `.litertlm` → LiteRT-LM (`litert-lm serve :9379`). Different container (TFLite + tokenizer + chat template). Not GGUF. Do not feed it to Strata’s reader.

`.litertlm` will never be faster *inside* Strata’s CUDA kernels until someone writes a converter to GGUF or a LiteRT backend. Unpack (`litert-lm unpack`) then convert is the long path.

## Speed on a real GPU

Build the native engine on the install machine (NVIDIA: `STRATA_ENABLE_CUDA`, AMD: `STRATA_ENABLE_HIP`). Use ISTA/Unsloth GGUFs for Qwen3.8 for the fast path. Everything else still runs locally via llama.cpp, just without Flash-Next fusions.

This QEMU box has virtio-gpu and 8 GiB RAM: native CUDA will not start here. Dispatch and import still work; the USB image is where the engine is compiled.

## Updates without losing Mixtral

`vendor/Strata` is a git clone of https://github.com/Niko1221/Strata. We take their bug fixes with:

```
./scripts/update-strata.sh --check   # what landed upstream
./scripts/update-strata.sh           # merge origin/main
```

After the merge, `scripts/check-strata-keep.sh` requires `engine/third_party/strata-llama` (including `src/models/llama.cpp`, which is how Mixtral 8x7B GGUF loads today). If upstream’s phase 3 deletes that folder, the update script **puts it back** from the pre-merge commit.

Mixtral is never in the native Flash-Next gate (`cli/strata-run` `NATIVE` dict). A Mixtral GGUF always goes: **strata-llama / Ollama**, not fused Qwen kernels.

Do not use `strata update` as the OS updater. That downloads their signed GitHub feed and can drop our runner. The `strata` wrapper sets `STRATA_NO_ACQUIRE=1` so that feed is refused.
