"""Recherche, applications installées, préférences et à propos."""
import json
import gi
gi.require_version("Gtk", "4.0"); gi.require_version("Adw", "1")
from gi.repository import Adw, GLib, Gtk
from .home import mint

def filtered(win, title, text, find):
    """Page avec un champ de recherche en direct au-dessus d'une liste."""
    entry = Gtk.SearchEntry(text=text, search_delay=300)
    listbox = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE, css_classes=["boxed-list"])
    listbox.set_placeholder(Adw.StatusPage(title=_("Nothing found"), icon_name="system-search-symbolic"))
    def refresh(*_args):
        listbox.remove_all()
        for row in win.app_rows(find(entry.get_text().strip())[:200]):
            listbox.append(row)
    entry.connect("search-changed", refresh)
    refresh()
    win.page(title, win.scroll(entry, listbox))
    entry.grab_focus()
    entry.set_position(-1)

def search(win, text):
    if not text.strip():
        return
    filtered(win, _("Search applications"), text,
        lambda t: win.cat.search(t, win.conf.get("summary", True), win.conf.get("description", False)) if t else [])

def installed(win):
    apps = sorted(win.cat.installed(), key=lambda a: a["name"].lower())
    filtered(win, _("Installed applications"), "",
        lambda t: [a for a in apps if t.lower() in (a["name"] + " " + a["pkg"]).lower()])

def preferences(win):
    group = Adw.PreferencesGroup()
    for key, title, default in [
            ("summary", mint("Search in packages summary (slower search)"), True),
            ("description", mint("Search in packages description (even slower search)"), False),
            ("flatpak", _("Show Flatpak applications"), True),
            ("reviews", _("Show Linux Mint reviews"), True),
            ("unverified", mint("Show unverified Flatpaks (not recommended)"), False)]:
        row = Adw.SwitchRow(title=title, active=win.conf.get(key, default))
        def changed(r, _p, key=key):
            win.conf[key] = r.get_active()
            path = GLib.build_filenamev([GLib.get_user_config_dir(), "mythicstore.json"])
            with open(path, "w") as f:
                json.dump(win.conf, f)
        row.connect("notify::active", changed)
        group.add(row)
    page = Adw.PreferencesPage()
    page.add(group)
    dialog = Adw.PreferencesDialog()
    dialog.add(page)
    dialog.present(win)

def about(win):
    Adw.AboutDialog(application_name="MythicStore", application_icon="com.mythicos.store", version="1.0.0",
        developer_name="Studio Hastag", license_type=Gtk.License.GPL_2_0,
        comments="Inspired by Linux Mint's mintinstall").present(win)
