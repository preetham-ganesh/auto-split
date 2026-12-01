import uuid
from typing import Any, Dict, List, Tuple, Optional
import streamlit as st
from splitwise.user import Friend
import splitwise
from datetime import date

from auto_split.core.receipt.extractor import (
    extract_receipt_with_gemini,
    ExtractedReceiptItem,
    ExtractedReceipt,
)


def get_splitwise_categories(splitwise_session: splitwise.Splitwise) -> Dict[str, int]:
    """Fetches Splitwise categories and subcategories as a flat name-to-ID mapping.

    Args:
        splitwise_session: An authenticated `splitwise.Splitwise` client instance used to query the Splitwise API.

    Returns:
        A dictionary mapping formatted category names (e.g., `'Food and drink > Groceries'`) to their corresponding
            integer Splitwise category IDs.

    Raises:
        splitwise.exception.SplitwiseException: If the API request to fetch categories fails or the session is
            unauthorized.
    """
    category_map: Dict[str, int] = {}
    categories = splitwise_session.getCategories()

    for parent in categories:
        parent_name = parent.getName()
        subcategories = parent.getSubcategories()

        if subcategories:
            for sub in subcategories:
                label = f"{parent_name} > {sub.getName()}"
                category_map[label] = int(sub.getId())
        else:
            category_map[parent_name] = int(parent.getId())

    return category_map


def render_bill_info(
    splitwise_session: splitwise.Splitwise,
) -> Tuple[str, float, Optional[str], Optional[int], date]:
    """Fetches Splitwise categories and subcategories as a flat name-to-ID mapping.

    Args:
        splitwise_session: An authenticated `splitwise.Splitwise` client instance used to query the Splitwise API.

    Returns:
        A dictionary mapping formatted category names (e.g., `'Food and drink > Groceries'`) to their corresponding
            integer Splitwise category IDs.

    Raises:
        splitwise.exception.SplitwiseException: If the API request to fetch categories fails or the session is
            unauthorized.
    """
    st.subheader("Bill Info")

    # 1. Cache categories once per session
    if "splitwise_categories" not in st.session_state:
        try:
            st.session_state["splitwise_categories"] = get_splitwise_categories(
                splitwise_session
            )
        except Exception:
            st.session_state["splitwise_categories"] = {}

    category_map: dict[str, int] = st.session_state["splitwise_categories"]
    category_labels = list(category_map.keys())

    # 2. Build payer options from confirmed members
    confirmed_members = st.session_state.get("confirmed_members") or []
    payer_options = {
        f"{_get_member_label(m)} (ID: {m.getId()})": str(m.getId())
        for m in confirmed_members
    }
    payer_labels = list(payer_options.keys())

    saved_payer_id = st.session_state.get("paid_by_id")
    default_payer_idx = 0
    if saved_payer_id and saved_payer_id in payer_options.values():
        default_payer_idx = list(payer_options.values()).index(saved_payer_id)

    # 3. Seed widget keys once so they never collide with default values
    st.session_state.setdefault(
        "bill_name_input", st.session_state.get("bill_name", "")
    )
    st.session_state.setdefault(
        "total_bill_cost_input", float(st.session_state.get("total_bill_cost", 0.0))
    )
    st.session_state.setdefault("bill_category_select", None)
    st.session_state.setdefault("bill_date_input", date.today())

    # 4. Render all 5 inputs in a single row
    col1, col2, col3, col4, col5 = st.columns([1.8, 1.4, 1.0, 1.0, 1.3])

    with col1:
        bill_name = st.text_input(
            "Bill Name",
            placeholder="e.g., Cheesecake Factory",
            key="bill_name_input",
        )

    with col2:
        selected_category_label = st.selectbox(
            "Category",
            options=category_labels,
            placeholder="Select category...",
            key="bill_category_select",
        )

    with col3:
        total_bill = st.number_input(
            "Total Bill Cost",
            min_value=0.0,
            step=1.00,
            format="%.2f",
            key="total_bill_cost_input",
        )

    with col4:
        bill_date = st.date_input(
            "Bill Date",
            key="bill_date_input",
        )

    with col5:
        selected_payer_label = st.selectbox(
            "Paid By",
            options=payer_labels,
            index=default_payer_idx if payer_labels else None,
            key="paid_by_select",
        )

    category_id = (
        category_map.get(selected_category_label) if selected_category_label else None
    )
    paid_by_id = (
        payer_options.get(selected_payer_label) if selected_payer_label else None
    )

    st.session_state["bill_name"] = bill_name.strip()
    st.session_state["total_bill_cost"] = float(total_bill)
    st.session_state["paid_by_id"] = paid_by_id
    st.session_state["category_id"] = category_id

    return bill_name.strip(), float(total_bill), paid_by_id, category_id, bill_date


