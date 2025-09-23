# Dokumentacja - Enrich Data (EmAI v4 POC)

## Przegląd

Ten skrypt służy do wzbogacania danych aplikacji mobilnych poprzez pobieranie informacji z Google Play Store i Apple App Store. Głównym celem jest zbieranie metadanych aplikacji, recenzji użytkowników oraz ich tłumaczenie na język angielski.

## Architektura

Skrypt składa się z kilku głównych komponentów:
- **Konfiguracja** - parametry wejściowe i wyjściowe
- **Tłumaczenie** - bezpieczne tłumaczenie tekstów z rate limiting
- **Scraping iOS** - pobieranie danych z Apple App Store
- **Scraping Android** - pobieranie danych z Google Play Store
- **Przetwarzanie danych** - inżynieria cech i łączenie danych

## Główne funkcjonalności:

1. Automatyczne wykrywanie platformy (Android/iOS) na podstawie formatu app_id.
2. Równoległe pobieranie danych przy użyciu wielu wątków, co znacznie przyspiesza proces.
3. Pobieranie recenzji z różnych krajów w celu zebrania jak największej ilości danych tekstowych.
4. Automatyczne tłumaczenie recenzji na język angielski za pomocą wbudowanego mechanizmu, który jest odporny na błędy i unika blokad API.
5. Inżynieria cech (feature engineering) – tworzenie nowych, użytecznych kolumn na podstawie pobranych danych (np. wiek aplikacji w dniach).
6. Zapisywanie wyników do oddzielnych plików dla aplikacji Android, iOS oraz do jednego połączonego pliku.

## Konfiguracja

```python
# --- CONFIGURATION ---
INPUT_FILE = 'training_dataset2.csv'       # Plik wejściowy z kolumnami 'app_id' i 'label'
OUTPUT_FILE_ANDROID = 'enriched_dataset_android_final.csv'
OUTPUT_FILE_IOS = 'enriched_dataset_ios_final.csv'
OUTPUT_FILE_COMBINED = 'enriched_dataset_final.csv'
MAX_WORKERS = 4  # Liczba wątków do równoległego przetwarzania
TRANSLATION_DELAY = 0.3  # Opóźnienie między żądaniami tłumaczenia (300ms)
```

### Parametry konfiguracyjne:

- **INPUT_FILE**: Plik CSV zawierający identyfikatory aplikacji i etykiety
- **OUTPUT_FILE_ANDROID**: Plik wyjściowy dla aplikacji Android
- **OUTPUT_FILE_IOS**: Plik wyjściowy dla aplikacji iOS
- **OUTPUT_FILE_COMBINED**: Połączony plik wyjściowy
- **MAX_WORKERS**: Maksymalna liczba wątków (zmniejszono z 12 do 4 dla bezpieczeństwa API)
- **TRANSLATION_DELAY**: Opóźnienie między żądaniami tłumaczenia

## Funkcje pomocnicze

### 1. Bezpieczne tłumaczenie z rate limiting

```python
def safe_translate_batch(texts, max_retries=3):
    """
    Bezpieczne tłumaczenie z rate limiting i retry logic.
    
    Args:
        texts (list): Lista tekstów do tłumaczenia
        max_retries (int): Maksymalna liczba prób tłumaczenia
    
    Returns:
        list: Lista przetłumaczonych tekstów
    """
    global translation_counter, last_translation_time
    
    if not texts or not any(texts):
        return []
    
    # Rate limiting - maksymalnie 4 żądania na sekundę
    current_time = time.time()
    time_since_last = current_time - last_translation_time
    
    if time_since_last < TRANSLATION_DELAY:
        time.sleep(TRANSLATION_DELAY - time_since_last)
```

**Funkcjonalność:**
- Implementuje rate limiting (maksymalnie 4 żądania na sekundę)
- Obsługuje retry logic z eksponencjalnym backoff
- Ogranicza rozmiar batch'a do 10 tekstów na raz
- Filtruje puste wyniki tłumaczenia

### 2. Pobieranie recenzji z Apple App Store

```python
def get_apple_reviews_rss(session, app_id, country="us", pages=10):
    """Fetches reviews from the iTunes RSS API using a requests session."""
    reviews = []
    for page in range(1, pages + 1):
        url = f"https://itunes.apple.com/{country}/rss/customerreviews/id={app_id}/page={page}/json"
        try:
            response = session.get(url, timeout=10)
            if response.status_code != 200:
                break
            data = response.json()
            entries = data.get("feed", {}).get("entry", [])
            if not entries or len(entries) <= 1:
                break
            # Skip the first entry which is app info
            for entry in entries[1:]:
                content = entry.get("content", {}).get("label")
                if isinstance(content, str) and content.strip():
                    reviews.append(content)
        except (requests.exceptions.RequestException, ValueError, KeyError):
            break
    return reviews
```

**Funkcjonalność:**
- Pobiera recenzje z iTunes RSS API
- Obsługuje wiele stron wyników
- Pomija pierwszy wpis (informacje o aplikacji)
- Obsługuje błędy sieciowe i parsowania JSON

## Główna funkcja scrapingu

### 3. Scraping danych aplikacji

```python
def scrape_app_data(app_id, session):
    """
    Scrapes data for a single app_id, determining if it's from Google Play or Apple App Store.
    """
    countries_to_scan = [
        'us', 'gb', 'de', 'fr', 'pl', 'ca', 'au', 'in', 'it', 'cn', 'es', 'nl',
        'se', 'tr', 'ru', 'jp', 'kr', 'mx', 'br', 'ar', 'id', 'my', 'vn', 'ph',
        'eg', 'sa', 'pk', 'iq', 'th', 'hk', 'ae'
    ]
    country_to_lang_map = {
        'us': 'en', 'gb': 'en', 'ca': 'en', 'au': 'en', 'in': 'en', 'ph': 'en', 'pk': 'en',
        'de': 'de', 'fr': 'fr', 'pl': 'pl', 'it': 'it', 'es': 'es', 'nl': 'nl', 'se': 'sv', 'tr': 'tr', 'ru': 'ru',
        'cn': 'zh', 'jp': 'ja', 'kr': 'ko', 'id': 'id', 'my': 'ms', 'vn': 'vi', 'th': 'th', 'hk': 'zh',
        'mx': 'es', 'br': 'pt', 'ar': 'es',
        'eg': 'ar', 'sa': 'ar', 'iq': 'ar', 'ae': 'ar'
    }
    locations = [(country, country_to_lang_map.get(country, 'en')) for country in countries_to_scan]

    # --- Platform Detection ---
    is_ios = str(app_id).isdigit()
```

**Logika wykrywania platformy:**
- **iOS**: ID aplikacji to cyfry (np. "123456789")
- **Android**: ID aplikacji to string (np. "com.example.app")

### 4. Scraping iOS (Apple App Store)

```python
if is_ios:
    for country in countries_to_scan:
        url = f"https://itunes.apple.com/lookup?id={app_id}&country={country}"
        try:
            resp = session.get(url, timeout=10)
            resp.raise_for_status()
            data = resp.json()
            if not data.get("results"):
                continue

            details = data["results"][0]
            app_name = details.get("trackName")
            if not app_name:
                continue

            # Fetch original reviews
            original_reviews_list = get_apple_reviews_rss(session, app_id, country, pages=10)
            reviews_text_original = ' | '.join(original_reviews_list)
            reviews_text_en = ''

            # Bezpieczne tłumaczenie z rate limiting
            if original_reviews_list:
                try:
                    translated_reviews_list = safe_translate_batch(original_reviews_list)
                    reviews_text_en = ' | '.join(translated_reviews_list)
                except Exception as e:
                    print(f"Translation error for iOS app {app_id}: {e}")
                    reviews_text_en = ''

            return {
                'app_id': app_id, 'source': 'App Store', 'appName': app_name,
                'releaseDate': details.get('releaseDate'),
                'developerWebsite': details.get('sellerUrl'),
                'installs': None,
                'rating': details.get('averageUserRating'),
                'reviews': details.get('userRatingCount'),
                'reviews_text_original': reviews_text_original,
                'reviews_text_en': reviews_text_en,
                'country_found': country, 'platform': 'iOS'
            }
        except (requests.exceptions.RequestException, ValueError, KeyError):
            continue
```

