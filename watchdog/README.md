# AIWS Core + healer

`aiws-core.service` is the system AI provider (Android AICore shape): one shared
inference slice, RAM cap, PSI eviction, performance governors, snapper last-good,
restart of a dead mux/desktop.

- Status: `aiws-core status` → `http://127.0.0.1:11433/status`
- Heal now: `aiws-core heal`
- Evict models: `aiws-core evict`
- Slow scan: `ai-heal.timer` still runs hourly and calls Core

No LLM runs in this process or in the kernel.
