"""ui/tabs/estimates.py — Анализ точности и калибровка T-Shirt размеров."""
import pandas as pd
import plotly.express as px
import streamlit as st
from config import DEFAULT_TEAM_ID, TEAMS, TSHIRT_ORDER, Team
from ui.bento import active_theme_mode, bento_palette, render_plotly
from utils.stats import calc_stats


def _render_overall_calibration(summary_df: pd.DataFrame) -> None:
    st.markdown("#### Завершенные задачи по сторпоинтам")
    st.caption(
        "Учитываются завершённые задачи с первой оценкой XS–XL и чистой работой больше 0 дней. "
        "Чистая работа включает активную аналитику, разработку и тестирование."
    )
    completed = summary_df.loc[summary_df["finished_at"].notna()]
    rows = []
    for size in TSHIRT_ORDER:
        work = completed.loc[completed["task_size"].eq(size), "Чистая работа (д.)"]
        mean, median, p85, count = calc_stats(work)
        rows.append({
            "Размер": size,
            "Задач в расчёте": count,
            "Среднее (д.)": mean if count else None,
            "P50 (д.)": median if count else None,
            "P85 (д.)": p85 if count else None,
        })
    if not any(row["Задач в расчёте"] for row in rows):
        st.info("За выбранный период нет завершённых задач с оценкой XS–XL и измеренным временем работы.")
        return
    st.dataframe(
        pd.DataFrame(rows), use_container_width=True, hide_index=True,
        column_config={
            column: st.column_config.NumberColumn(format="%.2f")
            for column in ("Среднее (д.)", "P50 (д.)", "P85 (д.)")
        },
    )


