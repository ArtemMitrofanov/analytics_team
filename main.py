"""main.py — Главная точка входа Streamlit приложения."""
import re
import sys
from collections import Counter
from hashlib import sha256
from pathlib import Path
from time import perf_counter

# Гарантируем регистрацию путей поиска модулей
APP_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = APP_DIR.parent
for path in (str(APP_DIR), str(PROJECT_ROOT)):
    if path not in sys.path:
        sys.path.insert(0, path)

import pandas as pd

from config import (
    CREATION_SIZE_PROJECT, DEFAULT_DEDUCT_HOURS, DEFAULT_WORK_END, DEFAULT_WORK_START,
    TEAMS, is_msfo_team, team_display_label, uses_first_task_size,
)
from data.pipeline import PIPELINE_VERSION, process_all_tasks_cached
from data.workflow import status_event_mask
from ui.periods import period_selectbox, render_section_period
from ui.team_admin import render_create_team, render_team_settings
from ui.tabs.dashboard import render_dashboard_tab
from ui.tabs.team_comparison import render_team_comparison
from ui.tabs.overview import render_overview_tab
from ui.tabs.periods import render_periods_tab
from ui.tabs.estimates import render_estimates_tab
from ui.tabs.deadlines import render_deadlines_tab
from ui.tabs.types import render_types_tab
from ui.tabs.priorities import render_priorities_tab
from ui.tabs.role_view import render_role_tab
from ui.tabs.task_detail import render_task_detail_tab
from ui.bento import inject_theme, render_section_nav, render_sidebar_summary, render_theme_toggle
from db import (
    get_all_events, get_event_months, get_summary_stats, clear_database, get_db_fingerprint, get_dsn,
    get_team_display_names, get_teams,
)
from auth import (
    render_login_page, render_user_info_sidebar
)
from access_control import (
    get_available_tabs, get_tab_labels,
    get_available_team_ids, filter_summary_by_role, filter_iter_df_by_role
)

REQUIRED_COLUMNS = {
    "timestamp", "changed_value", "added_values", "removed_values", "author_full_name"
}
OPTIONAL_COLUMNS = {"issue_id", "iissue_id", "activity_type"}

def validate_csv_schema(df: pd.DataFrame, filename: str) -> tuple[bool, list[str]]:
    """Проверяет наличие обязательных колонок в CSV. Возвращает (is_valid, errors)."""
    missing = REQUIRED_COLUMNS - set(df.columns)
    if missing:
        return False, [f"{filename}: отсутствуют обязательные колонки: {', '.join(sorted(missing))}"]
    return True, []


def team_name_from_issue_id(frame: pd.DataFrame) -> str | None:
    if "issue_id" not in frame:
        return None
    for issue_id in frame["issue_id"].dropna():
        value = str(issue_id).strip()
        if value:
            match = re.fullmatch(r"([^\s]+)-[0-9]+", value)
            return match[1] if match else None
    return None


