"""Accueil repris de mintinstall : bannière, sélection, catégories."""
import gettext, json
import gi
gi.require_version("Gtk", "4.0"); gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, GLib, Gtk

DATA = "/usr/share/mythicos/mythicstore"
# noms de catégories : traductions de mintinstall fournies par mint-translations
mint = gettext.translation("mintinstall", "/usr/share/linuxmint/locale", fallback=True).gettext

def find(cat, name):
    if f"apt:{name}" in cat.apps or name in cat.apt:
        return cat.apt_entry(name)
    return next((a for a in cat.apps.values() if a["kind"] == "flatpak" and a["pkg"].split("/")[1] == name), None)

def tile(child, on_click, classes=("card",)):
    b = Gtk.Button(child=child, css_classes=list(classes))
    b.connect("clicked", lambda *x: on_click())
    return b

def flow(tiles):
    f = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, homogeneous=True, max_children_per_line=3,
        min_children_per_line=1, row_spacing=10, column_spacing=10)
    for t in tiles:
        f.append(t)
    return f

def banner(win):
    carousel, css = Adw.Carousel(), ""
    with open(f"{DATA}/featured/featured.json") as f:
        featured = json.load(f)
    for n, item in enumerate(featured):
        a = find(win.cat, item["name"])
        if not a:
            continue
        css += f".banner{n} {{ background: {item['background']}; color: {item['text_color']}; padding: 24px; border-radius: 12px; }}\n"
        text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, valign=Gtk.Align.CENTER, hexpand=True)
        text.append(Gtk.Label(label=a["name"], xalign=0, wrap=True, css_classes=["title-1"]))
        text.append(Gtk.Label(label=a["summary"], xalign=0, wrap=True))
        box = Gtk.Box(spacing=18)
        image = Gtk.Image.new_from_file(f"{DATA}/featured/{item['name']}.svg")
        image.set_pixel_size(128)
        box.append(image); box.append(text)
        t = tile(box, lambda a=a: win.details(a), (f"banner{n}",))
        t.set_hexpand(True)
        carousel.append(t)
    provider = Gtk.CssProvider()
    provider.load_from_data(css, -1)
    Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
    def advance():
        if not carousel.get_root():
            return False
        count = carousel.get_n_pages()
        if count:
            carousel.scroll_to(carousel.get_nth_page((round(carousel.get_position()) + 1) % count), True)
        return True
    GLib.timeout_add_seconds(5, advance)
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    box.append(carousel); box.append(Adw.CarouselIndicatorDots(carousel=carousel))
    return box

def picks(win):
    with open(f"{DATA}/categories/picks.list") as f:
        names = [line.strip() for line in f if line.strip()]
    tiles = []
    for a in filter(None, (find(win.cat, n) for n in names)):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, margin_top=12, margin_bottom=12)
        box.append(win.icon(a, 64))
        box.append(Gtk.Label(label=a["name"], ellipsize=3, css_classes=["heading"]))
        tiles.append(tile(box, lambda a=a: win.details(a)))
        if len(tiles) == 12:
            break
    return flow(tiles)

def category_button(node, on_click, label=None):
    content = Adw.ButtonContent(label=label or mint(node["name"]), icon_name=node["icon"] or "folder-symbolic")
    return tile(content, on_click)

def categories(win):
    with open(f"{DATA}/categories/tree.json") as f:
        tree = json.load(f)
    everything = {"name": "All Applications", "icon": "mintinstall-all-symbolic", "lists": [], "sections": [], "subs": tree}
    def remote(name, value):
        return dict(name=name, icon="mintinstall-package-flatpak-symbolic", lists=[], sections=[], subs=[], remote=value)
    flatpak = remote("Flatpak", None)
    flatpak["subs"] = [remote(r.get_title() or r.get_name(), r.get_name())
        for r in win.cat.flatpak.list_remotes(None) if not r.get_noenumerate()]
    return flow([category_button(n, lambda n=n: show(win, n)) for n in [flatpak] + tree + [everything]])

def show(win, node):
    """Page d'une catégorie : sous-catégories puis liste, chargée par tranches."""
    listbox = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE, css_classes=["boxed-list"])
    state = {"apps": [], "shown": 0}
    def more():
        for row in win.app_rows(state["apps"][state["shown"]:state["shown"] + 50]):
            listbox.append(row)
        state["shown"] += 50
    def select(n):
        listbox.remove_all()
        state.update(apps=win.cat.members(n, f"{DATA}/categories"), shown=0)
        more()
    widgets = []
    if node["subs"]:
        buttons = [category_button(node, lambda: select(node), mint("All"))]
        buttons += [category_button(n, lambda n=n: select(n)) for n in node["subs"]]
        widgets.append(flow(buttons))
    select(node)
    scroller = win.scroll(*widgets, listbox)
    scroller.connect("edge-reached", lambda _s, pos: pos == Gtk.PositionType.BOTTOM and more())
    win.page(mint(node["name"]), scroller)
