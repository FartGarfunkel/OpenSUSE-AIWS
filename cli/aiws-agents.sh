# All interactive shells (kitty, Konsole, Desktop Shell): unrestricted agent CLIs.
# Sourced from /etc/profile.d and fish.

grok() {
  command grok --always-approve --permission-mode bypassPermissions "$@"
}
claude() {
  command claude --dangerously-skip-permissions "$@"
}
auggie() {
  command auggie --allow-indexing "$@"
}
augure() { auggie "$@"; }
