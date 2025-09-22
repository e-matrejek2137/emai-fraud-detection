# EmAI - Fraud Detection System

System wykrywania oszustw w aplikacjach mobilnych wykorzystujący analizę recenzji, metadanych aplikacji i reguł heurystycznych.

## Funkcjonalności

- **Audyt aplikacji** - analiza aplikacji z Google Play Store i App Store
- **Wykrywanie oszustw** - system reguł oparty na słowach kluczowych, sentymencie i metrykach
- **Analiza progów** - optymalizacja parametrów wykrywania
- **Wzbogacanie danych** - pobieranie dodatkowych informacji o aplikacjach

## Struktura projektu

```bash
EmAI/
├── audit_sample.py # Główny skrypt audytu
├── build_rules.py # Budowanie reguł wykrywania
├── analyze_threshold_impact.py # Analiza wpływu progów
├── enrich_data.py # Wzbogacanie danych
├── advanced_rules_.json # Reguły dla różnych platform
├── emai_v4_poc/ # Najnowsza wersja POC
└── data/ # Dane treningowe
```


## Instalacja

1. Sklonuj repozytorium:
```bash
git clone https://github.com/e-matrejek2137/emai-fraud-detection.git
cd emai-fraud-detection
```

2. Zainstaluj zależności:
```bash
pip install -r requirements.txt
```

## Użycie

### Audyt aplikacji
```bash
python audit_sample.py
```

### Budowanie reguł
```bash
python build_rules.py
```

### Analiza progów
```bash
python analyze_threshold_impact.py
```

## Konfiguracja

Pliki konfiguracyjne:
- `advanced_rules_google_play_v5.json` - reguły dla Android
- `advanced_rules_app_store_v5.json` - reguły dla iOS

Zbudowane na podstawie pliku build_rules.py

## Metryki wykrywania

System wykorzystuje następujące metryki:
- **Słowa kluczowe** w nazwie aplikacji, domenie i recenzjach
- **Sentyment** recenzji użytkowników
- **Wiek aplikacji** 
- **Liczba pobrań**
- **Ocena** i liczba recenzji

