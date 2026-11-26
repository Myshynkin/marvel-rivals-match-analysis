# Analiza meczów Marvel Rivals

Projekt łączy kolektory historii meczów w Pythonie i C#, usuwanie duplikatów, eksport CSV oraz prototyp modelu przewidującego wynik na podstawie składu drużyn. Plik exel.resureckt.py zawiera pomocniczy skrypt odzyskiwania uszkodzonych wierszy CSV.

Aby uruchomić program w Pythonie, zainstaluj zależności:

    python -m pip install -r requirements.txt

Do kolektora podaj lokalnie własny klucz API i gracza startowego. Przykład w PowerShell:

    $env:MARVEL_API_KEY = "<własny-klucz>"
    $env:MARVEL_SEED_PLAYER = "example-player"
    python marvelrivalsdataset.py

Katalog danych ustawia zmienna MARVEL_OUTPUT_DIR. Domyślnie jest to katalog data obok skryptów. Mając plik marvel_matches.csv, uruchom python marvelpredictor.py. Aplikacja wymaga Tkintera. Wersję C# otwórz w Visual Studio za pomocą rozwiązania w katalogu csharp. W C# można podać MARVEL_SEED_MATCH_UID jako alternatywę dla gracza startowego.

Wynik dokładności prototypu jest orientacyjny. Lustrzane rekordy tego samego meczu mogą trafić do zbioru treningowego i testowego, ponieważ obecny podział nie grupuje rekordów według meczu.
