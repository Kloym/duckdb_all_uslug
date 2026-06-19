import os
import glob
import pandas as pd
import duckdb

DB_FILE = 'insurance_data.duckdb'

def process_archive(archive_path, log_callback):
    con = duckdb.connect(DB_FILE)
    
    try:
        months = [d for d in os.listdir(archive_path) if os.path.isdir(os.path.join(archive_path, d))]
        total_processed = 0
        table_exists = False

        tables = con.execute("SHOW TABLES").fetchall()
        if any('consolidated_data' in t for t in tables):
            table_exists = True

        for month in months:
            month_path = os.path.join(archive_path, month)
            insurances = [d for d in os.listdir(month_path) if os.path.isdir(os.path.join(month_path, d))]
            
            for insurance in insurances:
                folder_path = os.path.join(month_path, insurance)
                
                r_files = glob.glob(os.path.join(folder_path, 'R*.xlsx')) + glob.glob(os.path.join(folder_path, 'R*.xls'))
                s_files = glob.glob(os.path.join(folder_path, 'S*.xlsx')) + glob.glob(os.path.join(folder_path, 'S*.xls'))
                d_files = glob.glob(os.path.join(folder_path, 'D*.xlsx')) + glob.glob(os.path.join(folder_path, 'D*.xls'))
                
                if r_files and s_files and d_files:
                    log_callback(f"Слияние: {month} — {insurance}...")

                    df_s = pd.read_excel(s_files[0], dtype=str)
                    df_r = pd.read_excel(r_files[0], dtype=str).drop(columns=['RECID'], errors='ignore')
                    df_d = pd.read_excel(d_files[0], dtype=str).drop(columns=['RECID'], errors='ignore')

                    merged = pd.merge(df_s, df_r, on='SN_POL', how='left', suffixes=('', '_из_R'))
                    merged = pd.merge(merged, df_d, on='IOTD', how='left', suffixes=('', '_из_D'))

                    merged['source_month'] = month
                    merged['source_insurance'] = insurance

                    if not table_exists:
                        con.execute("CREATE TABLE consolidated_data AS SELECT * FROM merged")
                        table_exists = True
                    else:

                        con.execute("INSERT INTO consolidated_data BY NAME SELECT * FROM merged")
                        
                    total_processed += len(merged)
                else:
                    log_callback(f"⚠️ Пропуск: {month}/{insurance} — нет всех 3 файлов.")
                    
        log_callback(f"✅ Готово! Всего загружено строк: {total_processed}")
    except Exception as e:
        log_callback(f"❌ Ошибка: {str(e)}")
    finally:
        con.close()