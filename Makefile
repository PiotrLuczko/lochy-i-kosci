# Dungeons & Dice (Lochy i Kości): the print kit
# Needs: python3 + jinja2, google-chrome, poppler-utils (pdfinfo/pdftoppm), pdfunite

PY        := python3
# not LANG: that variable would reach Chrome as its locale
LANGUAGES ?= pl en
BUILD     := $(PY) build/build.py $(foreach language,$(LANGUAGES),--language $(language))

.PHONY: all kids crawl rpg low check test simulate check-layout check-content preview clean help

help:
	@echo "make all           - builds every PDF (kids + crawl + rpg, in Polish and English)"
	@echo "make kids          - only the kids' edition"
	@echo "make crawl         - only Quick Dungeon"
	@echo "make rpg           - only Full Quest"
	@echo "make low           - everything in low-ink mode"
	@echo "make check         - validates 75 maps and the random number table"
	@echo "make test          - the full test suite (data, maps, balance, translations)"
	@echo "make check-layout  - finds pages whose content gets cut off"
	@echo "make check-content - checks that the tables from data/ really reached the PDFs, and English has no Polish"
	@echo "make simulate      - balance report: a bot plays hundreds of games"
	@echo "make preview       - PNG renders to look at before printing"
	@echo "make clean         - deletes out/ and the intermediate HTML"
	@echo "LANGUAGES=en make all   - builds only the languages given (pl and en by default)"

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
	@for language in $(LANGUAGES); do $(PY) build/check_content.py --language $$language || exit 1; done

# turns off page clipping: content that does not fit makes an extra page
check-layout:
	$(BUILD) --check-layout
	@echo "Rebuild with a plain 'make all': these PDFs are for diagnostics."

# PNG renders in out/<language>/_preview: the first page of every PDF + a few maps from different quests.
# The file name of the maps holds the sheet number, and that changes, so we search by pattern,
# because a hard-coded "03-mapy.pdf" stopped existing when the sheets were renumbered and the target broke.
preview:
	@for language in $(LANGUAGES); do \
		preview=out/$$language/_preview; \
		mkdir -p $$preview; \
		for f in $$(find out/$$language -name '*.pdf' -not -name 'KOMPLET-*' -not -name 'KIT-*'); do \
			base=$$(echo $$f | sed "s|out/$$language/||; s|/|-|g; s|\.pdf$$||"); \
			pdftoppm -png -r 100 -f 1 -l 1 "$$f" "$$preview/$$base"; \
		done; \
		maps=$$(ls out/$$language/crawl/a4/*-map[sy].pdf 2>/dev/null | head -1); \
		if [ -n "$$maps" ]; then \
			pdftoppm -png -r 100 -f 1  -l 1  "$$maps" $$preview/map-quest1; \
			pdftoppm -png -r 100 -f 6  -l 6  "$$maps" $$preview/map-final-boss; \
			pdftoppm -png -r 100 -f 13 -l 13 "$$maps" $$preview/map-quest3; \
		fi; \
		echo "Previews in $$preview/"; \
	done

clean:
	rm -rf out build/_html