def run_streamlit_app():
    """Точка входа для Streamlit. Вызывается только при запуске через `streamlit run main.py`."""
    run_started = perf_counter()
    timings: dict[str, float] = {}

    import streamlit as st
    from db import WrongTeamImport, is_file_loaded, load_dataframe_to_db, make_file_hash

    st.set_page_config(
        page_title="Team Process Analytics",
        page_icon=":material/bar_chart:",
        layout="wide",
        initial_sidebar_state="expanded",
    )
    inject_theme()
    title_col, theme_col = st.columns([5, 1], vertical_alignment="center")
    title_col.title("Комплексный процессный аудит")
    with theme_col:
        render_theme_toggle()

    # --- АУТЕНТИФИКАЦИЯ (сразу после title) ---
    if not render_login_page():
        st.stop()

    user_name = st.session_state.user_name
    user_role = st.session_state.user_role
    is_admin = user_role == "admin"
    database_key = sha256(get_dsn().encode()).hexdigest()

    teams = get_teams()
    team_ids = get_available_team_ids(user_name, teams)
    if not team_ids and not is_admin:
        with st.sidebar:
            render_user_info_sidebar()
        st.warning("У вашей учётной записи нет доступа к командам.")
        st.stop()
    imported_names = get_team_display_names(team_ids)
    team_names = {
        team_id: (
            team_display_label(teams[team_id], imported_names.get(team_id))
            if team_id in TEAMS else teams[team_id].name
        )
        for team_id in team_ids
    }
    display_names = team_names
    name_counts = Counter(team_names.values())
    team_names = {
        team_id: f"{name} ({team_id})" if name_counts[name] > 1 else name
        for team_id, name in team_names.items()
    }

    available_tabs = get_available_tabs(user_role)
    tab_labels = get_tab_labels()

    # Динамически создаём навигацию на основе роли
    tabs_to_render = [tab for tab in [
        "dashboard", "overview", "periods", "estimates", "deadlines", "types", "priorities",
        "qa", "dev", "analytics", "detail"
    ] if tab in available_tabs]

    nav_labels = [tab_labels[t] for t in tabs_to_render]
    can_compare = "comparison" in available_tabs
    comparing = can_compare and st.session_state.get("show_team_comparison", False)
    selected_label = st.session_state.get("main_nav", nav_labels[0])
    if selected_label not in nav_labels:
        selected_label = nav_labels[0]
    if not comparing and st.session_state.get("main_nav") != selected_label:
        st.session_state.main_nav = selected_label

    with st.sidebar:
        render_user_info_sidebar()
        preferred_team = st.session_state.pop("preferred_team", None)
        if preferred_team in team_ids:
            st.session_state.team_selector = preferred_team
        elif st.session_state.get("team_selector") not in team_ids:
            st.session_state.team_selector = team_ids[0] if team_ids else None
        open_create = open_settings = False
        if is_admin:
            label_col, create_col, settings_col = st.columns([1.0, 0.25, 0.25], gap="small")
            label_col.markdown('<span class="team-picker-label">Команда</span>', unsafe_allow_html=True)
            open_create = create_col.button(
                ":material/add: *Создать команду*", key="open_create_team", help="Создать команду",
            )
            open_settings = settings_col.button(
                ":material/edit: *Управление командой*", key="open_team_settings",
                help="Управление командой", disabled=st.session_state.team_selector is None,
            )
        team_id = st.selectbox(
            "Команда", team_ids, index=None, format_func=team_names.__getitem__, key="team_selector",
            disabled=not team_ids, label_visibility="collapsed" if is_admin else "visible",
        )
        team_notice = st.session_state.pop("team_notice", None)
        if team_notice:
            st.success(team_notice)
        if is_admin:
            if open_create:
                render_create_team()
            elif open_settings and team_id is not None:
                render_team_settings(team_id, display_names[team_id], team_names[team_id])
        if can_compare and team_ids:
            if comparing:
                next_navigation = {
                    "show_team_comparison": False,
                    "main_nav": st.session_state.get("return_team_section", nav_labels[0]),
                }
            else:
                next_navigation = {
                    "show_team_comparison": True,
                    "return_team_section": selected_label,
                }
            st.button(
                "Вернуться к команде" if comparing else tab_labels["comparison"],
                use_container_width=True,
                on_click=st.session_state.update,
                args=(next_navigation,),
            )

    if team_id is None:
        st.info("Создайте команду в боковой панели, чтобы начать работу.")
        return

    if comparing:
        def comparison_summary(compared_id: str) -> pd.DataFrame:
            window = DEFAULT_WORK_END - DEFAULT_WORK_START
            net_hours = window - DEFAULT_DEDUCT_HOURS
            return process_all_tasks_cached(
                get_db_fingerprint(team_id=compared_id),
                DEFAULT_WORK_START, DEFAULT_WORK_END, net_hours / window, net_hours,
                pipeline_version=PIPELINE_VERSION, database_key=database_key,
                team_id=compared_id, core_qa=teams[compared_id].qa,
                first_task_size=uses_first_task_size(teams[compared_id]),
                msfo_release=is_msfo_team(teams[compared_id]),
            )[0]

        render_team_comparison(
            team_names,
            lambda selected_id: get_summary_stats(team_id=selected_id),
            comparison_summary,
            lambda selected_id: get_event_months(team_id=selected_id),
        )
        return

    nav_col, content_col = st.columns([1, 4])
    with nav_col:
        selected_label = render_section_nav({tab: tab_labels[tab] for tab in tabs_to_render})

    selected_key = tabs_to_render[nav_labels.index(selected_label)]
    team = teams[team_id]
    team_name = team_names[team_id]
    stats_started = perf_counter()
    stats = get_summary_stats(team_id=team_id)
    timings["db_stats"] = perf_counter() - stats_started

    if selected_key == "dashboard":
        months_started = perf_counter()
        periods_m = pd.PeriodIndex(get_event_months(team_id=team_id), freq="M")
        timings["event_months"] = perf_counter() - months_started
    else:
        full_raw_df = get_all_events(team_id=team_id)
        timestamps = full_raw_df["timestamp"]
        periods_m = pd.PeriodIndex(timestamps.dropna().dt.to_period("M").unique(), freq="M").sort_values()

    show_upload = is_admin and selected_key == "dashboard"
    with content_col:
        if show_upload:
            team_col, upload_col = st.columns([4, 1], vertical_alignment="center")
            team_col.header(team_name)
            upload_panel = upload_col.popover(":material/upload: Загрузить CSV")
            with upload_panel, st.form(f"upload_{team_id}", clear_on_submit=True):
                uploaded_files = st.file_uploader(
                    "CSV-файлы журнала задач", type=["csv"], accept_multiple_files=True,
                )
                submitted = st.form_submit_button("Загрузить в команду", type="primary")
            if submitted and not uploaded_files:
                upload_panel.info("Выберите хотя бы один CSV-файл.")
        else:
            st.header(team_name)
            if selected_key != "dashboard":
                period_controls = st.container()

    with st.sidebar:
        with st.container():
            st.markdown('<h3 class="sidebar-analysis-title">Параметры анализа</h3>', unsafe_allow_html=True)
            work_start_h = st.number_input("Начало дня (час)", 0, 23, team.work_start, key=f"work_start_{team_id}")
            work_end_h = st.number_input("Конец дня (час)", 0, 23, team.work_end, key=f"work_end_{team_id}")
            deduct_hours = st.number_input("Обед + созвоны (часов)", 0.0, 8.0, team.deduct_hours, key=f"deduct_{team_id}")
        day_window = max(1.0, float(work_end_h - work_start_h))
        net_day_hours = max(1.0, day_window - deduct_hours)
        net_ratio = net_day_hours / day_window

        summary_rows = [
            ("Строки", f"{stats['total_rows']:,}".replace(",", " ")),
            ("Задачи", f"{stats['unique_tasks']:,}".replace(",", " ")),
            ("Файлы", f"{stats['loaded_files']:,}".replace(",", " ")),
        ]
        if stats['last_load']:
            last_load = pd.Timestamp(stats["last_load"])
            if last_load.tzinfo is not None:
                last_load = last_load.tz_convert("Asia/Yekaterinburg")
            summary_rows.append(("Последняя загрузка", last_load.strftime("%d.%m.%Y %H:%M")))
        render_sidebar_summary("Данные команды", summary_rows)

        if is_admin:
            if st.button("Очистить данные команды", type="secondary", key=f"clear_{team_id}"):
                clear_database(team_id=team_id)
                st.success("Данные команды удалены")
                st.rerun()

    if show_upload:
        with content_col:
            import_message = st.session_state.pop("team_import_message", None)
            if import_message:
                added, errors, warnings = import_message
                st.success(f"Добавлено строк: {added}")
                for error in errors:
                    st.error(error)
                for warning in warnings:
                    st.warning(warning)
        if submitted and uploaded_files:
            with upload_panel, st.spinner("Импортируем CSV…"):
                errors = []
                warnings = []
                added = 0
                for file in uploaded_files:
                    file_hash = make_file_hash(file.getvalue())
                    if is_file_loaded(file_hash, team_id=team_id):
                        continue
                    try:
                        try:
                            frame = pd.read_csv(file, on_bad_lines="skip", low_memory=False)
                        except pd.errors.ParserError:
                            file.seek(0)
                            frame = pd.read_csv(file, sep=None, engine="python", on_bad_lines="skip")
                    except (UnicodeError, pd.errors.ParserError, pd.errors.EmptyDataError) as exc:
                        errors.append(f"{file.name}: {exc}")
                        continue
                    valid, validation_errors = validate_csv_schema(frame, file.name)
                    if not valid:
                        errors.extend(validation_errors)
                        continue
                    frame["task_identifier"] = frame.get(
                        "issue_id", frame.get("iissue_id", Path(file.name).stem)
                    )
                    try:
                        added += load_dataframe_to_db(
                            frame, file.name, file_hash, team_id=team_id,
                            team_name=team_name_from_issue_id(frame),
                        )
                    except WrongTeamImport as exc:
                        warnings.append(f"{file.name}: {exc}")
            if added:
                st.session_state["team_import_message"] = (added, errors, warnings)
                st.rerun()
            for error in errors:
                upload_panel.error(error)
            for warning in warnings:
                upload_panel.warning(warning)
            if not (errors or warnings):
                upload_panel.info("Новые строки не добавлены.")

    if len(periods_m) == 0:
        if is_admin:
            if selected_key == "dashboard":
                st.info("База пуста. Загрузите CSV-файлы для начала анализа.")
            else:
                st.info("База пуста. Откройте «Дашборд», чтобы загрузить CSV.")
        else:
            st.warning("Данных нет. Обратитесь к администратору для загрузки данных.")
        st.stop()

    period = None
    if selected_key != "dashboard":
        bounds = timestamps.min().date(), timestamps.max().date()
        period_key = f"period_{team_id}_{selected_key}"
        with period_controls:
            if selected_key == "detail":
                with st.expander("Период активности"):
                    period = render_section_period(periods_m, bounds, key=period_key)
            else:
                period = render_section_period(periods_m, bounds, key=period_key)
                if selected_key == "periods":
                    scale_col, _ = st.columns(2)
                    with scale_col:
                        compare_scale = period_selectbox(
                            "Группировка", ["По месяцам", "По кварталам"], key=f"{period_key}_grouping",
                        )
                elif selected_key in {"overview", "estimates", "deadlines", "types", "priorities"}:
                    st.caption("При выборе дат учитываются задачи, у которых менялся статус в этот период.")

    fingerprint_started = perf_counter()
    db_fingerprint = get_db_fingerprint(team_id=team_id)
    timings["db_fingerprint"] = perf_counter() - fingerprint_started
    pipeline_started = perf_counter()
    (
        global_summary_df,
        all_qa_iters,
        all_dev_iters,
        all_an_iters,
        all_dev_revs,
        all_an_revs,
        all_reworks,
        all_qa_waits,
    ) = process_all_tasks_cached(
        db_fingerprint, work_start_h, work_end_h, net_ratio, net_day_hours,
        pipeline_version=PIPELINE_VERSION, database_key=database_key,
        team_id=team_id, core_qa=team.qa, first_task_size=uses_first_task_size(team), _timings=timings,
    )
    timings["pipeline"] = perf_counter() - pipeline_started

    if selected_key == "dashboard":
        dashboard_started = perf_counter()
        with content_col:
            render_dashboard_tab(global_summary_df, data_months=periods_m, timings=timings, team_id=team_id)
        timings["dashboard"] = perf_counter() - dashboard_started
        timings["total"] = perf_counter() - run_started
        cache_status = "miss" if "pipeline_events" in timings else "hit"
        durations = " ".join(f"{stage}_ms={seconds * 1000:.1f}" for stage, seconds in timings.items())
        print(f"dashboard_perf cache={cache_status} {durations}", file=sys.stderr, flush=True)
        return

    # Нормализация колонок для фильтрации и вкладок
    if "task_identifier" not in full_raw_df.columns:
        full_raw_df["task_identifier"] = full_raw_df["task_id"]

    start_date, end_date = period if period is not None else (None, None)
    if period is None:
        active_tids = global_summary_df["Задача"].dropna().unique()
    else:
        active_events = full_raw_df[
            (full_raw_df["timestamp"].dt.date >= start_date)
            & (full_raw_df["timestamp"].dt.date <= end_date)
            & status_event_mask(full_raw_df)
        ]
        active_tids = active_events["task_identifier"].dropna().unique()

    if selected_key == "periods":
        with content_col:
            render_periods_tab(
                periods_m, global_summary_df, period=period, active_task_ids=active_tids,
                quarterly=compare_scale == "По кварталам",
            )
        return

    summary_df = global_summary_df[global_summary_df["Задача"].isin(active_tids)].copy()
    qa_iter_df = all_qa_iters[all_qa_iters["Задача"].isin(active_tids)].copy() if not all_qa_iters.empty else all_qa_iters
    dev_iter_df = all_dev_iters[all_dev_iters["Задача"].isin(active_tids)].copy() if not all_dev_iters.empty else all_dev_iters
    an_iter_df = all_an_iters[all_an_iters["Задача"].isin(active_tids)].copy() if not all_an_iters.empty else all_an_iters
    dev_rev_df = all_dev_revs[all_dev_revs["Задача"].isin(active_tids)].copy() if not all_dev_revs.empty else all_dev_revs
    an_rev_df = all_an_revs[all_an_revs["Задача"].isin(active_tids)].copy() if not all_an_revs.empty else all_an_revs
    reworks_df = all_reworks[all_reworks["Задача"].isin(active_tids)].copy() if not all_reworks.empty else all_reworks
    qa_wait_df = all_qa_waits[all_qa_waits["Задача"].isin(active_tids)].copy() if not all_qa_waits.empty else all_qa_waits

    if summary_df.empty and selected_key not in {"qa", "detail"}:
        with content_col:
            st.warning("В выбранном периоде нет движения по статусам.")
    else:
        # Фильтруем данные по роли
        summary_df = filter_summary_by_role(summary_df, user_role, user_name)
        qa_iter_df = filter_iter_df_by_role(qa_iter_df, user_role, user_name)
        dev_iter_df = filter_iter_df_by_role(dev_iter_df, user_role, user_name)
        an_iter_df = filter_iter_df_by_role(an_iter_df, user_role, user_name)

        with content_col:
            if selected_key == "overview":
                render_overview_tab(summary_df, net_day_hours=net_day_hours)

            elif selected_key == "estimates":
                render_estimates_tab(
                    summary_df, qa_iter_df, dev_iter_df, an_iter_df, team=team,
                    overall_only=(team.project or imported_names.get(team_id, team.name)) == CREATION_SIZE_PROJECT,
                )

            elif selected_key == "deadlines":
                render_deadlines_tab(summary_df)

            elif selected_key == "types":
                render_types_tab(summary_df)

            elif selected_key == "priorities":
                render_priorities_tab(summary_df)

            elif selected_key == "qa":
                render_role_tab(
                    role_title="QA",
                    queue_events=full_raw_df,
                    queue_team_id=team_id,
                    work_status_col="В тестировании (дни)",
                    queue_status_col="Очередь ожидания QA (дни)",
                    cycle_col="Циклтайм QA (дни)",
                    flow_col="Flow Efficiency QA (%)",
                    table_cols=["Задача", "В тестировании (дни)", "Очередь ожидания QA (дни)", "Циклтайм QA (дни)", "Flow Efficiency QA (%)"],
                    iter_df=qa_iter_df,
                    rev_df=pd.DataFrame(),
                    wait_df=qa_wait_df,
                    summary_df=summary_df,
                    actor_col_name="Исполнитель",
                    net_day_hours=net_day_hours,
                    reworks_df=reworks_df,
                    role_key="qa",
                    start_date=start_date,
                    end_date=end_date,
                    work_start_h=work_start_h,
                    work_end_h=work_end_h,
                    net_ratio=net_ratio,
                    global_summary_df=global_summary_df,
                )

            elif selected_key == "dev":
                render_role_tab(
                    role_title="Разработка",
                    work_status_col="В разработке (д.)",
                    queue_status_col="Очередь/Код Ревью Dev (д.)",
                    cycle_col="Цикл Разработки (д.)",
                    flow_col="Flow Разработки (%)",
                    table_cols=["Задача", "К разработке (д.)", "В разработке (д.)", "К ревью (разработка) (д.)", "Ревью кода (д.)", "Цикл Разработки (д.)", "Flow Разработки (%)"],
                    iter_df=dev_iter_df,
                    rev_df=dev_rev_df,
                    summary_df=summary_df,
                    actor_col_name="Разработчик",
                    net_day_hours=net_day_hours,
                    role_key="dev",
                    start_date=start_date,
                    end_date=end_date,
                    work_start_h=work_start_h,
                    work_end_h=work_end_h,
                    net_ratio=net_ratio,
                    wait_col="К разработке (д.)",
                    rev_col="Ревью кода (д.)",
                    global_summary_df=global_summary_df,
                )

            elif selected_key == "analytics":
                render_role_tab(
                    role_title="Аналитика",
                    work_status_col="В аналитике (д.)",
                    queue_status_col="Очередь/Ревью Аналитики (д.)",
                    cycle_col="Цикл Аналитики (д.)",
                    flow_col="Flow Аналитики (%)",
                    table_cols=["Задача", "К аналитике (д.)", "В аналитике (д.)", "К ревью (аналитика) (д.)", "Ревью аналитики (д.)", "Цикл Аналитики (д.)", "Flow Аналитики (%)"],
                    iter_df=an_iter_df,
                    rev_df=an_rev_df,
                    summary_df=summary_df,
                    actor_col_name="Аналитик",
                    net_day_hours=net_day_hours,
                    role_key="an",
                    start_date=start_date,
                    end_date=end_date,
                    work_start_h=work_start_h,
                    work_end_h=work_end_h,
                    net_ratio=net_ratio,
                    wait_col="К аналитике (д.)",
                    rev_col="Ревью аналитики (д.)",
                    global_summary_df=global_summary_df,
                )

            elif selected_key == "detail":
                # Для детализации используем global_summary_df и все задачи (не отфильтрованные по роли)
                render_task_detail_tab(global_summary_df, active_tids)


if __name__ == "__main__":
    # Запуск только при прямом вызове python main.py (не при импорте в тестах)
    import streamlit as st
    from streamlit.runtime.scriptrunner import get_script_run_ctx
    
    if get_script_run_ctx() is not None:
        run_streamlit_app()
