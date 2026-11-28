# RK KANCELARIA 0.5.0 – DEV3.5, kandydat FINAL

Baza: `896e74e52686165822b4f61fb961788b04f10b75`, gałąź `refactor/dev3-cleanup`.
Zakres: rozszerzona kontrola ścieżek tworzenia kopii, szyfrowania, odzyskiwania, zapisu i zamknięcia, audytu statycznego i ryzyk wykrytych w powiązanym kodzie. Nie jest to formalne poświadczenie ASVS ani dowód braku usterek. Odbiór wymaga wykonania pełnej regresji na kandydacie oraz Windows CI i próby GUI.

## Ustalenia i sposób naprawy

| ID | Priorytet | Ustalenie / przewidywalna awaria | Zabezpieczenie kandydata |
|---|---|---|---|
| RK331 | P1 | Utrata dostępności klucza DPAPI powodowała ciche tworzenie kopii jawnej | Wszystkie zwykłe automatyczne kopie wymagają dostępnego klucza min. 12 znaków; również przy pierwszej konfiguracji. Brak klucza jest błędem, nie zgodą. |
| RK332 | P1 | Tekstowy status błędu traktowany jak sukces | Jawny predykat wyniku, brak fałszywego audytu, blokada przygotowania restore/Cloud i automatycznego sync po błędzie backupu. |
| RK333 | P1 | Jawny plik tymczasowy po błędzie szyfrowania | Kopia SQLite do pamięci dla kopii dziennej, przy zamknięciu, eksportu i testu odtworzenia; szyfrowanie i round-trip przed zapisem. |
| RK334 | P1 | Ręczny submit usuwał stan dirty przed odpowiedzią | Ręczny zapis korzysta z tej samej kolejki rewizji i potwierdzenia po transakcji; nawigacja wyłącznie po ACK i na lokalny adres. |
| RK335 | P1 | Serwer daemon nie czekał na aktywne żądania | Licznik przyjętych połączeń, limit 16, kontrolowane wygaszanie HTTP i OCR; brak backup/sync/zwolnienia dzierżawy przed potwierdzeniem. |
| RK336 | P2 | Wielowierszowe i nazwane szerokie wyjątki nie były wykrywane | AST dla rzeczywistych `except Exception/BaseException` z samym pass/return None; ujawnienie nowych miejsc bez automatycznych akceptacji. |
| RK337 | P2 | `builtins.eval/exec` i proste aliasy mogły ominąć skaner | AST dla wywołań bezpośrednich i importowanych aliasów; zachowanie czterech wcześniejszych uzasadnionych akceptacji. |
| RK338 | P2 | CI przepuszczało nowe niekrytyczne ostrzeżenia | `--strict` wymaga braku wszystkich otwartych ustaleń. Nieznane trafienie blokuje instalację i CI. |
| RK339 | P2 | Poprzedni klucz DPAPI nie był używany przy odzyskiwaniu | Historia chronionych blobów bez kasowania, jawne hasło starszej kopii, uwierzytelnianie przed stagingiem. |
| RK340 | P2 | Brak limitu kopii w pamięci | Limit obrazu SQLite 128 MiB, kontrola page_count i postępu, limit czasu backupu, kontrola długości obrazu. |
| RK341 | P1 | Pełny snapshot i test restore tworzyły jawne pliki DB; skasowane sekrety mogły zostać w wolnych stronach | In-memory, secure_delete, VACUUM, ponowna kontrola obrazu z rzeczywistych bajtów, brak tokenów sesji/Cloud/kluczy w logicznym eksporcie; limit generowanego ZIP 256 MiB. |
| RK342 | P1 | Inne ścieżki planowania mogły nadpisać pozostałości przerwanego stagingu | Wspólna kontrola pustego stagingu dla DB, snapshotu i Installed, zachowanie nieznanych plików do ręcznej weryfikacji. |
| RK343 | P2 | Zaufanie do istniejącej kopii dziennej bez uwierzytelnienia; ryzyko nadpisania ostatniego punktu | Uwierzytelnienie istniejącej kopii przed reuse; nowy plik przy nowej kopii, brak zastępowania istniejącego backupu. Retencja dopiero po nowej zweryfikowanej kopii. |
| RK344 | P1/P2 | Szybki, niesolony weryfikator klucza i niepotwierdzona zmiana env | Weryfikator wersjonowany PBKDF2-HMAC-SHA256 600000, losowa sól; zgodność starego formatu przy odczycie, migracja po potwierdzeniu klucza; dotychczasowy format szyfrowania kopii bez zmian. |
| RK345 | P2 | WebSocket: nieograniczona długość ramki i powtarzany timeout | Maks. 4096 bajtów, kontrolne maks. 125, maskowanie klienta, czas odczytu i przerwanie przy drain. |
| RK346 | P2 | Niepewny stan natywnego formularza lub ładowania Qt przy zamknięciu; komunikat po awarii renderera | Jawna decyzja operatora przy braku ACK/ładowaniu, wykrycie natywnego submitu, prawdziwa informacja o ryzyku utraty niezapisanych zmian. |
| RK347 | P2 | Stare ścieżki ignorowały błędy źródła Installed, FTS, audytu, metadanych, retencji, instalatora i skrótów | Kontekstowa diagnostyka/zwężenie wyjątku. Przy błędzie metadanych ELI zachowanie dotychczasowego aktu, bez zgłaszania niezweryfikowanej aktualizacji. |
| RK348 | P2 | Web restore różnił się od offline w rozpoznawaniu RKENC1/RKVAULT1/ZIP | Ten sam dekoder, osobne potwierdzenie zaufanego jawnego ZIP, brak fallback po błędzie hasła. |
| RK349 | P2 | Przekierowanie z niezweryfikowanego `return_to` | Centralna kontrola lokalnej ścieżki, brak CR/LF i backslash, kodowanie nagłówka. |
| RK350 | P2 | OCR stop_worker mógł nieograniczenie czekać na blokadę | Ograniczony czas próby uzyskania blokady i join; przy braku potwierdzenia zatrzymania nie wykonuje się automatycznej synchronizacji. |