def _get_member_label(member: Friend) -> str:
    """Formats a human-readable display label for a Splitwise group member.

    Args:
        member: A `splitwise.user.Friend` (or compatible user) object containing first name, last name, and ID getters.

    Returns:
        A formatted display string such as `'Jane Doe'` or `'ID: 12345'`.
    """
    parts = [
        part.strip()
        for part in (member.getFirstName(), member.getLastName())
        if part and part.strip()
    ]
    return " ".join(parts) if parts else f"ID: {member.getId()}"


def _new_item_row(members: List[Friend]) -> Dict[str, Any]:
    """Creates a blank receipt item row state with a unique identifier.

    Args:
        members: A list of `splitwise.user.Friend` objects representing the eligible participants for splitting the item.

    Returns:
        A dictionary representing the initial item row state with keys:
            - `uid` (`str`): A unique UUID4 string identifying the row.
            - `name` (`str`): Item description, initialized to `""`.
            - `cost` (`float`): Item cost, initialized to `0.0`.
            - `splits` (`Dict[str, Dict[str, Any]]`): Mapping of stringified
              member IDs to `{"included": False, "shares": None}`.
    """
    return {
        "uid": str(uuid.uuid4()),
        "name": "",
        "cost": 0.0,
        "splits": {
            str(m.getId()): {"included": False, "shares": None} for m in members
        },
    }


def render_transaction_items_table(members: List[Friend]) -> List[Dict[str, Any]]:
    """Renders an interactive Streamlit table for splitting transaction items among members.

    Args:
        members: A list of `splitwise.user.Friend` objects representing the
            participants available to split each transaction item.

    Returns:
        The updated list of item row dictionaries stored in
        `st.session_state["item_rows"]`, where each dictionary contains:
            - `uid` (`str`): Unique UUID4 row identifier.
            - `name` (`str`): Item description entered by the user.
            - `cost` (`float`): Item cost (`>= 0.0`).
            - `splits` (`Dict[str, Dict[str, Any]]`): Mapping of stringified
              member IDs to `{"included": bool, "shares": Optional[int]}`.
    """
    st.subheader("Transaction Items")

    member_ids = [str(m.getId()) for m in members]

    # Initialize or sync rows in session_state if members list changed
    if "item_rows" not in st.session_state or not st.session_state["item_rows"]:
        st.session_state["item_rows"] = [_new_item_row(members)]
    else:
        for row in st.session_state["item_rows"]:
            for mid in member_ids:
                row["splits"].setdefault(mid, {"included": False, "shares": None})

    # Column proportions: [# (0.5), Item Name (2.2), Cost (1.2), ...per member: (0.45 + 0.85), Delete (0.65)]
    base_widths = [0.5, 2.2, 1.2]
    member_sub_widths = [0.45, 0.85] * len(members)
    delete_width = [0.65]
    col_widths = base_widths + member_sub_widths + delete_width

    # --- 1. HEADER ROW ---
    top_header_widths = (
        base_widths + [sum(member_sub_widths[:2])] * len(members) + delete_width
    )
    top_cols = st.columns(top_header_widths, vertical_alignment="bottom")
    top_cols[0].markdown("**#**")
    top_cols[1].markdown("**Item Name**")
    top_cols[2].markdown("**Cost**")

    for idx, member in enumerate(members):
        top_cols[3 + idx].markdown(f"**{_get_member_label(member)}**")

    # Sub-header row (clarifies Checkbox vs Shares under each member)
    sub_cols = st.columns(col_widths, vertical_alignment="center")
    for idx in range(len(members)):
        base_idx = 3 + (idx * 2)
        sub_cols[base_idx].caption("Split")
        sub_cols[base_idx + 1].caption("Shares")

    st.divider()

    # --- 2. DATA ROWS + DELETE BUTTON + "ADD ROW" ON LAST ROW ONLY ---
    total_rows = len(st.session_state["item_rows"])
    add_new_row = False
    row_uid_to_delete: Optional[str] = None

    for row_idx, row in enumerate(st.session_state["item_rows"]):
        uid = row["uid"]
        cols = st.columns(col_widths, vertical_alignment="center")

        # Column 1: Item #
        cols[0].markdown(f"**{row_idx + 1}**")

        # Column 2: Item Name
        row["name"] = cols[1].text_input(
            "Item Name",
            value=row["name"],
            key=f"name_{uid}",
            label_visibility="collapsed",
            placeholder="e.g., Pizza",
        )

        # Column 3: Cost
        row["cost"] = cols[2].number_input(
            "Cost",
            value=float(row["cost"]),
            min_value=0.0,
            step=0.50,
            format="%.2f",
            key=f"cost_{uid}",
            label_visibility="collapsed",
        )

        # Member Columns: [Checkbox | No. of Shares]
        for m_idx, member in enumerate(members):
            mid = str(member.getId())
            chk_col = cols[3 + (m_idx * 2)]
            shr_col = cols[3 + (m_idx * 2) + 1]

            included = chk_col.checkbox(
                "Include",
                value=row["splits"][mid]["included"],
                key=f"chk_{uid}_{mid}",
                label_visibility="collapsed",
            )
            row["splits"][mid]["included"] = included

            if included:
                current_shares = row["splits"][mid]["shares"]
                default_shares = 1 if current_shares is None else int(current_shares)

                shares = shr_col.number_input(
                    "Shares",
                    value=default_shares,
                    min_value=1,
                    step=1,
                    key=f"shr_{uid}_{mid}",
                    label_visibility="collapsed",
                )
                row["splits"][mid]["shares"] = int(shares)
            else:
                shr_col.text_input(
                    "Shares",
                    value="",
                    placeholder="None",
                    disabled=True,
                    key=f"shr_disabled_{uid}_{mid}",
                    label_visibility="collapsed",
                )
                row["splits"][mid]["shares"] = None

        # Last Column: Delete This Row button
        delete_col = cols[-1]
        if delete_col.button(
            "🗑️",
            key=f"del_row_{uid}",
            help="Delete this row",
            type="tertiary",
        ):
            row_uid_to_delete = uid

        # Only show the add button beneath the final row
        if row_idx == total_rows - 1:
            add_col, _ = st.columns([2, 8])
            if add_col.button(
                f"➕ Add row below #{row_idx + 1}",
                key=f"add_below_{uid}",
                type="tertiary",
            ):
                add_new_row = True

    if row_uid_to_delete is not None:
        st.session_state["item_rows"] = [
            r for r in st.session_state["item_rows"] if r["uid"] != row_uid_to_delete
        ]
        # Keep at least one blank row if the user deleted the only remaining row
        if not st.session_state["item_rows"]:
            st.session_state["item_rows"] = [_new_item_row(members)]
        st.rerun()

    if add_new_row:
        st.session_state["item_rows"].append(_new_item_row(members))
        st.rerun()

    return st.session_state["item_rows"]


