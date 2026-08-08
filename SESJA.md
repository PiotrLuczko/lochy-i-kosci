# Dziennik sesji — Lochy i Kości

Zapis tego, **co powstało i dlaczego**, żeby dało się wrócić do projektu za tydzień
albo za rok i dorzucić kolejne rzeczy bez odtwarzania toku rozumowania od zera.

Data: 2026-08-05. Katalog startowy był pusty.

---

## 1. Czego dotyczyło zamówienie

Wydrukowana gra pen-and-paper w stylu D&D: arkusze postaci, mapy z komnatami w kratkę,
po których gracz wędruje rzucając kostką, z akcjami narysowanymi w polach (skarby, potwory),
oraz składana wersja kieszonkowa wielkości notatnika.

### Decyzje podjęte w trakcie rozmowy

| Pytanie | Wybór |
|---|---|
| Typ mapy | **Oba warianty** — gotowe plansze z ikonami ORAZ pusta kratkownica z tabelami do rysowania własnego lochu |
| Format | **A4 + zine kieszonkowy** (1 kartka A4 → 8 stron A7) |
| Zasady | **Lekki dungeon-crawl ORAZ pełne RPG** — a w trakcie doszła **wersja dla dzieci** |
| Język / druk | **Polski, kolorowy** (z przełącznikiem `--ink low` na tryb oszczędny) |
| Struktura folderów | system na górze (`dzieci` / `crawl` / `rpg`), format w środku (`a4` / `kieszonkowe`) |
| Ilość map | **dużo** — założenie „prądu długo nie będzie": 60 unikalnych lochów |
| Boss | tak, na każdej mapie, za zamkniętymi drzwiami; co szósta mapa to Władca Wyprawy |
| Wersja bez kostek | **tak, osobny folder** — dorzucona pod koniec sesji |

### Założenie nadrzędne: „długo nie będzie prądu"

To ono ukształtowało cały zestaw. Wydruk ma wystarczyć na wiele wieczorów bez komputera,
telefonu i dodruku, dlatego:
- 60 gotowych map zamiast kilku,
- wszystkie zasady, tabele i legendy **na papierze** — legenda ikon jest powtórzona
  na każdej mapie, żeby grać bez sięgania po arkusz zasad,
- kratkownice z tabelami losowymi na nieskończenie wiele własnych lochów,
- papierowa kostka do sklejenia, a na końcu **wersja w ogóle bez kostek**,
- spis treści z listą kontrolną wydruku na wierzchu każdego kompletu.

---

## 2. Co powstało

**32 dokumenty PDF + 3 sklejone komplety.** Wszystkie w formacie A4 —
24 pionowe (594,96 × 841,92 pt) i 11 poziomych dla książeczek.

```
out/dzieci/a4/        4 arkusze,  16 stron   (zasady obrazkowe, karta, 12 map, znaczniki)
out/dzieci/kieszonkowe/           GRA: 5 mini-lochów + zine dla dzieci
out/dzieci/kieszonkowe-bez-kostek/

out/crawl/a4/         8 arkuszy,  38 stron   (spis, zasady, karta, 24 mapy, kratkownice,
                                              tabele, dziennik wyprawy, znaczniki)
out/crawl/kieszonkowe/            GRA: 5 mini-lochów + zine zasad + zine tabel
out/crawl/kieszonkowe-bez-kostek/

out/rpg/a4/           9 arkuszy,  42 strony  (+ klasy i czary, 4 strony tabel)
out/rpg/kieszonkowe/              GRA: 5 mini-lochów + zine zasad + zine czarów
out/rpg/kieszonkowe-bez-kostek/
```

### Trzy systemy zasad na wspólnym szkielecie

- **Wyprawy Malucha** — 5 serduszek, jeden rodzaj rzutu (k6 ≥ 3 wygrywasz), duże ikony,
  nie da się przegrać na zawsze. 12 map w 3 wyprawach. Sesja 10-15 min.
- **Szybki Loch** — ŻYCIE / ATAK / OBRONA / ZŁOTO / 3 sloty. Walka na rzuty przeciwstawne.
  Zasady mieszczą się na jednej stronie. 24 mapy w 4 wyprawach. Sesja 20-40 min.
- **Pełna Wyprawa** — SIŁA / ZRĘCZNOŚĆ / UMYSŁ, 4 klasy po 2 zdolności, 12 czarów,
  poziomy 1-5, 8 slotów ekwipunku. Własne 24 mapy. Sesja 1-2 h.

Wszystkie trzy używają **tych samych ikon i tej samej mechaniki ruchu**, więc dziecko,
które zaczęło od Wypraw Malucha, przesiada się do Szybkiego Lochu bez uczenia się od nowa.

### Mechanika mapy

Rzut k6 = liczba komnat do przejścia, **kierunek wybiera gracz** (tylko przez otwarte
przejścia). Świadomie odrzuciliśmy czysty los — wybór kierunku daje decyzje zamiast
samego szczęścia. Wariant „czysty los" (1-2 →, 3-4 ↓, 5 ←, 6 ↑) został opisany jako opcja.

Generator (`build/dungeon.py`):
1. randomized DFS → drzewo rozpinające, potem ~16 % dodatkowych przejść na pętle,
2. BFS od wejścia → boss ląduje najdalej,
3. komnata bossa zostaje **zamurowana do jednego wyjścia**, a to wyjście to zamknięte drzwi,
4. klucz trafia w miejsce osiągalne **bez** przechodzenia przez drzwi,
5. treść rozkładana pasmami odległości: słabe potwory blisko wejścia, silne dalej,
   łupy w ślepych zaułkach (rozrzucone algorytmem farthest-point, żeby nie zrobił się
   jeden róg pełen skrzyń), ogniska równomiernie po planszy.

Walidacja `--check-all` sprawdza wszystkie 60 map: brak odciętych komnat, boss jest
ślepym zaułkiem za drzwiami, klucz po właściwej stronie, dość ognisk i łupów.

---

## 3. Test przez rozegranie — co wyszło

Na życzenie powstał `build/symulacja.py`: bot rozgrywa partie strategią „wyczyść loch,
potem boss", modelując OBRONĘ, mikstury, zwoje, zdolności klasowe i bonusy ze skrzyń.

