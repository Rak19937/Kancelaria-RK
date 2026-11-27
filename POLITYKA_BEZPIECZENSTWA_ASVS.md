# RK KANCELARIA — polityka bezpieczeństwa i kryteria odbioru

Status: obowiązujący cel projektowy od 0.5.0-dev2.1; **nie deklaracja zgodności**.
Standard referencyjny: OWASP ASVS v5.0.0, Level 3 (L1 + L2 + L3, wymagania mające zastosowanie).
Źródło: https://asvs.owasp.org/ oraz https://asvs.owasp.org/downloads/ (wersja 5.0.0, 30 maja 2025).
Dla aplikacji desktopowej uzupełniająco OWASP TCASVS: https://owasp.org/projects/thick-client-application-security-verification-standard.

## Reguły nadrzędne

- Domyślna odmowa przy braku możliwości potwierdzenia tożsamości, uprawnień, integralności lub kompletności danych. Nie naprawiać ani nie nadpisywać danych w sposób niejawny.
- Najmniejsze uprawnienia, izolacja danych, bezpieczeństwo wielowarstwowe, kontrola błędów bez ujawniania danych wrażliwych.
- Klucze, tokeny, akta i dane osobowe nie mogą trafiać do repozytorium, logów CI ani publicznych artefaktów. Wyłącznie dane syntetyczne w testach.
- Stosować sprawdzone biblioteki i algorytmy kryptograficzne. SHA-256 bez uwierzytelnienia jest kontrolą integralności, nie potwierdzeniem autentyczności.
- Zmiany bezpieczeństwa mają mieć testy pozytywne i negatywne, a operacje destrukcyjne także testy przerwania i odzyskania. Nie usuwać testów dla uzyskania zielonej kompilacji.
- Każde odstępstwo ma opis ryzyka, uzasadnienie, właściciela, termin oraz udokumentowane rozstrzygnięcie. Niewykonany test nie jest zaliczony.

## Zakres weryfikacji

Backend HTTP, GUI Qt/WebEngine i przeglądarka, wszystkie role użytkowników, tryb lokalny i LAN, integracje i API, OCR i dokumenty niezaufane, SQLite, magazyn plików, synchronizacja, eksporty, backup i recovery, system operacyjny, konfiguracja, zależności, kompilacja oraz aktualizacja. Granice zaufania: użytkownik–HTTP, renderer–backend, backend–DB/plik, import–parser/OCR, synchronizacja–nośnik/serwer, CI–artefakt, administrator–klucze.

## Rejestr weryfikacji (do uzupełnienia w DEV3/DEV4)

Dla każdego wymagania z oficjalnej listy ASVS 5.0.0 utrzymywać: identyfikator z wersją, poziom, zastosowanie (i uzasadnienie N/A), opis implementacji, wskazanie kodu, scenariusz i wynik testu, dowód, commit, osobę weryfikującą, status (niezweryfikowane / częściowe / zaliczone / niezaliczone / N/A). Ten plik jest polityką, nie pełną macierzą ASVS. Żadne wymaganie nie jest automatycznie uznane za zaliczone na podstawie audytu statycznego lub samego CI.

| Obszar prac | Status w DEV2.1 |
|---|---|
| Identyfikacja bazy, integralność backupu, kontrola przywracania | Częściowo wdrożone; testy lokalne, Windows do weryfikacji |
| Autentyczność manifestów, szyfrowanie wszystkich kopii i danych w spoczynku, zarządzanie kluczami | Otwarte; same hashe nie spełniają celu |
| Uwierzytelnianie, sesje, autoryzacja obiektowa, kontrola operacji administracyjnych | Wymaga pełnej analizy i testów |
| Walidacja, kodowanie wyjścia, pliki, SSRF, bezpieczeństwo przeglądarki i API | Wymaga pełnej analizy i testów |
| TLS i komunikacja, w tym LAN oraz WebSocket | Wymaga pełnej analizy i testów |
| Bezpieczna konfiguracja, rejestrowanie zdarzeń i odporność logów na modyfikację | Wymaga pełnej analizy i testów |
| Model zagrożeń, architektura, zależności/SBOM, podpisy aktualizacji, odtwarzalne buildy | Otwarte |
| Ochrona OS, uprawnienia plikowe, katalogi tymczasowe, sandbox parserów | Otwarte |
| Niezależny audyt bezpieczeństwa i testy penetracyjne | Niewykonane |

## Bramka wydania

Przed dopuszczeniem rzeczywistych akt: zatwierdzony zakres i model zagrożeń; pełna macierz wymagań z dowodami; brak nieusuniętych krytycznych/wysokich luk i niespełnionych wymagań mających zastosowanie do deklarowanego L3; pełne testy negatywne, awaryjne i migracyjne na docelowym Windows, testy odtworzenia danych i niezależna weryfikacja bezpieczeństwa. Samo zielone CI nie daje zgody na produkcję. Nie przedstawiać programu jako zgodnego z ASVS L3 przed udokumentowaniem spełnienia wymagań. Żadna wersja DEV nie jest produkcyjna.
