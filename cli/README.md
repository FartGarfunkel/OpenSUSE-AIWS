# Agent in the Desktop Shell

Type the same commands you use in Grok or Claude. There is no `ai` prefix and no sudo prompt.

```
grok
claude
augure                 # Augment's Auggie CLI

/agent grok
/agent claude
/agent augure

/model grok 4.6
/model grok 4.7
/model claude opus 5.5
/effort high
/context-window 128000
/help
```

Then talk in English. The agent runs `zypper`, `systemctl`, and the rest. Wheel / ai-ops is passwordless sudo.

## Local models

```
/models list
/models import ~/Downloads/whatever.gguf
/models import ~/Downloads/hf-folder
/models pull llama3.2
/models pull hf.co/unsloth/Qwen3-8B-GGUF
```

Accepted: `.gguf`, GGUF shards, Hugging Face folders (`.safetensors` + `config.json`), Ollama names, `hf.co/…`. Strata’s own packs (`.strata`, Qwen/Hy4/Inkling) still go through `strata models import` when you have a real GPU. Ollama serves generic GGUF on `127.0.0.1:11435`; `aiws-backend` on `11434` is the multiplexer.