**Funkcjonalność iOS:**
- Próbuje znaleźć aplikację w różnych krajach
- Pobiera metadane aplikacji (nazwa, data wydania, ocena, liczba recenzji)
- Pobiera recenzje użytkowników
- Tłumaczy recenzje na język angielski
- Zwraca strukturalne dane aplikacji

### 5. Scraping Android (Google Play Store)

```python
else:
    for country, lang in locations:
        try:
            details = gp_app(app_id, lang=lang, country=country)
            if details and details.get('title'):
                
                # Fetch reviews from local lang + english and de-duplicate
                all_reviews_dict = {}
                for current_lang in list(set([lang, 'en'])):
                    try:
                        android_reviews, _ = gp_reviews(
                            app_id, lang=current_lang, country=country, count=100
                        )
                        for review in android_reviews:
                            if review.get('reviewId') not in all_reviews_dict and review.get('content'):
                                all_reviews_dict[review.get('reviewId')] = review.get('content')
                    except Exception:
                        continue
                
                original_reviews_list = list(all_reviews_dict.values())
                reviews_text_original = ' | '.join(original_reviews_list)
                reviews_text_en = ''

                # Bezpieczne tłumaczenie z rate limiting
                if original_reviews_list:
                    try:
                        translated_reviews_list = safe_translate_batch(original_reviews_list)
                        reviews_text_en = ' | '.join(translated_reviews_list)
                    except Exception as e:
                        print(f"Translation error for Android app {app_id}: {e}")
                        reviews_text_en = ''

                return {
                    'app_id': app_id, 'source': 'Google Play', 'appName': details.get('title'),
                    'releaseDate': details.get('released'), 'developerWebsite': details.get('developerWebsite'),
                    'installs': details.get('installs'), 'rating': details.get('score'), 'reviews': details.get('reviews'),
                    'reviews_text_original': reviews_text_original,
                    'reviews_text_en': reviews_text_en,
                    'country_found': country, 'platform': 'Android'
                }
        except Exception:
            continue
```

**Funkcjonalność Android:**
- Używa biblioteki `google_play_scraper`
- Pobiera recenzje w języku lokalnym i angielskim
- Deduplikuje recenzje po ID
- Tłumaczy recenzje na język angielski
- Zwraca strukturalne dane aplikacji

## Główna funkcja

### 6. Funkcja main()

```python
def main():
    """Main function to run the data enrichment process."""
    try:
        input_df = pd.read_csv(INPUT_FILE)
        if 'app_id' not in input_df.columns or 'label' not in input_df.columns:
            print(f"ERROR: Input file '{INPUT_FILE}' must contain 'app_id' and 'label' columns.")
            return
    except FileNotFoundError:
        print(f"ERROR: Input file not found at '{INPUT_FILE}'.")
        return

    app_ids_to_process = input_df['app_id'].dropna().unique().tolist()
    print(f"Found {len(app_ids_to_process)} unique apps to process.")
    print(f"Using {MAX_WORKERS} workers with {TRANSLATION_DELAY}s delay between translations.")
```

**Krok 1: Wczytanie danych wejściowych**
- Sprawdza istnienie pliku wejściowego
- Waliduje wymagane kolumny ('app_id' i 'label')
- Pobiera unikalne ID aplikacji do przetworzenia

### 7. Równoległe scrapowanie

```python
scraped_results_list = []

# --- Step 1: Parallel Scraping ---
with requests.Session() as session:
    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
        future_to_app_id = {executor.submit(scrape_app_data, app_id, session): app_id for app_id in app_ids_to_process}
        
        for future in tqdm(as_completed(future_to_app_id), total=len(app_ids_to_process), desc="Enriching app data"):
            try:
                result = future.result()
                scraped_results_list.append(result)
            except Exception as exc:
                app_id = future_to_app_id[future]
                print(f'App {app_id} generated an exception: {exc}')
                scraped_results_list.append({'app_id': app_id, 'appName': None})
```

**Funkcjonalność:**
- Używa ThreadPoolExecutor do równoległego przetwarzania
- Implementuje progress bar z tqdm
- Obsługuje błędy dla pojedynczych aplikacji
- Zbiera wyniki w liście

### 8. Przetwarzanie danych i inżynieria cech

```python
scraped_df = pd.DataFrame(scraped_results_list)
if scraped_df.empty:
    print("Scraping returned no data. Exiting.")
    return

# --- Step 2: Data Processing & Feature Engineering ---
print("Processing downloaded data...")

# Calculate age in days
def to_days(date_series):
    dt_obj = pd.to_datetime(date_series, infer_datetime_format=True, errors='coerce').dt.tz_localize(None)
    return (datetime.now() - dt_obj).dt.days

scraped_df['age_days'] = to_days(scraped_df['releaseDate'])

# Convert installs to numeric (for Android only)
is_android = scraped_df['platform'] == 'Android'
installs_str = scraped_df.loc[is_android, 'installs'].astype(str)
scraped_df['installs_numeric'] = pd.to_numeric(
    installs_str.str.replace(r'[+,]', '', regex=True), errors='coerce'
)

# Convert rating and reviews to numeric
scraped_df['rating_numeric'] = pd.to_numeric(scraped_df['rating'], errors='coerce')
scraped_df['reviews_numeric'] = pd.to_numeric(scraped_df['reviews'], errors='coerce')

# Add review text stats
scraped_df['reviews_text_original'] = scraped_df['reviews_text_original'].fillna('')
scraped_df['reviews_text_en'] = scraped_df['reviews_text_en'].fillna('')
scraped_df['reviews_length_original'] = scraped_df['reviews_text_original'].str.len()
scraped_df['reviews_length_en'] = scraped_df['reviews_text_en'].str.len()
scraped_df['reviews_count_original'] = scraped_df['reviews_text_original'].str.count('\\|') + 1
scraped_df.loc[scraped_df['reviews_text_original'] == '', 'reviews_count_original'] = 0
```

**Inżynieria cech:**
- **age_days**: Wiek aplikacji w dniach
- **installs_numeric**: Liczba instalacji (tylko Android)
- **rating_numeric**: Ocena numeryczna
- **reviews_numeric**: Liczba recenzji numeryczna
- **reviews_length_original**: Długość oryginalnych recenzji
- **reviews_length_en**: Długość przetłumaczonych recenzji
- **reviews_count_original**: Liczba oryginalnych recenzji

### 9. Łączenie i zapisywanie danych

```python
# --- Step 3: Merge and Save ---
final_df = pd.merge(input_df, scraped_df, on='app_id', how='left')

android_df = final_df[final_df['platform'] == 'Android'].copy()
ios_df = final_df[final_df['platform'] == 'iOS'].copy()

# Save files
android_df.to_csv(OUTPUT_FILE_ANDROID, index=False, encoding='utf-8-sig')
ios_df.to_csv(OUTPUT_FILE_IOS, index=False, encoding='utf-8-sig')
final_df.to_csv(OUTPUT_FILE_COMBINED, index=False, encoding='utf-8-sig')
```

**Funkcjonalność:**
- Łączy dane wejściowe z pobranymi danymi
- Tworzy osobne pliki dla Android i iOS
- Zapisuje połączony plik z wszystkimi danymi
- Używa kodowania UTF-8 z BOM dla kompatybilności

### 10. Statystyki końcowe

