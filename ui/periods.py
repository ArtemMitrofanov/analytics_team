"""Выбор и запоминание периода отдельно для каждого раздела."""
from datetime import date

import pandas as pd
import streamlit as st

from data.monthly_metrics import format_month

DateRange = tuple[date, date]


def _remembered_default(key, signature, default, valid):
    settings = st.session_state.setdefault("section_period_settings", {})
    saved = settings.setdefault(key, {})
    # У Streamlit 1.37 изменение значения по умолчанию пересоздаёт виджет.
    # Пока виджет на экране, сохраняем его исходное значение по умолчанию.
    if key not in st.session_state or saved.get("signature") != signature:
        value = saved.get("value", default)
        saved.update(signature=signature, initial=value if valid(value) else default)
    return saved


def _save_period_value(key, valid) -> None:
    value = st.session_state[key]
    if valid(value):
        st.session_state.section_period_settings[key]["value"] = value


def period_selectbox(label, options, *, key, format_func=str, index=0):
    def valid(value):
        return value in options

    saved = _remembered_default(key, tuple(options), options[index], valid)
    return st.selectbox(
        label, options, index=options.index(saved["initial"]), key=key, format_func=format_func,
        on_change=_save_period_value, args=(key, valid),
    )


def period_date_input(label: str, bounds: DateRange, *, key: str) -> DateRange | None:
    first, last = bounds

    def valid(value):
        return len(value) == 2 and first <= value[0] <= value[1] <= last

    saved = _remembered_default(key, bounds, bounds, valid)
    period = st.date_input(
        label, value=saved["initial"], min_value=first, max_value=last, key=key, format="DD.MM.YYYY",
        on_change=_save_period_value, args=(key, valid),
    )
    if len(period) != 2:
        st.info("Выберите начальную и конечную даты.")
        return None
    return period[0], period[1]


def render_section_period(
    months: pd.PeriodIndex, bounds: DateRange, *, key: str, with_grouping: bool = False,
) -> tuple[DateRange | None, bool]:
    columns = st.columns(3 if with_grouping else 2)
    with columns[0]:
        mode = period_selectbox(
            "Период", ["Вся история", "Месяц", "Квартал", "Свой диапазон"], key=f"{key}_mode",
        )

    quarterly = False
    if with_grouping:
        with columns[1]:
            grouping = period_selectbox(
                "Группировка", ["По месяцам", "По кварталам"], key=f"{key}_grouping",
            )
            quarterly = grouping == "По кварталам"

    if mode == "Вся история":
        return None, quarterly

    with columns[-1]:
        if mode == "Свой диапазон":
            selected = period_date_input("Диапазон дат", bounds, key=f"{key}_range")
            if selected is None:
                st.stop()
            return selected, quarterly
        if mode == "Месяц":
            selected_period = period_selectbox(
                "Месяц", list(months), key=f"{key}_month",
                format_func=lambda month: format_month(month.start_time),
            )
        else:
            selected_period = period_selectbox(
                "Квартал", list(months.asfreq("Q").unique()), key=f"{key}_quarter",
                format_func=lambda quarter: f"Q{quarter.quarter} {quarter.year}",
            )
        return (selected_period.start_time.date(), selected_period.end_time.date()), quarterly
