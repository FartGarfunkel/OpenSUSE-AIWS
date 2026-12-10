#
# ai-usagebar: AI plan usage (Claude's 5-hour and weekly limits, Codex, Copilot, GLM,
# OpenRouter, Grok, ...) for the AI Usage Omarchy plugin, Waybar and the terminal.
# Upstream's signed release build (as Omarchy's ai-usagebar-bin), checked by
# packaging/ai-usagebar-fetch.sh against the pinned sha256 and release key.
#
Name:           ai-usagebar
Version:        %{?ai_usagebar_version}%{!?ai_usagebar_version:1.58.0}
Release:        0
Summary:        AI plan usage and limits (Claude, Codex, Copilot...) for bars and terminals
License:        MIT
URL:            https://github.com/akitaonrails/ai-usagebar
Source0:        ai-usagebar-linux-x86_64.tar.gz
ExclusiveArch:  x86_64

%description
ai-usagebar reports the usage of AI plans - Claude's 5-hour session and weekly limits,
Codex/ChatGPT, GitHub Copilot, Z.AI, OpenRouter, Grok and more - with reset countdowns,
for the AI Usage Omarchy plugin (aiws plugins add akitaonrails.ai-usagebar), Waybar and a
terminal view (ai-usagebar-tui). Claude and Codex reuse the logins of their own CLIs.
This is upstream's signed release build.

%prep
%setup -q -c

%build

%install
install -Dm0755 ai-usagebar %{buildroot}%{_bindir}/ai-usagebar
install -Dm0755 ai-usagebar-tui %{buildroot}%{_bindir}/ai-usagebar-tui
install -Dm0644 config.example.toml %{buildroot}%{_datadir}/ai-usagebar/config.example.toml

%files
%license LICENSE
%doc README.md
%{_bindir}/ai-usagebar
%{_bindir}/ai-usagebar-tui
%{_datadir}/ai-usagebar