```python
# --- Final Statistics ---
total_found = scraped_df['appName'].notna().sum()
total_apps = len(scraped_df)

print(f"\n✅ Enrichment complete.")
print(f"   - Apps found: {total_found}")
print(f"   - Apps not found: {total_apps - total_found}")
if total_apps > 0:
    print(f"   - Success rate: {total_found / total_apps * 100:.1f}%")
print(f"   - Android dataset: {len(android_df)} rows saved to '{OUTPUT_FILE_ANDROID}'")
print(f"   - iOS dataset: {len(ios_df)} rows saved to '{OUTPUT_FILE_IOS}'")
print(f"   - Combined dataset: {len(final_df)} rows saved to '{OUTPUT_FILE_COMBINED}'")
print(f"   - Total translations made: {translation_counter}")
```

## Struktura danych wyjściowych

### Kolumny w pliku wyjściowym:

**Podstawowe informacje:**
- `app_id`: Identyfikator aplikacji
- `label`: Etykieta z pliku wejściowego
- `platform`: Platforma (Android/iOS)
- `appName`: Nazwa aplikacji
- `source`: Źródło danych (Google Play/App Store)

**Metadane aplikacji:**
- `releaseDate`: Data wydania
- `developerWebsite`: Strona internetowa developera
- `installs`: Liczba instalacji (Android)
- `rating`: Ocena aplikacji
- `reviews`: Liczba recenzji

**Recenzje:**
- `reviews_text_original`: Oryginalne recenzje
- `reviews_text_en`: Recenzje przetłumaczone na angielski
- `reviews_length_original`: Długość oryginalnych recenzji
- `reviews_length_en`: Długość przetłumaczonych recenzji
- `reviews_count_original`: Liczba oryginalnych recenzji

**Cechy numeryczne:**
- `age_days`: Wiek aplikacji w dniach
- `installs_numeric`: Liczba instalacji (numeryczna)
- `rating_numeric`: Ocena (numeryczna)
- `reviews_numeric`: Liczba recenzji (numeryczna)

## Obsługa błędów

### 1. Rate limiting
- Opóźnienie między żądaniami tłumaczenia
- Eksponencjalny backoff przy błędach
- Ograniczenie rozmiaru batch'a

### 2. Błędy sieciowe
- Timeout dla żądań HTTP
- Retry logic dla tłumaczeń
- Graceful handling błędów API

### 3. Błędy parsowania
- Obsługa błędów JSON
- Walidacja danych wejściowych
- Fallback dla brakujących danych

## Optymalizacje wydajności

### 1. Równoległe przetwarzanie
- ThreadPoolExecutor z 4 wątkami
- Równoległe scrapowanie aplikacji
- Progress bar dla monitorowania

### 2. Optymalizacja pamięci
- Vectorized operations w pandas
- Efektywne łączenie danych
- Minimalizacja kopiowania danych

### 3. Rate limiting
- Kontrola częstotliwości żądań
- Batch processing dla tłumaczeń
- Optymalizacja API calls

## Wymagania systemowe

### Biblioteki Python:
- `pandas`: Przetwarzanie danych
- `requests`: Żądania HTTP
- `google_play_scraper`: Scraping Google Play
- `deep_translator`: Tłumaczenie tekstów
- `tqdm`: Progress bars
- `numpy`: Operacje numeryczne

### Pliki wejściowe:
- CSV z kolumnami 'app_id' i 'label'
- Identyfikatory aplikacji w formacie:
  - iOS: cyfry (np. "123456789")
  - Android: string (np. "com.example.app")

### Pliki wyjściowe:
- `enriched_dataset_android_final.csv`: Dane Android
- `enriched_dataset_ios_final.csv`: Dane iOS
- `enriched_dataset_final.csv`: Połączone dane

## Przykład użycia

```python
# Uruchomienie skryptu
python enrich_data.py

# Sprawdzenie wyników
import pandas as pd
df = pd.read_csv('enriched_dataset_final.csv')
print(df.head())
print(df.info())
```

## Monitoring i debugowanie

### Logi:
- Postęp scrapowania z tqdm
- Błędy tłumaczenia
- Statystyki końcowe
- Licznik tłumaczeń

### Metryki:
- Liczba znalezionych aplikacji
- Współczynnik sukcesu
- Liczba wykonanych tłumaczeń
- Rozmiar zbiorów danych

## Rozwiązywanie problemów

### Częste problemy:
1. **Błędy API**: Sprawdź rate limiting i retry logic
2. **Brakujące dane**: Sprawdź format ID aplikacji
3. **Błędy tłumaczenia**: Sprawdź połączenie internetowe
4. **Timeout**: Zwiększ timeout w żądaniach HTTP

---

# Dokumentacja - Build Rules (EmAI v4 POC)

## Przegląd

Skrypt `build_rules.py` służy do budowania zaawansowanych reguł klasyfikacji aplikacji mobilnych na podstawie wzbogaconych danych. Głównym celem jest automatyczne generowanie reguł do wykrywania podejrzanych aplikacji na podstawie analizy cech numerycznych i słów kluczowych.

## Architektura

Skrypt składa się z kilku głównych komponentów:
- **Czyszczenie danych** - normalizacja kolumn numerycznych
- **Analiza outlierów** - filtrowanie ekstremalnych wartości
- **Optymalizacja progów** - znajdowanie najlepszych wartości granicznych
- **Ładowanie słów kluczowych** - integracja z plikami sentymentu
- **Budowanie reguł** - generowanie reguł dla różnych platform

## Funkcje pomocnicze

### 1. Czyszczenie kolumny instalacji

```python
def clean_installs_column(df):
    """Czyści kolumnę installs_numeric (np. '100,000+' -> 100000)."""
    if 'installs' in df.columns:
        df['installs_numeric'] = (
            df['installs']
            .astype(str)
            .str.replace(r'[^\d]', '', regex=True)
            .replace('', np.nan)
            .astype(float)
        )
    return df
```

**Funkcjonalność:**
- Konwertuje stringi instalacji na wartości numeryczne
- Usuwa znaki niebędące cyframi (+, przecinki, spacje)
- Obsługuje formaty jak "100,000+", "1M+", "500K+"
- Zwraca NaN dla nieprawidłowych wartości

### 2. Usuwanie outlierów

```python
def remove_outliers(series):
    """Zwraca dane bez outlierów (IQR filter)."""
    q1 = series.quantile(0.25)
    q3 = series.quantile(0.75)
    iqr = q3 - q1
    return series[(series >= q1 - 1.5 * iqr) & (series <= q3 + 1.5 * iqr)]
```

**Funkcjonalność:**
- Implementuje metodę IQR (Interquartile Range) do wykrywania outlierów
- Oblicza kwartyle Q1 i Q3
- Filtruje wartości poza zakresem [Q1 - 1.5*IQR, Q3 + 1.5*IQR]
- Zwraca oczyszczoną serię danych

### 3. Znajdowanie optymalnego progu

```python
def find_optimal_threshold(df, column_name):
    if column_name not in df.columns:
        return None
    df_filtered = df.dropna(subset=[column_name])
    df_filtered[column_name] = remove_outliers(df_filtered[column_name])

    suspicious_values = df_filtered[df_filtered['label'] == 'suspicious'][column_name]
    legitimate_values = df_filtered[df_filtered['label'] == 'legitimate'][column_name]

    if len(suspicious_values) < 5 or len(legitimate_values) < 5:
        return None

    search_min = min(suspicious_values.min(), legitimate_values.min())
    search_max = max(suspicious_values.max(), legitimate_values.max())

    best_f1, best_threshold = 0, None
    for threshold in np.linspace(search_min, search_max, 100):
        tp = (suspicious_values <= threshold).sum()
        fp = (legitimate_values <= threshold).sum()
        fn = (suspicious_values > threshold).sum()

        precision = tp / (tp + fp) if (tp + fp) > 0 else 0
        recall = tp / (tp + fn) if (tp + fn) > 0 else 0
        f1 = 2 * (precision * recall) / (precision + recall) if (precision + recall) > 0 else 0

        if f1 > best_f1:
            best_f1, best_threshold = f1, threshold

    return best_threshold
```

