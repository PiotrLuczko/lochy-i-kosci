# Lochy i Kości — zestaw do druku
# Wymaga: python3 + jinja2, google-chrome, poppler-utils (pdfinfo/pdftoppm), pdfunite

PY      := python3
BUILD   := $(PY) build/build.py
PODGLAD := out/_podglad

.PHONY: all dzieci crawl rpg low check test symulacja sprawdz-uklad sprawdz-tresc preview clean help

help:
	@echo "make all       - buduje wszystkie PDF-y (dzieci + crawl + rpg)"
	@echo "make dzieci    - tylko wersja dla dzieci"
	@echo "make crawl     - tylko Szybki Loch"
	@echo "make rpg       - tylko Pełna Wyprawa"
	@echo "make low       - wszystko w trybie oszczędnym tuszem"
	@echo "make check     - walidacja 75 map i tabeli liczb losowych"
	@echo "make test      - pełny zestaw testów (dane, mapy, balans)"
	@echo "make sprawdz-uklad - wykrywa strony, na których treść jest ucinana"
	@echo "make sprawdz-tresc - sprawdza, czy tabele z data/ faktycznie doszły do PDF-ów"
	@echo "make symulacja - raport balansu: bot rozgrywa setki partii"
	@echo "make preview   - rendery PNG do obejrzenia przed drukiem"
	@echo "make clean     - kasuje out/ i pośredni HTML"

all: check
	$(BUILD)

test:
	$(PY) -m unittest discover -s tests -v

symulacja:
	$(PY) build/symulacja.py --powtorzen 60

dzieci:
	$(BUILD) dzieci

crawl:
	$(BUILD) crawl

rpg:
	$(BUILD) rpg

low:
	$(BUILD) --ink low

check:
	@$(PY) build/dungeon.py --check-all
	@$(PY) build/losowe.py --sprawdz

# Czy treść z data/*.json doszła do PDF-u. Uzupełnia sprawdz-uklad: tamten mierzy,
# dokąd sięga tusz, więc nie widzi tekstu połkniętego wewnątrz `overflow: hidden`.
sprawdz-tresc:
	@$(PY) build/sprawdz_tresc.py

# wyłącza przycinanie stron — treść, która się nie mieści, tworzy dodatkową stronę
sprawdz-uklad:
	$(BUILD) --sprawdz-uklad
	@echo "Przebuduj zwykłym 'make all' — te PDF-y są diagnostyczne."

# rendery PNG: pierwsza strona każdego PDF-u + kilka map z różnych wypraw
preview:
	@mkdir -p $(PODGLAD)
	@for f in $$(find out -name '*.pdf' -not -name 'KOMPLET-*'); do \
		base=$$(echo $$f | sed 's|out/||; s|/|-|g; s|\.pdf$$||'); \
		pdftoppm -png -r 100 -f 1 -l 1 "$$f" "$(PODGLAD)/$$base"; \
	done
	@# nazwa pliku map zawiera numer arkusza, a ten się zmienia — szukamy po wzorcu,
	@# bo zaszyte „03-mapy.pdf" przestało istnieć przy przenumerowaniu i cel się wywalał
	@mapy=$$(ls out/crawl/a4/*-mapy.pdf 2>/dev/null | head -1); \
	if [ -n "$$mapy" ]; then \
		pdftoppm -png -r 100 -f 1  -l 1  "$$mapy" $(PODGLAD)/mapa-wyprawa1; \
		pdftoppm -png -r 100 -f 6  -l 6  "$$mapy" $(PODGLAD)/mapa-boss-finalowy; \
		pdftoppm -png -r 100 -f 13 -l 13 "$$mapy" $(PODGLAD)/mapa-wyprawa3; \
	fi
	@echo "Podglądy w $(PODGLAD)/"

clean:
	rm -rf out build/_html