**Pierwsze uruchomienie wykryło poważny błąd projektowy.** Szybki Loch miał wtedy
31 % zwycięstw, a **mapy 5 i 6 każdej wyprawy: 0 %** — dosłownie nie do przejścia.
Przyczyna wyszła z rachunku prawdopodobieństwa: przy rzutach przeciwstawnych k6
różnica ATAK-u o 1 zmienia szansę wygrania rundy z 42 % na 58 %, a o 2 — na 72 %.
Potwory ★★★ miały ATAK +3 i życie 5-9 przeciw bohaterowi z ATAK +2, więc gracz
przegrywał 58 % rund i musiał wygrać ich sześć. Boss finałowy (14 życia, ATAK +4)
był poza zasięgiem o rząd wielkości.

Poprawki:
- życie potworów ściśnięte do 1-2 / 2-4 / 4-6, ATAK do 0-1 / 1-2 / 2-3,
- bossowie: 5-8 życia i ATAK +1..+3, finałowy 9 życia i ATAK +3,
- w RPG wzór `ATAK = SIŁA + broń` dawał wojownikowi +6 — zmieniony na
  **`ATAK = bonus broni + połowa atrybutu (w dół)`**,
- druga usterka wykryta przez symulację: **mapa 5 była trudniejsza niż finałowa mapa 6**,
  bo strażnik piątki miał wyższy ATAK niż Władca Wyprawy. Poprawione i zabezpieczone testem.

**Wynik końcowy** (60 partii na mapę i klasę, ~14 000 rozgrywek):

| System | Zwycięstwa | Krzywa trudności (mapa 1 → 6) | Rozstrzał klas |
|---|---|---|---|
| Wyprawy Malucha | 90 % | 88 → 93 % | 86-94 % |
| Szybki Loch | 72 % | 95 → 88 → 87 → 67 → 62 → 36 % | 63-86 % |
| Pełna Wyprawa | 89 % | 97 → 98 → 94 → 97 → 81 → 67 % | 76-98 % |

`tests/test_gra.py` (32 testy) zamraża te progi — psucie balansu edycją JSON-a
od teraz wywala testy.

---

## 4. Wersja bez kostek

Dorzucona na koniec: książeczka kieszonkowa ma działać w pociągu i w namiocie,
gdzie kostki zostały w domu. Trzy sposoby losowania:

1. **Ołówek sześciokątny** — napisz 1-6 na ściankach i turlaj. Najlepszy w podróży,
   bo ołówek i tak jest potrzebny.
2. **Moneta** — trzy rzuty jako liczba binarna, 110 i 111 przerzucasz. Daje uczciwe k6.
3. **Tabela 600 gotowych rzutów** w samej książeczce (`build/losowe.py`), pocięta
   na 4 bloki po 150 pól. Każde pole to para cyfr: pierwsza = k6, suma obu = 2k6,
   więc jedno pole obsługuje całą rundę walki. Ciąg jest generowany z ustalonego seeda
   i sprawdzany pod kątem równomierności rozkładu, braku długich serii i pokrycia sum 2-12.

Pierwszą partię zaczyna się od wiersza o numerze dzisiejszego dnia miesiąca — losowy
punkt startu bez potrzeby losowania.

---

## 4b. Poprawki po pierwszym obejrzeniu wydruków

Kolejna runda uwag do gotowych arkuszy — każda okazała się realnym błędem:

- **Nie było widać, gdzie zacząć.** Wejście było jedną ikoną wśród 63 pól. Teraz komnata
  startowa ma zielone tło i grubą ramkę, w zewnętrznym murze naprzeciw niej jest
  **wyłom**, a pod nim strzałka z podpisem START. Wyłom czyta się od razu jako „tędy się wchodzi".
- **Papierowa kostka nie dała się złożyć bez kleju.** Doszło **siedem klapek** na tych
  krawędziach, które w bryle się stykają (sześcian ma 12 krawędzi, 5 to zagięcia siatki).
  Skośne boki zaklinowują się o ścianki.
- **Arkusz znaczników ucinał dół** — podzielony na dwie strony, żetony dostały własną
  stronę i jest ich teraz po 32 zamiast 16, plus komplet pionków.
- **Tabele złota i klejnotów znikały poza arkuszem.** Stąd wzięło się najważniejsze
  narzędzie z tej rundy — patrz niżej.
- **Wersja kieszonkowa była tylko ściągą z zasadami, a nie grą.** Powstał
  `zine-GRA-loch-w-kieszeni.pdf`: uproszczone zasady na **jeden k6** (★ pokonujesz przy 3+,
  ★★ przy 4+, ★★★ przy 5+) i **pięć mini-lochów 6×8** narysowanych wprost na panelach A7,
  plus mini-karta postaci i tabela skarbów. Książeczka jest samowystarczalna.

### Wykrywacz ucinanej treści

`.page` ma stałą wysokość i `overflow: hidden`, więc nadmiar treści **znikał bez żadnego
ostrzeżenia**. To najgorszy możliwy rodzaj błędu w projekcie, który kończy się na papierze.

Pierwsze podejście — liczenie stron po zdjęciu przycinania — dawało fałszywe alarmy:
blok, który nie mieści się w resztce strony, Chrome przenosi w całości dalej, więc
„nadmiarowa strona" nie oznaczała ucinania. Działające rozwiązanie (`make sprawdz-uklad`)
renderuje arkusze na stronie **210×600 mm** i mierzy **najniższy niebiały piksel**.
Wszystko powyżej 297 mm to treść, która normalnie przepadała.

Przy pierwszym uruchomieniu znalazł **sześć arkuszy z ucinaną treścią**, w tym stronę
tabel wychodzącą 44 mm poza format i karty bossów na wszystkich mapach finałowych.
Po poprawkach: zero.

## 4c. Audyt zasad — co znalazł przegląd „na spokojnie"

Osobna runda: przeczytanie zasad pod kątem luk i **policzenie zdolności potworów**,
których symulator dotąd nie modelował (czytał tylko `zycie` i `atak`, a pole `zd` ignorował).

### Cztery potwory były matematycznie nie do pokonania

Zdolności zastosowane dosłownie, przeciw świeżemu Wojownikowi (Ż7 A+2 O1), 20 000 walk każdy:

