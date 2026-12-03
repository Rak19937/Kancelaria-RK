# RK KANCELARIA — roadmapa 0.5.0 STABLE i polityka rozwoju

Ustalenia z 3 grudnia 2026 r. Dokument normatywny projektu. Zmiany wymagają świadomej decyzji właściciela projektu i uzasadnienia w historii Git.

## 1. Stan wyjściowy i cel

- Gałąź: `refactor/dev4-billing`.
- Punkt odniesienia: `ee7a09a3cbcb469a3a892a5d6afb02cbbfdd18e8` (BILLING RC1). GitHub Actions [47180075075](https://github.com/Rak19937/Kancelaria-RK/actions/runs/47180075075): sukces, łącznie z testami, audytem i budową Windows Portable.
- Praktyczny odbiór Windows pozostaje otwarty. Zielone CI nie oznacza gotowości produkcyjnej.
- Cel: bezpieczny, stabilny, modułowy, ergonomiczny system kancelaryjny, bez utraty danych i dotychczasowych funkcji. Brak znanych nierozwiązanych błędów jest kryterium wydania, nie gwarancją absolutnej bezbłędności.

## 2. Kamienie milowe i wersje referencyjne

| Etap | Zakres | Punkt odbioru |
| --- | --- | --- |
| M1 | Windows, migracja kopii starej bazy, odbiór użytkowy | BILLING RC1 CHECKPOINT |
| M2 | Kompletność funkcjonalna i naprawy | 0.5.0 DEV4 FINAL |
| M3 | Rozdzielenie kodu i odpowiedzialności | 0.5.0 DEV5 FINAL |
| M4 | Bezpieczeństwo i niezawodność | 0.5.0 DEV6 FINAL |
| M5 | Wydajność, ergonomia i porządki | 0.5.0 BETA FINAL |
| M6 | Kompleksowy odbiór produkcyjny | 0.5.0 RC FINAL |
| M7 | Wydanie produkcyjne | 0.5.0 STABLE |

### M1 — odbiór Windows

Oddzielna instalacja Portable, pełna kopia katalogu danych przy zamkniętym programie, brak synchronizacji produkcyjnej, sprawdzenie rzeczywistej ścieżki danych. Nigdy nie uruchamiać starej wersji na zmigrowanej bazie. Sprawdzić start, migrację, restart, interfejs, sprawy, klientów, dokumenty/OCR, kalendarz, zadania, rozliczenia, eksport, różne konta i pełne odtworzenie kopii. Usterki rejestrować, grupować i priorytetyzować. Zagrożenia dla danych blokują użytkowanie. Nie umieszczać kopii danych w repozytorium ani CI.

### M2 — BILLING i kompletność funkcjonalna

- RC1: kartoteka klienta, powiązania wielu spraw, ewidencja kilku prawników, rozliczenia okresowe; odbiór praktyczny pozostaje otwarty.
- RC2: wspólne umowy, abonamenty, kilku klientów i płatników, zaliczki, nadpłaty, alokacja wpłat.
- RC3: taryfy kosztów procesowych, instancje, wyjątki i weryfikacja prawna; wersjonowanie podstaw prawnych, ręczne odstępstwa z uzasadnieniem.
- RC4: stoper start/pauza/wznów/stop dla uprawnionych osób, stawki indywidualne i historyczne, alerty, korekty i cykle.
- RC5: integracja pulpitu, kalendarza, dokumentów, eksportu/importu spraw i backup/recovery.
- BILLING FINAL: pełna regresja i odbiór modułu.
- DEV4 FINAL: odbiór funkcjonalny oraz naprawy z Windows. Zamrożenie nowych dużych funkcji aż do STABLE.

Rozliczenia: stabilne identyfikatory klientów i użytkowników, wiele spraw klienta, kilka osób w sprawie, odrębne role dostępu do pracy i finansów, rzeczywisty autor, oddzielne opisy wewnętrzne/klienckie/sądowe. Cykle tygodniowe, dwutygodniowe, miesięczne, kwartalne, roczne i dowolne. Zestawienia okresowe PDF/DOCX/XLSX jako załączniki do faktury, numer faktury, statusy, zatwierdzone niezmienne migawki, kontrolowane korekty i blokada podwójnego fakturowania. Zachować rozdział kwot umownych, wartości wewnętrznej pracy i kosztów sądowych. Uwzględnić zmianę prawnika, dezaktywację konta, równoczesne zapisy, zmianę stawek i umowy. Nawigacja z menu, kartoteki i sprawy, bez dublowania ewidencji czasu. Obsłużyć ryczałt, godziny, pro bono, model mieszany, etapowy, abonament i indywidualny; podatki, rabaty, wydatki, historię, płatności i rentowność. Premia za wynik wyłącznie jako dodatkowy składnik zgodny z zasadami etyki, po weryfikacji warunków.

### M3 — architektura

DEV5.1 odchudzenie `app.py`; DEV5.2 rozdział logiki, HTTP i prezentacji; DEV5.3 repozytoria danych i transakcje; DEV5.4 JS/CSS; DEV5.5 duplikaty, cykle importów i stan globalny; FINAL — audyt architektury. `app.py` ma składać komponenty, nie skupiać logiki biznesowej. Podział wg odpowiedzialności, nie mechaniczne przenoszenie plików. Zachować istniejące interfejsy i funkcjonalność; testować każdą ekstrakcję.

### M4 — bezpieczeństwo i niezawodność

DEV6.1 ACL; DEV6.2 SQL i HTTP; DEV6.3 kryptografia i sesje; DEV6.4 integralność, migracje i recovery; DEV6.5 cloud i konflikty; DEV6.6 odporność na awarie; FINAL — udokumentowana weryfikacja OWASP ASVS 5.0.0 L3 w adekwatnym zakresie. Bezpieczeństwo obowiązuje również na każdym wcześniejszym etapie.

### M5 — wydajność i ergonomia

BETA1 SQL i indeksy; BETA2 RAM/CPU i start/zamknięcie; BETA3 nawigacja, formularze i wygląd; BETA4 porządki i archiwizacja patchy; FINAL — pomiary i odbiór. Proponowane obciążenie syntetyczne: 10 tys. spraw, 100 tys. dokumentów, 100 tys. wpisów czasu, 25 kont; nie jest to potwierdzona wydajność. Ustalić mierzalne progi na podstawie pomiarów. Uporządkować zależności i jeden spójny mechanizm budowy ze źródeł.

### M6–M7 — odbiór i wydanie

RC1 pełne testy automatyczne; RC2 migracje obsługiwanych wersji; RC3 wieloużytkownikowość i długotrwałe testy; RC4 Windows Portable i Installed; RC FINAL audyt, instrukcje i odbiór. STABLE dopiero po spełnieniu kryteriów; następnie osobny cykl 0.6.0.

## 3. Obowiązkowa polityka bezpieczeństwa

- Domyślna odmowa, minimalne uprawnienia, weryfikacja dostępu po stronie serwera dla każdego obiektu i operacji, w tym eksportu, podglądu, wyszukiwania i API. Osobne konta; bez wspólnych haseł i nadawania wszystkim roli admin. Kontrola uprawnień po zmianie przydziału i odebraniu dostępu.
- Tajemnica zawodowa i minimalizacja danych: poufność dokumentów, opisów, stawek, klientów, logów, plików tymczasowych i eksportów. Oddzielić uprawnienia do ewidencji czasu od dostępu do finansów. Żadnych rzeczywistych danych klientów w CI, repozytorium i raportach testowych.
- Uwierzytelnianie, sesje, bezpieczne haszowanie haseł, rotacja i unieważnianie sesji. CSRF, XSS, IDOR, walidacja żądań, ograniczenia rozmiaru, bezpieczne ścieżki i obsługa niezaufanych plików/OCR.
- SQL parametryzowany; dynamiczne identyfikatory wyłącznie z zamkniętych, zaufanych list. Nie wyłączać audytu ani automatycznie odnawiać akceptacji. Zmiany zależności wymagają przeglądu.
- Transakcje, FK, ograniczenia, kontrola współbieżności, idempotencja, rollback i odporność na przerwane zapisy. Kwoty w groszach, stawki i zatwierdzone rozliczenia historyczne.
- Kontrolowane migracje, sprawdzenie wersji i tożsamości bazy, integralności i kompletności dokumentów. Kopia przed migracją, odwracalność przez pełne przywrócenie kopii, zakaz downgrade bazy bez procedury.
- Backup/recovery obejmuje dane i pliki, weryfikację sum, bezpieczne odtworzenie, symulacje awarii. Szyfrowanie i ochrona kluczy; cloud z uwierzytelnieniem, bezpiecznym transportem i wykrywaniem konfliktów. Brak cichego nadpisania danych.
- Audyt rzeczywistych autorów i operacji, ochrona historii, bez wycieku sekretów. Nie ukrywać wyjątków ani awarii.
- Kontrola zależności, podatności, pochodzenia i integralności artefaktów; budowanie z zatwierdzonego źródła.
- Rozliczyć pierwotne 77 ustaleń audytowych i wszystkie późniejsze ustalenia. Zachowane akceptacje nie są certyfikatem bezpieczeństwa. ASVS L3 wymaga macierzy wymagań, dowodów, uzasadnionych N/A i testów, nie tylko zielonego CI. Nie deklarować zgodności bez udokumentowanej weryfikacji.

## 4. Bramka każdej paczki

1. Analiza zagrożeń i skutków zmian.
2. Implementacja zgodna z architekturą.
3. Testy jednostkowe, negatywne i regresji, w tym uprawnień, współbieżności oraz migracji odpowiednio do zmian.
4. Kontrolowany przegląd wcześniejszych akceptacji audytowych; nowe ustalenia wymagają własnego uzasadnienia i przeglądu.
5. Pełny audyt `--strict`.
6. GitHub Actions i budowa Windows.
7. Odbiór i punkt kontrolny.

Nie osłabiać testów, nie wyłączać zabezpieczeń, nie ukrywać usterek. Testy automatyczne na danych syntetycznych. Usterka blokująca etap musi być rozliczona przed przejściem dalej. Rejestrować usterki z identyfikatorem, zakresem, priorytetem, odtworzeniem, naprawą i dowodem regresji.

## 5. Git i wydania

Zachować historię, nie nadpisywać gałęzi i nie używać force push. Kolejne gałęzie proponowane: `refactor/dev5-architecture`, `refactor/dev6-security`, `release/0.5.0-beta`, `release/0.5.0-rc`. Main dopiero po odbiorze. Każdy punkt referencyjny: tag, artefakt Windows, raport audytu, opis zmian, instrukcja rollback. Wersje FINAL etapów nie są wydaniami produkcyjnymi. Nie przechowywać danych klientów, sekretów ani przypadkowych archiwów w Git.

## 6. Kryteria STABLE

- [ ] Brak znanych nierozwiązanych błędów i nierozliczonych ustaleń bezpieczeństwa.
- [ ] Wszystkie wymagane testy zaliczone; pominięte testy wymagają rozliczenia.
- [ ] Brak utraty danych lub funkcji, sprawdzone migracje i odtwarzanie kopii.
- [ ] Zakończony podział architektury.
- [ ] Zweryfikowana praca wieloużytkownikowa i współbieżność.
- [ ] Zweryfikowane praktycznie Windows Portable i Installed.
- [ ] Udokumentowana weryfikacja adekwatnych wymagań ASVS L3.
- [ ] Pozytywny odbiór użytkowy i kompletna dokumentacja.

Absolutnego braku błędów nie da się zagwarantować. Bezpieczeństwo, stabilność, architektura i ergonomia są równorzędnymi priorytetami.
