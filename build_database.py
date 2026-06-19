import os
import glob
import logging
import pandas as pd
import duckdb
from dbfread import DBF


logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] %(message)s',
    datefmt='%Y-%m-%d %H:%M:%S'
)

DB_FILE = 'insurance_data.duckdb'

def get_data_file(folder_path, prefix):
    """
    Ищет файл, имя которого начинается на определенную букву (R, S, D),
    независимо от его расширения (.xlsx, .016, .026, .dbf)
    """
    for filename in os.listdir(folder_path):
        if filename.upper().startswith(prefix.upper()):
            return os.path.join(folder_path, filename)
    return None

def read_medical_file(file_path):
    """
    Функция чтения: определяет формат (Excel или DBF) 
    и возвращает чистый Pandas DataFrame, где все данные представлены как строки.
    """
    if not file_path:
        return None
        
    ext = file_path.lower().split('.')[-1]
    
    try:
        if ext in ['xls', 'xlsx']:
            df = pd.read_excel(file_path, dtype=str)

        else:
            table = DBF(file_path, encoding='cp866', char_decode_errors='ignore')
            df = pd.DataFrame(iter(table))
            df = df.astype(str)

        for col in df.columns:
            df[col] = df[col].str.strip()
            
        return df
            
    except Exception as e:
        logging.error(f"Не удалось прочитать файл {file_path}: {e}")
        return None

def process_pipeline(archive_dir):
    """Основной конвейер сборки аналитической базы данных"""
    if not os.path.exists(archive_dir):
        logging.error(f"Указанная папка архива не найдена по пути: {archive_dir}")
        return

    logging.info(f"Абсолютный путь к обрабатываемому архиву: {archive_dir}")
    logging.info(f"Подключение к локальной базе данных: {DB_FILE}")
    con = duckdb.connect(DB_FILE)
    
    total_rows_inserted = 0
    
    try:
        months = [d for d in os.listdir(archive_dir) if os.path.isdir(os.path.join(archive_dir, d))]
        logging.info(f"Найдено месяцев для обработки: {len(months)} ({', '.join(months)})")
        
        for month in months:
            month_path = os.path.join(archive_dir, month)
            insurances = [d for d in os.listdir(month_path) if os.path.isdir(os.path.join(month_path, d))]
            
            for insurance in insurances:
                folder_path = os.path.join(month_path, insurance)
                s_path = get_data_file(folder_path, 'S')
                r_path = get_data_file(folder_path, 'R')
                d_path = get_data_file(folder_path, 'D')
                
                if not (s_path and r_path and d_path):
                    logging.warning(f"Пропуск папки '{month}/{insurance}': не найден полный комплект файлов (S, R, D)")
                    continue
                
                logging.info(f">>> Слияние реестров: [Месяц: {month}] | [Страховая: {insurance}]")
                
                try:
                    df_s = read_medical_file(s_path)
                    df_r = read_medical_file(r_path)
                    df_d = read_medical_file(d_path)
                    
                    if df_s is None or df_r is None or df_d is None:
                        logging.error(f"Ошибка чтения компонентов в '{month}/{insurance}'. Папка пропущена.")
                        continue

                    df_r = df_r.drop(columns=['RECID'], errors='ignore')
                    df_d = df_d.drop(columns=['RECID'], errors='ignore')

                    merged_df = pd.merge(df_s, df_r, on='SN_POL', how='left', suffixes=('', '_из_R'))
                    merged_df = pd.merge(merged_df, df_d, on='IOTD', how='left', suffixes=('', '_из_D'))

                    merged_df['source_month'] = str(month)
                    merged_df['source_insurance'] = str(insurance)

                    table_exists = con.execute(
                        "SELECT count(*) FROM information_schema.tables WHERE table_name = 'consolidated_data'"
                    ).fetchone()[0] > 0
                    
                    if not table_exists:
                        con.execute("CREATE TABLE consolidated_data AS SELECT * FROM merged_df")
                        logging.info("Инициализирована базовая таблица 'consolidated_data'.")
                    else:
                        existing_cols = [row[0] for row in con.execute("DESCRIBE consolidated_data").fetchall()]
                        for col in merged_df.columns:
                            if col not in existing_cols:
                                con.execute(f'ALTER TABLE consolidated_data ADD COLUMN "{col}" VARCHAR')
                                logging.info(f"В структуру БД добавлена новая колонка: {col}")

                        con.execute(
                            "DELETE FROM consolidated_data WHERE source_month = ? AND source_insurance = ?",
                            (str(month), str(insurance))
                        )
                        con.execute("INSERT INTO consolidated_data BY NAME SELECT * FROM merged_df")
                    
                    rows_count = len(merged_df)
                    total_rows_inserted += rows_count
                    logging.info(f"Успешно добавлено строк: {rows_count}")
                    
                except Exception as e:
                    logging.error(f"Сбой обработки папки '{month}/{insurance}': {str(e)}")
                    continue
                    
        logging.info(f"🎉 Сборка завершена! Всего строк в аналитической базе: {total_rows_inserted}")
        
    except Exception as global_error:
        logging.critical(f"Критический сбой работы скрипта: {str(global_error)}")
    finally:
        con.close()
        logging.info("Сессия базы данных DuckDB успешно закрыта.")

if __name__ == '__main__':
    RELATIVE_PATH = 'Из Архива'
    ABSOLUTE_PATH = os.path.abspath(RELATIVE_PATH)
    
    process_pipeline(ABSOLUTE_PATH)