| Potwór | Zdolność jak napisana | Zwycięstwa |
|---|---|---|
| Troll Jaskiniowy | „regeneruje 1 życie na rundę" | **0,0 %** |
| Mroczny Rycerz | „odejmij 1 od każdego twojego trafienia" | **2,4 %** |
| Hydra Trójgłowa | „atakuje trzy razy" | **2,7 %** |
| Trollik Mostowy | „regeneruje 1 życie na koniec każdej rundy" | **6,5 %** |
| *kontrola: Ork Wojownik bez zdolności* | — | *92,1 %* |

Regeneracja 1/rundę bije szansę trafienia (0,42-0,58/rundę), więc potwór leczy się szybciej,
niż da się go zranić. „Odejmij 1 od trafienia" zerowało obrażenia, bo trafienie zadaje 1.
Mroczny Rycerz siedzi na sumie **8** — najczęstszym wyniku 2k6, czyli 14 % wszystkich
spotkań ★★★. Wszystkie cztery przepisane na wersje z limitem i zweryfikowane (35-58 %).

Do tego **Minotaur i Młody Smok** mieli za wysokie statystyki bazowe (29 % i 18 %) —
obniżone życie i oddech smoka dostał rzut na unik.

### Zdolności odwołujące się do nieistniejących zasad

„Tracisz 1 rację" (racji nie ma w Szybkim Lochu), „miecz bez bonusu" i „łuk bez bonusu"
(w Szybkim Lochu ATAK to jedna liczba, bez typów broni), „przerzuć jego kość" (nie wiadomo
czyją). Osiem takich miejsc przepisanych na sformułowania działające w każdym systemie.
Jedna zdolność — Ogr „wygrana o 4+ zabiera 2 życia" — **nie robiła nic**, bo powielała
zasadę trafienia krytycznego.

### Rzut na ruch prawie nie miał znaczenia

Przy 6-8 % pustych komnat wejście na ikonę kończyło ruch praktycznie zawsze po jednym polu.
Gęstość obniżona do **ok. 30 % pustych komnat**. Przy okazji wyszedł błąd w samym symulatorze:
pusta komnata zatrzymywała bota tak samo jak potwór — a zasady tego nie precyzowały.
Teraz mówią wprost: *pusta komnata i komnata już rozpatrzona nie zatrzymują ruchu*.

### Śmierć nic nie kosztowała

Mapy finałowe miały 179 tur i ~35 powrotów do ogniska — bot po prostu młócił w kółko.
Sprawdziliśmy dwa limity: twardy (2 powroty) i „każda śmierć wypala ognisko". Oba spychają
Szybki Loch z 71 % do 29-35 % zwycięstw, bo cała jego trudność stała na nieograniczonych
powrotach. Decyzja: **zostaje wersja z punktem kontrolnym** (przed pierwszym ogniskiem
śmierć kończy wyprawę — tak kończy się ok. 1/5 partii), a limit powrotów opisany jako
wariant dla chętnych, z podaną zmierzoną trudnością.

### Nowy arkusz: przykładowa rozgrywka + sytuacje sporne

`08-przykladowa-rozgrywka.pdf` — 22 tury **prawdziwej partii** rozegranej botem
(`build/przyklad.py`), z mapą, numerami postojów i dziennikiem, w którym każdy rzut
prowadzi do opisanego wyniku. Druga strona to **sytuacje sporne**: 30 rozstrzygnięć,
o które gracze pytają w pierwszej partii — czy pusta komnata zatrzymuje ruch, co się dzieje
po ucieczce, czy klucz przepada po śmierci, jak liczyć testy atrybutów bez atrybutów,
kto obrywa przy wspólnej walce.

Przy budowaniu tego arkusza wyszły jeszcze dwa błędy: narracja mówiła „Padasz", gdy walka
tylko przekroczyła limit rund (bohater żył), a panel objaśniający cytował rzuty wpisane
na sztywno, które nie zgadzały się z wygenerowaną partią. Oba naprawione — opisy są
teraz wyliczane z faktycznego dziennika.

### Weryfikacja końcowa

**48 000 rozgrywek** (200 partii na mapę i klasę): dzieci 93,6 %, Szybki Loch 71,5 %,
Pełna Wyprawa 91,0 %. Żadna mapa poniżej 16 %. Doszły **3 testy regresyjne**: każdy potwór
musi dawać świeżemu bohaterowi ponad 25 % szans, boss finałowy ponad 40 % bohaterowi
z dorobkiem, a opisy zdolności nie mogą zawierać leczenia bez limitu.

## 4d. Krainy — mapy w stylu układanki kafelkowej

Prośba: żeby plansze wyglądały bardziej jak w Carcassonne — rzeczki, mosty, lasy.

Kluczowa obserwacja: **plansza jest grafem**. Komnaty to wierzchołki, otwarte przejścia
to krawędzie — więc warstwę graficzną da się wymienić w całości, nie ruszając mechaniki:

| plan lochu | kraina |
|---|---|
| komnata | polana na kafelku terenu (łąka, las, wzgórza, pole, bagno, skały) |
| otwarte przejście | dukt między polanami |
| ściana | gęstwina — ciemny kreskowany pas przy krawędzi kafelka |
| — | rzeka meandrująca przez całą mapę wzdłuż krawędzi kafelków |
| — | most tam, gdzie rzeka przecina **przejezdny** dukt |

Most powstaje **wyłącznie** na otwartym przejściu, więc rzeka nigdy nie odcina drogi,
którą generator uznał za przejezdną. Dzięki temu wszystkie gwarancje (przechodzalność,
klucz przed drzwiami, dystans do bossa) obowiązują bez żadnej dodatkowej walidacji.

Teren nie jest wyłącznie ozdobą — dokłada jedną zasadę: **las, wzgórza, bagno i mosty
kończą ruch**, nawet na pustej polanie. To bezpieczna zmiana, bo nie dotyka połączeń,
a daje wędrówce przez dzicz inny rytm niż bieg korytarzem.

Teren układa się w plamy (sąsiad dziedziczy rodzaj z prawdopodobieństwem 60 %), a proporcje
zależą od motywu wyprawy — kopalnia dostaje skały i wzgórza, bagna trzcinowiska, las bory.

12 plansz na system, folder `out/<system>/plansze-krainy/`.

## 5. Rzeczy, które wyszły w praniu

- **Chrome bez `print-color-adjust: exact` wycina wszystkie tła** — pierwszy render
  wyszedł czarno-biały.
