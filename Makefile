# Dungeons & Dice (Lochy i Kości): the print kit
# Needs: python3 + jinja2, google-chrome, poppler-utils (pdfinfo/pdftoppm), pdfunite

PY      := python3
BUILD   := $(PY) build/build.py
PREVIEW := out/_preview

.PHONY: all kids crawl rpg low check test simulate check-layout check-content preview clean help

help:
	@echo "make all           - builds every PDF (kids + crawl + rpg)"
	@echo "make kids          - only the kids' edition"
	@echo "make crawl         - only Quick Dungeon"
	@echo "make rpg           - only Full Quest"
	@echo "make low           - everything in low-ink mode"
	@echo "make check         - validates 75 maps and the random number table"
	@echo "make test          - the full test suite (data, maps, balance)"
	@echo "make check-layout  - finds pages whose content gets cut off"
	@echo "make check-content - checks that the tables from data/ really reached the PDFs"
	@echo "make simulate      - balance report: a bot plays hundreds of games"
	@echo "make preview       - PNG renders to look at before printing"
	@echo "make clean         - deletes out/ and the intermediate HTML"

all: check
	$(BUILD)

test:
	$(PY) -m unittest discover -s tests -v

simulate:
	$(PY) build/simulation.py --repeats 60

kids:
	$(BUILD) kids

crawl:
	$(BUILD) crawl

rpg:
	$(BUILD) rpg

low:
	$(BUILD) --ink low

check:
	@$(PY) build/dungeon.py --check-all
	@$(PY) build/random_table.py --check

# Whether the content of data/*.json reached the PDF. Complements check-layout: that one measures
# how far the ink reaches, so it does not see text swallowed inside `overflow: hidden`.
check-content:
	@$(PY) build/check_content.py

# turns off page clipping: content that does not fit makes an extra page
check-layout:
	$(BUILD) --check-layout
	@echo "Rebuild with a plain 'make all': these PDFs are for diagnostics."

# PNG renders: the first page of every PDF + a few maps from different quests
preview:
	@mkdir -p $(PREVIEW)
	@for f in $$(find out -name '*.pdf' -not -name 'KOMPLET-*'); do \
		base=$$(echo $$f | sed 's|out/||; s|/|-|g; s|\.pdf$$||'); \
		pdftoppm -png -r 100 -f 1 -l 1 "$$f" "$(PREVIEW)/$$base"; \
	done
	@# the file name of the maps holds the sheet number, and that changes, so we search by pattern,
	@# because a hard-coded "03-mapy.pdf" stopped existing when the sheets were renumbered and the target broke
	@maps=$$(ls out/crawl/a4/*-mapy.pdf 2>/dev/null | head -1); \
	if [ -n "$$maps" ]; then \
		pdftoppm -png -r 100 -f 1  -l 1  "$$maps" $(PREVIEW)/map-quest1; \
		pdftoppm -png -r 100 -f 6  -l 6  "$$maps" $(PREVIEW)/map-final-boss; \
		pdftoppm -png -r 100 -f 13 -l 13 "$$maps" $(PREVIEW)/map-quest3; \
	fi
	@echo "Previews in $(PREVIEW)/"

clean:
	rm -rf out build/_html