## Decyzje bezpieczeństwa i ograniczenia

- Zwykłe automatyczne kopie są teraz wyłącznie szyfrowane, nawet gdy instalacja nigdy nie miała klucza. Administrator musi ustawić klucz (Windows DPAPI lub RK_BACKUP_KEY). Brak klucza nie blokuje startu, ale blokuje zwykłe automatyczne kopie i przygotowanie standardowego przywracania z UI. Jawnie wybrany offline recovery pozostaje osobną ścieżką DEV2.
- Format bazy 334, RKENC1 i RKVAULT1 pozostają niezmienione. Historia DPAPI jest związana z kontem Windows. Nie jest zamiennikiem bezpiecznego zewnętrznego przechowania haseł. Automatyczne odzyskiwanie próbuje bieżący, poprzedni i ograniczoną liczbę historycznych blobów; jawne hasło pozwala użyć starszej kopii.
- Retencja dotyczy zweryfikowanych nowych szyfrowanych kopii; istniejących jawnych kopii i niepewnych artefaktów nie kasujemy automatycznie. Pełne kopie zachowują 7 ostatnich plików, zamiast wymuszać nadpisanie jednego pliku dziennie. Kopie dzienne i przy zamknięciu – 30 według dotychczasowej polityki.
- Limity 128 MiB dla obrazu SQLite i 256 MiB dla generowanego pełnego ZIP ograniczają ryzyko OOM. Duże archiwa wymagają odrębnej strategii strumieniowej w DEV4; żadnego niejawnego zapisu plaintext. Limity nie stanowią gwarancji konkretnego zużycia RAM; system operacyjny może stronicować pamięć.
- Aktywna baza, dokumenty, świadomy eksport admina oraz część dzienników, stagingu i kwarantanny DEV2 pozostają lokalnymi danymi wymagającymi ochrony systemu plików. Nie wolno ich automatycznie usuwać ani zmieniać sposobu odzyskiwania bez odrębnego projektu. DEV4 powinien objąć ACL, szyfrowanie dysku/nośnika, limity uploadu, logi, analizę XSS/CSRF/ACL i zależności, testy wielosesyjne i threat model. Brak potwierdzenia fizycznej odporności na zanik zasilania.
- Skaner nie stanowi kompletnej analizy przepływu danych, nie wykrywa dowolnego dynamicznego aliasowania, wszystkich wyciszeń błędów ani podatności JS. Rozszerzenie AST obejmuje realne broad-pass/return-None i direct eval/exec oraz proste importy builtins; nie zatwierdza nowych trafień. Cztery wcześniejsze akceptacje są zachowane tylko przy niezmienionych źródłach i zależnościach.
- Zmiana SQL: żaden z 95 dynamicznych AST sinków nie powinien się zmienić. Dopuszczone zakresy zmiany otoczenia: `verify_restorable_database` (ta sama lista tabel, możliwość weryfikacji otwartego połączenia pamięciowego) i dwa identyczne `recovery_test_restore` (ta sama lista tabel, źródło sprawdzone w pamięci). Instalator sprawdza każdą konstrukcję, zakres leksykalny, źródła i pełny inventory. Wszelkie inne zmiany zatrzymują instalację.
- Nie przetestowano tutaj całego repozytorium ani realnego GUI Qt. Lokalne testy wydzielonych funkcji korzystają z syntetycznych baz i odtworzonych zależności. Nie ma połączenia sieciowego do klonowania prywatnego repozytorium w kontenerze. Pełne testy wykonuje instalator na archiwum dokładnego commita, potem Windows CI. Nie uruchamiać na danych kancelarii, nie scalać z main do odbioru.
