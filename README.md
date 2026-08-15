# Lochy i Kości

Gra pen-and-paper do wydrukowania. Wchodzisz do lochu, walczysz z potworami, zbierasz
skarby i pokonujesz bossa — potrzebujesz tylko wydruku, ołówka i kostki k6.
Bez Mistrza Gry: mapa mówi, co jest w komnacie, tabele mówią, co się dzieje.

**60 gotowych map**, trzy poziomy zasad, wersja kieszonkowa i wariant zupełnie bez kostek.

Wszystko powstaje z danych JSON i szablonów jinja2, renderowanych przez Chrome headless.
Generator lochów jest deterministyczny — to samo ziarno zawsze daje tę samą planszę.

---

# Dla grających

## Od czego zacząć

Wybierz system i wydrukuj jego komplet:

| Folder | Dla kogo | Sesja | Stron |
|---|---|---|---|
| `out/dzieci/a4/` | dzieci, pierwsza gra tego typu | 10-15 min | 17 |
| `out/crawl/a4/` | szybka gra na wieczór | 20-40 min | 42 |
| `out/rpg/a4/` | pełne RPG z rozwojem postaci | 1-2 h | 45 |

W każdym folderze `KOMPLET-*.pdf` zawiera wszystko w jednym pliku; pierwsza strona to
**spis treści z listą kontrolną wydruku** — ile czego wydrukować i w ilu kopiach.

Nie musisz drukować wszystkiego naraz. Na pierwszy wieczór wystarczy: zasady, tabele,
karta postaci i sześć map pierwszej wyprawy.

## Wersje kieszonkowe

`out/*/kieszonkowe/zine-GRA-loch-w-kieszeni.pdf` — **cała gra w jednej książeczce**:
uproszczone zasady na jeden k6 i **pięć mini-lochów** narysowanych wprost na stronach.
Nie potrzebujesz do niej żadnych innych arkuszy — tylko kostka i ołówek.

Pozostałe pliki w `kieszonkowe/` to podręczne ściągi: pełne zasady i tabele w tym samym
formacie, do noszenia obok dużych map.

Jedna kartka A4 składa się w **8-stronicową książeczkę A7** wielkości dłoni.
Trzy zgięcia i jedno nacięcie; instrukcja ze schematem jest na drugiej stronie pliku.

`out/*/kieszonkowe-bez-kostek/` — to samo, plus **600 gotowych rzutów w tabeli** oraz
dwa sposoby losowania bez kości: sześciokątnym ołówkiem i monetą. Na wyjazd, gdzie
kostki zostają w domu.

## Jak się gra

1. Rzuć **k6** — tyle komnat możesz przejść.
2. Idź w górę, w dół, w lewo lub w prawo — ale **nigdy przez grubą czarną kreskę**, to ściana.
3. Zaczynasz na zielonym polu **START** — tam, gdzie w zewnętrznym murze jest wyłom.
4. Wejście do komnaty z ikoną kończy ruch. Ikona mówi, na którą tabelę rzucić.
5. Rozpatrzoną komnatę zamaluj w rogu ołówkiem.
6. Znajdź **klucz**, otwórz **zamknięte drzwi** i pokonaj **bossa** w najdalszej komnacie.

Sześć map tworzy jedną **wyprawę** o rosnącej trudności, zakończoną walką z Władcą Wyprawy.
Postać przechodzi między mapami razem ze złotem i ekwipunkiem.

## Rady

- Graj **ołówkiem** albo używaj żetonów z arkusza znaczników — jeden wydruk mapy
  wystarczy wtedy na dziesiątki partii.
- Włóż mapy w koszulki i pisz flamastrem suchościeralnym, jeśli masz.
- Nie masz kostek? Arkusz znaczników ma **papierową k6 z klapkami** — składa się bez kleju.
- Skończyły się mapy? Arkusze **„Rysuj własny loch"** dają nieskończenie wiele nowych.

---

# Dla budujących

## Wymagania

- **Python 3** z pakietem `jinja2`
- **google-chrome** — render HTML → PDF (tryb headless)
- **poppler-utils** — `pdfinfo` (kontrola rozmiaru stron), `pdftoppm` (podglądy PNG)
- **pdfunite** — sklejanie kompletów

Nie ma kroku instalacji ani virtualenva — wszystko uruchamia się `make`iem z katalogu
projektu.

## Generowanie PDF-ów

```bash
make all
```

Buduje **wszystko** do `out/`. Przed renderem sam odpala walidację (`make check`), więc
nie zbudujesz kompletu z zepsutą mapą. Trwa kilka minut — Chrome renderuje 37 dokumentów.

Wynik:

| Ścieżka | Co to jest |
| --- | --- |
| `out/<system>/a4/*.pdf` | pojedyncze arkusze A4, numerowane w kolejności wydruku |
| `out/<system>/a4/KOMPLET-<system>.pdf` | wszystkie arkusze A4 sklejone w jeden plik |
| `out/<system>/kieszonkowe/*.pdf` | zine 8×A7 na kartce A4 poziomo |
| `out/<system>/kieszonkowe-bez-kostek/*.pdf` | jw. plus tabela 600 rzutów |

Systemy: `dzieci` (Wyprawy Malucha), `crawl` (Szybki Loch), `rpg` (Pełna Wyprawa).

Węższe przebiegi, gdy nie potrzebujesz wszystkiego:

