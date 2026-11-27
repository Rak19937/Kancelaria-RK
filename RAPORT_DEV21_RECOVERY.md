# RK KANCELARIA 0.5.0-dev2.1 — wzmocnienie odzyskiwania danych

Podstawa aktualizacji: commit 11eeb7afdca161d899ee35077b366dd329c31901, refactor/dev2-integrity.
Cel: naprawy wynikające z ponownego audytu DEV2, zgodnie z polityką docelowego OWASP ASVS 5.0.0 Level 3. Nie jest to deklaracja zgodności ASVS.

## Zmiany

- `rk_core/db_identity.py`: kontrola znacznika SQLite application_id, rozpoznawalnych wersji i wymaganej struktury tabel. Nie akceptuje obcej bazy tylko dlatego, że przechodzi integrity_check. Starsze rozpoznawalne bazy bez znacznika zachowują ścieżkę migracji; nieznane schematy są odrzucane. Znacznik i rozpoznawanie tabel nie stanowią podpisu kryptograficznego.
- `rk_core/sync_atomic.py`, `rk_sync.py`: manifest SHA-256 kopii awaryjnej tworzony przed zmianami, sprawdzenie kopii przed odzyskiwaniem, weryfikacja stagingu i końcowego stanu, zachowanie dziennika przy nieudanym odzyskaniu, blokada synchronizacji przy oczekującym restore lub transakcjach plikowych. Nieznane/stare dzienniki bez manifestu wymagają ręcznego odzyskania; nie wolno dopisywać manifestu do niezweryfikowanej kopii po awarii.
- `app.py`, `rk_dev5_snapshot.py`, `rk_core/snapshot_consistency.py`: wymagany manifest pełnego snapshotu, preflight ZIP (ścieżki, duplikaty, kolizje wielkości liter i nazw katalogów, nazwy specjalne Windows, dowiązania, limity), weryfikacja całego wyodrębnionego stanu z manifestem, ponowna kontrola przed restore i kontrola referencji plikowych przed rozpoczęciem OCR przy uruchomieniu. Snapshoty bez manifestu są celowo odrzucane. Nie omijać kontroli przez ręczne tworzenie manifestu dla nieznanych danych.
- `rk_core/file_transactions.py`, `rk_domains/http_drafts.py`: operacje tworzenia, aktualizacji, odtwarzania wersji i przekazywania pliku projektu do dokumentów z dziennikiem; błąd kopiowania nie może być ukrywany jako prawidłowa wersja projektu. Odtwarzanie dzienników projektów przy starcie.
- `app.py`, `rk_domains/http_workspace.py`: przechowywanie metadanych wersji dokumentu w koszu, sprawdzanie ich plików/hashów przy przywracaniu, zachowanie w snapshotach, bezpieczne usuwanie wersji przy opróżnianiu kosza. Nie odzyskuje automatycznie metadanych już utraconych w starych wersjach. Nie obejmuje wszystkich zależności dokumentów ani pełnego agregatu sprawy.
- `POLITYKA_BEZPIECZENSTWA_ASVS.md`: standard projektowy L3, bramki wydania, wymagania wobec rejestru dowodów i jawne luki do dalszej pracy.
- Zaktualizowano wersję aplikacji, metadane opisowe EXE i nazwę artefaktu CI. Schemat SQLite pozostaje 333; application_id jest znacznikiem formatu.

## Weryfikacja

Lokalne testy na Linuksie (wyłącznie dane syntetyczne): pełna sekwencja 44 skryptów TEST_*.py i test nawigacji Node zakończyła się kodem 0; 353 testy unittest, 0 pominiętych, w tym 10 nowych testów DEV2.1 (jeden zawiera wiele przypadków ZIP). Po ostatnim zaostrzeniu nazw ścieżek/dowiązań powtórzono TEST_DEV21_RECOVERY, TEST_REFACTOR_CORE, TEST_REFACTOR_HTTP, TEST_DEV2_INTEGRITY, TEST_PATCH_RK_040_DEV2_ALL i TEST_STABILIZACJA_040_DEV2, wszystkie zaliczone. Analiza składni: 158 plików Python, 0 błędów. Rzeczywisty Tesseract przeszedł na Linuksie. Nie uruchomiono builda Windows ani testów DPAPI lokalnie.

Scenariusze nowych testów: odmowa obcej bazy i obcego application_id; uszkodzona baza, zmodyfikowany dokument i brak manifestu w backupie awaryjnym (odmowa przed mutacją); poprawne pełne odzyskanie; rollback po uszkodzeniu danych podczas synchronizacji; odmowa synchronizacji z oczekującym przywracaniem; test rzeczywistej aplikacji (wersje dokumentu w koszu, błąd kopiowania projektu, poprawna aktualizacja projektu, blokada uruchomienia przy brakującym dokumencie); kolizje i niedozwolone ścieżki ZIP.

Zmiany historycznych testów: realistyczny hash fikcyjnego dokumentu zamiast literalnego `stary-hash`; fikcyjne bazy mają wymagane podstawowe tabele; rollback korzysta z prawidłowo zamkniętych kopii SQLite i manifestów; dostosowanie asercji wersji programu i polityki zakazującej kopii bez manifestu. Brak usuniętych testów. Jeden stary test rollbacku nadal używa atrapy dodatkowego callbacku; niezależna weryfikacja pełnego stanu odbywa się w produkcyjnym commit_staged. Nie jest to dowód odporności na fizyczną utratę zasilania.

## Ograniczenia i ryzyka — nie dopuścić do produkcji

- Hashe i znaczniki bazy nie uwierzytelniają danych wobec atakującego, który może zmienić manifest i jego źródło. Autentyczność manifestów, szyfrowanie wszystkich kopii, klucze, ochrona OS i niezależna weryfikacja pozostają otwarte. Kopie awaryjne synchronizacji wciąż mogą zawierać dane jawne.
- Weryfikacja struktury bazy obejmuje zestaw wymaganych tabel/kolumn, nie pełne formalne porównanie schematu i wszystkich reguł domeny. Obsługa wymienionych historycznych wersji jest warunkowa; potrzebne rzeczywiste testy migracji na kopiach każdej wspieranej wersji.
- Pełna kontrola plików przy starcie może być kosztowna; ma blokować dostęp przy niespójności. Nie usuwać jej w celu obejścia błędu. Tryb naprawy tylko do odczytu i diagnostyka wymagają osobnego etapu.
- Nie wszystkie transakcje i zależności spraw/kosza są objęte dziennikiem. Dzienniki transakcji i manifesty nie są odporne na złośliwe modyfikacje przez proces o tym samym poziomie uprawnień. Odporność na twarde przerwanie zasilania i niezależne procesy ignorujące blokadę nie jest gwarantowana.
- Backup i restore nadal mają limity pamięci i rozmiarów; stare dane z nieprawidłowym hashem, nazwą lub brakiem dokumentu mogą zostać zablokowane. Wymagają kontrolowanej naprawy na kopii danych, bez automatycznego akceptowania niezgodności.
- ASVS 5.0.0 L3 jest przyjętym celem, a nie wynikiem audytu. Macierz wszystkich wymagań, model zagrożeń, TLS/LAN, autoryzacja, bezpieczeństwo sesji, ochrona lokalna, dostarczanie aktualizacji oraz testy penetracyjne pozostają do pełnego wdrożenia i weryfikacji.
- Wydanie tylko na osobnej gałęzi, wyłącznie z danymi testowymi. Po CI Windows ponowny audyt DEV2.1 i testy użytkowe przed decyzją o DEV3.