def compute_and_display_member_costs(
    members: List[Friend],
    item_rows: List[Dict[str, Any]],
    total_bill_cost: float,
) -> Dict[str, float]:
    """Computes per-member owed amounts from item rows and renders a Streamlit cost breakdown.

    Args:
        members: A list of `splitwise.user.Friend` objects representing the participants in the expense split.
        item_rows: A list of item row dictionaries (as produced by `render_transaction_items_table`), each containing
            `"cost"` (`float`) and `"splits"` mapping stringified member IDs to `{"included": bool, "shares":
            Optional[int]}`.
        total_bill_cost: The total bill amount to reconcile against, including tax, tip, or adjustments.

    Returns:
        A dictionary mapping each member's stringified Splitwise ID to their final owed amount (`float`), rounded to
            two decimal places.
    """
    st.divider()
    st.subheader("Cost Breakdown per Member")

    member_ids = [str(m.getId()) for m in members]
    computed_shares: Dict[str, float] = {mid: 0.0 for mid in member_ids}
    items_total_cost = 0.0
    unassigned_cost = 0.0

    # 1. Calculate per-member share row by row
    for row in item_rows:
        cost = float(row.get("cost") or 0.0)
        items_total_cost += cost

        # Sum shares of checked members in this row
        row_total_shares = sum(
            int(split["shares"])
            for split in row["splits"].values()
            if split.get("included") and split.get("shares")
        )

        if row_total_shares > 0:
            for mid in member_ids:
                split = row["splits"].get(mid, {})
                if split.get("included") and split.get("shares"):
                    share_ratio = int(split["shares"]) / row_total_shares
                    computed_shares[mid] += cost * share_ratio
        else:
            # Row has a cost > 0 but nobody is checked
            unassigned_cost += cost

    # Round individual computed shares to 2 decimal places
    rounded_shares = {mid: round(amt, 2) for mid, amt in computed_shares.items()}
    computed_members_sum = round(sum(rounded_shares.values()), 2)

    # 2. Check for discrepancies (0.009 catches any difference >= $0.01)
    bill_vs_items_diff = round(total_bill_cost - items_total_cost, 2)
    bill_vs_members_diff = round(total_bill_cost - computed_members_sum, 2)

    has_discrepancy = (
        abs(bill_vs_items_diff) > 0.009
        or abs(bill_vs_members_diff) > 0.009
        or unassigned_cost > 0
    )

    # Summary bar comparing Entered Bill Total vs. Sum of Items
    m_col1, m_col2, m_col3 = st.columns(3)
    m_col1.metric("Entered Bill Total", f"${total_bill_cost:.2f}")
    m_col2.metric("Items Table Sum", f"${items_total_cost:.2f}")
    m_col3.metric(
        "Discrepancy",
        f"${bill_vs_members_diff:+.2f}",
        delta=f"{bill_vs_members_diff:+.2f}" if has_discrepancy else "Exact match",
        delta_color="inverse" if has_discrepancy else "normal",
    )

    final_amounts: Dict[str, float] = {}

    # 3. Render Read-Only vs. Editable Member Amounts
    if not has_discrepancy:
        st.success("Totals match! Member shares are locked.")
        cols = st.columns(len(members))
        for idx, member in enumerate(members):
            mid = str(member.getId())
            amt = rounded_shares[mid]
            final_amounts[mid] = amt
            with cols[idx]:
                st.metric(_get_member_label(member), f"${amt:.2f}")
    else:
        reasons = []
        if abs(bill_vs_items_diff) > 0.009:
            reasons.append(
                f"Items sum (${items_total_cost:.2f}) differs from Bill Total (${total_bill_cost:.2f}) by ${bill_vs_items_diff:+.2f}."
            )
        if unassigned_cost > 0:
            reasons.append(f"${unassigned_cost:.2f} in items has no members selected.")
        if (
            abs(bill_vs_members_diff) > 0.009
            and abs(bill_vs_items_diff) <= 0.009
            and unassigned_cost == 0
        ):
            reasons.append(
                f"Rounding difference of ${bill_vs_members_diff:+.2f} detected."
            )

        st.warning(
            "**Discrepancy detected:** "
            + " ".join(reasons)
            + " Adjust member amounts below:"
        )

        # Optional helper button to distribute tax/tip proportionally across members
        if (
            items_total_cost > 0
            and total_bill_cost > 0
            and abs(bill_vs_members_diff) > 0.009
        ):
            if st.button("Auto-adjust proportionally to match Bill Total"):
                scale = (
                    total_bill_cost / computed_members_sum
                    if computed_members_sum > 0
                    else 0
                )
                running_sum = 0.0
                for idx, m_id in enumerate(member_ids):
                    if idx < len(member_ids) - 1:
                        adjusted = round(rounded_shares[m_id] * scale, 2)
                        st.session_state[f"final_amt_{m_id}"] = adjusted
                        running_sum += adjusted
                    else:
                        # Put remaining cents on last member so sum is exact
                        st.session_state[f"final_amt_{m_id}"] = round(
                            total_bill_cost - running_sum, 2
                        )
                st.rerun()

        # Sync widget states BEFORE rendering st.number_input widgets
        if st.session_state.get("_last_rounded_shares") != rounded_shares:
            for m_id in member_ids:
                st.session_state[f"final_amt_{m_id}"] = float(rounded_shares[m_id])
            st.session_state["_last_rounded_shares"] = rounded_shares.copy()

        cols = st.columns(len(members))
        for idx, member in enumerate(members):
            mid = str(member.getId())
            widget_key = f"final_amt_{mid}"

            if widget_key not in st.session_state:
                st.session_state[widget_key] = float(rounded_shares[mid])

            with cols[idx]:
                edited_amt = st.number_input(
                    _get_member_label(member),
                    min_value=0.0,
                    step=0.01,
                    format="%.2f",
                    key=widget_key,
                )
                final_amounts[mid] = round(float(edited_amt), 2)

        edited_sum = round(sum(final_amounts.values()), 2)
        remaining = round(total_bill_cost - edited_sum, 2)
        if abs(remaining) > 0.009:
            st.error(
                f"Adjusted member sum is **${edited_sum:.2f}** (off from ${total_bill_cost:.2f} by **${remaining:+.2f}**)."
            )
        else:
            st.success(f"Adjusted shares now sum to **${edited_sum:.2f}**.")

    return final_amounts


