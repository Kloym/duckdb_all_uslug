import os
import duckdb
import pandas as pd
from dbfread import DBF

DB_FILE = 'insurance_data.duckdb'
TEST_FOLDER = 'тест_столбиков'
REPORT_FILE = 'отчет_по_столбцам.txt'

def get_data_file(folder_path, prefix):
    for filename in os.listdir(folder_path):
        if filename.upper().startswith(prefix.upper()):
            return os.path.join(folder_path, filename)
    return None

def read_medical_file(file_path):
    if not file_path: return None
    ext = file_path.lower().split('.')[-1]
    if ext in ['xls', 'xlsx']:
        return pd.read_excel(file_path, dtype=str)
    else:
        table = DBF(file_path, encoding='cp866', char_decode_errors='ignore')
        return pd.DataFrame(iter(table)).astype(str)

def generate_report():
    if not os.path.exists(TEST_FOLDER):
        print(f"❌ Ошибка: Папка '{TEST_FOLDER}' не найдена!")
        return

    print("⏳ Собираем данные для отчета...")
    con = duckdb.connect(DB_FILE)
    report_lines = []
    
    try:
        db_columns_info = con.execute("DESCRIBE consolidated_data").fetchall()
        db_columns = sorted([row[0] for row in db_columns_info])
        
        report_lines.append("=" * 60)
        report_lines.append("                 ОТЧЕТ ПО СВЕРКЕ СТОЛБЦОВ")
        report_lines.append("=" * 60 + "\n")
        
        report_lines.append(f"[ БАЗА ДАННЫХ DuckDB ] — Найдено колонок: {len(db_columns)}")
        report_lines.append("-" * 60)
        for col in db_columns:
            report_lines.append(f"  • {col}")
        report_lines.append("\n")

        s_path = get_data_file(TEST_FOLDER, 'S')
        r_path = get_data_file(TEST_FOLDER, 'R')
        d_path = get_data_file(TEST_FOLDER, 'D')
        
        if not (s_path and r_path and d_path):
            print("❌ Ошибка: В папке должны лежать все 3 файла (S, R, D)!")
            return
            
        df_s = read_medical_file(s_path)
        df_r = read_medical_file(r_path)
        df_d = read_medical_file(d_path)

        s_cols_original = sorted(df_s.columns.tolist())
        r_cols_original = sorted(df_r.columns.tolist())
        d_cols_original = sorted(df_d.columns.tolist())
        
        report_lines.append(f"[ ФАЙЛ S ] ({os.path.basename(s_path)}) — Найдено колонок: {len(s_cols_original)}")
        report_lines.append("-" * 60)
        for col in s_cols_original:
            report_lines.append(f"  • {col}")
        report_lines.append("\n")
            
        report_lines.append(f"[ ФАЙЛ R ] ({os.path.basename(r_path)}) — Найдено колонок: {len(r_cols_original)}")
        report_lines.append("-" * 60)
        for col in r_cols_original:
            report_lines.append(f"  • {col}")
        report_lines.append("\n")
            
        report_lines.append(f"[ ФАЙЛ D ] ({os.path.basename(d_path)}) — Найдено колонок: {len(d_cols_original)}")
        report_lines.append("-" * 60)
        for col in d_cols_original:
            report_lines.append(f"  • {col}")
        report_lines.append("\n")

        r_cols_clean = set(col for col in r_cols_original if col != 'RECID')
        d_cols_clean = set(col for col in d_cols_original if col != 'RECID')
        
        missing_columns = []
        for col in df_s.columns:
            if col not in db_columns: missing_columns.append(f"Из файла S: {col}")
                
        for col in r_cols_clean:
            if col not in db_columns and f"{col}_из_R" not in db_columns:
                missing_columns.append(f"Из файла R: {col}")
                
        for col in d_cols_clean:
            if col not in db_columns and f"{col}_из_D" not in db_columns:
                missing_columns.append(f"Из файла D: {col}")

        report_lines.append("=" * 60)
        report_lines.append(" ИТОГОВЫЙ ВЕРДИКТ ")
        report_lines.append("=" * 60)
        
        if not missing_columns:
            report_lines.append("✅ УСПЕХ: Абсолютно все столбцы из трех файлов успешно")
            report_lines.append("перенесены в базу данных (с учетом отсечения лишних RECID).")
        else:
            report_lines.append("⚠️ ВНИМАНИЕ: В базе данных НЕ ХВАТАЕТ следующих колонок:")
            for missing in missing_columns:
                report_lines.append(f"  - {missing}")

        with open(REPORT_FILE, 'w', encoding='utf-8') as f:
            f.write('\n'.join(report_lines))
            
        print(f"✅ Готово! Отчет сохранен в файл: {REPORT_FILE}")
        print("Откройте его в блокноте для проверки.")
                
    except duckdb.CatalogException:
        print("❌ Ошибка: Таблица 'consolidated_data' не найдена. База пустая?")
    except Exception as e:
        print(f"❌ Произошла ошибка: {e}")
    finally:
        con.close()

if __name__ == '__main__':
    generate_report()