# AIWS (sourced by startplasma before KWin starts, for every Plasma-based desktop):
# AIWS Retro and openSUSE Plasma share one account and its settings, so the look each
# keeps (fonts, colours, window frames, Plasma style, splash, lock screen) is put in
# place here. `aiws retro env` is quick when nothing changes. Never blocks a login.
if [ "${AIWS_DESKTOP:-}" = retro ]; then
    QT_QPA_PLATFORM=offscreen timeout 25 /usr/bin/aiws retro env retro >/dev/null 2>&1 || :
else
    # a Retro session earlier this boot leaves these in the user manager's environment
    systemctl --user unset-environment PLASMA_DEFAULT_SHELL AIWS_DESKTOP >/dev/null 2>&1 || :
    QT_QPA_PLATFORM=offscreen timeout 25 /usr/bin/aiws retro env plasma >/dev/null 2>&1 || :
fi
