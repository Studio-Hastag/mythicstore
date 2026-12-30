"""Catalogue et transactions, sans GTK."""
import json, os, threading
import apt, gi
gi.require_version("AppStream", "1.0"); gi.require_version("Flatpak", "1.0"); gi.require_version("PackageKitGlib", "1.0")
from gi.repository import AppStream, Flatpak, Gio, GLib, PackageKitGlib as Pk

CACHE = os.path.join(GLib.get_user_cache_dir(), "mythicstore", "catalogue.json")

def bits(*v):
    return sum(1 << int(x) for x in v)

class Catalogue:
    def __init__(self):
        self.apps, self.apt, self.updates = {}, None, set()
        self.flatpak = Flatpak.Installation.new_system(None)

    def stamp(self):
        paths = ["/var/lib/apt/lists", "/var/lib/flatpak/appstream"]
        for r in self.flatpak.list_remotes(None):
            paths.append(r.get_appstream_dir(None).get_path())
        return [5] + [os.path.getmtime(p) for p in paths if os.path.exists(p)] + [GLib.get_language_names()[0]]

    def load(self, force=False):
        self.apt = apt.Cache()
        try:
            self.updates = {r.format_ref() for r in self.flatpak.list_installed_refs_for_update(None)}
        except GLib.Error:
            self.updates = set()
        stamp = self.stamp()
        try:
            with open(CACHE) as f:
                data = json.load(f)
            if not force and data["stamp"] == stamp:
                self.apps = data["apps"]
                return
        except (OSError, ValueError, KeyError):
            pass
        pool = AppStream.Pool()
        pool.add_flags(AppStream.PoolFlags.LOAD_FLATPAK)
        pool.load()
        apps = {}
        for c in pool.get_components().as_array():
            b = c.get_bundle(AppStream.BundleKind.FLATPAK)
            if b:
                kind, pkg = "flatpak", b.get_id()
            elif c.get_pkgname():
                kind, pkg = "apt", c.get_pkgname()
            else:
                continue
            found = sorted(c.get_icons(), key=lambda i: i.get_width(), reverse=True)
            icon = [v for i in found for v in (i.get_filename(), i.get_name()) if v]
            shots = [s.get_images()[0].get_url() for s in c.get_screenshots_all() if s.get_images()]
            apps[f"{kind}:{pkg}"] = dict(kind=kind, pkg=pkg, name=c.get_name() or pkg, summary=c.get_summary() or "",
                desc=c.get_description() or "", icon=icon, cats=list(c.get_categories()), shots=shots[:4],
                remote=c.get_origin(), id=c.get_id(),
                home=c.get_url(AppStream.UrlKind.HOMEPAGE),
                verified=c.get_custom_value("flathub::verification::verified") == "true")
        self.set_remotes(apps)
        self.apps = apps
        os.makedirs(os.path.dirname(CACHE), exist_ok=True)
        with open(CACHE, "w") as f:
            json.dump({"stamp": stamp, "apps": apps}, f)

    def set_remotes(self, apps):
        """Le nom du dépôt vient de Flatpak, pas de l'« origin » d'AppStream."""
        remotes = {}
        for r in self.flatpak.list_remotes(None):
            if r.get_disabled():
                continue
            try:
                refs = self.flatpak.list_remote_refs_sync_full(r.get_name(), Flatpak.QueryFlags.ONLY_CACHED, None)
            except GLib.Error:
                refs = self.flatpak.list_remote_refs_sync(r.get_name(), None)
            for ref in refs:
                remotes.setdefault(ref.format_ref(), r.get_name())
        for ref in self.flatpak.list_installed_refs(None):
            remotes[ref.format_ref()] = ref.get_origin()
        flat = [k for k, a in apps.items() if a["kind"] == "flatpak"]
        for k in flat:
            if apps[k]["pkg"] in remotes:
                apps[k]["remote"] = remotes[apps[k]["pkg"]]
            else:
                del apps[k]  # aucun dépôt ne la propose : impossible à installer
        # sans information de vérification, on ne masque rien
        if not any(apps.get(k, {}).get("verified") for k in flat):
            for k in flat:
                if k in apps:
                    apps[k]["verified"] = True

    def apt_entry(self, name):
        if f"apt:{name}" in self.apps:
            return self.apps[f"apt:{name}"]
        if name not in self.apt or not self.apt[name].candidate:
            return None
        v = self.apt[name].candidate
        return dict(kind="apt", pkg=name, name=name, summary=v.summary, desc=v.description, icon=None, cats=[], shots=[], id=name)

    def search(self, text, summary=True, description=False, limit=200):
        """Classement par pertinence : nom exact, début du nom, nom, résumé, description."""
        words = text.lower().split()
        def has(s):
            s = s.lower()
            return all(w in s for w in words)
        def rank(a):
            name, t = a["name"].lower(), " ".join(words)
            if name == t or a["pkg"] == t:
                return 0
            if name.startswith(t):
                return 1
            if has(a["name"] + " " + a["pkg"]):
                return 2
            if summary and has(a["summary"]):
                return 3
            if description and has(a["desc"]):
                return 4
        found = [(rank(a), a["name"].lower(), a) for a in self.apps.values()]
        found = [f for f in found if f[0] is not None]
        seen = {f[2]["pkg"] for f in found}
        for p in self.apt:
            if p.name not in seen and p.candidate and has(p.name):
                found.append((5, p.name, self.apt_entry(p.name)))
        return [f[2] for f in sorted(found, key=lambda f: f[:2])][:limit]

    def category(self, cat):
        return sorted((a for a in self.apps.values() if cat in a["cats"]), key=lambda a: a["name"].lower())

    def members(self, node, folder):
        if "remote" in node:
            found = (a for a in self.apps.values() if a["kind"] == "flatpak" and node["remote"] in (None, a["remote"]))
            return sorted(found, key=lambda a: a["name"].lower())
        names, sections = [], set()
        def walk(n):
            sections.update(n["sections"])
            for f in n["lists"]:
                with open(os.path.join(folder, f)) as h:
                    names.extend(l.strip() for l in h if l.strip() and not l.startswith(("#", "fp")))
            for s in n["subs"]:
                walk(s)
        walk(node)
        if sections:
            names += [p.name for p in self.apt if p.candidate and p.candidate.section.split("/")[-1] in sections]
        found = filter(None, (self.apt_entry(n) for n in dict.fromkeys(names)))
        return sorted(found, key=lambda a: a["name"].lower())

    def refs(self):
        return {r.format_ref(): r for r in self.flatpak.list_installed_refs(None)}

    def is_installed(self, a):
        if a["kind"] == "flatpak":
            return a["pkg"] in self.refs()
        return a["pkg"] in self.apt and self.apt[a["pkg"]].is_installed

    def is_updatable(self, a):
        if a["kind"] == "flatpak":
            return a["pkg"] in self.updates
        return a["pkg"] in self.apt and self.apt[a["pkg"]].is_upgradable

    def installed(self):
        refs = self.refs()
        return [a for a in self.apps.values() if (a["pkg"] in refs if a["kind"] == "flatpak" else self.is_installed(a))]