def render_estimates_tab(
    summary_df: pd.DataFrame,
    qa_iter_df: pd.DataFrame,
    dev_iter_df: pd.DataFrame,
    an_iter_df: pd.DataFrame,
    *,
    team: Team = TEAMS[DEFAULT_TEAM_ID],
    overall_only: bool = False,
):
    if overall_only:
        st.subheader("Оценка задач")
        columns = {"task_size": "Размер задачи"}
        if "task_size_changes" in summary_df.columns:
            columns = {"task_size": "Первая оценка", "task_size_changes": "Изменений оценки"}
            _render_overall_calibration(summary_df)
            st.markdown("#### Общий список задач с оценкой")
            st.caption(
                "В списке есть завершённые и незавершённые задачи. Первая оценка — первое непустое "
                "значение Size. У задач без оценки поле пустое. В счётчик входят смены размера."
            )
        else:
            st.caption("Размер задачи берётся из поля Size при создании задачи.")
        st.dataframe(
            summary_df[["Задача", *columns]].rename(columns=columns),
            use_container_width=True,
            hide_index=True,
        )
        return

    st.subheader("Сопоставление плановых и фактических оценок")
    st.caption(
        "В выборку входят завершённые и незавершённые задачи. "
        "Совпадения и отклонения считаются по задачам, у которых есть обе оценки XS–XL для этапа."
    )

    est_df = summary_df.copy()
    palette = bento_palette(active_theme_mode())

    def eval_accuracy(plan_col: str, fact_col: str, data: pd.DataFrame):
        if plan_col not in data.columns or fact_col not in data.columns:
            return 0, 0.0, 0.0, 0.0
        valid = data[(data[plan_col].isin(TSHIRT_ORDER)) & (data[fact_col].isin(TSHIRT_ORDER))]
        if valid.empty:
            return 0, 0.0, 0.0, 0.0
        total = len(valid)
        order_map = {k: i for i, k in enumerate(TSHIRT_ORDER)}
        exact = (valid[plan_col] == valid[fact_col]).sum()
        under = (valid[fact_col].map(order_map) > valid[plan_col].map(order_map)).sum()
        over = (valid[fact_col].map(order_map) < valid[plan_col].map(order_map)).sum()
        return total, (exact / total * 100), (under / total * 100), (over / total * 100)

    tot_d, acc_d, under_d, _ = eval_accuracy("dev_plan", "dev_fact", est_df)
    tot_q, acc_q, under_q, _ = eval_accuracy("qa_plan", "qa_fact", est_df)
    tot_a, acc_a, under_a, _ = eval_accuracy("an_plan", "an_fact", est_df)

    e1, e2, e3, e4 = st.columns(4)
    acc_parts = [v for v, t in ((acc_d, tot_d), (acc_q, tot_q), (acc_a, tot_a)) if t > 0]
    under_parts = [v for v, t in ((under_d, tot_d), (under_q, tot_q), (under_a, tot_a)) if t > 0]
    avg_acc = sum(acc_parts) / len(acc_parts) if acc_parts else 0.0
    avg_under = sum(under_parts) / len(under_parts) if under_parts else 0.0

    e1.metric("Совпадение плана и факта", f"{avg_acc:.1f}%")
    e2.metric("Недооценка сложности (Факт > План)", f"{avg_under:.1f}%", delta_color="inverse")
    e3.metric("Задач с обеими оценками разработки", f"{tot_d} шт")
    e4.metric("Задач с обеими оценками QA", f"{tot_q} шт")

    st.markdown("---")
    st.markdown("#### Время работы по фактическим размерам задач")
    st.caption("Количество включает все задачи с указанным фактическим размером. Статистика в днях учитывает только положительное время работы на этапе.")

    est_role_qa, est_role_dev, est_role_an = st.tabs([
        "Тестирование",
        "Разработка",
        "Аналитика",
    ])

    def render_calibration(role_name: str, plan_col: str, fact_col: str, days_col: str, data: pd.DataFrame, iter_df: pd.DataFrame = None, core_team: tuple[str, ...] | None = None, actor_col: str = "Исполнитель"):
        col_tbl, col_chart = st.columns([1, 1])
        cal_rows = []
        for sz in TSHIRT_ORDER:
            sub = data[data[fact_col] == sz] if fact_col in data.columns else pd.DataFrame()
            cnt = len(sub)
            if cnt > 0:
                mean_d, med_d, p85_d, _ = calc_stats(sub.get(days_col, pd.Series(dtype=float)))
            else:
                mean_d = med_d = p85_d = 0.0
            cal_rows.append({
                "Размер": sz,
                "Задач (шт)": cnt,
                "Среднее (д.)": round(mean_d, 2),
                "Медиана (д.)": round(med_d, 2),
                "P85 SLE (д.)": round(p85_d, 2),
            })
        cal_df = pd.DataFrame(cal_rows)
        with col_tbl:
            st.markdown(f"**Статистика по фактическим размерам ({role_name})**")
            st.dataframe(cal_df, use_container_width=True, hide_index=True)

        with col_chart:
            valid_counts = []
            for sz in TSHIRT_ORDER:
                p_cnt = (data[plan_col] == sz).sum() if plan_col in data.columns else 0
                f_cnt = (data[fact_col] == sz).sum() if fact_col in data.columns else 0
                valid_counts.append({"Размер": sz, "Тип": "План", "Количество": p_cnt})
                valid_counts.append({"Размер": sz, "Тип": "Факт", "Количество": f_cnt})
            fig_pf = px.bar(
                pd.DataFrame(valid_counts),
                x="Размер",
                y="Количество",
                color="Тип",
                barmode="group",
                title=f"Распределение {role_name}: План vs Факт",
                color_discrete_map={"План": palette["indigo"], "Факт": palette["emerald"]}
            )
            fig_pf.update_layout(height=300)
            render_plotly(fig_pf, key=f"chart_estimates_dist_{role_name}")

        # Эффективность сотрудников по факт-оценке (для всех ролей) — только таблица
        if core_team is not None and iter_df is not None and not iter_df.empty and fact_col in data.columns:
            fact_map = data.set_index("Задача")[fact_col].to_dict()
            iter_enriched = iter_df.copy()
            iter_enriched["fact_value"] = iter_enriched["Задача"].map(fact_map)
            iter_enriched = iter_enriched[iter_enriched["fact_value"].notna() & (iter_enriched["fact_value"] != "")]

            if not iter_enriched.empty:
                # Детальная агрегация: по сотруднику И оценке
                eff = iter_enriched.groupby([actor_col, "fact_value"]).agg(
                    задач=("Задача", "nunique"),
                    сумм_дней=("Раб. дней", "sum"),
                ).reset_index()
                eff["среднее_дней"] = (eff["сумм_дней"] / eff["задач"]).round(2)
                eff = eff.sort_values([actor_col, "fact_value"])
                eff = eff.rename(columns={
                    actor_col: f"ФИО",
                    "fact_value": f"Оценка факт",
                    "задач": "Задач (шт)",
                    "сумм_дней": "Сумма дней",
                    "среднее_дней": f"Среднее время (д.)",
                })
                
                # Фильтруем только core team из config/team.json
                eff = eff[eff["ФИО"].isin(core_team)]
                
                if not eff.empty:
                    # Отдельные таблицы по каждому сотруднику
                    for person in eff["ФИО"].unique():
                        person_data = eff[eff["ФИО"] == person].drop(columns=["ФИО"])
                        st.markdown(f"**{person}**")
                        st.dataframe(person_data, use_container_width=True, hide_index=True)
                else:
                    st.info(f"Нет данных по участникам Core Team для текущего периода.")
            else:
                st.info(f"Нет данных по фактическим оценкам для текущего периода.")

    with est_role_qa:
        render_calibration("QA", "qa_plan", "qa_fact", "В тестировании (дни)", est_df, qa_iter_df, team.qa, "Исполнитель")

    with est_role_dev:
        render_calibration("Разработки", "dev_plan", "dev_fact", "В разработке (д.)", est_df, dev_iter_df, team.dev, "Разработчик")

    with est_role_an:
        render_calibration("Аналитики", "an_plan", "an_fact", "В аналитике (д.)", est_df, an_iter_df, team.analytics, "Аналитик")

    st.markdown("---")
    st.markdown("#### Список задач и их оценок")

    filter_mismatch = st.checkbox("Показать только задачи с несовпадением Плана и Факта", value=False)

    base_cols = ["Задача", "task_size", "an_plan", "an_fact", "В аналитике (д.)", "dev_plan", "dev_fact", "В разработке (д.)", "qa_plan", "qa_fact", "В тестировании (дни)", "Полный Lead Time (д.)"]
    existing_cols = [c for c in base_cols if c in est_df.columns]
    tbl_est = est_df[existing_cols].copy()

    rename_dict = {
        "task_size": "Размер задачи",
        "an_plan": "План Аналитика", "an_fact": "Факт Аналитика", "В аналитике (д.)": "Дней в аналитике",
        "dev_plan": "План Dev", "dev_fact": "Факт Dev", "В разработке (д.)": "Дней в dev",
        "qa_plan": "План QA", "qa_fact": "Факт QA", "В тестировании (дни)": "Дней в QA"
    }
    tbl_est = tbl_est.rename(columns={k: v for k, v in rename_dict.items() if k in tbl_est.columns})

    if filter_mismatch:
        mismatch_mask = pd.Series(False, index=tbl_est.index)
        for plan_name, fact_name in (
            ("План Dev", "Факт Dev"),
            ("План QA", "Факт QA"),
            ("План Аналитика", "Факт Аналитика"),
        ):
            if plan_name in tbl_est.columns and fact_name in tbl_est.columns:
                mismatch_mask |= tbl_est[plan_name].astype(str) != tbl_est[fact_name].astype(str)
        tbl_est = tbl_est[mismatch_mask]

    search_est_q = st.text_input("Быстрый поиск задачи по номеру:", placeholder="Например: 2421", key="search_est_table")
    if search_est_q.strip():
        tbl_est = tbl_est[tbl_est["Задача"].astype(str).str.contains(search_est_q.strip(), case=False, na=False)]

    st.caption(f"Отображено задач: **{len(tbl_est)}** из **{len(est_df)}**")
    st.dataframe(tbl_est, use_container_width=True, hide_index=True)

    csv_est_exp = tbl_est.to_csv(index=False).encode("utf-8-sig")
    st.download_button("Скачать реестр оценок (CSV)", csv_est_exp, "task_estimations.csv", "text/csv")