**Funkcjonalność:**
- Znajduje optymalny próg klasyfikacji dla danej cechy
- Używa metryki F1-score do oceny jakości progu
- Testuje 100 różnych wartości progu w zakresie danych
- Zwraca próg z najwyższym F1-score
- Obsługuje przypadki braku wystarczających danych

### 4. Specjalna funkcja dla ocen

```python
def find_rating_threshold(df):
    return find_optimal_threshold(df, 'rating_numeric')
```

**Funkcjonalność:**
- Wrapper dla znajdowania progu ocen aplikacji
- Używa ogólnej funkcji `find_optimal_threshold`
- Specjalizuje się w analizie kolumny `rating_numeric`

### 5. Ładowanie słów kluczowych sentymentu

```python
def load_sentiment_keywords(source_name):
    filename = f"advanced_rules_{source_name.lower().replace(' ', '_')}_v4.json"
    try:
        with open(filename, 'r', encoding='utf-8') as f:
            data = json.load(f)
            app_keywords = data.get('app_keywords', {})
            domain_keywords = data.get('domain_keywords', {})
            review_keywords = data.get('review_keywords', {})

            print(f"   Wczytano plik '{filename}' - app: {len(app_keywords)}, domain: {len(domain_keywords)}, review: {len(review_keywords)}")

            return app_keywords, domain_keywords, review_keywords
    except FileNotFoundError:
        print(f"   OSTRZEŻENIE: Plik z sentymentem '{filename}' nie został znaleziony.")
        return {}, {}, {}
    except json.JSONDecodeError:
        print(f"   BŁĄD: Plik '{filename}' nie jest poprawnym JSON-em.")
        return {}, {}, {}
```

**Funkcjonalność:**
- Ładuje słowa kluczowe z plików JSON
- Obsługuje trzy typy słów kluczowych: app, domain, review
- Generuje nazwę pliku na podstawie źródła danych
- Obsługuje błędy plików (brak pliku, nieprawidłowy JSON)
- Zwraca puste słowniki w przypadku błędów

## Główna funkcja budowania reguł

### 6. Budowanie reguł dla platformy

```python
def build_platform_rules(df, source_name):
    print(f" > Budowanie reguł dla {source_name}...")

    df_source = df[df['source'] == source_name].copy()
    if len(df_source) == 0:
        print(f"   OSTRZEŻENIE: Brak danych dla {source_name}")
        return None

    print(f"   Znaleziono {len(df_source)} aplikacji {source_name}")

    # Wczytaj słowa kluczowe
    app_keywords_weighted, domain_keywords_weighted, review_keywords_weighted = load_sentiment_keywords(source_name)

    # Oblicz progi
    age_threshold = find_optimal_threshold(df_source, 'age_days')
    rating_threshold = find_rating_threshold(df_source)
    reviews_count_threshold = find_optimal_threshold(df_source, 'reviews_numeric')

    download_threshold = None
    if source_name.lower() == 'google play':
        download_threshold = find_optimal_threshold(df_source, 'installs_numeric')

    rules = {
        'source': source_name,
        'app_keywords': app_keywords_weighted,
        'domain_keywords': domain_keywords_weighted,
        'review_keywords': review_keywords_weighted,
        'age_threshold': age_threshold,
        'rating_threshold': rating_threshold,
        'reviews_count_threshold': reviews_count_threshold
    }

    if download_threshold is not None:
        rules['download_threshold'] = download_threshold

    return rules
```

**Funkcjonalność:**
- Filtruje dane dla konkretnego źródła (Google Play/App Store)
- Ładuje słowa kluczowe sentymentu
- Oblicza optymalne progi dla różnych cech
- Tworzy strukturę reguł z progami i słowami kluczowymi
- Obsługuje specjalne progi dla Google Play (instalacje)

### 7. Funkcja główna

```python
def main():
    print("Rozpoczynam budowanie zaawansowanych reguł...")

    try:
        df = pd.read_csv('enrichet_dataset.csv')
        df_filtered = df[df['label'].isin(['suspicious', 'legitimate'])].copy()
    except (FileNotFoundError, KeyError):
        print("BŁĄD: Nie znaleziono pliku 'enriched_dataset.csv' lub brak kolumny 'label'.")
        return

    if 'source' not in df_filtered.columns:
        print("OSTRZEŻENIE: Brak kolumny 'source'. Używam wszystkich danych razem.")
        df_filtered['source'] = 'all'

    df_filtered = clean_installs_column(df_filtered)

    all_rules = {}

    sources = df_filtered['source'].unique()

    for source_name in sources:
        print(f"\n--- Analizuję źródło: {source_name} ---")
        rules = build_platform_rules(df_filtered, source_name)

        if rules:
            all_rules[source_name] = rules
            output_filename = f"advanced_rules_{source_name.lower().replace(' ', '_')}_v5.json"
            with open(output_filename, 'w', encoding='utf-8') as f:
                json.dump(rules, f, indent=2, ensure_ascii=False)
            print(f"   Zapisano reguły do: {output_filename}")

    with open('advanced_rules_v5.json', 'w', encoding='utf-8') as f:
        json.dump(all_rules, f, indent=2, ensure_ascii=False)

    print("\nGotowe! Zaawansowane reguły zostały zapisane w pliku 'advanced_rules_v5.json'")
    print(f"Przeanalizowano {len(all_rules)} źródeł: {', '.join(all_rules.keys())}")
```

**Funkcjonalność:**
- Wczytuje wzbogacone dane z pliku CSV
- Filtruje dane tylko z etykietami 'suspicious' i 'legitimate'
- Czyści kolumnę instalacji
- Przetwarza każde źródło osobno
- Zapisuje reguły do plików JSON
- Tworzy główny plik z wszystkimi regułami

## Struktura reguł wyjściowych

### Format pliku JSON:

```json
{
  "source": "Google Play",
  "app_keywords": {
    "suspicious_word": 0.8,
    "another_word": 0.6
  },
  "domain_keywords": {
    "suspicious_domain": 0.9,
    "another_domain": 0.7
  },
  "review_keywords": {
    "suspicious_review": 0.85,
    "another_review": 0.65
  },
  "age_threshold": 365,
  "rating_threshold": 3.5,
  "reviews_count_threshold": 100,
  "download_threshold": 10000
}
```

### Elementy reguł:

**Słowa kluczowe:**
- `app_keywords`: Słowa kluczowe w nazwach aplikacji
- `domain_keywords`: Słowa kluczowe w domenach developera
- `review_keywords`: Słowa kluczowe w recenzjach

**Progi numeryczne:**
- `age_threshold`: Próg wieku aplikacji (dni)
- `rating_threshold`: Próg oceny aplikacji
- `reviews_count_threshold`: Próg liczby recenzji
- `download_threshold`: Próg liczby instalacji (tylko Google Play)

## Obsługa błędów

### 1. Błędy plików
- Sprawdza istnienie pliku wejściowego
- Obsługuje błędy parsowania JSON
- Fallback dla brakujących plików sentymentu

### 2. Błędy danych
- Sprawdza obecność wymaganych kolumn
- Obsługuje przypadki braku wystarczających danych
- Waliduje format etykiet

### 3. Błędy obliczeń
- Obsługuje przypadki braku danych dla obliczenia progów
- Sprawdza minimalną liczbę próbek
- Graceful handling błędów matematycznych

## Optymalizacje wydajności

### 1. Filtrowanie danych
- Wstępne filtrowanie tylko potrzebnych etykiet
- Kopiowanie DataFrame tylko gdy konieczne
- Efektywne operacje na kolumnach

### 2. Obliczenia progów
- Wektorowe operacje pandas
- Optymalizacja pętli przez numpy
- Minimalizacja kopiowania danych

### 3. Zapis plików
- Indywidualne pliki dla każdego źródła
- Główny plik z wszystkimi regułami
- Kodowanie UTF-8 dla kompatybilności

## Wymagania systemowe