def apply_extracted_receipt_to_state(
    extracted: ExtractedReceipt,
    members: List[Friend],
    category_map: Dict[str, int],
) -> None:
    """Populates Streamlit `session_state` fields and item rows from an extracted receipt.

    Args:
        extracted: An `ExtractedReceipt` model containing structured receipt fields parsed from an image.
        members: A list of `splitwise.user.Friend` objects used to initialize default split structures for each newly
            created item row.
        category_map: A dictionary mapping formatted category names to integer Splitwise category IDs, used to validate
            `extracted.suggested_category`.

    Returns:
        None.
    """
    if extracted.merchant_name:
        st.session_state["bill_name"] = extracted.merchant_name.strip()
        st.session_state["bill_name_input"] = extracted.merchant_name.strip()

    if extracted.total_amount is not None and extracted.total_amount > 0:
        st.session_state["total_bill_cost"] = round(float(extracted.total_amount), 2)
        st.session_state["total_bill_cost_input"] = round(
            float(extracted.total_amount), 2
        )

    if extracted.suggested_category and extracted.suggested_category in category_map:
        st.session_state["bill_category_select"] = extracted.suggested_category
        st.session_state["category_id"] = category_map[extracted.suggested_category]

    if extracted.receipt_date:
        try:
            st.session_state["bill_date_input"] = date.fromisoformat(
                extracted.receipt_date
            )
        except ValueError:
            pass

    # Combine extracted line items with non-zero tax and tip as standardized items
    combined_items = list(extracted.items)

    if extracted.tax is not None and extracted.tax > 0:
        combined_items.append(
            ExtractedReceiptItem(name="Tax", cost=round(float(extracted.tax), 2))
        )

    if extracted.tip is not None and extracted.tip > 0:
        combined_items.append(
            ExtractedReceiptItem(name="Tip", cost=round(float(extracted.tip), 2))
        )

    new_rows = []
    for item in combined_items:
        if not item.name and item.cost is None:
            continue

        row = _new_item_row(members)
        row["name"] = item.name.strip() if item.name else ""
        row["cost"] = round(float(item.cost), 2) if item.cost is not None else 0.0
        new_rows.append(row)

    if new_rows:
        st.session_state["item_rows"] = new_rows
        st.session_state.pop("_last_rounded_shares", None)
        for m in members:
            st.session_state.pop(f"final_amt_{m.getId()}", None)


