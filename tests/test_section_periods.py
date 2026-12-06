from datetime import date

import pandas as pd
from streamlit.testing.v1 import AppTest


def test_periods_are_restored_by_section_and_team(tmp_path):
    script = tmp_path / "section_periods_app.py"
    script.write_text(
        """from datetime import date
import pandas as pd
import streamlit as st
from ui.periods import render_section_period

section = st.radio("Section", ["overview", "qa"], key="section")
team = st.radio("Team", ["first", "second"], key="team")
period, quarterly = render_section_period(
    pd.period_range("2026-01", "2026-04", freq="M"),
    (date(2026, 1, 1), date(2026, 4, 30)),
    key=f"{team}_{section}",
    with_grouping=section == "overview",
)
st.write(str(quarterly))
st.write(str(period))
""",
        encoding="utf-8",
    )
    app = AppTest.from_file(str(script)).run()
    app.selectbox(key="first_overview_grouping").select("По кварталам").run()
    assert app.markdown[-2].value == "True"
    app.selectbox(key="first_overview_mode").select("Месяц").run()
    app.selectbox(key="first_overview_month").select(pd.Period("2026-02", freq="M")).run()
    assert not app.exception
    assert app.markdown[-1].value == "(datetime.date(2026, 2, 1), datetime.date(2026, 2, 28))"

    app.selectbox(key="first_overview_month").select(pd.Period("2026-03", freq="M"))
    app.radio(key="section").set_value("qa").run()
    assert app.selectbox(key="first_qa_mode").value == "Вся история"
    assert [widget.label for widget in app.selectbox] == ["Период"]
    app.selectbox(key="first_qa_mode").select("Свой диапазон").run()
    app.date_input(key="first_qa_range").set_value((date(2026, 4, 2),)).run()
    assert app.info[0].value == "Выберите начальную и конечную даты."
    assert not app.markdown, "An incomplete range must not render results for the whole history."
    expected = date(2026, 4, 2), date(2026, 4, 5)
    app.date_input(key="first_qa_range").set_value(expected).run()
    assert not app.exception

    app.radio(key="team").set_value("second").run()
    assert app.selectbox(key="second_qa_mode").value == "Вся история"
    app.radio(key="team").set_value("first").run()
    assert app.date_input(key="first_qa_range").value == expected

    app.radio(key="section").set_value("overview").run()
    assert app.selectbox(key="first_overview_mode").value == "Месяц"
    assert str(app.selectbox(key="first_overview_month").value) == "2026-03"
    assert app.selectbox(key="first_overview_grouping").value == "По кварталам"


def test_dynamics_clips_quarters_to_the_selected_dates(tmp_path):
    script = tmp_path / "period_dynamics_app.py"
    script.write_text(
        """from datetime import date
import pandas as pd
import streamlit as st
from ui.tabs.periods import render_periods_tab

summary = pd.DataFrame({
    "Задача": ["before", "inside", "after", "open-active", "open-outside"],
    "finished_at": pd.to_datetime([
        "2026-03-09", "2026-03-12 23:59:59.999", "2026-03-13", None, None,
    ], format="mixed"),
})
render_periods_tab(
    pd.period_range("2026-01", "2026-04", freq="M"),
    summary,
    period=(date(2026, 3, 10), date(2026, 3, 12)),
    active_task_ids=["open-active"],
    quarterly=st.checkbox("Quarterly", key="quarterly"),
)
""",
        encoding="utf-8",
    )
    app = AppTest.from_file(str(script)).run()
    assert not app.exception
    assert app.dataframe[0].value["Период"].tolist() == ["Март 2026", "В работе (не завершено)"]
    app.checkbox(key="quarterly").check().run()
    assert not app.exception
    rows = app.dataframe[0].value
    assert rows["Период"].tolist() == ["Q1 2026", "В работе (не завершено)"]
    assert rows["Задач (шт)"].tolist() == [1, 1]
