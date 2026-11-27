# RK KANCELARIA 0.5.0-dev1 — raport integracji i testów

Bazowy commit: `166c48e88b341df8bda33bc12a0c9db65198dd20`. Integracja z pełnym ZIP użytkownika. Nie wysłano zmian do GitHub (403 przy tworzeniu gałęzi w poprzednim etapie). Środowisko testowe: Linux, Python 3.13.5, Node 22.16.0. Wszystkie dane testowe są syntetyczne; repozytorium i rzeczywista baza nie zostały zmodyfikowane.

## Wyniki

- 42/42 pliki `TEST_*.py` zakończyły się powodzeniem; 329 testów unittest i 6 samodzielnych skryptów integracyjnych; 0 pominiętych w wykonanej serii. Testy były wykonywane partiami, a po poprawkach powtarzano testy dotknięte zmianą.
- Dodatkowo `TEST_NAV_DEV3_NODE.cjs`: PASS.
- Audyt składni Python i JavaScript: 0 błędów. Audyt heurystyczny repozytorium: 0 krytycznych zgłoszeń, 180 ostrzeżeń (nie stanowi certyfikacji bezpieczeństwa).
- Test realnego HTTP: logowanie, blokada CSRF, tworzenie sprawy, dokumentu i projektu pisma, dwa terminy/zadania, odczyt dokumentu, skrzynka wpływu, główne widoki, usunięcie sprawy, zaszyfrowany snapshot oraz faktyczne odtworzenie bazy i plików z kopii. PASS.
- Prawdziwy Tesseract na dwóch syntetycznych obrazach: dokument i skrzynka wpływu. PASS na Linuxie; na Windows test jest opcjonalny, jeśli Tesseract nie ma w PATH.
- Migracja z faktycznej wersji bazowej DEV7, schemat 332 → 333: zachowana próbna sprawa i pliki, odzyskano przerwane zadania OCR. PASS. Test wykonano na oddzielnej syntetycznej bazie utworzonej przez stary kod.
- Wykryty w integracji błąd ekranu Bezpieczeństwo (odwołanie do usuniętej kolejki RAM) został naprawiony; test HTTP przeszedł ponownie. Zaktualizowano stare testy sprawdzające położenie kodu i numer schematu oraz fixture kolejki. Nie wyłączono funkcjonalnych asercji.

## Ograniczenia

Brak wykonanej kompilacji Windows EXE, testów Qt WebEngine, rzeczywistej konfiguracji Windows/DPAPI, dużych zbiorów danych, pełnego testu wielu użytkowników i synchronizacji podczas awarii. Brak gwarancji kompletnej niezależności modułów: istnieje wspólna fasada `RuntimeServices`, potrzebne dalsze wydzielenie serwisów i repozytoriów. Blokada snapshotów jest procesowa, nie chroni całkowicie przed zewnętrznymi edytorami. Zmiany schematu są addytywne, ale nie należy uruchamiać starszego programu na bazie już zaktualizowanej bez odtworzenia zgodnej kopii. Nie używać jako wersji produkcyjnej przed testami Windows.

Szczegóły: `RAPORT_REFACTOR.json`, `REFACTOR_DEV1.md`.
