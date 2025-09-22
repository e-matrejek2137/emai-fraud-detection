import pandas as pd
import numpy as np
import json
import re
import time
from datetime import datetime
from thefuzz import fuzz
from google_play_scraper import app as gp_app, reviews as gp_reviews
from tqdm import tqdm
import requests
# from deep_translator import GoogleTranslator
from concurrent.futures import ThreadPoolExecutor, as_completed
from collections import Counter
from vaderSentiment.vaderSentiment import SentimentIntensityAnalyzer

analyzer = SentimentIntensityAnalyzer()

# === KONFIG ===
INPUT_FILE = '27135-wrzesien.csv'
OUTPUT_FILE = 'audit_results-27135-wrzesien-v5.csv'
RULES_FILES = {
    'Android': 'advanced_rules_google_play_v5.json',
    'iOS': 'advanced_rules_app_store_v5.json'
}
# TRANSLATION_DELAY = 0.3
# translation_counter = 0
# last_translation_time = 0
MAX_WORKERS = 10
MAX_REVIEWS_PER_APP = 20

# === FUNKCJE POMOCNICZE ===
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


# def safe_translate_batch(texts, max_retries=3):
#     global translation_counter, last_translation_time

#     if not texts or not any(texts):
#         return []

#     current_time = time.time()
#     time_since_last = current_time - last_translation_time
#     if time_since_last < TRANSLATION_DELAY:
#         time.sleep(TRANSLATION_DELAY - time_since_last)

#     for attempt in range(max_retries):
#         try:
#             translator = GoogleTranslator(source='auto', target='en')
#             translated = translator.translate_batch(texts)
#             translation_counter += 1
#             last_translation_time = time.time()
#             return [t for t in translated if t and t.strip()]
#         except Exception:
#             if attempt < max_retries - 1:
#                 time.sleep((2 ** attempt) * TRANSLATION_DELAY)
#             else:
#                 return []
#     return []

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

def detect_platform(app_id):
    return 'iOS' if str(app_id).isdigit() else 'Android'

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

# --- NOWE FUNKCJE SCORINGU ---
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

# === RÓWNOLEGŁE SCRAPOWANIE ===
def scrape_and_prepare(app_id, session):
    app_data = scrape_app_data(app_id, session)
    reviews_texts = app_data.get("reviews_text_en", "")
    if isinstance(reviews_texts, str):
        reviews_list = reviews_texts.split(" | ")
    else:
        reviews_list = []
    reviews_list = reviews_list[:MAX_REVIEWS_PER_APP]
    return app_id, app_data, reviews_list

# === GŁÓWNA FUNKCJA ===
def main():
    input_df = pd.read_csv(INPUT_FILE)
    if 'app_id' not in input_df.columns:
        print("BŁĄD: Brakuje kolumny 'app_id' w pliku wejściowym.")
        return

    print(f"Rozpoczynam audyt {len(input_df)} aplikacji...")

    results = []
    # all_reviews_for_translation = {}

    with requests.Session() as session, ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
        futures = {
            executor.submit(scrape_and_prepare, app_id, session): app_id
            for app_id in input_df['app_id'].dropna().unique()
        }
        for future in tqdm(as_completed(futures), total=len(futures)):
            app_id = futures[future]
            try:
                app_id, app_data, reviews = future.result()
                # all_reviews_for_translation[app_id] = reviews
                results.append(app_data)
            except Exception as e:
                print(f"Błąd przy {app_id}: {e}")

    # tłumaczenie batchowe
    # translated_reviews = {}
    # batch_size = 50
    # for i in range(0, len(results), batch_size):
    #     batch = results[i:i+batch_size]
    #     texts = []
    #     app_index_map = {}
    #     idx = 0
    #     for app in batch:
    #         orig = app.get("reviews_text_original", "")
    #         reviews_list = orig.split(" | ") if orig else []
    #         app_index_map[app['app_id']] = (idx, len(reviews_list))
    #         idx += len(reviews_list)
    #         texts.extend(reviews_list)

    #     translations = safe_translate_batch(texts) if texts else []
        
    #     # przypisz przetłumaczone recenzje do aplikacji
    #     for app in batch:
    #         start, count = app_index_map[app['app_id']]
    #         app['reviews_text_en'] = " | ".join(translations[start:start+count]) if count > 0 else ""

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

        # reviews_en = translated_reviews.get(app_id, [])
        # app_data['reviews_text_en'] = " | ".join(reviews_en)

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
            # 'reviews_text_en': app_data.get('reviews_text_en'),
            'final_suspicion_probability': final_score,
            **scores
        })

    pd.DataFrame(final_results).to_csv(OUTPUT_FILE, index=False, encoding='utf-8-sig')
    print(f"Zapisano wynikowy plik: {OUTPUT_FILE}")

if __name__ == '__main__':
    main()