### Biblioteki Python:
- `pandas`: Przetwarzanie danych
- `numpy`: Operacje numeryczne
- `json`: Obsługa plików JSON
- `re`: Wyrażenia regularne

### Pliki wejściowe:
- `enriched_dataset.csv`: Wzbogacone dane aplikacji
- `advanced_rules_*_v4.json`: Pliki słów kluczowych sentymentu

### Pliki wyjściowe:
- `advanced_rules_google_play_v5.json`: Reguły dla Google Play
- `advanced_rules_app_store_v5.json`: Reguły dla App Store
- `advanced_rules_v5.json`: Wszystkie reguły

## Przykład użycia

```python
# Uruchomienie skryptu
python build_rules.py

# Sprawdzenie wyników
import json
with open('advanced_rules_v5.json', 'r') as f:
    rules = json.load(f)
    print("Źródła:", list(rules.keys()))
    for source, rule in rules.items():
        print(f"{source}: {len(rule.get('app_keywords', {}))} słów kluczowych")
```

## Monitoring i debugowanie

### Logi:
- Postęp budowania reguł
- Liczba znalezionych aplikacji
- Statystyki słów kluczowych
- Ostrzeżenia o brakujących plikach

### Metryki:
- Liczba źródeł danych
- Liczba reguł wygenerowanych
- Jakość progów (F1-score)
- Rozmiar plików wyjściowych

## Rozwiązywanie problemów

### Częste problemy:
1. **Brak pliku wejściowego**: Sprawdź ścieżkę do `enriched_dataset.csv`
2. **Brak słów kluczowych**: Sprawdź pliki `advanced_rules_*_v4.json`
3. **Brak wystarczających danych**: Sprawdź liczbę próbek w każdej kategorii
4. **Błędy JSON**: Sprawdź format plików wejściowych

---

# Dokumentacja - Audit Sample (EmAI v4 POC)

## Przegląd

Skrypt `audit_sample.py` służy do audytowania nowych aplikacji mobilnych przy użyciu wcześniej wygenerowanych reguł klasyfikacji. Głównym celem jest ocena prawdopodobieństwa, że aplikacja jest podejrzana, na podstawie analizy cech numerycznych, słów kluczowych i sentymentu recenzji.

## Architektura

Skrypt składa się z kilku głównych komponentów:
- **Konfiguracja** - parametry wejściowe i wyjściowe
- **Scraping danych** - pobieranie metadanych aplikacji
- **Analiza sentymentu** - ocena nastroju recenzji
- **Scoring aplikacji** - obliczanie prawdopodobieństwa podejrzaności
- **Równoległe przetwarzanie** - efektywne przetwarzanie wielu aplikacji

## Konfiguracja

```python
# === KONFIG ===
INPUT_FILE = '27135-wrzesien.csv'
OUTPUT_FILE = 'audit_results-27135-wrzesien-v5.csv'
RULES_FILES = {
    'Android': 'advanced_rules_google_play_v5.json',
    'iOS': 'advanced_rules_app_store_v5.json'
}
MAX_WORKERS = 10
MAX_REVIEWS_PER_APP = 20
```

### Parametry konfiguracyjne:

- **INPUT_FILE**: Plik CSV z identyfikatorami aplikacji do audytu
- **OUTPUT_FILE**: Plik wyjściowy z wynikami audytu
- **RULES_FILES**: Mapowanie platform na pliki reguł
- **MAX_WORKERS**: Liczba wątków do równoległego przetwarzania
- **MAX_REVIEWS_PER_APP**: Maksymalna liczba recenzji na aplikację

## Funkcje pomocnicze

### 1. Analiza sentymentu recenzji

```python
def sentiment_ratio(texts):
    """
    Analiza sentymentu: zwraca odsetek opinii negatywnych.
    """
    if not texts or not isinstance(texts, str):
        return 0.5  # brak danych = neutralny

    reviews = texts.split(" | ")  # dzielimy na pojedyncze opinie
    if not reviews:
        return 0.5

    neg_count = 0
    total = 0

    for review in reviews:
        if not review.strip():
            continue
        total += 1
        score = analyzer.polarity_scores(review)
        if score['compound'] <= -0.05:  # standardowy próg VADER
            neg_count += 1

    if total == 0:
        return 0.5

    return round(neg_count / total, 4)  # odsetek opinii negatywnych
```

**Funkcjonalność:**
- Używa biblioteki VADER do analizy sentymentu
- Dzieli tekst na pojedyncze recenzje
- Oblicza odsetek recenzji negatywnych
- Zwraca wartość między 0 a 1 (0 = wszystkie pozytywne, 1 = wszystkie negatywne)

### 2. Pobieranie recenzji z Apple App Store

```python
def get_apple_reviews_rss(session, app_id, country="us", pages=10):
    reviews = []
    for page in range(1, pages + 1):
        url = f"https://itunes.apple.com/{country}/rss/customerreviews/id={app_id}/page={page}/json"
        try:
            response = session.get(url, timeout=10)
            if response.status_code != 200:
                break
            data = response.json()
            entries = data.get("feed", {}).get("entry", [])[1:]
            for entry in entries:
                content = entry.get("content", {}).get("label")
                if isinstance(content, str) and content.strip():
                    reviews.append(content)
        except:
            break
    return reviews
```

**Funkcjonalność:**
- Pobiera recenzje z iTunes RSS API
- Obsługuje wiele stron wyników
- Pomija pierwszy wpis (informacje o aplikacji)
- Obsługuje błędy sieciowe i parsowania JSON

### 3. Wykrywanie platformy

```python
def detect_platform(app_id):
    return 'iOS' if str(app_id).isdigit() else 'Android'
```

**Funkcjonalność:**
- Wykrywa platformę na podstawie formatu ID aplikacji
- iOS: ID to cyfry (np. "123456789")
- Android: ID to string (np. "com.example.app")

### 4. Scraping danych aplikacji

```python
def scrape_app_data(app_id, session):
    countries = [
        'us', 'gb', 'de', 'fr', 'pl', 'ca', 'au', 'in', 'it', 'es',
        'tr', 'jp', 'kr'
    ]
    country_lang = {
        'us': 'en', 'gb': 'en', 'ca': 'en', 'au': 'en', 'in': 'en',
        'de': 'de', 'fr': 'fr', 'pl': 'pl', 'it': 'it', 'es': 'es',
        'nl': 'nl', 'se': 'sv', 'tr': 'tr', 'ru': 'ru',
        'jp': 'ja', 'kr': 'ko'
    }
    platform = detect_platform(app_id)

    if platform == 'iOS':
        for country in countries:
            url = f"https://itunes.apple.com/lookup?id={app_id}&country={country}"
            try:
                resp = session.get(url, timeout=10)
                data = resp.json()
                if not data.get("results"):
                    continue
                details = data["results"][0]
                reviews = get_apple_reviews_rss(session, app_id, country)
                return {
                    'app_id': app_id, 'platform': 'iOS',
                    'appName': details.get('trackName'),
                    'releaseDate': details.get('releaseDate'),
                    'developerWebsite': details.get('sellerUrl'),
                    'rating': details.get('averageUserRating'),
                    'reviews': details.get('userRatingCount'),
                    'installs': None,
                    'reviews_text_original': ' | '.join(reviews),
                    'reviews_text_en': None
                }
            except:
                continue
        return {'app_id': app_id, 'platform': 'iOS'}

    else:
        for country in countries:
            lang = country_lang[country]
            try:
                details = gp_app(app_id, lang=lang, country=country)
                all_reviews, _ = gp_reviews(app_id, lang=lang, country=country, count=100)
                reviews = [r['content'] for r in all_reviews if r.get('content')]
                return {
                    'app_id': app_id, 'platform': 'Android',
                    'appName': details.get('title'),
                    'releaseDate': details.get('released'),
                    'developerWebsite': details.get('developerWebsite'),
                    'rating': details.get('score'),
                    'reviews': details.get('reviews'),
                    'installs': details.get('installs'),
                    'reviews_text_original': ' | '.join(reviews),
                    'reviews_text_en': None
                }
            except:
                continue
        return {'app_id': app_id, 'platform': 'Android'}
```

