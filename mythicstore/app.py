import gettext, json, os, sys, threading, urllib.request
import gi
gi.require_version("Gtk", "4.0"); gi.require_version("Adw", "1")
from gi.repository import Adw, Gio, GLib, Gtk
from . import details, home, views
from .home import mint
from .engine import Catalogue, Task

gettext.install("mythicstore", "/usr/share/locale")
CONFIG = os.path.join(GLib.get_user_config_dir(), "mythicstore.json")
class Window(Adw.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title="MythicStore", default_width=900, default_height=700)
        self.cat, self.reviews, self.task = Catalogue(), {}, None
        self.queue, self.shown = [], None
        try:
            with open(CONFIG) as f:
                self.conf = json.load(f)
        except (OSError, ValueError):
            self.conf = {"flatpak": True, "reviews": True}
        self.nav = Adw.NavigationView()
        self.toasts = Adw.ToastOverlay(child=self.nav)
        self.progress = Gtk.ProgressBar(hexpand=True, valign=Gtk.Align.CENTER)
        self.bar = Gtk.ActionBar(revealed=False)
        self.bar.set_center_widget(self.progress)
        cancel = Gtk.Button(label=_("Cancel"))
        cancel.connect("clicked", lambda *x: self.task and self.task.cancel.cancel())
        self.bar.pack_end(cancel)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.toasts.set_vexpand(True)
        box.append(self.toasts); box.append(self.bar)
        self.set_content(box)
        self.ready = False
        self.home()
        self.reload()

    def thread(self, work, then):
        def run():
            try:
                result = work()
            except Exception as e:
                GLib.idle_add(self.toast, str(e))
                return
            GLib.idle_add(lambda: then(result) and False)
        threading.Thread(target=run, daemon=True).start()

    def reload(self, force=False):
        self.thread(lambda: self.cat.load(force), lambda _r: (setattr(self, "ready", True), self.home()))
        if self.conf["reviews"]:
            self.thread(self.fetch_reviews, lambda r: setattr(self, "reviews", r))

    def fetch_reviews(self):
        out = {}
        with urllib.request.urlopen("https://community.linuxmint.com/data/new-reviews.list", timeout=30) as r:
            for line in r.read().decode("utf-8", "replace").splitlines():
                e = line.split("~~~")
                if len(e) >= 5:
                    out.setdefault(e[0], []).append((e[2], float(e[3]), e[4]))
        return out

    def toast(self, text):
        self.toasts.add_toast(Adw.Toast(title=GLib.markup_escape_text(text)))

    def page(self, title, child, root=False):
        view = Adw.ToolbarView(content=child)
        header = Adw.HeaderBar()
        view.add_top_bar(header)
        page = Adw.NavigationPage(title=title, child=view)
        if root:
            self.nav.replace([page])
        else:
            self.nav.push(page)
        return header

    def scroll(self, *widgets):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18, margin_top=18, margin_bottom=18, margin_start=12, margin_end=12)
        for w in widgets:
            box.append(w)
        return Gtk.ScrolledWindow(child=Adw.Clamp(child=box, maximum_size=760), vexpand=True)

    def row(self, title, subtitle, action):
        row = Adw.ActionRow(title=GLib.markup_escape_text(title), subtitle=GLib.markup_escape_text(subtitle), activatable=True, subtitle_lines=2)
        row.connect("activated", lambda *x: action())
        return row

    def group(self, title, rows):
        g = Adw.PreferencesGroup(title=title)
        for r in rows:
            g.add(r)
        return g

    def app_rows(self, apps):
        rows = []
        for a in apps:
            hidden = a and a["kind"] == "flatpak" and (not self.conf["flatpak"] or (a["remote"] == "flathub"
                and not a.get("verified") and not self.conf.get("unverified", False)))
            if a and not hidden:
                row = self.row(a["name"], a["summary"], lambda a=a: self.details(a))
                row.add_prefix(self.icon(a, 32))
                row.add_suffix(Gtk.Label(label="Flatpak" if a["kind"] == "flatpak" else "APT", css_classes=["dim-label"]))
                rows.append(row)
        return rows

    def icon(self, a, size):
        """Fichier existant, sinon icône du thème, sinon image de Mint, sinon paquet."""
        candidates = list(a["icon"] or [])
        short = a["pkg"].split("/")[1] if a["kind"] == "flatpak" else a["pkg"].split(":")[0]
        path = next((c for c in candidates if os.path.isabs(c) and os.path.exists(c)), None)
        if not path:
            theme = Gtk.IconTheme.get_for_display(self.get_display())
            names = [os.path.splitext(os.path.basename(c))[0] if "." in c[-5:] else c for c in candidates]
            name = next((n for n in names + [short] if theme.has_icon(n)), None)
            featured = f"{home.DATA}/featured/{short}.svg"
            if not name and os.path.exists(featured):
                path = featured
        img = Gtk.Image.new_from_file(path) if path else Gtk.Image.new_from_icon_name(name or "package-x-generic")
        img.set_pixel_size(size)
        return img

    def show_list(self, title, apps):
        rows = self.app_rows(apps[:200])
        self.page(title, self.scroll(self.group("", rows)) if rows else Adw.StatusPage(title=_("Nothing found")))

    def home(self):
        search = Gtk.SearchEntry(placeholder_text=_("Search applications"), search_delay=300)
        search.connect("activate", lambda e: views.search(self, e.get_text()))
        cats = home.categories(self)
        if self.ready:
            top = [home.banner(self), home.picks(self)]
        else:
            top = [Gtk.Spinner(spinning=True, halign=Gtk.Align.CENTER, width_request=24, height_request=24)]
        search.set_sensitive(self.ready)
        cats.set_sensitive(self.ready)
        header = self.page("MythicStore", self.scroll(search, *top, cats), root=True)
        menu = Gio.Menu()
        for label, name, fn in [(_("Installed applications"), "installed", lambda: views.installed(self)),
                (_("Open a .flatpakref file"), "ref", lambda: self.choose("flatpakref")),
                (_("Add a Flatpak repository"), "remote", lambda: self.choose("add_remote")),
                (_("Software sources"), "sources", lambda: Gio.Subprocess.new(["mythicos-sources"], Gio.SubprocessFlags.NONE)),
                (_("Refresh"), "refresh", lambda: self.reload(True)),
                (_("Preferences"), "prefs", lambda: views.preferences(self)),
                (mint("About"), "about", lambda: views.about(self))]:
            act = Gio.SimpleAction.new(name, None)
            act.connect("activate", lambda *x, fn=fn: fn())
            act.set_enabled(self.ready)
            self.add_action(act)
            menu.append(label, "win." + name)
        header.pack_end(Gtk.MenuButton(icon_name="open-menu-symbolic", menu_model=menu, primary=True))

    def details(self, a):
        details.show(self, a)
        self.shown = (self.nav.get_visible_page(), a)

    def refresh_details(self):
        if self.shown and self.nav.get_visible_page() == self.shown[0]:
            self.nav.pop()
            self.details(self.shown[1])

    def choose(self, action):
        def chosen(dialog, result):
            try:
                path = dialog.open_finish(result).get_path()
            except GLib.Error:
                return
            if action == "flatpakref" and path.endswith(".deb"):
                self.run_task("deb", path)
            else:
                self.run_task(action, path)
        Gtk.FileDialog().open(self, None, chosen)

    def ask(self, lines):
        """Appelé depuis le fil de la transaction ; attend la réponse."""
        answer, event = [False], threading.Event()
        def show():
            d = Adw.AlertDialog(heading=_("Apply these changes?"))
            d.set_extra_child(Gtk.ScrolledWindow(child=Gtk.Label(label="\n".join(lines), xalign=0), min_content_height=180))
            d.add_response("no", _("Cancel")); d.add_response("yes", _("Continue"))
            def response(_d, r):
                answer[0] = r == "yes"
                event.set()
            d.connect("response", response)
            d.present(self)
        GLib.idle_add(show)
        event.wait()
        return answer[0]

    def run_task(self, action, arg):
        if self.task:
            self.queue.append((action, arg))
            return self.toast(_("Another operation is in progress") + f" (+{len(self.queue)})")
        def done(error):
            self.task = None
            self.bar.set_revealed(False)
            self.toast(error or _("Operation finished"))
            if self.queue:
                self.run_task(*self.queue.pop(0))
            else:
                self.thread(lambda: self.cat.load(True), lambda _r: self.refresh_details())
        self.task = Task(self.cat, lambda p: GLib.idle_add(self.progress.set_fraction, p / 100), self.ask, lambda e: GLib.idle_add(done, e))
        self.progress.set_fraction(0)
        self.bar.set_revealed(True)
        self.task.start(action, arg)

class App(Adw.Application):
    def __init__(self):
        super().__init__(application_id="com.mythicos.store", flags=Gio.ApplicationFlags.HANDLES_OPEN)

    def do_activate(self):
        (self.props.active_window or Window(self)).present()

    def do_open(self, files, _n, _hint):
        self.do_activate()
        path = files[0].get_path()
        self.props.active_window.run_task("deb" if path.endswith(".deb") else "flatpakref", path)

def main():
    return App().run(sys.argv)
