# RK KANCELARIA – DEV4 BILLING RC0 (eksperymentalna paczka źródłowa)

Baza: `3713c35a13e52cfb4b8ce3c38fa00e6b54455340`, gałąź `refactor/dev3-cleanup` (DEV3.6 RC1). Docelowa nowa gałąź: `refactor/dev4-billing`. Nie nadpisywać main ani DEV3.6. Instalator zatrzymuje się, jeżeli lokalny HEAD zawiera inne zmiany, np. nieopublikowane RC2.

## Instalacja (Codespaces)

Paczka nie zawiera całego repozytorium ani EXE. Rozpakuj ZIP poza repozytorium, np. do `/tmp/rk-billing`. W czystym repozytorium:

```bash
git fetch origin
git switch -c refactor/dev4-billing origin/refactor/dev3-cleanup
python /tmp/rk-billing/ZASTOSUJ_DEV4_BILLING.py --repo "$PWD" --check
python /tmp/rk-billing/ZASTOSUJ_DEV4_BILLING.py --repo "$PWD"
python -m unittest -v TEST_CASE_BILLING
python -m compileall -q rk_core rk_domains app.py

git diff --stat
git status --short
```

Nie wykonuj `git reset --hard` ani `push --force`. Nie uruchamiaj na rzeczywistych danych. Po kontroli zmian możesz utworzyć commit i wypchnąć osobną gałąź zwykłym `git push -u origin refactor/dev4-billing`. Istniejący workflow reaguje na `refactor/**`, lecz na tym etapie pełny audyt i Windows CI NIE są potwierdzone. Nie usuwaj ani nie zmieniaj automatycznie rejestru akceptacji SQL. Historyczne akceptacje są powiązane z kodem, więc zmiana plików może wymagać ponownego audytu. Nazwa artefaktu Windows pozostaje taka jak w bazie RC1; nie traktuj jej jako potwierdzenia tożsamości wydania.

## Użycie

Karta sprawy → Rozliczenia klienta. Dotychczasowa zakładka Finanse (roszczenia) pozostaje niezależna. Wybierz etap. Ustal sposób rozliczenia i stawkę. Wprowadzaj kwoty wynagrodzenia netto, VAT w procentach oraz wydatki/wpłaty/raty w kwotach faktycznych. Kwoty są liczone w groszach z zaokrągleniem do grosza dla każdego wpisu czasu. Stawka na wpisie jest historyczna. Domyślna stawka kancelarii dotyczy nowych konfiguracji. Istniejące wpisy ewidencji czasu wymagają ręcznego przypisania do etapu; nie są automatycznie doliczane do honorarium. Anulowane wpisy czasu są pomijane. Korekty wykonuje się w istniejącym module Czas pracy. Przerwę realizuje się przez zapis odcinka i rozpoczęcie następnego; nie ma odrębnej funkcji Pauza/Wznów. Pomiar odbywa się w tej samej ewidencji DEV3. Stawka i etap są ustalane przy zapisie stopera, a nie przy jego uruchomieniu.

Wybierz neutralny opis do sądu przy każdym wpisie, który ma znaleźć się w spisie. Puste pole = pominięcie wpisu w eksporcie. Opis wewnętrzny i stawki nie są przenoszone do spisu. Uzasadnienie jest jawne, wymaga indywidualnej weryfikacji. Eksport umowy i spisu (DOCX/PDF) jest projektem; nie jest kompletną umową, fakturą, rozliczeniem podatkowym ani gotowym pismem do automatycznego złożenia. Premię za wynik wpisuje się wyłącznie jako należną kwotę dodatkową; program nie ocenia ważności warunku premiowego. Abonament obejmuje ręcznie podaną liczbę okresów, a nie automatyczne naliczanie w kalendarzu. Raty to plan płatności, nie dodatkowe należności. Zaległość jest sygnalizowana w zakładce sprawy (brak globalnych alertów i wysyłki powiadomień). Rentowność to uproszczona kalkulacja netto minus wpisane koszty własne, bez automatycznych podatków/ZUS. Wartość pracy obejmuje także nierozliczalne wpisy pro bono.

Kalkulator zawiera ograniczony zestaw stawek I instancji wg Dz.U. 2026 poz. 215 (https://eli.gov.pl/eli/DU/2026/215/ogl): § 2, § 3, sam rozwód, alimenty stałe lub wg WPS. Wybór podstawy i kwoty wniosku pozostaje ręczny. Dla innych rodzajów spraw/instancji użyj stawki ręcznej. Szacunkowy limit podwyższenia wg § 15 ust. 3 nie jest gwarancją zasądzenia i nie obejmuje wszystkich wyjątków, kumulacji roszczeń, zwrotu wydatków ani sankcji z art. 226² k.p.c. Dla nieustalonego WPS wyświetlana jest sześciokrotność bez ograniczenia WPS; użytkownik musi to zweryfikować. Kwotę rzeczywiście obciążającą klienta trzeba sprawdzić przed podpisaniem § 16.

## Migracja, integracja i ograniczenia

Nowy schemat 335, cztery tabele powiązane z istniejącymi sprawami i ewidencją czasu, bez modyfikacji starych zapisów. Zmiany powinny zostać objęte zwykłym pełnym snapshotem SQLite; nie wykonano testu pełnego recovery nowego schematu na rzeczywistym repozytorium. Odrębny eksport/import pojedynczej sprawy nie został rozszerzony o nowe dane. Nie używać poprzedniej wersji na bazie po migracji 335. Testuj w odrębnym katalogu danych. Wersja wyłącznie administratora, zachowuje istniejące ograniczenia DEV5 ACL oraz CSRF. Do zrobienia: pełne testy migracji, recovery, eksport/import spraw, audyt, regresje HTTP i Qt/Windows, pełna automatyzacja taryf i alertów, prawdziwa Pauza/Wznów, dynamiczne pola i edycja historii, ewentualne usprawnienia UI.
