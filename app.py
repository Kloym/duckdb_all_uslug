import streamlit as st
import duckdb
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import os
import sys
import threading
import time
import webbrowser
from st_aggrid import AgGrid, GridOptionsBuilder, GridUpdateMode, ColumnsAutoSizeMode


st.set_page_config(
    page_title="Аналитика ОМС",
    page_icon="📊",
    layout="wide",
    initial_sidebar_state="expanded",
)

DB_FILE = "insurance_data.duckdb"


@st.cache_resource
def get_db_connection():
    if not os.path.exists(DB_FILE):
        return None
    return duckdb.connect(DB_FILE, read_only=True)


con = get_db_connection()
if not con:
    st.error("❌ База данных не найдена. Запустите скрипт сборки реестров.")
    st.stop()

all_columns = [row[0] for row in con.execute("DESCRIBE consolidated_data").fetchall()]
has_revenue = "Сумма" in all_columns


@st.cache_data(ttl=600)
def get_filter_options():
    months = ["Все"] + [
        r[0]
        for r in con.execute(
            "SELECT DISTINCT source_month FROM consolidated_data WHERE source_month IS NOT NULL"
        ).fetchall()
    ]
    insurances = ["Все"] + [
        r[0]
        for r in con.execute(
            "SELECT DISTINCT source_insurance FROM consolidated_data WHERE source_insurance IS NOT NULL"
        ).fetchall()
    ]
    return months, insurances


available_months, available_insurances = get_filter_options()

with st.sidebar:
    st.image("https://cdn-icons-png.flaticon.com/512/2830/2830305.png", width=60)
    st.header("🎛️ Панель управления")

    filter_month = st.selectbox("📅 Месяц выгрузки", available_months)
    filter_insurance = st.selectbox("🛡️ Страховая компания", available_insurances)

    st.divider()
    st.subheader("Поиск пациента (Профиль)")
    search_patient = st.text_input(
        "Введите номер полиса (SN_POL)...", placeholder="Например: 7768450..."
    )

    st.divider()
    yoy_compare = st.toggle(
        "📈 Включить YoY сравнение (к прошлому месяцу/году)", value=False
    )

conditions = ["1=1"]
params = []
if filter_month != "Все":
    conditions.append("source_month = ?")
    params.append(filter_month)
if filter_insurance != "Все":
    conditions.append("source_insurance = ?")
    params.append(filter_insurance)
if search_patient:
    conditions.append("SN_POL LIKE ?")
    params.append(f"%{search_patient}%")

where_clause = " WHERE " + " AND ".join(conditions)

st.title("🛡️ Executive Dashboard: Реестры ОМС")

kpi_query = f"""
    SELECT 
        COUNT(*) as total_mes,
        COUNT(DISTINCT SN_POL) as total_patients,
        COUNT(DISTINCT IOTD) as active_depts
        {", SUM(CAST(Сумма AS FLOAT)) as total_sum" if has_revenue else ""}
    FROM consolidated_data
    {where_clause}
"""
kpi_data = con.execute(kpi_query, params).fetchone()

col1, col2, col3, col4 = st.columns(4)
with col1:
    st.metric("Количество услуг (строк)", f"{kpi_data[0]:,}".replace(",", " "))
with col2:
    st.metric("Уникальных пациентов", f"{kpi_data[1]:,}".replace(",", " "))
with col3:
    st.metric("Активных отделений", f"{kpi_data[2]:,}".replace(",", " "))
with col4:
    if has_revenue and kpi_data[3]:
        st.metric("Выручка (Сумма)", f"{kpi_data[3]:,.2f} ₽".replace(",", " "))
    else:
        st.metric("Статус БД", "OK 🟢")

st.markdown("---")

tab_grid, tab_abc, tab_sql, tab_patient = st.tabs(
    [
        "⚡ Интерактивный реестр (AG Grid)",
        "💼 ABC-Анализ и Графики",
        "💻 SQL-Песочница",
        "🧑 Карточка пациента",
    ]
)


with tab_grid:
    st.subheader("Матрица данных (Умная таблица)")
    st.caption(
        "Используйте панель справа в таблице (☰) для скрытия/отображения колонок, группировки и фильтрации. Данные можно выгрузить в CSV кликом правой кнопкой мыши."
    )

    df_grid = con.execute(
        f"SELECT * FROM consolidated_data {where_clause} LIMIT 50000", params
    ).df()

    date_cols = [
        c for c in df_grid.columns if "DATE" in c.upper() or "DAT" in c.upper()
    ]
    for c in date_cols:
        df_grid[c] = pd.to_datetime(df_grid[c], errors="coerce").dt.strftime("%d-%m-%Y")

    gb = GridOptionsBuilder.from_dataframe(df_grid)
    gb.configure_default_column(
        enablePivot=True,
        enableValue=True,
        enableRowGroup=True,
        filter=True,
        sortable=True,
    )
    gb.configure_side_bar(filters_panel=True, columns_panel=True)
    gb.configure_pagination(paginationAutoPageSize=False, paginationPageSize=20)
    grid_options = gb.build()

    AgGrid(
        df_grid,
        gridOptions=grid_options,
        enable_enterprise_modules=True,
        update_mode=GridUpdateMode.NO_UPDATE,
        columns_auto_size_mode=ColumnsAutoSizeMode.FIT_ALL_COLUMNS_TO_VIEW,
        theme="alpine",
        height=600,
        width="100%",
    )

