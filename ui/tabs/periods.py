"""ui/tabs/periods.py — Динамика метрик по месяцам и кварталам (по дате завершения задачи)."""
import pandas as pd
import plotly.express as px
import streamlit as st

from data.monthly_metrics import format_month
from data.workflow import RELEASED_AT
from ui.bento import active_theme_mode, bento_palette, render_plotly
from ui.periods import DateRange
from utils.stats import calc_stats


def render_periods_tab(
    months: pd.PeriodIndex,
    global_summary_df: pd.DataFrame,
    *,
    period: DateRange | None,
    active_task_ids,
    quarterly: bool,
) -> None:
    st.subheader("Динамика по периодам")
    palette = bento_palette(active_theme_mode())
    finance = RELEASED_AT in global_summary_df.columns
    milestone = "готовности к релизу" if finance else "завершения"
    pending_label = "Без даты готовности к релизу" if finance else "Без даты завершения"
    st.caption(
        f"Строки по месяцам и кварталам группируют задачи по дате {milestone}. "
        f"При выборе дат строка «{pending_label}» включает задачи, у которых менялся статус за этот период."
    )

    buckets = months.asfreq("Q").unique() if quarterly else months
    first, end_exclusive = (
        (pd.Timestamp(period[0]), pd.Timestamp(period[1]) + pd.Timedelta(days=1))
        if period is not None
        else (buckets[0].start_time, (buckets[-1] + 1).start_time)
    )

    if "finished_at" in global_summary_df.columns:
        finished_dt = pd.to_datetime(global_summary_df["finished_at"], errors="coerce")
    else:
        finished_dt = pd.Series(pd.NaT, index=global_summary_df.index)

    compare_rows = []
    for bucket in buckets:
        start = max(bucket.start_time, first)
        end = min((bucket + 1).start_time, end_exclusive)
        if start >= end:
            continue
        in_period = (finished_dt >= start) & (finished_dt < end)
        sp_df = global_summary_df[in_period]

        if not sp_df.empty:
            lt_m, lt_med, lt_p85, _ = calc_stats(sp_df.get("Полный Lead Time (д.)", pd.Series(dtype=float)))
            wt_m, wt_med, wt_p85, _ = calc_stats(sp_df.get("Всего очередей (д.)", pd.Series(dtype=float)))
            wk_m, wk_med, wk_p85, _ = calc_stats(sp_df.get("Чистая работа (д.)", pd.Series(dtype=float)))
            fl_m, fl_med, _, _ = calc_stats(sp_df.get("Сквозной Flow Efficiency (%)", pd.Series(dtype=float)))

            qa_act = sp_df[sp_df.get("В тестировании (дни)", pd.Series(0, index=sp_df.index)) > 0]
            qa_w_m, qa_w_med, qa_w_p85, _ = calc_stats(qa_act.get("В тестировании (дни)", pd.Series(dtype=float)))
            qa_q_m, qa_q_med, qa_q_p85, _ = calc_stats(qa_act.get("Очередь ожидания QA (дни)", pd.Series(dtype=float)))
            qa_c_m, qa_c_med, qa_c_p85, _ = calc_stats(qa_act.get("Циклтайм QA (дни)", pd.Series(dtype=float)))
            qa_fl_m, _, _, _ = calc_stats(qa_act.get("Flow Efficiency QA (%)", pd.Series(dtype=float)))

            dev_act = sp_df[sp_df.get("В разработке (д.)", pd.Series(0, index=sp_df.index)) > 0]
            dev_w_m, dev_w_med, dev_w_p85, _ = calc_stats(dev_act.get("В разработке (д.)", pd.Series(dtype=float)))
            dev_q_m, dev_q_med, dev_q_p85, _ = calc_stats(dev_act.get("Очередь/Код Ревью Dev (д.)", pd.Series(dtype=float)))
            dev_c_m, dev_c_med, dev_c_p85, _ = calc_stats(dev_act.get("Цикл Разработки (д.)", pd.Series(dtype=float)))
            dev_fl_m, _, _, _ = calc_stats(dev_act.get("Flow Разработки (%)", pd.Series(dtype=float)))

            an_act = sp_df[sp_df.get("В аналитике (д.)", pd.Series(0, index=sp_df.index)) > 0]
            an_w_m, an_w_med, an_w_p85, _ = calc_stats(an_act.get("В аналитике (д.)", pd.Series(dtype=float)))
            an_q_m, an_q_med, an_q_p85, _ = calc_stats(an_act.get("Очередь/Ревью Аналитики (д.)", pd.Series(dtype=float)))
            an_c_m, an_c_med, an_c_p85, _ = calc_stats(an_act.get("Цикл Аналитики (д.)", pd.Series(dtype=float)))
            an_fl_m, _, _, _ = calc_stats(an_act.get("Flow Аналитики (%)", pd.Series(dtype=float)))

            compare_rows.append({
                "Период": f"Q{bucket.quarter} {bucket.year}" if quarterly else format_month(bucket.start_time),
                "Задач (шт)": len(sp_df),
                "Lead Time Ср (д.)": round(lt_m, 2),
                "Lead Time Мед (д.)": round(lt_med, 2),
                "Lead Time P85 (д.)": round(lt_p85, 2),
                "Очереди Ср (д.)": round(wt_m, 2),
                "Чистая работа Ср (д.)": round(wk_m, 2),
                "Сквозной Flow (%)": round(fl_m, 1),
                "QA В тестировании Ср (д.)": round(qa_w_m, 2),
                "QA Очередь Ср (д.)": round(qa_q_m, 2),
                "QA Циклтайм Ср (д.)": round(qa_c_m, 2),
                "QA Flow (%)": round(qa_fl_m, 1),
                "Dev В разработке Ср (д.)": round(dev_w_m, 2),
                "Dev Очередь/Ревью Ср (д.)": round(dev_q_m, 2),
                "Dev Цикл Ср (д.)": round(dev_c_m, 2),
                "Dev Flow (%)": round(dev_fl_m, 1),
                "An В аналитике Ср (д.)": round(an_w_m, 2),
                "An Очередь/Ревью Ср (д.)": round(an_q_m, 2),
                "An Цикл Ср (д.)": round(an_c_m, 2),
                "An Flow (%)": round(an_fl_m, 1),
            })

    # Незавершённые задачи — отдельной строкой, чтобы не терять из виду
    not_finished = global_summary_df[
        finished_dt.isna() & global_summary_df["Задача"].isin(active_task_ids)
    ]
    if not not_finished.empty:
        lt_m, lt_med, lt_p85, _ = calc_stats(not_finished.get("Полный Lead Time (д.)", pd.Series(dtype=float)))
        wt_m, _, _, _ = calc_stats(not_finished.get("Всего очередей (д.)", pd.Series(dtype=float)))
        wk_m, _, _, _ = calc_stats(not_finished.get("Чистая работа (д.)", pd.Series(dtype=float)))
        fl_m, _, _, _ = calc_stats(not_finished.get("Сквозной Flow Efficiency (%)", pd.Series(dtype=float)))
        qa_act = not_finished[not_finished.get("В тестировании (дни)", pd.Series(0, index=not_finished.index)) > 0]
        dev_act = not_finished[not_finished.get("В разработке (д.)", pd.Series(0, index=not_finished.index)) > 0]
        an_act = not_finished[not_finished.get("В аналитике (д.)", pd.Series(0, index=not_finished.index)) > 0]
        qa_w_m, _, _, _ = calc_stats(qa_act.get("В тестировании (дни)", pd.Series(dtype=float)))
        qa_q_m, _, _, _ = calc_stats(qa_act.get("Очередь ожидания QA (дни)", pd.Series(dtype=float)))
        qa_c_m, _, _, _ = calc_stats(qa_act.get("Циклтайм QA (дни)", pd.Series(dtype=float)))
        qa_fl_m, _, _, _ = calc_stats(qa_act.get("Flow Efficiency QA (%)", pd.Series(dtype=float)))
        dev_w_m, _, _, _ = calc_stats(dev_act.get("В разработке (д.)", pd.Series(dtype=float)))
        dev_q_m, _, _, _ = calc_stats(dev_act.get("Очередь/Код Ревью Dev (д.)", pd.Series(dtype=float)))
        dev_c_m, _, _, _ = calc_stats(dev_act.get("Цикл Разработки (д.)", pd.Series(dtype=float)))
        dev_fl_m, _, _, _ = calc_stats(dev_act.get("Flow Разработки (%)", pd.Series(dtype=float)))
        an_w_m, _, _, _ = calc_stats(an_act.get("В аналитике (д.)", pd.Series(dtype=float)))
        an_q_m, _, _, _ = calc_stats(an_act.get("Очередь/Ревью Аналитики (д.)", pd.Series(dtype=float)))
        an_c_m, _, _, _ = calc_stats(an_act.get("Цикл Аналитики (д.)", pd.Series(dtype=float)))
        an_fl_m, _, _, _ = calc_stats(an_act.get("Flow Аналитики (%)", pd.Series(dtype=float)))
        compare_rows.append({
            "Период": pending_label,
            "Задач (шт)": len(not_finished),
            "Lead Time Ср (д.)": round(lt_m, 2),
            "Lead Time Мед (д.)": round(lt_med, 2),
            "Lead Time P85 (д.)": round(lt_p85, 2),
            "Очереди Ср (д.)": round(wt_m, 2),
            "Чистая работа Ср (д.)": round(wk_m, 2),
            "Сквозной Flow (%)": round(fl_m, 1),
            "QA В тестировании Ср (д.)": round(qa_w_m, 2),
            "QA Очередь Ср (д.)": round(qa_q_m, 2),
            "QA Циклтайм Ср (д.)": round(qa_c_m, 2),
            "QA Flow (%)": round(qa_fl_m, 1),
            "Dev В разработке Ср (д.)": round(dev_w_m, 2),
            "Dev Очередь/Ревью Ср (д.)": round(dev_q_m, 2),
            "Dev Цикл Ср (д.)": round(dev_c_m, 2),
            "Dev Flow (%)": round(dev_fl_m, 1),
            "An В аналитике Ср (д.)": round(an_w_m, 2),
            "An Очередь/Ревью Ср (д.)": round(an_q_m, 2),
            "An Цикл Ср (д.)": round(an_c_m, 2),
            "An Flow (%)": round(an_fl_m, 1),
        })

    cmp_df = pd.DataFrame(compare_rows)

    if not cmp_df.empty:
        st.markdown("#### Время работы и ожидания по периодам")
        overview_cols = [
            "Период", "Задач (шт)",
            "Lead Time Ср (д.)", "Lead Time Мед (д.)", "Lead Time P85 (д.)",
            "Очереди Ср (д.)", "Чистая работа Ср (д.)", "Сквозной Flow (%)"
        ]
        st.dataframe(cmp_df[overview_cols], use_container_width=True, hide_index=True)

        c_g1, c_g2 = st.columns(2)
        with c_g1:
            fig_lt = px.bar(
                cmp_df,
                x="Период",
                y=["Lead Time Ср (д.)", "Lead Time Мед (д.)", "Lead Time P85 (д.)"],
                barmode="group",
                title="Сквозной Lead Time по периодам (Среднее / Медиана / P85)",
                text_auto=".2f",
                color_discrete_sequence=[palette["indigo"], palette["cyan"], palette["violet"]]
            )
            fig_lt.update_layout(height=360, yaxis_title="Рабочие дни (д.)")
            render_plotly(fig_lt, key="chart_periods_lt")

        with c_g2:
            fig_work_wait = px.bar(
                cmp_df,
                x="Период",
                y=["Чистая работа Ср (д.)", "Очереди Ср (д.)"],
                barmode="group",
                title="Соотношение чистой работы и очередей (д.)",
                text_auto=".2f",
                color_discrete_sequence=[palette["emerald"], palette["rose"]]
            )
            fig_work_wait.update_layout(height=360, yaxis_title="Рабочие дни (д.)")
            render_plotly(fig_work_wait, key="chart_periods_work_wait")

        st.markdown("---")
        st.markdown("#### Время и эффективность потока по этапам")
        st.caption("Для каждого этапа учитываются задачи с положительным временем работы на этом этапе.")

        role_tab_qa, role_tab_dev, role_tab_an = st.tabs([
            "Тестирование",
            "Разработка",
            "Аналитика",
        ])

        with role_tab_qa:
            qa_cmp_cols = ["Период", "QA В тестировании Ср (д.)", "QA Очередь Ср (д.)", "QA Циклтайм Ср (д.)", "QA Flow (%)"]
            st.dataframe(cmp_df[qa_cmp_cols], use_container_width=True, hide_index=True)
            fig_qa_cmp = px.bar(
                cmp_df,
                x="Период",
                y=["QA В тестировании Ср (д.)", "QA Очередь Ср (д.)", "QA Циклтайм Ср (д.)"],
                barmode="group",
                title="Динамика этапа QA (в днях)",
                text_auto=".2f",
                color_discrete_sequence=[palette["emerald"], palette["amber"], palette["indigo"]]
            )
            fig_qa_cmp.update_layout(height=350, yaxis_title="Рабочие дни (д.)")
            render_plotly(fig_qa_cmp, key="chart_periods_qa_cmp")

        with role_tab_dev:
            dev_cmp_cols = ["Период", "Dev В разработке Ср (д.)", "Dev Очередь/Ревью Ср (д.)", "Dev Цикл Ср (д.)", "Dev Flow (%)"]
            st.dataframe(cmp_df[dev_cmp_cols], use_container_width=True, hide_index=True)
            fig_dev_cmp = px.bar(
                cmp_df,
                x="Период",
                y=["Dev В разработке Ср (д.)", "Dev Очередь/Ревью Ср (д.)", "Dev Цикл Ср (д.)"],
                barmode="group",
                title="Динамика этапа разработки (в днях)",
                text_auto=".2f",
                color_discrete_sequence=[palette["indigo"], palette["violet"], palette["cyan"]]
            )
            fig_dev_cmp.update_layout(height=350, yaxis_title="Рабочие дни (д.)")
            render_plotly(fig_dev_cmp, key="chart_periods_dev_cmp")

        with role_tab_an:
            an_cmp_cols = ["Период", "An В аналитике Ср (д.)", "An Очередь/Ревью Ср (д.)", "An Цикл Ср (д.)", "An Flow (%)"]
            st.dataframe(cmp_df[an_cmp_cols], use_container_width=True, hide_index=True)
            fig_an_cmp = px.bar(
                cmp_df,
                x="Период",
                y=["An В аналитике Ср (д.)", "An Очередь/Ревью Ср (д.)", "An Цикл Ср (д.)"],
                barmode="group",
                title="Динамика этапа аналитики (в днях)",
                text_auto=".2f",
                color_discrete_sequence=[palette["cyan"], palette["amber"], palette["emerald"]]
            )
            fig_an_cmp.update_layout(height=350, yaxis_title="Рабочие дни (д.)")
            render_plotly(fig_an_cmp, key="chart_periods_an_cmp")
    else:
        st.info("За выбранный период нет задач для построения динамики.")