def render_receipt_uploader(
    splitwise_session: splitwise.Splitwise,
    members: List[Friend],
) -> None:
    """Renders a collapsible Streamlit receipt uploader that extracts items via Gemini.

    Args:
        splitwise_session: An authenticated `splitwise.Splitwise` client instance used to fetch available Splitwise
            categories for item classification.
        members: A list of `splitwise.user.Friend` objects used to initialize default split structures when extracted
            items are applied to state.

    Returns:
        None.
    """
    with st.expander("Scan Receipt with Gemini (Optional)", expanded=False):
        uploaded_file = st.file_uploader(
            "Upload receipt image",
            type=["png", "jpg", "jpeg", "webp"],
            key="receipt_image_uploader",
        )

        if uploaded_file is not None:
            col_preview, col_action = st.columns([1, 2], vertical_alignment="center")
            with col_preview:
                st.image(uploaded_file, caption="Uploaded Receipt", width=220)

            with col_action:
                if st.button("Extract Items from Receipt", type="primary"):
                    # Ensure categories are loaded so Gemini can match them
                    if "splitwise_categories" not in st.session_state:
                        try:
                            st.session_state["splitwise_categories"] = (
                                get_splitwise_categories(splitwise_session)
                            )
                        except Exception:
                            st.session_state["splitwise_categories"] = {}

                    category_map = st.session_state["splitwise_categories"]

                    with st.spinner("Extracting receipt entities with Gemini..."):
                        try:
                            extracted = extract_receipt_with_gemini(
                                uploaded_file,
                                available_categories=list(category_map.keys()),
                            )
                            if extracted:
                                apply_extracted_receipt_to_state(
                                    extracted, members, category_map
                                )
                                st.rerun()
                            else:
                                st.warning("Could not extract data from this receipt.")
                        except Exception as e:
                            st.error(f"Receipt extraction failed: {e}")