with tab_abc:
    st.subheader("Визуальный и Бизнес-анализ")

    c1, c2 = st.columns([1, 2])
    with c1:
        st.markdown("**Распределение пациентов по Отделениям (Топ-10)**")
        df_pie = con.execute(
            f"""
            SELECT IOTD, COUNT(DISTINCT SN_POL) as pats 
            FROM consolidated_data {where_clause} 
            GROUP BY IOTD ORDER BY pats DESC LIMIT 10
        """,
            params,
        ).df()
        fig_pie = px.pie(df_pie, values="pats", names="IOTD", hole=0.4)
        st.plotly_chart(fig_pie, use_container_width=True)

    with c2:
        st.markdown("**ABC-Анализ Отделений (По правилу Парето)**")
        st.info(
            "Показывает, какие отделения приносят основной объем услуг (или выручки). Группа А - 80% объема."
        )

        abc_query = f"""
            SELECT IOTD as "Отделение", COUNT(*) as "Объем"
            FROM consolidated_data {where_clause}
            GROUP BY IOTD ORDER BY "Объем" DESC
        """
        df_abc = con.execute(abc_query, params).df()

        if not df_abc.empty:
            total_vol = df_abc["Объем"].sum()
            df_abc["Доля"] = df_abc["Объем"] / total_vol
            df_abc["Накопленная_доля"] = df_abc["Доля"].cumsum()
            df_abc["Группа ABC"] = df_abc["Накопленная_доля"].apply(
                lambda x: (
                    "A (Ключевые)"
                    if x <= 0.8
                    else ("B (Поддерживающие)" if x <= 0.95 else "C (Хвост)")
                )
            )

            fig_abc = px.bar(
                df_abc.head(25),
                x="Отделение",
                y="Объем",
                color="Группа ABC",
                color_discrete_map={
                    "A (Ключевые)": "#01B574",
                    "B (Поддерживающие)": "#FF7D00",
                    "C (Хвост)": "#E11D48",
                },
            )
            st.plotly_chart(fig_abc, use_container_width=True)

with tab_sql:
    st.subheader("SQL-Редактор (DuckDB)")
    st.markdown("Таблица в базе называется `consolidated_data`.")

    sql_query = st.text_area(
        "Введите SQL запрос:",
        value="SELECT IOTD, COUNT(*) as amount \nFROM consolidated_data \nGROUP BY IOTD \nORDER BY amount DESC \nLIMIT 10;",
        height=150,
    )

    if st.button("🚀 Выполнить SQL", type="primary"):
        try:
            with st.spinner("Выполнение запроса..."):
                sql_result = con.execute(sql_query).df()
                st.success(f"Успешно! Возвращено строк: {len(sql_result)}")
                st.dataframe(sql_result, use_container_width=True, hide_index=True)
        except Exception as e:
            st.error(f"Ошибка в синтаксисе SQL: {e}")

with tab_patient:
    if not search_patient:
        st.info(
            "👈 Введите номер полиса пациента (SN_POL) в боковой панели слева, чтобы увидеть его историю."
        )
    else:
        st.subheader(f"📇 История болезни: {search_patient}")

        pat_df = con.execute(
            f"SELECT * FROM consolidated_data WHERE SN_POL LIKE ?",
            [f"%{search_patient}%"],
        ).df()

        if pat_df.empty:
            st.warning("Пациент не найден.")
        else:
            p_c1, p_c2, p_c3 = st.columns(3)
            p_c1.metric("Всего визитов/услуг", len(pat_df))
            p_c2.metric(
                "Уникальных диагнозов (DS)",
                pat_df["DS"].nunique() if "DS" in pat_df.columns else "Н/Д",
            )
            p_c3.metric("Посещено отделений", pat_df["IOTD"].nunique())

            st.markdown("### Детализация оказанных услуг")
            st.dataframe(pat_df, use_container_width=True, hide_index=True)


def open_browser():
    time.sleep(1.5)
    webbrowser.open_new("http://localhost:8501")


def run():
    if "streamlit" not in sys.modules:
        threading.Thread(target=open_browser, daemon=True).start()
        from streamlit.web import cli as stcli

        sys.argv = [
            "streamlit",
            "run",
            sys.argv[0],
            "--server.port=8501",
            "--server.headless=true",
        ]
        sys.exit(stcli.main())


if __name__ == "__main__":
    run()
