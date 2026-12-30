"""Fiche d'application, d'après mintinstall : source, lancement, détails, notes."""
import os, re, urllib.request
import gi
gi.require_version("Gtk", "4.0"); gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gio, GLib, Gtk
from .home import mint

def label(text, *classes, **kw):
    return Gtk.Label(label=text, xalign=0, wrap=True, css_classes=list(classes), **kw)

def launcher(a):
    if a["kind"] == "flatpak":
        app_id = a["pkg"].split("/")[1]
        return lambda: Gio.Subprocess.new(["flatpak", "run", app_id], Gio.SubprocessFlags.NONE)
    name = a["id"] if a["id"].endswith(".desktop") else a["id"] + ".desktop"
    try:
        info = Gio.DesktopAppInfo.new(name)
    except TypeError:
        return None
    return lambda: info.launch([], None)

def facts(win, a):
    out = [("Package", a["pkg"])]
    if a["kind"] == "apt" and a["pkg"] in win.cat.apt:
        p = win.cat.apt[a["pkg"]]
        v = p.installed or p.candidate
        out += [("Version", v.version), ("Download size", GLib.format_size(v.size)),
                ("Installed size", GLib.format_size(v.installed_size))]
    elif a["kind"] == "flatpak":
        ref = win.cat.refs().get(a["pkg"])
        out.append(("Remote", a["remote"] or ""))
        if ref:
            out += [("Version", ref.get_appdata_version() or ""), ("Installed size", GLib.format_size(ref.get_installed_size()))]
    return [(k, v) for k, v in out if v and v != GLib.format_size(0)]

def show(win, a):
    installed = win.cat.is_installed(a)
    head = Gtk.Box(spacing=18)
    head.append(win.icon(a, 96))
    titles = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, hexpand=True, valign=Gtk.Align.CENTER)
    titles.append(label(a["name"], "title-1"))
    titles.append(label(a["summary"], "dim-label"))
    head.append(titles)
    buttons = Gtk.Box(spacing=6, valign=Gtk.Align.CENTER)
    def button(text, style, action):
        b = Gtk.Button(label=text, css_classes=[style] if style else [])
        b.connect("clicked", lambda *x: action())
        buttons.append(b)
    if installed:
        start = launcher(a)
        if start:
            button(mint("Launch"), "suggested-action", start)
        if win.cat.is_updatable(a):
            button(_("Update"), "suggested-action", lambda: win.run_task("update", a))
        button(_("Remove"), "destructive-action", lambda: win.run_task("remove", a))
    else:
        button(_("Install"), "suggested-action", lambda: win.run_task("install", a))
    head.append(buttons)
    widgets = [head]

    # choix APT / Flatpak quand l'application existe des deux côtés
    others = [o for o in win.cat.apps.values() if o["name"].lower() == a["name"].lower()
              and (o["kind"] != a["kind"] or o["pkg"] != a["pkg"])]
    if others:
        choices = [a] + others
        names = [f"Flatpak ({o['remote']})" if o["kind"] == "flatpak" else "APT" for o in choices]
        drop = Gtk.DropDown.new_from_strings(names)
        drop.set_halign(Gtk.Align.END)
        def switch(d, _p):
            win.nav.pop()
            show(win, choices[d.get_selected()])
        drop.connect("notify::selected", switch)
        widgets.append(drop)

    if a["shots"]:
        carousel = Adw.Carousel(height_request=360, spacing=12)
        for url in a["shots"]:
            pic = Gtk.Picture(hexpand=True)
            carousel.append(pic)
            win.thread(lambda url=url: urllib.request.urlopen(url, timeout=20).read(),
                lambda data, pic=pic: pic.set_paintable(Gdk.Texture.new_from_bytes(GLib.Bytes.new(data))))
        widgets += [carousel, Adw.CarouselIndicatorDots(carousel=carousel)]

    text = re.sub(r"<li>", "• ", a["desc"])
    text = re.sub(r"<[^>]+>", "", text)
    widgets.append(label(re.sub(r"\n\s*\n+", "\n\n", text).strip()))

    rows = [Adw.ActionRow(title=mint(k), subtitle=GLib.markup_escape_text(v), subtitle_selectable=True) for k, v in facts(win, a)]
    if a.get("home"):
        rows.append(win.row(mint("Website"), a["home"], lambda: Gtk.UriLauncher(uri=a["home"]).launch(win, None, None)))
    widgets.append(win.group(mint("Details"), rows))

    revs = win.reviews.get(a["pkg"].split("/")[1] if a["kind"] == "flatpak" else a["pkg"], [])
    if win.conf["reviews"] and revs:
        avg = sum(r[1] for r in revs) / len(revs)
        summary = Gtk.Box(spacing=24)
        summary.append(Gtk.Label(label=f"{avg:.1f}", css_classes=["title-1"]))
        bars = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, hexpand=True)
        for stars in range(5, 0, -1):
            line = Gtk.Box(spacing=8)
            line.append(Gtk.Label(label=f"{stars} ★"))
            share = sum(1 for r in revs if round(r[1]) == stars) / len(revs)
            line.append(Gtk.ProgressBar(fraction=share, hexpand=True, valign=Gtk.Align.CENTER))
            bars.append(line)
        summary.append(bars)
        widgets += [label(f"{_('Reviews')} ({len(revs)})", "heading"), summary,
            win.group("", [Adw.ActionRow(title=GLib.markup_escape_text(f"{u} — {s:.0f} ★"),
                subtitle=GLib.markup_escape_text(c)) for u, s, c in revs[-10:][::-1]])]
    win.page(a["name"], win.scroll(*widgets))