- **Kropkowana siatka pomocnicza w komnatach zabijała czytelność ścian.** Usunięta;
  teraz ściana to gruba czarna kreska, przejście to brak kreski. To była najważniejsza
  poprawka wizualna — bez niej nie dało się grać, bo nie było widać, którędy wolno iść.
- **Papierowa kostka miała złą siatkę** — ścianki naprzeciwległe dawały 6 i 8 zamiast 7.
  Poprawiony układ krzyża: 1 na górze, 2·3·5·4 w środku, 6 na dole.
- **Równoległe instancje Chrome muszą mieć osobne `--user-data-dir`**, inaczej
  wysypują się na `SingletonLock`.
- Notacja testów atrybutów była niespójna („ZRĘCZNOŚĆ ≥ 4" nie dawało się przełożyć
  na rzut). Ujednolicona do progu dla `k6 + atrybut`, wartości 7 / 8 / 9.
- W szablonach dla dzieci `<b>` miał `display: block`, przez co każde pogrubienie
  łamało zdanie na osobną linię. Naprawione selektorem `> b:first-child`.

---

## 6. Co można dorzucić następnym razem

Pomysły, które nie weszły, ale mają sens:

- **Więcej wypraw** — dopisanie bloku w `data/kampanie.json` i `make all` generuje
  kolejne 6 map. Koszt: kilka minut.
- **Karty przedmiotów do wycięcia** zamiast wpisywania ekwipunku na karcie.
- **Mapy dwustronne** — awers plansza, rewers opis komnat dla Mistrza Gry.
- **Tryb kooperacyjny dla 4 graczy** z osobnym torem inicjatywy.
- **Wariant „mapa w koszulce"** — arkusz z siatką bez ikon, do rysowania flamastrem
  suchościeralnym.
- **Wersja angielska** — treść siedzi w JSON-ach, więc to głównie tłumaczenie danych;
  szablony są od tego niezależne.
- **Arkusz A4 z tabelą liczb losowych** (dziś jest tylko w wersji kieszonkowej).
- **Więcej mini-lochów w wersji kieszonkowej** — `dungeon.zbuduj_kieszonkowe()`
  generuje je z listy nazw w `kampanie.json`, więc druga książeczka to kilka linijek.
- Symulator mógłby modelować **zdolności specjalne potworów** (dziś ignoruje pole `zd`),
  co dałoby dokładniejszy obraz balansu.

## 7. Jak wrócić do pracy

```bash
cd ~/Projects/d-d
make test        # czy wszystko nadal trzyma się kupy
make all         # przebuduj PDF-y
make preview     # obejrzyj rendery zanim pójdą na drukarkę
```

Szczegóły techniczne i pułapki — w `CLAUDE.md`.

## 4e. Eksperyment: mapy jako obrazy rastrowe (odrzucony)

Pytanie: czy renderowanie krain jako PNG zamiast SVG dałoby ładniejszy, bardziej
przestrzenny efekt. Powstał `build/krainy_png.py` — renderer na numpy i Pillow,
z rzeczami niedostępnymi w wektorze bez rozdmuchania pliku: cieniowaniem z **mapy
wysokości** (jasność liczona z nachylenia powierzchni względem światła), miękkim
przenikaniem granic terenu i rozmyciem gaussowskim cieni.

**Wynik: gorzej niż wektor.** Pierwsze podejście dało teren wyglądający jak wzór moro
(cieniowanie o rząd wielkości za mocne i za drobne) i drogi przypominające zadrapania.
Po korekcie parametrów — mapa wysokości tylko z niskich częstotliwości, cieniowanie
45 zamiast 260, granice terenu rozmyte 0,075 zamiast 0,22 kafelka — obraz przestał
razić, ale nadal czyta się jako **rozmazany**, a nie malarski: barwy terenu zlewają się
w papkę, drogi są ciemnymi kreskami, a skalowanie szumu zostawia widoczne koncentryczne
pierścienie.

Wniosek: różnicy nie robi technika rasteryzacji, tylko **jakość źródła**. Kafelki
z gry są malowane ręcznie i oświetlane silnikiem 3D; proceduralny szum tego nie zastąpi.
Żeby raster wygrał, trzeba by prawdziwych malowanych tekstur — to inny projekt,
nie zmiana parametru.

Jedna rzecz przemawia za rastrem: **rozmiar pliku**. Mapa jako JPEG q88 waży 1,0 MB
wobec ~2 MB na mapę w wersji wektorowej. Gdyby kiedyś doszły malowane tekstury,
ten kierunek stanie się opłacalny — dlatego renderer został w repozytorium jako
eksperyment, a nie skasowany.

Przy okazji wyszła ważna pułapka wektorowa: **`feGaussianBlur` w SVG wysadza PDF**.
Chrome rasteryzuje każdy filtrowany element w rozdzielczości druku — plik krain urósł
z 25 MB do 87 MB i nie dało się go nawet wysłać. Miękkie plamy trzeba robić
gradientami promienistymi, które zostają wektorem.

## 4f. Krainy 3D w Blenderze — pipeline działa, grafika wymaga dopracowania

Decyzja: **dwie wersje obok siebie** — wektorowa zostaje bez zmian, a obok powstaje
render 3D. Godot został odrzucony na rzecz Blendera: Godot to silnik czasu rzeczywistego,
którego tryb `--headless` celowo wyłącza renderowanie, więc do zapisania obrazka trzeba by
wirtualnego bufora ramki. Blender renderuje bezgłowo z założenia (`blender -b -P skrypt.py`)
i ma pełne API Pythona do budowy sceny z danych.

### Co działa

`build/krainy3d.py` buduje scenę z tych samych danych lochu i renderuje PNG:
kafelki jako niskie bryły o wysokości zależnej od terenu, drogi jako wstęgi wzdłuż tych
samych krzywych co w wektorze, rzeka, mosty, chatki, wieżyczki i drzewa jako bryły 3D.
Kamera jest **ortograficzna prosto z góry** — warunek konieczny, bo przy perspektywie
przestałoby być jednoznaczne, na którym polu stoi pionek. Głębię niosą wyłącznie cienie,
bo słońce pada skośnie mimo pionowej kamery. Render jednej mapy: ok. 3 sekundy.

### Co po drodze wyszło

- **Światło wypełniające o mocy 260 kasowało wszystkie cienie** — render wyglądał
  płasko jak rysunek, czyli tracił jedyny powód, żeby renderować w 3D. Zostało jedno
  słońce plus słabe niebo jako wypełnienie.
