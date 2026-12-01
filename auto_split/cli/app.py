import streamlit as st

from auto_split.core.splitwise.utils import initialize_session
from auto_split.core.splitwise.members import (
    choose_members_for_transaction_by_group,
    choose_members_for_transaction_individually,
    display_selected_members,
)
from auto_split.core.splitwise.bill_items import (
    render_transaction_items_table,
    render_bill_info,
    compute_and_display_member_costs,
    render_receipt_uploader,
)
from auto_split.core.splitwise.transactions import (
    post_transaction_to_splitwise,
    render_duplicate_check_panel,
)

st.set_page_config(layout="wide")


def start_application():
    """Renders and orchestrates the main Auto Split Streamlit web application.

    Args:
        None.

    Returns:
        None.
    """
    # Sets product name & version.
    product_name = "Auto Split"
    product_version = "v1.0"

    st.title(product_name)
    st.write("Automate adding transactions to split wise.")
    st.caption(f"Version: {product_version}")

    splitwise_session = initialize_session()
    if not splitwise_session:
        return

    if "confirmed_members" not in st.session_state:
        st.session_state["confirmed_members"] = None
    if "selected_group_id" not in st.session_state:
        st.session_state["selected_group_id"] = None

    if st.session_state["confirmed_members"] is None:
        # Toggle if the transaction is being split with a single user or a group
        is_group = st.toggle(
            "Split with group",
            value=False,
            help="Toggle ON to split with a group, or OFF to split with a single user.",
        )

        selected_group_id = None
        if is_group:
            result = choose_members_for_transaction_by_group(splitwise_session)
            if result:
                selected_members, selected_group_id = result
            else:
                selected_members = []
        else:
            selected_members = choose_members_for_transaction_individually(
                splitwise_session
            )

        if selected_members and st.button("Confirm Members", type="primary"):
            st.session_state["confirmed_members"] = selected_members
            st.session_state["selected_group_id"] = selected_group_id
            st.rerun()

    else:
        display_selected_members(st.session_state["confirmed_members"])
        # 0. Optional receipt OCR/extraction via Gemini
        render_receipt_uploader(
            splitwise_session, st.session_state["confirmed_members"]
        )

        # 1. Total bill input before the table
        bill_name, total_amount, paid_by_id, category_id, bill_date = render_bill_info(
            splitwise_session
        )

        # 2. Itemized split table
        item_rows = render_transaction_items_table(
            st.session_state["confirmed_members"]
        )

        # 3. Compute shares, check discrepancy, and return final member amounts
        final_member_amounts = compute_and_display_member_costs(
            st.session_state["confirmed_members"], item_rows, total_amount
        )

        # 4. Check for similar existing transactions in the same group/friends & date range
        render_duplicate_check_panel(
            splitwise_session=splitwise_session,
            bill_name=bill_name,
            total_amount=total_amount,
            bill_date=bill_date,
            members=st.session_state["confirmed_members"],
            group_id=st.session_state.get("selected_group_id"),
        )

        # 4. Submit transaction only when explicitly clicked
        st.divider()
        if st.button(
            "Submit Transaction to Splitwise",
            type="primary",
            use_container_width=True,
        ):
            success = post_transaction_to_splitwise(
                splitwise_session=splitwise_session,
                bill_name=bill_name,
                total_amount=total_amount,
                paid_by_id=paid_by_id,
                member_amounts=final_member_amounts,
                members=st.session_state["confirmed_members"],
                group_id=st.session_state.get("selected_group_id"),
                category_id=category_id,
                bill_date=bill_date,
                currency_code="USD",
            )
            if success:
                st.balloons()


if __name__ == "__main__":
    start_application()
