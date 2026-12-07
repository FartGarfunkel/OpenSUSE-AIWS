#!/bin/false
# uwsm plugin for the AIWS Hyprland session (installed to /usr/share/uwsm/plugins/).
# uwsm names plugins after the compositor command, here start-aiws-hyprland,
# so Hyprland's own plugin (hyprland.sh) is not used; this mirrors it.
# sourced by uwsm environment preloader

quirks_start_aiws_hyprland() {
	# append "Hyprland" to XDG_CURRENT_DESKTOP if not already there
	if [ "${__WM_DESKTOP_NAMES_EXCLUSIVE__}" != "true" ]; then
		case "A:${XDG_CURRENT_DESKTOP}:Z" in
		*:Hyprland:*) true ;;
		*) export XDG_CURRENT_DESKTOP="${XDG_CURRENT_DESKTOP}:Hyprland" ;;
		esac
	fi

	# mark additional vars for export on finalize
	UWSM_FINALIZE_VARNAMES="${UWSM_FINALIZE_VARNAMES}${UWSM_FINALIZE_VARNAMES:+ }HYPRLAND_INSTANCE_SIGNATURE HYPRLAND_CMD HYPRCURSOR_THEME HYPRCURSOR_SIZE XCURSOR_SIZE XCURSOR_THEME AIWS_SESSION AIWS_HYPR_PATH"
	export UWSM_FINALIZE_VARNAMES

	# mark additional vars to wait for
	UWSM_WAIT_VARNAMES="${UWSM_WAIT_VARNAMES}${UWSM_WAIT_VARNAMES:+ }HYPRLAND_INSTANCE_SIGNATURE"
	export UWSM_WAIT_VARNAMES
}