```bash
make dzieci      # tylko jeden system
make crawl
make rpg
make low         # wszystko w wersji oszczędnej tuszem (--ink low)
```

Numeracja w nazwach plików (`01-zasady`, `02-karta-postaci`) steruje kolejnością
sklejania kompletu przez `pdfunite` — zmiana nazwy zmienia kolejność w `KOMPLET-*.pdf`.

## Walidacja

```bash
make check
```

Dwie kontrole, obie bez renderowania czegokolwiek — sekundy, nie minuty:

- **75 map** — 60 dużych plansz A4 i 15 mini-lochów z książeczek: czy każda jest
  przechodzalna, da się dojść od startu do bossa, klucz leży przed drzwiami, które otwiera,
  i żadna komnata nie jest odcięta.
- **tabela liczb losowych** — czy 1200 rzutów k6 ma równomierny rozkład i ciągłą numerację
  pól. To ona zastępuje kostkę w wersji bez kości, więc przekłamanie psuje całą grę.

```bash
make test
```

**58 testów** (unittest): struktura danych w `data/*.json`, spójność map, balans walk
i zgodność tabel z zasadami wydrukowanymi na arkuszach. Ta ostatnia grupa łapie rozjazd,
którego nie widać w żadnym pojedynczym pliku — np. tabelę, która mówi co innego niż
zasady obok niej.

**Uruchamiaj po każdej zmianie w `data/`.** Progi balansu i limity zdolności potworów
są opisane w [`CLAUDE.md`](CLAUDE.md).

```bash
make sprawdz-uklad
```

Wykrywa arkusze, na których **treść jest ucinana**. Strony mają stałą wysokość
i `overflow: hidden`, więc nadmiar znika bez śladu — tak przepadły kiedyś tabele złota
i klejnotów. Diagnostyka renderuje arkusze na stronie 210×600 mm i mierzy, dokąd sięga
tusz; wszystko powyżej 297 mm (210 mm dla książeczek) jest zgłaszane.

**Uruchamiaj po każdej zmianie w `templates/`.** PDF-y z tego przebiegu są tymczasowe
i mają zły rozmiar strony — potem przebuduj zwykłym `make all`.

```bash
make sprawdz-tresc
```

Sprawdza dwie rzeczy: czy **treść z `data/*.json` faktycznie doszła do PDF-u** i czy pliki
mają ustalone metadane (build jest powtarzalny co do bajtu — dwa przebiegi na tych samych
danych dają identyczne pliki, więc `git status` po `make all` zostaje czysty). Pomiar
tuszu nie widzi tekstu połkniętego wewnątrz `overflow: hidden` — panel książeczki potrafi
uciąć trzy ostatnie wiersze tabeli i nie wyjść poza stronę. Ta kontrola bierze ostatnie
pozycje tabel i szuka ich w gotowych plikach. Uruchamiaj po `make all`.

## Balans

```bash
make symulacja                                  # 60 powtórzeń
python3 build/symulacja.py --powtorzen 200      # ~48 000 partii, dokładniej
```

Bot rozgrywa partie i wypisuje raport: odsetek zwycięstw per system, per mapa i per klasa
postaci. Uruchom po każdej zmianie statystyk potworów, klas albo bossów — progi, w które
trzeba trafić, są w `tests/test_gra.py::TestBalans`.

## Podgląd bez drukowania

```bash
make preview
```

Zapisuje rendery PNG do `out/_podglad/`: pierwsza strona każdego PDF-u plus kilka map
z różnych wypraw. Szybsze niż otwieranie czterdziestu plików.

```bash
make clean       # kasuje out/ i pośredni HTML
```

## Gdzie co siedzi

```
build/dungeon.py     generator lochów (seedowany, z walidacją przechodzalności)
build/losowe.py      tabela liczb losowych — kostka na papierze
build/przyklad.py    bot rozgrywa jedną partię -> arkusz „przykładowa rozgrywka"
build/symulacja.py   bot rozgrywający partie; mierzy balans
build/build.py       manifest + jinja2 -> HTML -> Chrome -> PDF -> pdfunite
data/*.json          CAŁA treść gry: potwory, skarby, klasy, czary, kampanie
templates/*.j2       układ arkuszy; base + _makra + _zine to wspólne szkielety
assets/css/          print.css (wspólne), mapa.css, zine.css
assets/svg/ikony.svg sprite <symbol> — zero zależności od fontów
out/<system>/<format>/  wynikowe PDF-y
```

**Treść gry mieszka w `data/*.json`, nie w szablonach.** Nowy potwór, czar czy skarb
to edycja JSON-a i `make all`. Szablony tylko układają dane na stronie.

**Ikony rysuj w `assets/svg/ikony.svg` jako `<symbol id="ik-nazwa">`** — bez emoji
i fontów ikonowych, żeby wydruk wyglądał tak samo na każdej maszynie.

**Nie zmieniaj `seed_bazowy` w `data/kampanie.json` bez potrzeby** — unieważnia to
wszystkie już wydrukowane mapy.

Reguły projektowe, progi balansu i pułapki druku przez Chrome: [`CLAUDE.md`](CLAUDE.md).
Historia decyzji i porzuconych kierunków: [`SESJA.md`](SESJA.md) — to dziennik pisany
w czasie przeszłym, nie opis obecnego stanu.
