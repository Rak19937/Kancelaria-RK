# RK KANCELARIA 0.5.0-dev1 — fundament architektury

**Status: kandydat deweloperski; nie wersja produkcyjna.** Bazą jest DEV7, commit 166c48e88b341df8bda33bc12a0c9db65198dd20. Nie zmieniono świadomie reguł merytorycznych kalkulatora terminów, adresów dotychczasowych tras, szablonów ekranów ani kolejności istniejących kontroli ACL/CSRF. Wymaga to jednak testów end-to-end.

## Budowa i zależności

- `app.py` pozostaje punktem kompozycji i przejściową fasadą zgodności. Nie migruje danych ani nie tworzy katalogu danych przy zwykłym imporcie. `prepare_runtime()` wykonuje te czynności jawnie w uruchamianym backendzie. Dla jawnego katalogu `SPRAWNIK_DATA_DIR` nie skanuje starych danych z innych miejsc.
- `rk_core/helpers.py`: funkcje pomocnicze przeniesione bez zmiany ich ciał.
- `rk_domains/http_*.py`: metody domenowe wydzielone przy pomocy AST i symbol table. Zależności aplikacyjne są deklarowane przez `rk_required_services`, pobierane jawnie z `rk_runtime`. Funkcje standardowej biblioteki mają zwykłe importy. Raport JSON wyszczególnia faktycznie przeniesione i pozostawione metody. Nie jest to jeszcze docelowa pełna separacja warstw service/repository/views; adapter zgodności nadal udostępnia starsze funkcje i stan.
- `rk_domains/http_registry.py`: statyczna lista wbudowanych domen. Nie importuje `app.py`. Dodanie modułu to dodanie własnego pliku i rejestracja klasy w tym miejscu, zadeklarowanie potrzebnych usług, dopisanie trasy po istniejącej bramce ACL/CSRF i testy. Walidator odrzuca zduplikowane nazwy metod nowych domen i brak wymaganej usługi. Nie wolno omijać ACL ani przyznawać dostępu przez samo pokazanie pozycji menu.
- Stare mixiny nie szukają już modułu przez `sys.modules[type(self).__module__]`; wymagają przekazanego kontekstu. Docelowo zamiast szerokiego adaptera powinny przyjmować małe, jawne serwisy. Oddzielanie repozytoriów SQL od HTML pozostaje następnym etapem.

## OCR

`rk_ocr_jobs` jest jedyną tabelą planującą kolejkę; jeden worker obsługuje dokumenty i wpływy. Dawna tabela `inbox_analysis_jobs` pozostaje projekcją statusu dla istniejących ekranów. Schemat SQLite 333 jest zmianą addytywną. Zadania dokumentów są zapisywane transakcyjnie przy dodaniu lub podmianie pliku (wyzwalacze SQLite). Przerwane zadania są wznawiane po starcie, usunięcie dokumentu usuwa jego zadanie, generacja uniemożliwia publikację przestarzałego wyniku. Nie wykonuje się OCR w transakcji ani pod globalną blokadą danych. Nie jest to jeszcze dowód działania rzeczywistego Tesseract na Windows. Synchronous podgląd tekstowych formatów pozostaje odrębnym odczytem podglądu, nie drugą kolejką OCR. Automatyczna analiza nie zatwierdza czynności procesowych.

## Snapshot i odzyskiwanie

Zarządzane modyfikacje HTTP i zapisy workera korzystają ze wspólnej blokady procesowej. Snapshot zawiera kopię SQLite oraz pliki dokumentów i projektów. Sprawdza referencje, integralność, klucze obce, manifest SHA-256 liczony z faktycznie archiwizowanych bajtów i stabilność inwentarza. Nowe snapshoty sprawdzane są ponownie podczas przygotowania odtworzenia. Nie zastępuje się poprzedniej zaplanowanej operacji odtwarzania. Starsze kopie samej bazy pozostają obsługiwane. Automatyczna pełna kopia lokalna jest zaszyfrowana i wykonywana przy starcie (jeśli nie ma kopii danego dnia) oraz odświeżana przy zamknięciu; wymaga poprawnie skonfigurowanego klucza backupu min. 12 znaków. Bez klucza pełna kopia automatyczna jest pomijana i ten fakt trafia do logu. Siedem ostatnich pełnych kopii. Zaszyfrowany plik można wskazać w dotychczasowym ekranie Recovery, używając hasła kopii; nadal trzeba wykonać praktyczny test odtwarzania.

Blokada jest wewnątrz jednego procesu. CLI korzysta z istniejącego mechanizmu blokady aplikacji, podobnie jak Desktop. Nie jest to gwarancja izolacji przed innymi procesami, zewnętrznymi edytorami, synchronizacją uruchomioną w niekontrolowany sposób ani uszkodzeniem dysku. Wykrywanie zmiany metadanych plików podczas snapshotu ogranicza ryzyko, ale nie rozwiązuje wszystkich scenariuszy. Wysokie obciążenie oraz bardzo duże dokumenty wymagają odrębnych testów (ZIP nadal buforowany w pamięci, zgodnie z dotychczasowym interfejsem; limit 512 MB). Blokada GET/POST może ograniczyć równoległość obsługi użytkowników LAN.

## Wydania, testy i cofnięcie

Nowy workflow buduje kod z zatwierdzonego commita, bez skryptów nakładających poprawki i bez automatycznych commitów. Publikacja artefaktu następuje dopiero po testach, kompilacji, self-teście EXE i kontroli sum kontrolnych. Workflow otrzymuje tylko `contents: read`. Historyczne workflow zachowano w `docs/history/` jako tekst. Stare skrypty aktualizacji zostały zachowane dla historycznych testów, ale nie są częścią nowego procesu wydawniczego.

Nie używaj prawdziwej bazy do testów. W pierwszej kolejności test nowego rdzenia, test pełnego importu i bazy, starsze testy funkcjonalne i bezpieczeństwa, build oraz ręczna próba sprawy → dokument → termin → usunięcie → przywrócenie → ponowne uruchomienie. Przed aktualizacją produkcyjną zamknij wszystkie instancje i zrób niezależną kopię całego katalogu danych. W razie cofnięcia wersji odtwórz także **pasującą** kopię danych, a nie sam plik EXE — stara wersja nie jest zatwierdzona do pracy z nowym schematem. Nie wdrażaj przed zaliczeniem pełnego CI i ręcznych testów Windows.