- **Rzeka chowała się pod kafelkami**, bo leżała na z=−0,05, a wierzchy kafelków sięgały
  wyżej. Relief został spłaszczony, rzeka podniesiona.
- **Blender 4.0 domyślnie mapuje kolory przez AgX**, który spłaszcza kontrast i odsyca
  barwy — wychodziła z tego prana pastel zamiast zadanych kolorów materiałów.
  Naprawia to `view_settings.view_transform = "Standard"`. To była najważniejsza
  pojedyncza poprawka.
- Kaskada cieni rozciąga się domyślnie na 200 jednostek przy scenie wielkości kilkunastu —
  mapa cieni traci rozdzielczość i cienie rozmywają się w plamy.

### Stan i co dalej

Pipeline jest sprawny, ale **grafika nie jest jeszcze lepsza od wektorowej**: teren czyta
się jako płaskie kolorowe kwadraty, a cienie są albo rozmyte, albo ledwo widoczne —
zależnie od parametrów, których dobieranie na ślepo przestało być produktywne.

Żeby ta wersja wygrała z wektorem, potrzeba pracy nad **kierunkiem artystycznym**,
a nie kolejnego parametru:
1. materiały proceduralne na teren (szum, zróżnicowanie odcienia) zamiast płaskiego koloru,
2. fazowane krawędzie kafelków (modyfikator Bevel) — złapią światło i dadzą czytelne styki,
3. bogatsza roślinność i zabudowa: kilka wariantów brył zamiast jednej,
4. dopracowanie ekspozycji: kontrast słońce/niebo tak, żeby cienie były wyraźne,
   ale nie czarne,
5. dopiero potem osadzenie w arkuszach A4 (`krainy3d.html.j2`) i wpięcie do manifestu
   jako `plansze-krainy-3d`.

Wektorowe krainy pozostają wersją domyślną i to one są w `out/`.

## 4g. Kierunek „Heroes 3" — diagnoza i częściowa realizacja

Pytanie: czy zamiast 3D dałoby się zrobić mapę wyglądającą jak w Heroes of Might & Magic III.

**Kluczowe rozpoznanie: Heroes 3 nie jest trójwymiarowy.** To płaska mapa oglądana prosto
z góry, a wrażenie głębi robią **sprite'y rysowane w rzucie 3/4 z wypaloną świetlistością
i cieniem**. To dobra wiadomość — wracamy do wektora, zachowując ostrość druku i rozsądny
rozmiar pliku, zamiast walczyć z proceduralnymi materiałami w Blenderze.

Trzy rzeczy odróżniają tamten wygląd od naszego:

1. **Płynne przejścia terenu.** W Heroesach trawa nie kończy się na krawędzi kafelka,
   tylko organicznie przechodzi w piach czy bagno.
2. **Gęstość dekoracji** — mapa nigdzie nie jest pusta.
3. **Głębsza, nasycona paleta** — nasza była za jasna i pastelowa.

### Zrobione

Punkty 2 i 3: paleta przyciemniona i nasycona (zieleń z `#8fc63f` na `#6fa832`, drogi
z jasnobrązowych na ziemiste), kępy zieleni pojawiają się też poza lasem, w lesie jest
ich więcej, kontrast cienia podbity.

### Punkt 1 też zrobiony: plamy zamiast kwadratów

Twarde kwadraty kafelków były po podbiciu kontrastu największą słabością — sąsiadujące
tereny stykały się linią prostą zamiast przenikać. Naprawa wymagała **rozdzielenia warstw**,
bo wcześniej każdy kafelek był osobnym SVG z obciętą zawartością (`overflow: hidden`),
więc plama terenu fizycznie nie mogła wyjść poza swoje pole.

Nowa struktura (`warstwa_terenu()` i `warstwa_obiektow()` w `krainy.py`):

1. **Teren rysowany raz na całą planszę.** Łąka jest tłem, a każde pole o innym terenie
   dostaje nieregularną, wygładzoną plamę o promieniu 58-68 jednostek przy kafelku
   szerokości 100. Plamy wychodzą poza swoje pole i sąsiednie plamy tego samego terenu
   zlewają się w jeden organiczny obszar.
2. **Promień celowo poniżej 100** — dzięki temu plama nigdy nie zakrywa środka sąsiedniego
   pola, gdzie siedzi ikona zawartości. Czytelność planszy pozostaje nienaruszona.
3. **Kolejność malowania**: pole → bagno → wzgórza → skały → las, żeby wyraziste tereny
   zostały na wierzchu.
4. **Drogi, zieleń i zabudowa osobną warstwą na wierzchu** — bez tego plamy terenu
   sąsiednich pól zamalowałyby drogi narysowane wcześniej.

Efekt uboczny: **plik schudł z 30 MB do 21 MB**, bo zamiast 63 osobnych rysunków kafelków
powstają dwie warstwy z mniejszą liczbą większych kształtów.

### Co zostało z kierunku „Heroes 3"

Sprite'y w rzucie 3/4 — drzewa i zabudowa oglądane lekko z boku, z wypaloną świetlistością
i własnym cieniem. Dziś zabudowa ma dwie ściany i dwuspadowy dach, ale roślinność jest
wciąż rysowana z góry. To następny sensowny krok, jeśli wygląd ma iść dalej w tę stronę.

## 4h. Ikony z bryłowatością

Ikony zawartości były płaskimi plamami jednego koloru. Dostały wytłoczenie techniką,
która nie wymagała przerysowywania dwudziestu symboli: **ten sam symbol rysowany trzy razy** —
warstwa cienia przesunięta w prawo-dół (ciemna, półprzezroczysta), warstwa bliku przesunięta
w lewo-górę (biała) i warstwa główna na wierzchu. Kierunek światła ten sam co w całym
krajobrazie, czyli z lewej góry.

Krążek pod ikoną dostał fazowany rant (jasny od strony światła, ciemny od spodu)
i zewnętrzny ciemny pierścień udający cień pod uniesionym żetonem.

**Pułapka po drodze:** cień rzucany jako `::before` z `z-index: -1` **maluje się nad tłem
elementu**, a nie pod nim, bo `.polana` ma własny kontekst układania (`position` + `z-index`).
Efekt: wszystkie krążki zrobiły się szare. Pseudoelement o ujemnym z-index chowa się pod
tłem tylko wtedy, gdy element NIE tworzy kontekstu układania. Zastąpione zewnętrznym
pierścieniem (`outline`).

