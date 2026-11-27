# Wgranie RK KANCELARIA 0.5.0-dev1 do GitHub

**Tylko do gałęzi testowej `refactor/core`. Nie nadpisuj `main`.**

1. Na GitHub w repozytorium `Rak19937/Kancelaria-RK` wybierz gałąź `main` i utwórz nową gałąź `refactor/core`. Podstawą ma być commit `166c48e88b341df8bda33bc12a0c9db65198dd20`.
2. Rozpakuj paczkę **ZMIENIONE_PLIKI**, nie przesyłaj samego ZIP. Wybierz na GitHub gałąź `refactor/core`, kliknij Add file → Upload files. Przeciągnij zawartość rozpakowanego folderu, zachowując katalogi `rk_core`, `rk_domains`, `docs`, `.github` i wszystkie pliki w katalogu głównym. Nie wrzucaj nadrzędnego folderu jako nowego podkatalogu repo. Upewnij się, że `.github/workflows/aktualizacja-dev5.yml` i `.github/workflows/main.yml` są faktycznie aktualizowane (nie uruchamiaj starego workflow na nowym kodzie). Nie przesyłaj danych, `.venv` ani plików roboczych.
3. Commit bezpośrednio na `refactor/core`. Nie scalaj do `main`. W zakładce Actions uruchomi się workflow **RK KANCELARIA - direct source build (0.5)**. Po pozytywnych testach pojawi się artefakt `RK-KANCELARIA-050-DEV1-TEST-ONLY`. Jeśli nie uruchomi się automatycznie, wybierz ten workflow i Run workflow dla `refactor/core`.
4. Pobierz artefakt, rozpakuj w osobnym katalogu. Zrób testy z fikcyjną bazą, bez kopiowania prawdziwego Data i bez automatycznego parowania z Installed. W testowym uruchomieniu ustaw jawny, nowy katalog `SPRAWNIK_DATA_DIR` (np. przez PowerShell `$env:SPRAWNIK_DATA_DIR = 'C:\RK_DEV_TEST\Data'`), aby wykluczyć synchronizację rzeczywistych danych. Nie uruchamiaj historycznych skryptów ZASTOSUJ/PATCH/AKTUALIZACJA.
5. Dopiero po testach Windows, odtworzeniu backupu i zatwierdzeniu przez użytkownika rozważ scalenie.

Paczka pełnych źródeł zawiera całe drzewo, ale do aktualizacji istniejącego repo użyj mniejszej paczki zmienionych plików. W niej nie ma Data ani danych klientów. Pliki `.github` są obowiązkowe. Na GitHub nie trzeba uruchamiać generatora ani kopiować poprzedniego pakietu refaktoryzacyjnego.
