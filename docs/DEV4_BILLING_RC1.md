# RK KANCELARIA – DEV4 BILLING RC1

Wersja eksperymentalna. Baza: `11d4be396273690c609bcb25bac364e74e550d73` (BILLING RC0 HF2), gałąź `refactor/dev4-billing`. Nie scalać z main; nie uruchamiać na danych rzeczywistych. Wersja schematu 336. Po migracji nie używać starszej aplikacji na tej samej bazie; zachować pełny snapshot i testować odtworzenie w osobnym katalogu.

## Instalacja

Rozpakuj ZIP poza repozytorium (np. `/tmp/rk-billing-rc1`). W katalogu repozytorium, z aktywnym środowiskiem Python z zależnościami projektu:

```bash
python /tmp/rk-billing-rc1/ZASTOSUJ_DEV4_BILLING_RC1.py --repo "$PWD" --check
python /tmp/rk-billing-rc1/ZASTOSUJ_DEV4_BILLING_RC1.py --repo "$PWD"
git status --short
git diff --stat
```

Instalator wymaga dokładnego commitu bazowego, właściwej gałęzi, braku zmian śledzonych i zgodności inwentarza zależności z poprzednim audytem. Sprawdza sumy paczki, wszystkie punkty integracji, składnię i niezmienność AST dynamicznych SQL wraz z funkcjami zawierającymi te wywołania. Nie tworzy nowych akceptacji. Po zastosowaniu uruchamia wybrane testy i audyt `--strict`, przywraca zmienione pliki/rejestr przy błędzie. Nie modyfikuje prawdziwej bazy, nie zatwierdza ani nie wypycha zmian Git. CI Windows pozostaje niezależnym wymogiem. Nazwa artefaktu Windows oraz związane z nią asercje są aktualizowane do DEV4 BILLING RC1; wewnętrzne historyczne VERSION pozostaje bez zmian.

## Nawigacja i organizacja pracy

- Administrator: główne menu **Rozliczenia klientów**, karta podmiotu → **Rozliczenia klienta / zestawienia okresowe**, sprawa → **Rozliczenia klienta** → linki do klienta, zespołu i uprawnień.
- Z kartoteki finansowej klienta aktywuj cykl i domyślną stawkę, następnie jawnie przypisz sprawy. Identyfikacja klienta przez `entities.id`, nie nazwisko. Nie automatyzujemy połączeń po nazwie ani nie zakładamy, że każdy uczestnik jest klientem.
- Administrator nadaje dostęp w istniejącym ekranie uprawnień sprawy. Prowadzący i osoby z uprawnieniem `edit` mogą rejestrować własne czynności. Użytkownik `read` ma jedynie podgląd własnego czasu. Konto nieprzydzielone nie ma dostępu. Zwykłe konto: **Moje sprawy → konkretna sprawa → Moja ewidencja czasu pracy**. Nie udostępniamy mu sald, stawek umownych, zestawień innych klientów, historii rozliczeń ani wpisów innych pracowników. Administrator widzi zespół i jego wpisy.
- Każdy wpis przypisany jest do zalogowanego użytkownika, niezależnie od pola przesłanego przez formularz. Token formularza zapobiega powtórzeniu tego samego zapisu. Czas pozostaje w jednej tabeli DEV3, nie w drugim konkurencyjnym rejestrze. Uprawnienia i zapis są weryfikowane w transakcji. Stawka nowego wpisu pochodzi z warunków etapu (albo propozycji klienta dla niezapisanych warunków; taki wpis nie jest rozliczalny aż do świadomego zatwierdzenia). Prawnik nie może sam zmieniać stawek. Wersja RC1: ręczny wpis minut dla zwykłego użytkownika; stoper administratora pozostaje istniejący.

## Rozliczenie okresowe

