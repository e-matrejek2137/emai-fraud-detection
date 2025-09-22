import pandas as pd
import os
from tqdm import tqdm
from datetime import datetime
from google_play_scraper import app as gp_app, reviews as gp_reviews
import warnings
import time
import random
import numpy as np
from deep_translator import GoogleTranslator
import requests
from concurrent.futures import ThreadPoolExecutor, as_completed

# --- CONFIGURATION ---
INPUT_FILE = 'training_dataset2.csv'       # Input file with 'app_id' and 'label' columns
OUTPUT_FILE_ANDROID = 'enriched_dataset_android_final.csv'
OUTPUT_FILE_IOS = 'enriched_dataset_ios_final.csv'
OUTPUT_FILE_COMBINED = 'enriched_dataset_final.csv'
MAX_WORKERS = 4  # Zmniejszono z 12 do 4, aby uniknąć przekroczenia limitów API
TRANSLATION_DELAY = 0.3  # Opóźnienie między żądaniami tłumaczenia (300ms)

# --- SETUP ---
warnings.filterwarnings('ignore')
tqdm.pandas(desc="Processing Data")

# Globalny licznik dla rate limiting
translation_counter = 0
last_translation_time = 0

def safe_translate_batch(texts, max_retries=3):
    """
    Bezpieczne tłumaczenie z rate limiting i retry logic.
    """
    global translation_counter, last_translation_time
    
    if not texts or not any(texts):
        return []
    
    # Rate limiting - maksymalnie 4 żądania na sekundę (bezpieczniej niż 5)
    current_time = time.time()
    time_since_last = current_time - last_translation_time
    
    if time_since_last < TRANSLATION_DELAY:
        time.sleep(TRANSLATION_DELAY - time_since_last)
    
    for attempt in range(max_retries):
        try:
            # Ogranicz liczbę tekstów do tłumaczenia na raz
            batch_size = min(10, len(texts))  # Maksymalnie 10 tekstów na raz
            texts_to_translate = texts[:batch_size]
            
            translator = GoogleTranslator(source='auto', target='en')
            translated = translator.translate_batch(texts_to_translate)
            
            # Aktualizuj liczniki
            translation_counter += 1
            last_translation_time = time.time()
            
            # Filtruj puste wyniki
            return [t for t in translated if t and t.strip()]
            
        except Exception as e:
            print(f"Translation attempt {attempt + 1} failed: {str(e)[:100]}...")
            if attempt < max_retries - 1:
                # Eksponencjalne backoff
                wait_time = (2 ** attempt) * TRANSLATION_DELAY
                print(f"Waiting {wait_time:.1f}s before retry...")
                time.sleep(wait_time)
            else:
                print(f"All translation attempts failed for batch. Skipping translation.")
                return []
    
    return []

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
            break # Stop if there's a network error, JSON error, or missing key
    return reviews

def scrape_app_data(app_id, session):
    """
    Scrapes data for a single app_id, determining if it's from Google Play or Apple App Store.
    This function combines the best logic from both original scripts.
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

    # ===================================================================
    # BRANCH 1: iOS App Store (using robust logic from script 2)
    # ===================================================================
    if is_ios:
        for country in countries_to_scan:
            url = f"https://itunes.apple.com/lookup?id={app_id}&country={country}"
            try:
                resp = session.get(url, timeout=10)
                resp.raise_for_status() # Check for HTTP errors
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
                continue # Try next country on failure
        
        # If not found in any country
        return {'app_id': app_id, 'platform': 'iOS', 'appName': None}

    # ===================================================================
    # BRANCH 2: Android Google Play (using robust logic from script 1)
    # ===================================================================
    else:
        for country, lang in locations:
            try:
                details = gp_app(app_id, lang=lang, country=country)
                if details and details.get('title'):
                    
                    # Fetch reviews from local lang + english and de-duplicate
                    all_reviews_dict = {}
                    for current_lang in list(set([lang, 'en'])): # list(set(...)) ensures 'en' is tried only once
                        try:
                            android_reviews, _ = gp_reviews(
                                app_id, lang=current_lang, country=country, count=100
                            )
                            for review in android_reviews:
                                if review.get('reviewId') not in all_reviews_dict and review.get('content'):
                                    all_reviews_dict[review.get('reviewId')] = review.get('content')
                        except Exception:
                            continue # Ignore errors fetching reviews for a specific language
                    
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
                continue # Try next country on failure

        # If not found in any country
        return {'app_id': app_id, 'platform': 'Android', 'appName': None}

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
                    scraped_results_list.append({'app_id': app_id, 'appName': None}) # Append failure case

    scraped_df = pd.DataFrame(scraped_results_list)
    if scraped_df.empty:
        print("Scraping returned no data. Exiting.")
        return

    # --- Step 2: Data Processing & Feature Engineering (using vectorized operations) ---
    print("Processing downloaded data...")

    # Calculate age in days
    def to_days(date_series):
        # This vectorized approach is faster than .apply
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

    # --- Step 3: Merge and Save ---
    final_df = pd.merge(input_df, scraped_df, on='app_id', how='left')

    android_df = final_df[final_df['platform'] == 'Android'].copy()
    ios_df = final_df[final_df['platform'] == 'iOS'].copy()

    # Save files
    android_df.to_csv(OUTPUT_FILE_ANDROID, index=False, encoding='utf-8-sig')
    ios_df.to_csv(OUTPUT_FILE_IOS, index=False, encoding='utf-8-sig')
    final_df.to_csv(OUTPUT_FILE_COMBINED, index=False, encoding='utf-8-sig')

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


if __name__ == "__main__":
    main()