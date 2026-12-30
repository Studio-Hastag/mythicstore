all:
	for f in po/*.po; do l=$$(basename $$f .po); mkdir -p build/$$l; msgfmt -o build/$$l/mythicstore.mo $$f; done
install:
	install -d $(DESTDIR)/usr/share/mythicos/mythicstore
	cp -r data/featured data/categories $(DESTDIR)/usr/share/mythicos/mythicstore
	install -Dm644 -t $(DESTDIR)/usr/share/icons/hicolor/scalable/categories data/icons/*.svg
	install -Dm644 data/com.mythicos.store.svg $(DESTDIR)/usr/share/icons/hicolor/scalable/apps/com.mythicos.store.svg
	install -Dm755 data/mythicstore $(DESTDIR)/usr/bin/mythicstore
	install -Dm644 data/com.mythicos.store.desktop $(DESTDIR)/usr/share/applications/com.mythicos.store.desktop
	install -d $(DESTDIR)/usr/lib/mythicos/mythicstore
	install -m644 mythicstore/*.py $(DESTDIR)/usr/lib/mythicos/mythicstore
	for d in build/*; do install -Dm644 $$d/mythicstore.mo $(DESTDIR)/usr/share/locale/$${d#build/}/LC_MESSAGES/mythicstore.mo; done
clean:
	rm -rf build