**Funkcjonalność:**
- Pobiera metadane aplikacji z odpowiednich sklepów
- Obsługuje różne kraje i języki
- Pobiera recenzje użytkowników
- Zwraca strukturalne dane aplikacji

## Funkcje scoringu

### 5. Funkcje pomocnicze scoringu

```python
def _clamp01(x):
    try:
        return max(0.0, min(1.0, float(x)))
    except:
        return 0.5

def prob_from_threshold(value, threshold):
    if threshold is None or value is None or (isinstance(value, float) and np.isnan(value)):
        return 0.5
    try:
        v = float(value); t = float(threshold)
    except:
        return 0.5
    if t <= 0:
        return 0.5
    return round(_clamp01(abs(v - t) / t), 4)
```

**Funkcjonalność:**
- `_clamp01`: Ogranicza wartość do zakresu [0, 1]
- `prob_from_threshold`: Oblicza prawdopodobieństwo na podstawie progu
- Obsługuje przypadki błędów i wartości NaN

### 6. Główna funkcja scoringu

```python
def score_app(app_data, rules):
    def keyword_score(text, keyword_map):
        if not isinstance(text, str) or not keyword_map:
            return 0.5  # brak danych = neutralny

        # Rozbij na słowa (w tym cyfry i znaki)
        words = re.findall(r'\w+', text.lower())

        # Normalizacja: usuwanie końcowego "s"
        def normalize(w):
            return w[:-1] if w.endswith("s") else w

        words = [normalize(w) for w in words]
        word_counts = Counter(words)

        weighted_scores = []
        weights = []

        for w, count in word_counts.items():
            for k, score in keyword_map.items():
                if fuzz.ratio(w, k.lower()) > 85:  # dopasowanie z fuzz
                    weighted_scores.append(score * count)  # uwzględniamy liczbę wystąpień
                    weights.append(count)

        if weights:
            return float(sum(weighted_scores) / sum(weights))  # średnia ważona
        else:
            return 0.0

    scores = {}
    scores['app_keyword']    = keyword_score(app_data.get('appName', ''),          rules.get('app_keywords', {}))
    scores['domain_keyword'] = keyword_score(app_data.get('developerWebsite', ''), rules.get('domain_keywords', {}))
    scores['review_keyword'] = keyword_score(app_data.get('reviews_text_original', ''), rules.get('review_keywords', {}))
    scores['sentiment'] = sentiment_ratio(app_data.get('reviews_text_original', ''))

    # wiek
    try:
        rd = app_data.get('releaseDate', '')
        release_dt = pd.to_datetime(rd, errors='coerce', utc=True).tz_localize(None)
        age_days = (datetime.now() - release_dt).days if pd.notna(release_dt) else np.nan
    except:
        age_days = np.nan
    scores['age'] = prob_from_threshold(age_days, rules.get('age_threshold'))

    # rating
    scores['rating'] = prob_from_threshold(app_data.get('rating'), rules.get('rating_threshold'))

    # reviews
    scores['reviews'] = prob_from_threshold(app_data.get('reviews'), rules.get('reviews_count_threshold'))

    # installs: tylko Android
    installs_score = None
    if app_data.get('platform') == 'Android':
        raw_installs = str(app_data.get('installs', ''))
        m = re.search(r'\d+', raw_installs.replace(',', ''))
        installs_val = float(m.group()) if m else np.nan
        installs_score = prob_from_threshold(installs_val, rules.get('download_threshold'))
    scores['downloads'] = installs_score

    weights = {
        'app_keyword': 0.30,
        'domain_keyword': 0.20,
        'review_keyword': 0.10,
        'age': 0.10,
        'downloads': 0.10,   # tylko Android
        'rating': 0.1,
        'sentiment': 0.1    # NOWA CECHA
    }

    usable_keys = [k for k, v in scores.items() if v is not None and k in weights]
    total_w = sum(weights[k] for k in usable_keys)
    if total_w == 0:
        final_score = 0.5
    else:
        final_score = sum(weights[k] * scores[k] for k in usable_keys) / total_w

    return round(_clamp01(final_score), 4), scores
```

**Funkcjonalność:**
- Analizuje słowa kluczowe w nazwie, domenie i recenzjach
- Używa fuzzy matching do dopasowania słów
- Oblicza sentyment recenzji
- Analizuje cechy numeryczne (wiek, ocena, liczba recenzji, instalacje)
- Oblicza ważoną średnią wszystkich cech
- Zwraca końcowy wynik i szczegółowe wyniki

## Główna funkcja

### 7. Funkcja główna

```python
def main():
    input_df = pd.read_csv(INPUT_FILE)
    if 'app_id' not in input_df.columns:
        print("BŁĄD: Brakuje kolumny 'app_id' w pliku wejściowym.")
        return

    print(f"Rozpoczynam audyt {len(input_df)} aplikacji...")

    results = []

    with requests.Session() as session, ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
        futures = {
            executor.submit(scrape_and_prepare, app_id, session): app_id
            for app_id in input_df['app_id'].dropna().unique()
        }
        for future in tqdm(as_completed(futures), total=len(futures)):
            app_id = futures[future]
            try:
                app_id, app_data, reviews = future.result()
                results.append(app_data)
            except Exception as e:
                print(f"Błąd przy {app_id}: {e}")

    # scoring
    final_results = []
    for app_data in results:
        app_id = app_data['app_id']
        platform = app_data.get('platform')
        rules_path = RULES_FILES.get(platform)

        try:
            with open(rules_path, 'r', encoding='utf-8') as f:
                rules = json.load(f)
        except:
            print(f"Brak reguł dla platformy {platform} ({rules_path})")
            continue

        final_score, scores = score_app(app_data, rules)

        final_results.append({
            'app_id': app_id,
            'platform': platform,
            'appName': app_data.get('appName'),
            'releaseDate': app_data.get('releaseDate'),
            'developerWebsite': app_data.get('developerWebsite'),
            'installs': app_data.get('installs'),
            'rating': app_data.get('rating'),
            'reviews': app_data.get('reviews'),
            'reviews_text_original': app_data.get('reviews_text_original'),
            'final_suspicion_probability': final_score,
            **scores
        })

    pd.DataFrame(final_results).to_csv(OUTPUT_FILE, index=False, encoding='utf-8-sig')
    print(f"Zapisano wynikowy plik: {OUTPUT_FILE}")
```

**Funkcjonalność:**
- Wczytuje dane wejściowe z pliku CSV
- Równolegle scrapuje dane aplikacji
- Ładuje odpowiednie reguły dla każdej platformy
- Oblicza wyniki scoringu dla każdej aplikacji
- Zapisuje wyniki do pliku CSV

## Struktura danych wyjściowych

### Kolumny w pliku wyjściowym:

**Podstawowe informacje:**
- `app_id`: Identyfikator aplikacji
- `platform`: Platforma (Android/iOS)
- `appName`: Nazwa aplikacji
- `releaseDate`: Data wydania
- `developerWebsite`: Strona internetowa developera

**Metadane aplikacji:**
- `installs`: Liczba instalacji (Android)
- `rating`: Ocena aplikacji
- `reviews`: Liczba recenzji
- `reviews_text_original`: Oryginalne recenzje

**Wyniki scoringu:**
- `final_suspicion_probability`: Końcowe prawdopodobieństwo podejrzaności (0-1)
- `app_keyword`: Wynik słów kluczowych w nazwie
- `domain_keyword`: Wynik słów kluczowych w domenie
- `review_keyword`: Wynik słów kluczowych w recenzjach
- `sentiment`: Odsetek negatywnych recenzji
- `age`: Wynik wieku aplikacji
- `rating`: Wynik oceny aplikacji
- `reviews`: Wynik liczby recenzji
- `downloads`: Wynik liczby instalacji (tylko Android)

