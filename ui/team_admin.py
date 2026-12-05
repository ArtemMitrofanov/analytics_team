"""Окна администратора для создания и управления командами."""
import streamlit as st

from access_control import get_tab_labels
from auth import get_authenticated_user
from db import create_team, delete_team, rename_team


def _check_session(username: str, team_id: str | None = None) -> None:
    # При отправке формы Streamlit перезапускает только диалог.
    # Проверяем сессию перед записью, как при полном перезапуске приложения.
    if get_authenticated_user() != username or (
        team_id is not None and st.session_state.get("team_selector") != team_id
    ):
        st.rerun()


@st.dialog("Создать команду")
def render_create_team() -> None:
    with st.form("create_team"):
        name = st.text_input(
            "Название", max_chars=100,
            help="Если оставить пустым, подставится название из словаря или префикс.",
        )
        project = st.text_input("Префикс issue_id", placeholder="Finance", max_chars=100)
        subsystem = st.text_input(
            "Subsystem (необязательно)", placeholder="МСФО. п00272", max_chars=200,
        )
        submitted = st.form_submit_button("Создать", type="primary")
    if not submitted:
        return

    username = st.session_state.user_name
    _check_session(username)
    try:
        team_id = create_team(username, name, project, subsystem)
    except (ValueError, PermissionError) as exc:
        st.warning(str(exc))
        return

    st.session_state.update(
        preferred_team=team_id,
        team_notice="Команда создана.",
        main_nav=get_tab_labels()["dashboard"],
        show_team_comparison=False,
    )
    st.rerun()


def _team_settings() -> None:
    # Streamlit 1.37 переиспользует функцию фрагмента при открытии того же диалога.
    # Берём выбранную команду из состояния, чтобы не использовать данные прошлого открытия.
    team_id, name, display_label = st.session_state.team_settings
    username = st.session_state.user_name
    with st.form(f"rename_team_{team_id}"):
        new_name = st.text_input("Название команды", value=name, max_chars=100)
        save_name = st.form_submit_button("Сохранить название", type="primary")
    if save_name:
        _check_session(username, team_id)
        try:
            rename_team(username, team_id, new_name)
        except (ValueError, PermissionError) as exc:
            st.warning(str(exc))
        else:
            st.session_state.update(preferred_team=team_id, team_notice="Название сохранено.")
            st.rerun()

    st.markdown("#### Удаление команды")
    with st.form(f"delete_team_{team_id}", clear_on_submit=True):
        confirmed = st.checkbox(f"Подтверждаю удаление команды «{display_label}» и всех её данных")
        remove_team = st.form_submit_button("Удалить команду")
    if not remove_team:
        return
    if not confirmed:
        st.warning("Подтвердите удаление команды и её данных.")
        return

    _check_session(username, team_id)
    try:
        deleted_rows = delete_team(username, team_id)
    except (ValueError, PermissionError) as exc:
        st.warning(str(exc))
        return

    st.session_state.team_notice = (
        f"Команда «{display_label}» удалена. Удалено строк: {deleted_rows:,}."
    )
    st.rerun()


def render_team_settings(team_id: str, name: str, display_label: str) -> None:
    st.session_state.team_settings = team_id, name, display_label
    st.dialog(f"Управление командой: {display_label}")(_team_settings)()
