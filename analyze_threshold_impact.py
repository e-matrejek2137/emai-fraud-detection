import pandas as pd
import numpy as np
import os

def detect_platform(app_id):
    """Wykrywa platformę aplikacji na podstawie app_id."""
    if str(app_id).isdigit():
        return 'iOS'
    else:
        return 'Android'

def analyze_impact(results_file='audit_results-27135-wrzesien-v5.csv', performance_file='27135-wrzesien.csv'):
    """
    Analizuje wpływ filtrowania aplikacji na podstawie różnych progów
    prawdopodobieństwa bycia 'suspicious', z uwzględnieniem platformy.
    """
    try:
        results_df = pd.read_csv(results_file)
        performance_df = pd.read_csv(performance_file)
    except FileNotFoundError as e:
        print(f"BŁĄD: Nie znaleziono pliku: {e.filename}")
        print("Upewnij się, że oba pliki znajdują się w folderze.")
        return

    # Upewnij się, że kluczowe kolumny istnieją
    required_cols_perf = ['app_id', 'bid_responses', 'imps', 'spend_usd', 'clicks', 'conversions', 'conversions_orderpurchase']
    if not all(col in performance_df.columns for col in required_cols_perf):
        print(f"BŁĄD: Plik '{performance_file}' musi zawierać kolumny: {required_cols_perf}")
        return
        
    required_cols_results = ['app_id', 'final_suspicion_probability']
    if not all(col in results_df.columns for col in required_cols_results):
        print(f"BŁĄD: Plik '{results_file}' musi zawierać kolumny: {required_cols_results}")
        return

    # Dodaj kolumnę platformy jeśli nie istnieje
    if 'platform' not in results_df.columns:
        results_df['platform'] = results_df['app_id'].apply(detect_platform)

    # Połącz dane
    merged_df = pd.merge(performance_df, results_df[['app_id', 'final_suspicion_probability', 'platform']], on='app_id', how='left')
    merged_df['final_suspicion_probability'].fillna(0, inplace=True)

    metric_columns = ['bid_responses', 'imps', 'spend_usd', 'clicks', 'conversions', 'conversions_orderpurchase']
    
    # Sprawdź dostępne platformy
    platforms = merged_df['platform'].unique()
    platforms = [p for p in platforms if pd.notna(p)]
    
    print(f"Znalezione platformy: {platforms}")
    
    # Analiza dla każdej platformy osobno
    for platform in platforms:
        print(f"\n{'='*80}")
        print(f"         ANALIZA DLA PLATFORMY: {platform.upper()}")
        print(f"{'='*80}")
        
        platform_df = merged_df[merged_df['platform'] == platform].copy()
        
        if len(platform_df) == 0:
            print(f"Brak danych dla platformy {platform}")
            continue
            
        # --- Analiza PRZED filtrowaniem dla platformy ---
        totals_before = platform_df[metric_columns].sum()
        
        # Oblicz wyjściowy CTR
        ctr_before = (totals_before['clicks'] / totals_before['imps'] * 100) if totals_before['imps'] > 0 else 0
        
        print(f"  SUMARYCZNE METRYKI PRZED FILTROWANIEM - {platform.upper()}")
        print(f"  Liczba aplikacji: {len(platform_df)}")
        print(totals_before.to_string())
        print(f"\n  Wyjściowy CTR: {ctr_before:.4f}%")
        print()

        # --- Analiza PO filtrowaniu dla różnych progów ---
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

        if analysis_results:
            summary_df = pd.DataFrame(analysis_results)
            print(f"  WPŁYW FILTROWANIA NA METRYKI DLA RÓŻNYCH PROGÓW - {platform.upper()}")
            print(summary_df.to_string(index=False))
        else:
            print(f"  Brak wyników do analizy dla platformy {platform}")
    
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
    print()

    # --- Analiza PO filtrowaniu dla różnych progów (wszystkie platformy) ---
    thresholds = [0.25, 0.5, 0.6, 0.7, 0.75, 0.8, 0.9]
    analysis_results_all = []

    for threshold in thresholds:
        df_after = merged_df[merged_df['final_suspicion_probability'] < threshold]
        
        totals_after = df_after[metric_columns].sum()
        retained_percentage = (totals_after / totals_before_all * 100).fillna(100)
        
        apps_before_count = len(merged_df['app_id'].unique())
        apps_after_count = len(df_after['app_id'].unique())
        apps_filtered_count = apps_before_count - apps_after_count
        apps_filtered_percentage = (apps_filtered_count / apps_before_count) * 100
        
        # Oblicz CTR po filtracji i zmianę
        ctr_after = (totals_after['clicks'] / totals_after['imps'] * 100) if totals_after['imps'] > 0 else 0
        ctr_change = ctr_after - ctr_before_all

        result_row = {
            'Próg (Threshold)': f"< {threshold}",
            'Liczba odfiltrowanych appek': f"{apps_filtered_count} ({apps_filtered_percentage:.1f}%)",
            'Zachowany Spend (%)': f"{retained_percentage['spend_usd']:.2f}%",
            'Zachowane Konwersje (%)': f"{retained_percentage['conversions']:.2f}%",
            'CTR po filtracji (%)': f"{ctr_after:.4f}",
            'Zmiana CTR (p.p.)': f"{ctr_change:+.4f}",
        }
        analysis_results_all.append(result_row)

    summary_df_all = pd.DataFrame(analysis_results_all)
    print(f"  WPŁYW FILTROWANIA NA METRYKI DLA RÓŻNYCH PROGÓW - WSZYSTKIE PLATFORMY")
    print(summary_df_all.to_string(index=False))

if __name__ == "__main__":
    PERFORMANCE_FILE = '27136.csv'
    if os.path.exists(PERFORMANCE_FILE) and not os.path.exists('audit_input.csv'):
        try:
            os.rename(PERFORMANCE_FILE, 'audit_input.csv')
            print(f"Zmieniono nazwę pliku '{PERFORMANCE_FILE}' na 'audit_input.csv' dla spójności.")
        except Exception as e:
            print(f"Nie udało się zmienić nazwy pliku: {e}")
            print("Upewnij się, że plik z danymi biznesowymi nazywa się 'audit_input.csv'.")
    
    analyze_impact()