# Applications APT installées via MythicStore (lu par mythicos-backup)
INSTALLED = os.path.join(GLib.get_user_data_dir(), "mythicstore", "installed")

def record(name, present):
    try:
        os.makedirs(os.path.dirname(INSTALLED), exist_ok=True)
        try:
            with open(INSTALLED) as f:
                names = set(f.read().split())
        except FileNotFoundError:
            names = set()
        names.add(name) if present else names.discard(name)
        with open(INSTALLED, "w") as f:
            f.writelines(n + "\n" for n in sorted(names))
    except OSError as e:
        print(e)

class Task:
    """Une transaction dans un fil séparé. progress(0-100), confirm(lignes)->bool, done(erreur)."""
    def __init__(self, catalogue, progress, confirm, done):
        self.cat, self.progress, self.confirm, self.done = catalogue, progress, confirm, done
        self.cancel = Gio.Cancellable()

    def start(self, action, arg):
        def run():
            error = None
            try:
                getattr(self, action)(arg)
            except Exception as e:
                if not self.cancel.is_cancelled():
                    error = str(e)
            self.done(error)
        threading.Thread(target=run, daemon=True).start()

    def _pk_progress(self, p, _type, _data=None):
        if 0 <= p.get_percentage() <= 100:
            self.progress(p.get_percentage())

    def _apt(self, a, action):
        client = Pk.Client()
        client.set_property("interactive", True)
        res = client.resolve(bits(Pk.FilterEnum.NEWEST, Pk.FilterEnum.ARCH), [a["pkg"]], self.cancel, self._pk_progress, None)
        pkgs = res.get_package_array()
        installed = [p for p in pkgs if p.get_info() == Pk.InfoEnum.INSTALLED]
        ids = [p.get_id() for p in (installed if action == "remove" else pkgs)][:1]
        if action == "update":
            ups = client.get_updates(0, self.cancel, self._pk_progress, None).get_package_array()
            ids = [p.get_id() for p in ups if p.get_name() == a["pkg"]]
        if not ids:
            raise RuntimeError(a["pkg"])
        def go(flags):
            if action == "remove":
                return client.remove_packages(flags, ids, True, False, self.cancel, self._pk_progress, None)
            method = client.update_packages if action == "update" else client.install_packages
            return method(flags, ids, self.cancel, self._pk_progress, None)
        sim = go(bits(Pk.TransactionFlagEnum.SIMULATE))
        lines = [f"{Pk.info_enum_to_string(p.get_info())} : {p.get_name()}" for p in sim.get_package_array()]
        if self.confirm(lines or [a["pkg"]]):
            res = go(bits(Pk.TransactionFlagEnum.ONLY_TRUSTED))
            if res.get_error_code():
                raise RuntimeError(res.get_error_code().get_details())
            if action != "update":
                record(a["pkg"], action == "install")

    def _flatpak(self, add):
        t = Flatpak.Transaction.new_for_installation(self.cat.flatpak, self.cancel)
        add(t)
        def new_op(_t, _op, p):
            p.connect("changed", lambda p: self.progress(p.get_progress()))
        t.connect("new-operation", new_op)
        t.connect("ready", lambda t: self.confirm([o.get_ref() for o in t.get_operations()]))
        t.connect("add-new-remote", lambda *x: self.confirm([x[-1]]))
        try:
            t.run(self.cancel)
        except GLib.Error as e:
            if not e.matches(Flatpak.error_quark(), Flatpak.Error.ABORTED):
                raise

    def install(self, a):
        if a["kind"] == "apt":
            return self._apt(a, "install")
        self._flatpak(lambda t: t.add_install(a["remote"], a["pkg"], None))

    def remove(self, a):
        if a["kind"] == "apt":
            return self._apt(a, "remove")
        self._flatpak(lambda t: t.add_uninstall(a["pkg"]))

    def update(self, a):
        if a["kind"] == "apt":
            return self._apt(a, "update")
        self._flatpak(lambda t: t.add_update(a["pkg"], None, None))

    def flatpakref(self, path):
        with open(path, "rb") as f:
            data = GLib.Bytes.new(f.read())
        self._flatpak(lambda t: t.add_install_flatpakref(data))

    def deb(self, path):
        client = Pk.Client()
        client.set_property("interactive", True)
        def go(flag):
            return client.install_files(bits(flag), [path], self.cancel, self._pk_progress, None)
        sim = go(Pk.TransactionFlagEnum.SIMULATE).get_package_array()
        if self.confirm([p.get_name() for p in sim] or [os.path.basename(path)]):
            # un fichier local n'est pas signé : pas de ONLY_TRUSTED
            res = go(Pk.TransactionFlagEnum.NONE)
            if res.get_error_code():
                raise RuntimeError(res.get_error_code().get_details())

    def add_remote(self, path):
        with open(path, "rb") as f:
            data = GLib.Bytes.new(f.read())
        name = os.path.splitext(os.path.basename(path))[0]
        remote = Flatpak.Remote.new_from_file(name, data)
        self.cat.flatpak.add_remote(remote, True, self.cancel)
        self.cat.flatpak.update_appstream_sync(name, None, self.cancel)
