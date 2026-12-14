"""ui/tabs/overview.py — Сквозная воронка поставки и фазы жизненного цикла."""
import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from config import (
    ALL_TRACKED_STATUSES,
    STATUS_ANALYTICS_WAIT,
    STATUS_ANALYTICS_WORK,
    STATUS_ANALYTICS_REVIEW,
    STATUS_DEV_WAIT,
    STATUS_DEV_WORK,
    STATUS_DEV_REVIEW,
    STATUS_QA_WORK,
)
from data.workflow import FINANCE_ACTIVE_STATUSES, FINANCE_EXTRA_STATUSES, RELEASED_AT
from ui.bento import active_theme_mode, bento_palette, render_plotly
from utils.stats import calc_stats


def render_overview_tab(
    summary_df: pd.DataFrame,
    net_day_hours: float = 7.0
):
    finance = RELEASED_AT in summary_df.columns
    title = "Аналитика → Проектирование → Разработка → QA" if finance else "Аналитика → Разработка → QA"
    st.subheader(f"Время прохождения этапов ({title})")
    st.caption(
        "По статусам и этапам могут учитываться незавершённые задачи. "
        "Для Finance сквозные метрики рассчитаны до перехода в «К релизу»."
        if finance else
        "Учитываются завершённые и незавершённые задачи. "
        "Для незавершённых задач показано время по зафиксированным переходам."
    )
    palette = bento_palette(active_theme_mode())
    mean_lead, med_lead, p85_lead, _ = calc_stats(summary_df.get("Полный Lead Time (д.)", pd.Series(dtype=float)))
    mean_wait, med_wait, p85_wait, _ = calc_stats(summary_df.get("Всего очередей (д.)", pd.Series(dtype=float)))
    mean_work, med_work, p85_work, _ = calc_stats(summary_df.get("Чистая работа (д.)", pd.Series(dtype=float)))
    mean_flow, med_flow, p85_flow, _ = calc_stats(summary_df.get("Сквозной Flow Efficiency (%)", pd.Series(dtype=float)))

    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Lead Time до «К релизу»" if finance else "Суммарное время по этапам",
              f"{mean_lead:.2f} д.", f"Мед: {med_lead:.2f} | P85: {p85_lead:.2f}")
    m2.metric("Суммарно очередей", f"{mean_wait:.2f} д.", f"Мед: {med_wait:.2f} | P85: {p85_wait:.2f}", delta_color="inverse")
    m3.metric("Чистая работа", f"{mean_work:.2f} д.", f"Мед: {med_work:.2f} | P85: {p85_work:.2f}")
    m4.metric("Сквозной Flow Efficiency", f"{mean_flow:.1f}%", f"Мед: {med_flow:.1f}% | P85: {p85_flow:.1f}%")

    st.markdown("---")
    st.subheader("Время по статусам в рабочих днях")
    status_stats = []
    statuses = [*ALL_TRACKED_STATUSES, *FINANCE_EXTRA_STATUSES] if finance else ALL_TRACKED_STATUSES
    for st_name in statuses:
        col = f"{st_name} (д.)"
        s = summary_df.get(col, pd.Series(dtype=float))
        mean_v, med_v, p85_v, cnt_v = calc_stats(s)
        phase = (
            "Аналитика"
            if st_name in STATUS_ANALYTICS_WAIT + STATUS_ANALYTICS_WORK + STATUS_ANALYTICS_REVIEW
            else ("Разработка" if st_name in STATUS_DEV_WAIT + STATUS_DEV_WORK + STATUS_DEV_REVIEW else "Тестирование")
        )
        if st_name in FINANCE_EXTRA_STATUSES:
            phase = "Проектирование" if "проектирован" in st_name.casefold() else "Подготовка и ожидание"
        cat = (
            "Работа" if st_name in STATUS_ANALYTICS_WORK + STATUS_DEV_WORK + STATUS_QA_WORK
            or st_name in FINANCE_ACTIVE_STATUSES else "Очередь / Ревью"
        )
        status_stats.append({
            "Этап": phase,
            "Тип": cat,
            "Статус": st_name,
            "Среднее (д.)": round(mean_v, 2),
            "Медиана (д.)": round(med_v, 2),
            "P85 (д.)": round(p85_v, 2),
            "Задач с этапом": cnt_v,
        })
    stat_table_df = pd.DataFrame(status_stats)
    st.dataframe(stat_table_df, use_container_width=True, hide_index=True)

    st.markdown("---")
    st.subheader("Сравнение времени этапов по задачам")
    fig_phases = go.Figure()
    fig_phases.add_trace(
        go.Bar(
            name="Аналитика (Очередь/Ревью)",
            x=summary_df["Задача"],
            y=summary_df.get("Очередь/Ревью Аналитики (д.)", 0),
            marker_color=palette["amber"],
        )
    )
    fig_phases.add_trace(
        go.Bar(
            name="Аналитика (Работа)",
            x=summary_df["Задача"],
            y=summary_df.get("В аналитике (д.)", 0),
            marker_color=palette["cyan"],
        )
    )
    fig_phases.add_trace(
        go.Bar(
            name="Разработка (Очередь/Ревью)",
            x=summary_df["Задача"],
            y=summary_df.get("Очередь/Код Ревью Dev (д.)", 0),
            marker_color=palette["violet"],
        )
    )
    fig_phases.add_trace(
        go.Bar(
            name="Разработка (Работа)",
            x=summary_df["Задача"],
            y=summary_df.get("В разработке (д.)", 0),
            marker_color=palette["indigo"],
        )
    )
    fig_phases.add_trace(
        go.Bar(
            name="QA (Очередь/Доработки)",
            x=summary_df["Задача"],
            y=summary_df.get("Очередь ожидания QA (дни)", 0)
            + summary_df.get("Доработки у dev (дни)", 0),
            marker_color=palette["rose"],
        )
    )
    fig_phases.add_trace(
        go.Bar(
            name="QA (Тестирование)",
            x=summary_df["Задача"],
            y=summary_df.get("В тестировании (дни)", 0),
            marker_color=palette["emerald"],
        )
    )
    fig_phases.update_layout(barmode="stack", xaxis_title="Задача", yaxis_title="Рабочие дни (д.)", height=380)
    render_plotly(fig_phases, key="chart_overview_phases")