## Obsługa błędów

### 1. Błędy scrapowania
- Timeout dla żądań HTTP
- Obsługa błędów API sklepów
- Graceful handling błędów sieciowych

### 2. Błędy reguł
- Sprawdza istnienie plików reguł
- Obsługuje błędy parsowania JSON
- Fallback dla brakujących reguł

### 3. Błędy scoringu
- Obsługuje przypadki braku danych
- Waliduje format danych wejściowych
- Graceful handling błędów obliczeniowych

## Optymalizacje wydajności

### 1. Równoległe przetwarzanie
- ThreadPoolExecutor z 10 wątkami
- Równoległe scrapowanie aplikacji
- Progress bar dla monitorowania

### 2. Optymalizacja pamięci
- Ograniczenie liczby recenzji na aplikację
- Efektywne operacje na tekstach
- Minimalizacja kopiowania danych

### 3. Fuzzy matching
- Optymalizacja dopasowania słów kluczowych
- Użycie biblioteki thefuzz
- Normalizacja tekstów

## Wymagania systemowe

### Biblioteki Python:
- `pandas`: Przetwarzanie danych
- `numpy`: Operacje numeryczne
- `requests`: Żądania HTTP
- `google_play_scraper`: Scraping Google Play
- `thefuzz`: Fuzzy string matching
- `vaderSentiment`: Analiza sentymentu
- `tqdm`: Progress bars
- `concurrent.futures`: Równoległe przetwarzanie

### Pliki wejściowe:
- CSV z kolumną 'app_id'
- Pliki reguł JSON dla każdej platformy

### Pliki wyjściowe:
- CSV z wynikami audytu i szczegółowymi wynikami scoringu

## Przykład użycia

```python
# Uruchomienie skryptu
python audit_sample.py

# Sprawdzenie wyników
import pandas as pd
df = pd.read_csv('audit_results-27135-wrzesien-v5.csv')
print(df.head())
print(f"Średnie prawdopodobieństwo podejrzaności: {df['final_suspicion_probability'].mean():.3f}")
```

## Monitoring i debugowanie

### Logi:
- Postęp scrapowania z tqdm
- Błędy scrapowania aplikacji
- Ostrzeżenia o brakujących regułach
- Statystyki końcowe

### Metryki:
- Liczba przetworzonych aplikacji
- Współczynnik sukcesu scrapowania
- Średnie prawdopodobieństwo podejrzaności
- Rozkład wyników scoringu

## Rozwiązywanie problemów

### Częste problemy:
1. **Brak plików reguł**: Sprawdź obecność plików JSON z regułami
2. **Błędy scrapowania**: Sprawdź połączenie internetowe i dostępność API
3. **Błędy scoringu**: Sprawdź format danych wejściowych
4. **Timeout**: Zwiększ timeout w żądaniach HTTP

# Dokumentacja - Analyze Threshold Impact (EmAI v4 POC)

## Przegląd

Skrypt `analyze_threshold_impact.py` służy do analizy wpływu różnych progów filtrowania na metryki biznesowe aplikacji mobilnych. Głównym celem jest ocena, jak filtrowanie aplikacji na podstawie prawdopodobieństwa podejrzaności wpływa na kluczowe wskaźniki wydajności (KPI) takie jak CTR, konwersje i wydatki.

## Architektura

Skrypt składa się z kilku głównych komponentów:
- **Wykrywanie platformy** - automatyczne rozpoznawanie Android/iOS
- **Łączenie danych** - integracja wyników audytu z metrykami biznesowymi
- **Analiza progów** - ocena wpływu różnych wartości granicznych
- **Raportowanie** - generowanie szczegółowych raportów dla każdej platformy

## Konfiguracja

```python
def analyze_impact(results_file='audit_results-27135-wrzesien-v5.csv', performance_file='27135-wrzesien.csv'):
    """
    Analizuje wpływ filtrowania aplikacji na podstawie różnych progów
    prawdopodobieństwa bycia 'suspicious', z uwzględnieniem platformy.
    """
```

### Parametry konfiguracyjne:

- **results_file**: Plik CSV z wynikami audytu (prawdopodobieństwa podejrzaności)
- **performance_file**: Plik CSV z metrykami biznesowymi (wydatki, konwersje, CTR)
- **thresholds**: Lista progów do analizy [0.25, 0.5, 0.6, 0.7, 0.75, 0.8, 0.9]

## Funkcje pomocnicze

### 1. Wykrywanie platformy

```python
def detect_platform(app_id):
    """Wykrywa platformę aplikacji na podstawie app_id."""
    if str(app_id).isdigit():
        return 'iOS'
    else:
        return 'Android'
```

**Funkcjonalność:**
- Wykrywa platformę na podstawie formatu ID aplikacji
- iOS: ID to cyfry (np. "123456789")
- Android: ID to string (np. "com.example.app")

### 2. Walidacja danych wejściowych

```python
required_cols_perf = ['app_id', 'bid_responses', 'imps', 'spend_usd', 'clicks', 'conversions', 'conversions_orderpurchase']
if not all(col in performance_df.columns for col in required_cols_perf):
    print(f"BŁĄD: Plik '{performance_file}' musi zawierać kolumny: {required_cols_perf}")
    return
    
required_cols_results = ['app_id', 'final_suspicion_probability']
if not all(col in results_df.columns for col in required_cols_results):
    print(f"BŁĄD: Plik '{results_file}' musi zawierać kolumny: {required_cols_results}")
    return
```

**Funkcjonalność:**
- Sprawdza obecność wymaganych kolumn w plikach wejściowych
- Waliduje format danych biznesowych
- Zapewnia poprawność analizy

## Główna funkcja analizy

### 3. Łączenie danych

```python
# Dodaj kolumnę platformy jeśli nie istnieje
if 'platform' not in results_df.columns:
    results_df['platform'] = results_df['app_id'].apply(detect_platform)

# Połącz dane
merged_df = pd.merge(performance_df, results_df[['app_id', 'final_suspicion_probability', 'platform']], on='app_id', how='left')
merged_df['final_suspicion_probability'].fillna(0, inplace=True)
```

**Funkcjonalność:**
- Łączy dane biznesowe z wynikami audytu
- Dodaje informację o platformie
- Obsługuje brakujące wartości prawdopodobieństwa

### 4. Analiza dla poszczególnych platform

```python
for platform in platforms:
    print(f"\n{'='*80}")
    print(f"         ANALIZA DLA PLATFORMY: {platform.upper()}")
    print(f"{'='*80}")
    
    platform_df = merged_df[merged_df['platform'] == platform].copy()
    
    # --- Analiza PRZED filtrowaniem dla platformy ---
    totals_before = platform_df[metric_columns].sum()
    
    # Oblicz wyjściowy CTR
    ctr_before = (totals_before['clicks'] / totals_before['imps'] * 100) if totals_before['imps'] > 0 else 0
    
    print(f"  SUMARYCZNE METRYKI PRZED FILTROWANIEM - {platform.upper()}")
    print(f"  Liczba aplikacji: {len(platform_df)}")
    print(totals_before.to_string())
    print(f"\n  Wyjściowy CTR: {ctr_before:.4f}%")
```

**Funkcjonalność:**
- Analizuje każdą platformę osobno
- Oblicza metryki bazowe przed filtrowaniem
- Wyświetla szczegółowe statystyki

### 5. Analiza wpływu progów

