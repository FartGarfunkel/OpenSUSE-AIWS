"""Keep the 3 Desktop Shell panes. Extra splits still close."""


def main(args):
    pass


def handle_result(args, answer, target_window_id, boss):
    tab = boss.active_tab
    if tab is None:
        return
    if len(tab.windows) <= 3:
        return
    w = boss.window_id_map.get(target_window_id)
    if w is not None:
        boss.close_window(w)


handle_result.no_ui = True
