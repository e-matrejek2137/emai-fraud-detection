import pandas as pd
import numpy as np
import json
import warnings
import re
warnings.filterwarnings('ignore')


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


def remove_outliers(series):
    """Zwraca dane bez outlierów (IQR filter)."""
    q1 = series.quantile(0.25)
    q3 = series.quantile(0.75)
    iqr = q3 - q1
    return series[(series >= q1 - 1.5 * iqr) & (series <= q3 + 1.5 * iqr)]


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


def find_rating_threshold(df):
    return find_optimal_threshold(df, 'rating_numeric')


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

if __name__ == "__main__":
    main()
