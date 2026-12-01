import re
from typing import List, Tuple

import streamlit as st
import splitwise
from splitwise.user import Friend

RE_EXTRACT_SPLITWISE_ID = r"ID:\s*(\d+)"


def choose_members_for_transaction_by_group(
    splitwise_session: splitwise.Splitwise,
) -> Tuple[List[Friend], int]:
    """Renders a Streamlit group selector and returns the selected group's members and ID.

    Args:
        splitwise_session: An authenticated `splitwise.Splitwise` client instance used to retrieve groups and group
            membership details.

    Returns:
        A 2-tuple `(members, group_id)` where `members` is a list of `splitwise.user.Friend` objects belonging to the
            selected group and `group_id` is the extracted group ID string (note: annotated as `int` in the signature,
            though `re.findall` returns a `str`), or `None` if no groups are available or fetching fails.
    """
    st.subheader("Group Split")
    try:
        groups = [g for g in splitwise_session.getGroups() if g.getId() != 0]
        if groups:
            group_names = [f"{g.getName()} (ID: {g.getId()})" for g in groups]
            selected_group = st.selectbox("Select Group", options=group_names)
            selected_group_id = re.findall(RE_EXTRACT_SPLITWISE_ID, selected_group)[0]
            selected_group_info = splitwise_session.getGroup(selected_group_id)
            return selected_group_info.getMembers(), selected_group_id
        else:
            st.info("No groups found.")
    except Exception as e:
        st.error(f"Failed to fetch groups: {e}")


def choose_members_for_transaction_individually(
    splitwise_session: splitwise.Splitwise,
    include_current_user: bool = True,
) -> List[Friend]:
    """Renders a Streamlit multi-select widget to choose individual friends for a split.

    Args:
        splitwise_session: An authenticated `splitwise.Splitwise` client instance used to retrieve friends and current
            user details.
        include_current_user: If `True`, prepends the authenticated user (`splitwise_session.getCurrentUser()`) to the
            selected list whenever at least one friend is chosen. Defaults to `True`.

    Returns:
        A list of selected `splitwise.user.Friend` (and optionally `CurrentUser`) objects, an empty list `[]` if no
            friends are selected, or `None` if the user has no friends or an error occurs while fetching them.
    """
    st.subheader("Individual Users Split")
    try:
        friends = splitwise_session.getFriends()
        if friends:
            friends_by_id = {str(f.getId()): f for f in friends}
            friend_options = [
                f"{f.getFirstName()} {f.getLastName() or ''}".strip()
                + (f" ({f.getEmail()})" if f.getEmail() else "")
                + f" (ID: {f.getId()})"
                for f in friends
            ]
            selected_options = st.multiselect(
                "Select Users / Friends", options=friend_options
            )

            if not selected_options:
                return []

            selected_ids = [
                re.findall(RE_EXTRACT_SPLITWISE_ID, opt)[0] for opt in selected_options
            ]
            selected_members = [friends_by_id[uid] for uid in selected_ids]

            # Match group.getMembers() behavior by including the current user
            if include_current_user:
                selected_members.insert(0, splitwise_session.getCurrentUser())
            return selected_members
        else:
            st.info("No friends found.")
    except Exception as e:
        st.error(f"Failed to fetch friends: {e}")


def display_selected_members(members: List[Friend]) -> None:
    """Renders a Streamlit header with member badges and a button to reset selection.

    Args:
        members: A list of `splitwise.user.Friend` (or compatible user) objects representing the confirmed participants
            in the expense split.

    Returns:
        None.
    """
    col_title, col_btn = st.columns([4, 1], vertical_alignment="center")
    with col_title:
        st.subheader(f"Splitting with ({len(members)})")
    with col_btn:
        if st.button("Change", use_container_width=True):
            st.session_state["confirmed_members"] = None
            st.rerun()

    badge_list = []
    for m in members:
        name_parts = [
            part.strip()
            for part in (m.getFirstName(), m.getLastName())
            if part and part.strip()
        ]
        full_name = " ".join(name_parts)
        if full_name:
            badge_list.append(f":gray-badge[**{full_name}** · `{m.getId()}`]")
        else:
            badge_list.append(f":gray-badge[`{m.getId()}`]")
    st.markdown(" ".join(badge_list))