1. Zapisz warunki etapu jako godzinowe albo mieszane. Ewidencjonuj czas. Dotychczasowe nieprzypisane wpisy przypnij do etapu w RC0.
2. W kartotece klienta w sekcji **Godziny do zatwierdzenia dla klienta** wybierz wpis, zatwierdź klienta, jawny opis oraz stawkę VAT. Wpis jest przypisywany do jednego klienta; nie kopiujemy automatycznie opisów wewnętrznych ani sądowych. Stawkę konkretnego wpisu można wcześniej skorygować w dotychczasowym module Czas pracy, przez administratora.
3. Wybierz okres, w razie potrzeby odznacz sprawy, wyświetl podgląd. Cykl klienta wyznacza domyślne daty; dwutygodniowy jest ruchomym oknem ostatnich 14 dni, nie cyklem od stałej daty umowy. Dowolny okres można zmienić ręcznie.
4. Zatwierdzenie zapisuje migawkę danych i blokuje ponowne rozliczenie tych samych czynności. Zmiana danych od momentu podglądu powoduje odmowę zapisu. Migawka obejmuje stawki, czas i kwoty, bez wewnętrznego opisu. Generuj PDF, DOCX lub XLSX z historii. W Excelu opisy są tekstem, nie formułami. Eksport jest załącznikiem, nie fakturą. Zawsze sprawdź jawne opisy, VAT i kwoty przed wysłaniem.
5. Status: zatwierdzone → zafakturowane (nr faktury) → opłacone. Status opłacone nie tworzy automatycznie wpłaty na sprawie. Zatwierdzenie można anulować z przyczyną tylko przed oznaczeniem faktury. Po zafakturowaniu nie ma jeszcze procesu korekty; wpis jest zablokowany przed edycją/anulowaniem/usunięciem, również z istniejącej ewidencji. Nie usuwaj spraw zawierających zablokowane wpisy. Historyczna migawka pozostaje po anulowaniu; nowe zatwierdzenie ma odrębny numer.

## Zakres i ograniczenia RC1

- Salda z RC0 są sumowane dla spraw z jednym klientem finansowym; gdy sprawa ma kilku klientów, nie przypisujemy automatycznie całego salda każdemu. Wiele podmiotów może być przypisanych, lecz każda czynność ma jednego płatnika. Nie ma jeszcze podziału jednego wpisu, wspólnej umowy na wiele spraw, rozdzielania wspólnej wpłaty, osobnego płatnika i klienta, globalnego konta zaliczek ani rozliczeń procentowych współklientów.
- Okresowy załącznik obejmuje wyłącznie jawnie przypisane, rozliczalne czynności z etapów godzinowych/mieszanych. Nie zawiera podstawowego ryczałtu, abonamentu, premii, wydatków, rat ani rabatów; etapy z rabatem wymagają ręcznego rozliczenia (odmowa zatwierdzenia). Zaokrąglenie do grosza na pozycję; sprawdzić zgodność z fakturą. Faktura korygująca, rozliczenia zbiorczych abonamentów i wydatków, rozliczenie okresowe wszystkich typów umów, historyczne wersje stawek oddzielnie dla kosztu wewnętrznego i ceny dla klienta – kolejne etapy. Nie ma globalnych alertów.
- Baza rozszerzona addytywnie o sześć tabel i trzy wyzwalacze. Profil schematu obejmuje nowe tabele. Pełny audyt FK/wyzwalaczy w procedurze recovery, migrację na starszych rzeczywistych danych i eksport/import pojedynczych spraw trzeba zweryfikować w kolejnych etapach. Moduł nie zmienia kalkulatora taryf prawnych RC0.
- Lokalnie (izolowana SQLite + RC0): osiem testów logiki rozliczeń, duplikacji, prywatności eksportu, dat, historii i powiązań; składnia nowych plików. Testy adaptera HTTP z rzeczywistymi usługami ACL i czasu oraz pełna regresja wymagają repozytorium użytkownika; instalator uruchamia je przed zatwierdzeniem. Pełny test GUI/Windows, Cloud, Recovery oraz audyt bezpieczeństwa nadal wymagane przed STABLE.