### Świadoma różnica wobec Heroes 3

W Heroesach obiekty stoją bezpośrednio na terenie, bez żadnej podkładki. U nas ikona siedzi
w kremowym krążku i **to zostaje celowo**: na wydrukowanej planszy, gdzie pod spodem jest
zróżnicowany teren, gracz musi rozpoznać zawartość pola na pierwszy rzut oka. Krążek jest
decyzją o czytelności, nie niedoróbką graficzną — plansza ma służyć grze ołówkiem,
nie robić wrażenie na ekranie.

## 4i. Gęstość dekoracji i granica rozmiaru pliku

Ze zrzutu z Heroes 3 najbardziej rzuca się w oczy **gęstość**: lasy to kilkanaście drobnych
drzew, a między nimi krzaki, grzyby, kwiaty i kamienie. Mapa nigdzie nie jest pusta.

Doszła funkcja `_drobiazg()` — grzyby, kępki kwiatów i kamyki rozsiewane po każdym terenie
zależnie od jego rodzaju, oraz gęstsze bory (kilkanaście małych kęp zamiast kilku dużych).

**Twarde ograniczenie, na które trafiliśmy: rozmiar pliku.** Każda kępa drzew to sześć
kształtów, więc gęstość przekłada się wprost na wagę PDF-a. Pierwsza wersja (13-18 kęp
na kafelek lasu, 2-5 drobiazgów na każde pole) dała **35 MB** — powyżej limitu wysyłki
i za ciężko na wydruk. Po przycięciu do 9-13 kęp i 1-3 drobiazgów plik waży **27 MB**.

To realna granica tego kierunku: w wektorze gęstość Heroesów kosztuje megabajty, bo każdy
listek jest osobnym obiektem, a nie pikselem tekstury. Gdyby dekoracja miała jeszcze
urosnąć, trzeba by albo podzielić plik na dwa po sześć plansz, albo zejść na raster
(gdzie gęstość nic nie kosztuje, ale traci się ostrość druku).

### Błąd po drodze

Wstawiając blok drobiazgów rozerwałem łańcuch `if/elif` wyboru terenu — blok wylądował
między gałęzią łąki a gałęzią skał i Python przestał się parsować. Warto pamiętać przy
edycjach skryptem: wstawka „po tej gałęzi" musi trafić ZA cały łańcuch, nie w jego środek.

## 4j. Zwrot: pixel art — i to jest właściwa odpowiedź

Propozycja: potworki i mapa narysowane jak w grach z lat 80. Ocena: **technicznie
najlepszy z wszystkich rozważanych kierunków**, i to nie z grzeczności.

1. **Heroes 3 jest pixel artem.** Celujemy więc w oryginał, a nie w jego imitację
   rysowaną krzywymi.
2. **Piksel w wektorze to zwykły prostokąt** — najostrzejsza rzecz, jaką drukarka
   potrafi odtworzyć. Żadnego rozmycia, żadnej rasteryzacji.
3. **Nasza największa słabość staje się zaletą.** Płaskie kolory z twardymi krawędziami
   wyglądały na niedokończone w konwencji malarskiej; w pixel arcie są jedyną słuszną
   estetyką.

### Wynik pomiaru, który rozstrzyga sprawę

| wersja | waga jednej planszy |
|---|---|
| malarska wektorowa | ~2 250 KB |
| **pixel art** | **20 KB** |

Ponad tysiąckrotna różnica. Bierze się stąd, że sąsiadujące piksele tego samego koloru
scalamy w jeden prostokąt (kodowanie długości serii), więc cały kafelek terenu to
kilkanaście obiektów zamiast setek okręgów i krzywych. Znika problem, który blokował
zwiększanie gęstości dekoracji — tu gęstość praktycznie nic nie kosztuje.

### Jak to zbudowane (`build/pixele.py`)

- **Sprite'y jako ASCII art**: jedna litera to jeden piksel, kropka to przezroczystość,
  paleta w słowniku. Da się je czytać i poprawiać wprost w kodzie, bez edytora grafiki.
- **Teren z ditheringiem na granicach**: kafelek dzielimy na 8×8 pikseli, a przy krawędzi
  losujemy, który z dwóch terenów wygrywa — im bliżej sąsiada, tym większa jego szansa.
  Tak łączono tereny w tamtej epoce i stąd te schodkowe przejścia.
- `shape-rendering="crispEdges"` wyłącza antyaliasing, żeby piksele zostały pikselami.

**Błąd po drodze:** początkowo losowałem odcień terenu dopiero przy scalaniu ciągów,
więc cały scalony ciąg dostawał jeden odcień i mapa pokryła się poziomymi pasami.
Odcień musi być wybrany dla pojedynczego piksela, PRZED scalaniem.

### Rozmiar piksela: jedna siatka dla całej planszy

Pierwsza wersja miała teren dzielony na 8×8 pikseli na kafelek, czyli piksel terenu
o boku 12,5 jednostki, podczas gdy piksel sprite'a ma 4 (16 pikseli na 64 jednostki).
Teren był trzy razy grubszy od potworków i wyglądały jak narysowane w innej rozdzielczości.

Poprawka: **25 podziałów na kafelek**, co daje piksel terenu równy 4 jednostkom —
dokładnie tyle co piksel sprite'a. Cała plansza leży wtedy na jednej siatce, tak jak
w prawdziwych grach z tamtej epoki. Koszt: plik urósł z 20 KB do 104 KB, czyli nadal
kilkaset razy mniej niż wersja malarska.

### Ścieżki

Trakty biegną od środka kafelka do środka krawędzi, więc sąsiednie pola stykają się
drogami i powstaje spójna sieć — ta sama informacja o przejściach co w wersji malarskiej.
Lekkie falowanie w poprzek (sinus z losową fazą) sprawia, że trakt nie jest linijką.

### Roślinność jako osobne sprite'y

Porównanie z nowoczesnym pixel artem (Songs of Conquest) pokazało jedną zasadniczą różnicę:
tam **ziemia jest pokryta osobnymi obiektami** — świerkami, krzakami, kępkami trawy,
kamieniami i kwiatami — a u nas był goły szum terenu.

