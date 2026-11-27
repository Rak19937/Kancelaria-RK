# RK KANCELARIA 0.5.0-dev2 — integralność danych

Punkt odniesienia: 00c7f71f87cc62c6254b09ee36814fdb2c57198e (main, zielony build 45985193296).
Wydanie testowe. Schemat SQLite pozostaje 333: nie wprowadzono nowych tabel danych użytkownika.

## Zmiany
- `rk_core/file_transactions.py`: dziennik intencji, zapis i kopiowanie nowych plików przed zatwierdzeniem bazy, czyszczenie starych i osieroconych plików dopiero po odczycie zatwierdzonego stanu SQLite. Obejmuje standardowe dodawanie/podmianę/odtwarzanie wersji dokumentu, relokację, skrzynkę wpływu oraz czyszczenie kosza. Dziennik pozostaje do odzyskania, jeśli czyszczenie się nie powiedzie.
- `rk_core/data_lease.py`: uchwyt systemowy (flock na POSIX, msvcrt na Windows), trzymany przez aplikację/synchronizator. Synchronizacja blokuje oba rozłączne katalogi, import Installed blokuje źródło.
- `rk_core/database.py`, `rk_core/schema.py`: wspólna transakcja migracyjna, skrypty SQL bez niejawnego COMMIT, jawna odmowa nowszego schematu. SQLite synchronous=FULL. Nie ma jeszcze numerowanego rejestru osobnych migracji; ten pozostaje na dalszą refaktoryzację.
- `rk_core/snapshot_consistency.py`: kontrola spójności SQLite, kluczy obcych, ścieżek, referencji plikowych oraz dostępnych hashy zwykłych dokumentów, wersji i pism w skrzynce. W starszych rekordach bez hashy możliwa jest kontrola obecności, nie zgodności z historycznym hashem. Kontrola obejmuje dokumenty w koszu.
- `app.py`: manifest przygotowanego stanu, ponowne sprawdzenie przed zmianą danych, odmowa drugiego oczekującego odtworzenia, blokada nowych żądań modyfikujących po zaplanowaniu restore, walidacja kandydatów recovery. Kopia SQLite jest dopuszczona wyłącznie, gdy jej referencje są zgodne z aktualnym zestawem plików.
- `rk_core/sync_atomic.py`: checkpoint i zamknięcie WAL przed wymianą bazy; w razie awarii zachowanie starych plików bocznych w kwarantannie przy odtwarzaniu znanej kopii; obsługa odzyskania dziennika dla podmiany samej bazy.
- Zaktualizowano metadane wersji i nazwę artefaktu. Zmienione dotychczasowe asercje wersji/umiejscowienia migracji; żadnego testu nie wyłączono.

## Wyniki lokalne
- 43/43 skrypty TEST_*.py: kod wyjścia 0.
- 343 testy unittest, w tym 14 nowych testów DEV2; 0 pominiętych; dodatkowe samodzielne scenariusze integracyjne również zakończone poprawnie.
- TEST_NAV_DEV3_NODE.cjs: OK.
- Rzeczywisty OCR Tesseract na syntetycznym obrazie: OK (Linux).
- Audyt składni: 157/157 plików Python. Heurystyczny audyt bezpieczeństwa: 0 krytycznych flag, 181 ostrzeżeń; nie jest to dowód braku podatności.
- Zestaw regresji odtwarza wymuszony błąd metody document_update po zapisaniu nowego pliku i odrzucenie niekompletnego przygotowanego snapshotu w rzeczywistym runtime.

## Ograniczenia i warunki odbioru
1. Nie wykonano testów blokad msvcrt, rzeczywistego EXE/PyInstaller ani odtwarzania na Windows. Wymagany zielony GitHub Actions z artefaktem RK-KANCELARIA-050-DEV2-TEST-ONLY.
2. Testy symulują błędy transakcji oraz restart, nie gwarantują odporności na fizyczne odcięcie zasilania ani awarie nośnika. OS-lock jest przeznaczony dla lokalnego systemu plików; nie otwierać jednocześnie starszego programu, który nie respektuje nowego uchwytu, i nie zakładać bezpieczeństwa udziałów sieciowych.
3. Nie wszystkie stare ścieżki zapisów objęto nową warstwą (m.in. projekty pism, pełne usuwanie spraw, pozostałe operacje sejfu i zewnętrzne edytory). Dalszy audyt i rozszerzenie transakcji przed STABLE są konieczne. Przed pełnym przywróceniem zamknąć zewnętrzne edytory. Stan zapisany przed restore może zostać celowo zastąpiony wybraną kopią.
4. Zabezpieczenie całego procesu aktualizacji pełną szyfrowaną kopią, pełne szyfrowanie kopii synchronizacyjnych, limity pamięci/HTTP snapshotów, retencja, duplikaty repozytorium i ujednolicenie interfejsów pozostają otwarte. Nie traktować DEV2 jako wersji produkcyjnej.
5. Zrobić oddzielną kompletną kopię katalogu Data (przy zamkniętej aplikacji), przed jakąkolwiek aktualizacją. Nie używać rzeczywistych akt na etapie testów.

## Wgranie
Pracować na gałęzi refactor/dev2-integrity utworzonej z 00c7f71. NIE przesyłać pojedynczych spłaszczonych plików i NIE nadpisywać main.
Paczka ZIP zawiera wyłącznie nowe/zmodyfikowane źródła z ich ścieżkami. Rozpakować do głównego katalogu lokalnego klonu na właściwej gałęzi. Alternatywnie użyć git apply --check, następnie git apply --index dla dostarczonego patcha. Nie stosować obu metod naraz. Zatwierdzić i wypchnąć gałąź; sprawdzić Actions. Plik patch służy wyłącznie do naniesienia źródeł na gałąź — CI nie łata kodu podczas kompilacji.