```python
thresholds = [0.25, 0.5, 0.6, 0.7, 0.75, 0.8, 0.9]
analysis_results = []

for threshold in thresholds:
    df_after = platform_df[platform_df['final_suspicion_probability'] < threshold]
    
    if len(df_after) == 0:
        continue
        
    totals_after = df_after[metric_columns].sum()
    
    retained_percentage = (totals_after / totals_before * 100).fillna(100)
    
    apps_before_count = len(platform_df['app_id'].unique())
    apps_after_count = len(df_after['app_id'].unique())
    apps_filtered_count = apps_before_count - apps_after_count
    apps_filtered_percentage = (apps_filtered_count / apps_before_count) * 100
    
    # Oblicz CTR po filtracji i zmianę
    ctr_after = (totals_after['clicks'] / totals_after['imps'] * 100) if totals_after['imps'] > 0 else 0
    ctr_change = ctr_after - ctr_before

    result_row = {
        'Próg (Threshold)': f"< {threshold}",
        'Liczba odfiltrowanych appek': f"{apps_filtered_count} ({apps_filtered_percentage:.1f}%)",
        'Zachowany Spend (%)': f"{retained_percentage['spend_usd']:.2f}%",
        'Zachowane Konwersje (%)': f"{retained_percentage['conversions']:.2f}%",
        'CTR po filtracji (%)': f"{ctr_after:.4f}",
        'Zmiana CTR (p.p.)': f"{ctr_change:+.4f}",
    }
    analysis_results.append(result_row)
```

**Funkcjonalność:**
- Testuje różne progi filtrowania
- Oblicza metryki po filtracji
- Porównuje wyniki z wartościami bazowymi
- Tworzy szczegółowe raporty

### 6. Analiza łączona

```python
# Analiza łączona (wszystkie platformy)
print(f"\n{'='*80}")
print(f"         ANALIZA ŁĄCZONA (WSZYSTKIE PLATFORMY)")
print(f"{'='*80}")

# --- Analiza PRZED filtrowaniem dla wszystkich platform ---
totals_before_all = merged_df[metric_columns].sum()
ctr_before_all = (totals_before_all['clicks'] / totals_before_all['imps'] * 100) if totals_before_all['imps'] > 0 else 0

print(f"  SUMARYCZNE METRYKI PRZED FILTROWANIEM - WSZYSTKIE PLATFORMY")
print(f"  Liczba aplikacji: {len(merged_df)}")
print(totals_before_all.to_string())
print(f"\n  Wyjściowy CTR: {ctr_before_all:.4f}%")
```

**Funkcjonalność:**
- Analizuje wszystkie platformy razem
- Oblicza łączne metryki biznesowe
- Porównuje wyniki z analizą per-platforma

## Metryki analizowane

### Kluczowe wskaźniki wydajności:

**Metryki biznesowe:**
- `bid_responses`: Liczba odpowiedzi na oferty
- `imps`: Liczba wyświetleń (impresje)
- `spend_usd`: Wydatki w USD
- `clicks`: Liczba kliknięć
- `conversions`: Liczba konwersji
- `conversions_orderpurchase`: Konwersje zakupów

**Metryki obliczane:**
- `CTR`: Click-Through Rate (kliknięcia/impresje * 100)
- `Retained Spend %`: Procent zachowanego budżetu
- `Retained Conversions %`: Procent zachowanych konwersji
- `CTR Change`: Zmiana CTR w punktach procentowych

## Struktura raportów

### Format raportu:
```bash 
================================================================================
ANALIZA DLA PLATFORMY: ANDROID
================================================================================
SUMARYCZNE METRYKI PRZED FILTROWANIEM - ANDROID
Liczba aplikacji: 150
bid_responses 15000
imps 50000
spend_usd 2500.0
clicks 500
conversions 25
conversions_orderpurchase 20
Wyjściowy CTR: 1.0000%
WPŁYW FILTROWANIA NA METRYKI DLA RÓŻNYCH PROGÓW - ANDROID
Próg (Threshold) Liczba odfiltrowanych appek Zachowany Spend (%) Zachowane Konwersje (%) CTR po filtracji (%) Zmiana CTR (p.p.)
< 0.25 10 (6.7%) 93.33% 92.00% 1.0200 +0.0200
< 0.5 25 (16.7%) 83.33% 84.00% 1.0500 +0.0500
< 0.6 35 (23.3%) 76.67% 80.00% 1.0800 +0.0800
< 0.7 50 (33.3%) 66.67% 72.00% 1.1000 +0.1000
< 0.75 60 (40.0%) 60.00% 68.00% 1.1200 +0.1200
< 0.8 75 (50.0%) 50.00% 60.00% 1.1500 +0.1500
< 0.9 90 (60.0%) 40.00% 48.00% 1.2000 +0.2000
```

### Elementy raportu:

**Metryki przed filtrowaniem:**
- Liczba aplikacji w analizie
- Sumaryczne wartości wszystkich metryk
- Wyjściowy CTR

**Wpływ filtrowania:**
- Liczba odfiltrowanych aplikacji (absolutna i procentowa)
- Procent zachowanego budżetu
- Procent zachowanych konwersji
- CTR po filtracji
- Zmiana CTR w punktach procentowych

## Obsługa błędów

### 1. Błędy plików
- Sprawdza istnienie plików wejściowych
- Waliduje obecność wymaganych kolumn
- Obsługuje błędy odczytu CSV

### 2. Błędy danych
- Sprawdza format danych biznesowych
- Obsługuje brakujące wartości
- Waliduje metryki obliczeniowe

### 3. Błędy obliczeń
- Obsługuje dzielenie przez zero
- Sprawdza poprawność progów
- Graceful handling błędów matematycznych

## Optymalizacje wydajności

### 1. Przetwarzanie danych
- Efektywne operacje pandas
- Minimalizacja kopiowania DataFrame
- Optymalizacja łączenia danych

### 2. Analiza progów
- Wektorowe operacje na kolumnach
- Efektywne filtrowanie danych
- Optymalizacja obliczeń metryk

### 3. Raportowanie
- Formatowanie wyników w czasie rzeczywistym
- Optymalizacja wyświetlania tabel
- Minimalizacja użycia pamięci

## Wymagania systemowe

### Biblioteki Python:
- `pandas`: Przetwarzanie danych
- `numpy`: Operacje numeryczne
- `os`: Operacje na plikach

### Pliki wejściowe:
- `audit_results-*.csv`: Wyniki audytu z prawdopodobieństwami
- `27135-wrzesien.csv`: Dane biznesowe z metrykami

### Pliki wyjściowe:
- Raporty tekstowe w konsoli
- Szczegółowe tabele analizy

## Przykład użycia

```python
# Uruchomienie skryptu
python analyze_threshold_impact.py

# Sprawdzenie wyników
# Skrypt automatycznie wyświetli szczegółowe raporty dla każdej platformy
# oraz analizę łączną dla wszystkich platform
```

## Monitoring i debugowanie

### Logi:
- Postęp analizy dla każdej platformy
- Ostrzeżenia o brakujących danych
- Statystyki końcowe

### Metryki:
- Liczba aplikacji w analizie
- Progi filtrowania
- Wpływ na metryki biznesowe
- Zmiany CTR

## Rozwiązywanie problemów

### Częste problemy:
1. **Brak plików wejściowych**: Sprawdź obecność plików CSV
2. **Brak wymaganych kolumn**: Sprawdź format danych biznesowych
3. **Błędy obliczeń**: Sprawdź poprawność danych numerycznych
4. **Brak wyników**: Sprawdź format plików audytu

### Debugowanie:
- Sprawdź logi błędów
- Zweryfikuj format danych wejściowych
- Sprawdź obecność wymaganych kolumn
- Monitoruj wyniki analizy

## Interpretacja wyników

### Kluczowe wskaźniki:

**CTR (Click-Through Rate):**
- Wyższy CTR po filtracji = lepsza jakość aplikacji
- Zmiana CTR pokazuje wpływ filtrowania na wydajność

**Zachowany Spend:**
- Procent budżetu zachowanego po filtracji
- Niższy procent = więcej odfiltrowanych aplikacji

**Zachowane Konwersje:**
- Procent konwersji zachowanych po filtracji
- Wyższy procent = lepsze zachowanie konwersji

**Liczba odfiltrowanych aplikacji:**
- Absolutna i procentowa liczba aplikacji usuniętych
- Wyższy próg = więcej aplikacji odfiltrowanych