Doszedł zestaw miniaturowych sprite'ów (3-9 pikseli) rozsypywanych po terenie zależnie
od jego rodzaju, oraz bogatsza paleta: cztery odcienie na teren zamiast trzech.

**Pułapka:** początkowo wykluczałem środek każdego kafelka „pod ikonę", ale przy 25
podziałach ten środek to praktycznie cały kafelek — roślinność mieściła się tylko
w czteropikselowej ramce i mapa wyglądała na pustą. Wykluczenie musi dotyczyć **wyłącznie
pól, które faktycznie mają ikonę**; puste pola zarastają w całości i to one dają mapie gęstość.

### Gotowe

Osiem sprite'ów zawartości (nietoperz, goblin, ogr, smok-boss, skrzynia, ognisko, klucz,
wrota), sześć sprite'ów roślinności, teren z ditheringiem na jednej siatce pikseli
i sieć ścieżek. Cała plansza: **148 KB** wobec 27 MB wersji malarskiej.
Próbka: `out/_probka-pixel/`.

### Do zrobienia

1. Pozostałe sprite'y: złoto, klejnot, mikstura, kupiec, ołtarz, zagadka, pułapka,
   woda, pajęczyna, czaszka — około dziesięciu.
2. Rzeka i mosty w konwencji pikselowej.
3. Wpięcie do manifestu jako osobny format, np. `plansze-pixel`, obok wersji malarskiej,
   razem ze stroną objaśnień.
4. Rozważyć, czy pixel art nie powinien zastąpić także ikon na planszach lochowych —
   byłaby wtedy jedna spójna konwencja w całym zestawie.

## 4k. Plansza z izometrycznego tilesetu

Dostarczony zestaw: `tiles/Isometric Terrain Tiles/Spritesheet.png` — 432×384,
siatka 9×8, czyli **72 kafelki po 48×48 px**. Trawa, las, śnieg, piach, woda, lawa, góry,
a co najważniejsze: **gotowe warianty dróg** — proste, zakręty, rozjazdy i skrzyżowania.

### Dopasowanie kafelków wykrywane z obrazka, nie zgadywane

Zamiast ręcznie spisywać, który kafelek ma jaką drogę, `build/izo.py` **analizuje piksele**:
dla każdego kafelka sprawdza, czy trakt dotyka której z czterech krawędzi rombu, i buduje
sygnaturę (NE, SE, SW, NW). Generator lochu daje wyjścia komnaty jako N/E/S/W, a przy
układzie izometrycznym odwzorowują się one na krawędzie: N→NE, E→SE, S→SW, W→NW.
Kafelek dobierany jest po dokładnym trafieniu sygnatury, a przy jego braku — po najbliższej.

### Dwa błędy w wykrywaniu, oba pouczające

1. **Dopasowanie po dokładnych barwach zawiodło.** Trakt ma kilka odcieni zależnie
   od strony oświetlenia, a część z nich pokrywa się z detalami trawy, więc odejmowanie
   „kafelek z drogą minus kafelek bez drogi" gubiło jaśniejsze odcienie. Zastąpione regułą
   barwną: trakt jest brązowo-różowy (czerwony dominuje nad zielenią), trawa zielona.
2. **Geometrię rombu trzeba było zmierzyć, nie zgadnąć.** Przyjąłem, że romb wypełnia
   komórkę 48×48 — a naprawdę kafelek zaczyna się dopiero na y=16, górna ściana ma
   wierzchołki (24,16) (47,27) (24,38) (0,27), a niżej są boczne ścianki o grubości 9 px.
   Przez to próbkowałem przezroczystość u góry i brązową ściankę u dołu: **każdy kafelek,
   nawet woda, wychodził jakby miał drogi na dole**. Po zmierzeniu profilu pikseli
   (dla każdego wiersza zakres nieprzezroczystych x) wszystko zaskoczyło.

### Układ

`ekran_x = (x − y) · 24`, `ekran_y = (x + y) · 11`, rysowane od tyłu do przodu
(rosnące `x+y`), żeby boczne ścianki poprawnie się przykrywały. Plansza 7×9 zajmuje
408×213 px, czyli po przeskalowaniu ok. 188×98 mm — mieści się w szerokości A4
i zostaje mnóstwo miejsca pod kartę bossa.

Arkusz osadzony jako jeden obrazek w data URI, kafelki wycinane przez `background-position` —
72 kafelki to jedno pobranie grafiki, nie 72.

Próbka: `out/_probka-izo/` (plansza + kontaktówka tilesetu z numerami).

### Co zostaje

1. **Trakty nie zawsze się schodzą** na styku kafelków — gdy dla danej kombinacji wyjść
   nie ma kafelka, wybierany jest najbliższy i zostaje urwany kawałek drogi. Do rozwiązania
   albo przez dorysowanie brakujących wariantów, albo przez łatkę zakrywającą styk.
2. Ikony zawartości są duże względem kafelka i zasłaniają teren — wymagają zmniejszenia
   albo przesunięcia nad kafelek.
3. Tło musi być białe (w próbce jest ciemne), a plansza wpasowana w arkusz A4 razem
   z nagłówkiem i kartą bossa.
4. **Licencja tilesetu** — do sprawdzenia przed drukiem, jeśli zestaw miałby być rozdawany.

## 4l. Własny generator kafelków — i pomiar, który go uzasadnia

Pytanie: czy da się wygenerować kafelki samemu, zamiast pobierać.

Odpowiedź brzmi tak, a uzasadnia ją **pomiar pokrycia** pobranego zestawu. Policzyłem,
ile z 15 możliwych kombinacji wyjść (4 pojedyncze + 6 par + 4 trójki + 1 skrzyżowanie)
ma każda rodzina kafelków:

| rodzina | pokrycie |
|---|---|
| trawa | **9 / 15** |
| las | **4 / 15** |

Brakowało prawie wszystkich **ślepych zaułków** (`NE`, `NW`, `SW` — nie ma ani jednego,
jest tylko `SE`), a ślepe zaułki w labiryncie są normą — generator celowo umieszcza
w nich łupy. To jest właściwa przyczyna urwanych traktów na planszy izometrycznej:
nie błąd doboru kafelka, tylko **braki w zestawie**. Przy braku trafienia kod wybierał
najbliższą sygnaturę i zostawał wystający kawałek drogi.

### Rozwiązanie: `build/kafelki_gen.py`

Generuje **komplet 15 wariantów dla każdego terenu** (60 kafelków dla czterech terenów),
więc każda komnata dostaje kafelek pasujący co do krawędzi. Do tego:

- **zero pytań o licencję** — wszystko własne, można drukować i rozdawać,
- **pełna kontrola palety** — kafelki pasują do reszty zestawu,
- **dowolne rozszerzanie** — nowy teren to jeden wpis w słowniku.

Geometria: romb 96×48 (proporcja 2:1) plus 18 px bocznej ścianki, lewa jaśniejsza
od prawej — to samo źródło światła co w całym projekcie.

Próbka wszystkich wariantów: `out/_probka-izo/kafelki-wygenerowane.pdf`.

### Uratowany arkusz

Pobrany tileset izometryczny został przez pomyłkę nadpisany w `./tiles`. Miałem jego
kopię roboczą i przywróciłem go do `tiles/izometryczny/Spritesheet.png`, żeby nie przepadł —
`build/izo.py` nadal z niego korzysta i wciąż jest sprawną alternatywą.

### Notatka o heksach

Rozważane, odrzucone. Nie z powodów technicznych — generator jest grafowy, więc zmiana
z czterech sąsiadów na sześć to podmiana tabeli przesunięć, a BFS, drzewo rozpinające
i walidacja działają bez zmian. Powód jest inny: chodziło o **grafikę, nie o kształt pola**,
a przejście na heksy oznaczałoby przegenerowanie 60 map, przestrojenie balansu i przepisanie
zasad wszędzie, gdzie stoi „↑ ↓ ← →". Ciekawostka na przyszłość: na heksie k6 mapuje się
idealnie na sześć kierunków, więc wariant „czysty los" byłby elegantszy niż dziś.

### Przykładowa plansza z własnych kafelków

`build/mapa_izo.py` składa całość: graf lochu z `dungeon.py`, kafelki z `kafelki_gen.py`,
sprite'y zawartości z `pixele.py`. Kafelek dobierany jest po **dokładnym** dopasowaniu
wyjść komnaty do krawędzi rombu, bez przybliżeń — możliwe wyłącznie dzięki komplecie
15 wariantów. Trakty łączą się bez urwań, czego nie dało się osiągnąć na pobranym zestawie.

Rysowanie od tyłu do przodu (rosnące `x+y`), żeby boczne ścianki nie przykrywały sąsiadów.

Próbka: `out/_probka-izo/mapa-izo-wlasna.pdf`.

**Obserwacja o proporcjach:** plansza 7×9 w izometrii ma proporcję ok. 1,9:1, więc na A4
zajmuje 190×99 mm — szerokość jest wiążąca i zostaje sporo miejsca pod spodem. W wersji
produkcyjnej trafi tam karta bossa i dziennik, tak jak na pozostałych arkuszach map.
Gdyby kiedyś robić lochy pod izometrię, **kwadratowa siatka (np. 8×8) wypełniałaby stronę
lepiej** niż obecna 7×9.

### Widok z góry — i to jest wersja, przy której warto zostać

Skoro kafelki generujemy sami, dorobienie wariantu z rzutem prostym z góry to jedna
funkcja (`kafel_kwadrat` w `kafelki_gen.py`) — ta sama paleta, te same drogi, inny rzut.

**Wypada lepiej od izometrii z trzech powodów:**

1. **Wypełnia arkusz.** Siatka 7×9 kwadratów po 27 mm zajmuje 190×244 mm, czyli prawie
   całą stronę. Izometria dawała 190×99 mm i zostawiała dwie trzecie kartki pustej,
   bo romb ma proporcję ok. 1,9:1.
2. **Pola są jednoznaczne.** Przy grze ołówkiem to ważniejsze niż efektowność — widać
   dokładnie, na którym polu stoi pionek i które są sąsiednie.
3. **Kierunki mapują się wprost** (N→N, E→E, S→S, W→W), bez przeliczania rzutu, więc
   zasady ruchu nie wymagają żadnej zmiany.

Plansza waży 1,4 MB — przy dwunastu mapach ok. 17 MB, czyli mniej niż wersja malarska
wektorowa (27 MB) i z dużo lepszym efektem.

Próbka: `out/_probka-izo/mapa-z-gory.pdf`. Generowanie:
`python3 build/mapa_izo.py --widok gora --mapa N`.

### Co zostaje do wpięcia w komplet

1. Karta bossa i dziennik pod planszą — na razie arkusz ma sam nagłówek i mapę.
2. Strona objaśnień z legendą terenu i ikon.
3. Pozostałe sprite'y zawartości (złoto, klejnot, mikstura, kupiec, ołtarz, zagadka,
   pułapka, woda, pajęczyna, czaszka) — dziś jest osiem z osiemnastu.
4. Wpięcie do manifestu jako format `plansze-kafelkowe` i wygenerowanie kompletu 12 map.

### Rzut trzech czwartych: podłoże z góry, obiekty stojące

Ostatnia i najważniejsza poprawka wyglądu. Wcześniej drzewa były **kółkami widzianymi
z góry** — czyli podłoże i obiekty w tym samym rzucie, co daje płaski, techniczny efekt.
Carcassonne i Heroes 3 robią inaczej: **podłoże prosto z góry, ale wszystko, co na nim
stoi, oglądane z boku pod kątem**.

Zmienione w `kafelki_gen.py`:

- **świerki** — pień plus trzy piętra igliwia, lewa strona jaśniejsza,
- **drzewa liściaste** — pień i korona z blikiem od strony światła,
- **chatki** — ściana frontowa z drzwiami, ciemniejszy bok, dwuspadowy dach,
- **głazy** — bryła z zacienioną prawą ścianką,
- każdy obiekt ma **cień u podstawy** i jest zakotwiczony dolną krawędzią, więc rośnie
  w górę i czyta się jak postawiony na kafelku, a nie namalowany na nim.

Obiekty w obrębie kafelka rysowane są **od tyłu do przodu** (rosnące y), żeby bliższe
zasłaniały dalsze — bez tego drzewo z dolnego rzędu wystawałoby zza tego, które stoi
przed nim.

Chatki pojawiają się na polach bez ikony zawartości, dzięki czemu puste pola przestają
być pustką, a nic nie zasłania informacji potrzebnej do gry.
