from typing import Dict, List, Optional
import streamlit as st
import splitwise
from splitwise.category import Category
from splitwise.expense import Expense
from splitwise.user import ExpenseUser, Friend
from datetime import date, datetime, timedelta
from difflib import SequenceMatcher
from typing import Any, Dict, List, Optional
import streamlit as st


def post_transaction_to_splitwise(
    splitwise_session: splitwise.Splitwise,
    bill_name: str,
    total_amount: float,
    paid_by_id: Optional[str],
    member_amounts: Dict[str, float],
    members: List[Friend],
    group_id: Optional[int] = None,
    category_id: Optional[int] = None,
    bill_date: Optional[date] = None,
    item_rows: Optional[List[Dict[str, Any]]] = None,
    currency_code: str = "USD",
) -> bool:
    """Validates, builds, and posts an itemized expense to Splitwise.

    Args:
        splitwise_session: An authenticated `splitwise.Splitwise` client instance used to submit the expense.
        bill_name: Description or title of the expense.
        total_amount: Total cost of the bill (must be greater than `0.0`).
        paid_by_id: Stringified Splitwise user ID of the member who paid the bill, or `None` if unselected.
        member_amounts: Dictionary mapping stringified member IDs to their owed dollar amounts (`float`).
        members: List of `splitwise.user.Friend` (or compatible user) objects participating in the expense.
        group_id: Optional Splitwise group ID; `None` or `0` creates a non-group expense. Defaults to `None`.
        category_id: Optional integer Splitwise category ID to assign to the expense. Defaults to `None`.
        bill_date: Optional `datetime.date` of the transaction, formatted at `12:00:00Z` to prevent timezone-induced day
            shifts. Defaults to `None`.
        item_rows: Optional list of item row dictionaries formatted into the expense's details/notes field via
            `format_itemized_notes`. Defaults to `None`.
        currency_code: Three-letter ISO currency code for the expense. Defaults to `"USD"`.

    Returns:
        `True` if the expense passes validation and is created on Splitwise without errors; `False` if validation fails,
            the API returns errors, or an exception occurs.
    """
    # 1. Pre-flight validation
    if not bill_name or not bill_name.strip():
        st.error("Please enter a **Bill Name** before posting.")
        return False

    if total_amount <= 0:
        st.error("**Total Bill Cost** must be greater than $0.00.")
        return False

    if not paid_by_id:
        st.error("Please select who paid for the bill.")
        return False

    rounded_total = round(float(total_amount), 2)
    rounded_owed_sum = round(sum(float(amt) for amt in member_amounts.values()), 2)

    if abs(rounded_total - rounded_owed_sum) > 0.009:
        st.error(
            f"Cannot post: sum of member shares (${rounded_owed_sum:.2f}) does not match "
            f"Total Bill Cost (${rounded_total:.2f})."
        )
        return False

    expense = Expense()
    expense.setDescription(bill_name.strip())
    expense.setCost(f"{rounded_total:.2f}")
    expense.setCurrencyCode(currency_code)

    if bill_date is not None:
        # Noon UTC prevents US/international timezone offsets from shifting the date by +/- 1 day
        expense.setDate(f"{bill_date.isoformat()}T12:00:00Z")

    if category_id is not None:
        category = Category()
        category.setId(int(category_id))
        expense.setCategory(category)

    if group_id and int(group_id) != 0:
        expense.setGroupId(int(group_id))

    if item_rows:
        itemized_details = format_itemized_notes(item_rows, members)
        if itemized_details:
            expense.setDetails(itemized_details)

    # 3. Attach ExpenseUser entries for payer and participants
    for member in members:
        mid = str(member.getId())
        owed = round(float(member_amounts.get(mid, 0.0)), 2)
        paid = rounded_total if mid == str(paid_by_id) else 0.0

        # Skip members who neither paid nor owe anything
        if paid == 0.0 and owed == 0.0:
            continue

        expense_user = ExpenseUser()
        expense_user.setId(int(mid))
        expense_user.setPaidShare(f"{paid:.2f}")
        expense_user.setOwedShare(f"{owed:.2f}")
        expense.addUser(expense_user)

    # 4. Submit to Splitwise API
    try:
        created_expense, errors = splitwise_session.createExpense(expense)
        if errors:
            st.error(f"Splitwise API Error: {errors.getErrors()}")
            return False

        st.success(
            f"Posted **{created_expense.getDescription()}** "
            f"(${rounded_total:.2f}) to Splitwise! (Expense ID: `{created_expense.getId()}`)"
        )
        return True
    except Exception as e:
        st.error(f"Failed to post transaction to Splitwise: {e}")
        return False


def _name_similarity(a: str, b: str) -> float:
    """Computes normalized string similarity between two descriptions.

    Args:
        a: The first description string to compare.
        b: The second description string to compare.

    Returns:
        A float in `[0.0, 1.0]` representing similarity, where `0.0` indicates no similarity (or an empty input) and
            `1.0` indicates an exact match.
    """
    a_clean, b_clean = a.strip().lower(), b.strip().lower()
    if not a_clean or not b_clean:
        return 0.0
    if a_clean in b_clean or b_clean in a_clean:
        return 0.90
    return SequenceMatcher(None, a_clean, b_clean).ratio()


def find_similar_transactions(
    splitwise_session: splitwise.Splitwise,
    bill_name: str,
    total_amount: float,
    target_date: date,
    members: List[Friend],
    group_id: Optional[int] = None,
    day_window: int = 3,
    amount_tolerance: float = 1.00,
    search_all_user_groups: bool = True,
) -> List[Dict[str, Any]]:
    """Queries Splitwise for potential duplicate expenses near a target date.

    Args:
        splitwise_session: An authenticated `splitwise.Splitwise` client instance used to query groups and expenses.
        bill_name: Description or title of the candidate bill to compare against existing expense descriptions.
        total_amount: Total cost of the candidate bill (`float`).
        target_date: Center `datetime.date` around which the search window is constructed.
        members: List of `splitwise.user.Friend` objects participating in the split; queried individually when
            `search_all_user_groups` is `False` and no `group_id` is specified.
        group_id: Optional Splitwise group ID to scope the search when `search_all_user_groups` is `False`. Defaults to
            `None`.
        day_window: Number of days before and after `target_date` to include in the API query range. Defaults to `3`.
        amount_tolerance: Maximum absolute dollar difference allowed to flag an amount match. Defaults to `1.00`.
        search_all_user_groups: If `True`, queries all visible expenses involving the current user across all groups
            and non-group splits in a single call. Defaults to `True`.

    Returns:
        A list of dictionaries describing matching Splitwise expenses, each
        containing:
            - `id` (`int`): Splitwise expense ID.
            - `description` (`str`): Expense title/description.
            - `cost` (`float`): Expense cost.
            - `currency` (`str`): Three-letter currency code (defaults to `"USD"`).
            - `date` (`str`): ISO date prefix (`YYYY-MM-DD`) or `"Unknown date"`.
            - `group_name` (`str`): Resolved group name or `"Non-group expenses"`.
            - `paid_by` (`str`): Comma-separated payer names or `"Unknown"`.
            - `reasons` (`str`): Human-readable summary of match criteria
              (e.g., `"Exact amount match · Similar name (90%)"`).
    """
    dated_after = datetime.combine(
        target_date - timedelta(days=day_window), datetime.min.time()
    ).isoformat()
    dated_before = datetime.combine(
        target_date + timedelta(days=day_window), datetime.max.time()
    ).isoformat()

    # Build group_id -> group_name lookup so we can label where each match lives
    group_names_by_id: Dict[int, str] = {0: "Non-group expenses"}
    try:
        for g in splitwise_session.getGroups():
            group_names_by_id[int(g.getId())] = g.getName() or f"Group {g.getId()}"
    except Exception:
        pass

    fetched_expenses = []
    seen_ids = set()

    try:
        if search_all_user_groups:
            # Omitting group_id and friend_id fetches all expenses involving the current user
            # across every group and individual split in a single API call.
            expenses = splitwise_session.getExpenses(
                dated_after=dated_after,
                dated_before=dated_before,
                visible=True,
                limit=100,
            )
            for exp in expenses:
                if exp.getId() not in seen_ids:
                    seen_ids.add(exp.getId())
                    fetched_expenses.append(exp)
        elif group_id and int(group_id) != 0:
            expenses = splitwise_session.getExpenses(
                group_id=int(group_id),
                dated_after=dated_after,
                dated_before=dated_before,
                visible=True,
                limit=50,
            )
            for exp in expenses:
                if exp.getId() not in seen_ids:
                    seen_ids.add(exp.getId())
                    fetched_expenses.append(exp)
        else:
            current_user_id = str(splitwise_session.getCurrentUser().getId())
            for member in members:
                mid = str(member.getId())
                if mid == current_user_id:
                    continue
                expenses = splitwise_session.getExpenses(
                    friend_id=int(mid),
                    dated_after=dated_after,
                    dated_before=dated_before,
                    visible=True,
                    limit=50,
                )
                for exp in expenses:
                    if exp.getId() not in seen_ids:
                        seen_ids.add(exp.getId())
                        fetched_expenses.append(exp)
    except Exception as e:
        st.warning(f"Could not check for duplicate transactions: {e}")
        return []

    matches: List[Dict[str, Any]] = []
    for exp in fetched_expenses:
        # Skip Splitwise debt-settlement payments
        if getattr(exp, "getPayment", lambda: False)():
            continue

        exp_desc = exp.getDescription() or ""
        exp_cost = float(exp.getCost() or 0.0)
        exp_date_raw = exp.getDate() or ""
        exp_date_str = exp_date_raw[:10] if exp_date_raw else "Unknown date"

        exp_gid = int(exp.getGroupId() or 0)
        exp_group_name = group_names_by_id.get(exp_gid, f"Group ID: {exp_gid}")

        cost_diff = abs(exp_cost - float(total_amount))
        name_sim = _name_similarity(bill_name, exp_desc)

        is_amount_close = total_amount > 0 and cost_diff <= amount_tolerance
        is_name_close = name_sim >= 0.65

        if is_amount_close or is_name_close:
            reasons = []
            if cost_diff < 0.01:
                reasons.append("Exact amount match")
            elif is_amount_close:
                reasons.append(f"Amount within ${cost_diff:.2f}")
            if is_name_close:
                reasons.append(f"Similar name ({int(name_sim * 100)}%)")

            payers = [
                f"{u.getFirstName()} {u.getLastName() or ''}".strip()
                for u in (exp.getUsers() or [])
                if float(u.getPaidShare() or 0.0) > 0
            ]

            matches.append(
                {
                    "id": exp.getId(),
                    "description": exp_desc,
                    "cost": exp_cost,
                    "currency": exp.getCurrencyCode() or "USD",
                    "date": exp_date_str,
                    "group_name": exp_group_name,
                    "paid_by": ", ".join(payers) if payers else "Unknown",
                    "reasons": " · ".join(reasons),
                }
            )

    return matches


def render_duplicate_check_panel(
    splitwise_session: splitwise.Splitwise,
    bill_name: str,
    total_amount: float,
    bill_date: date,
    members: List[Friend],
    group_id: Optional[int] = None,
) -> None:
    """Renders an interactive Streamlit panel to check for duplicate Splitwise expenses.

    Args:
        splitwise_session: An authenticated `splitwise.Splitwise` client instance used to query Splitwise expense history.
        bill_name: Description or title of the candidate bill to check for name similarity.
        total_amount: Total cost of the candidate bill (`float`) to compare against historical expense amounts.
        bill_date: Center `datetime.date` around which the `+/- day_window` search range is applied.
        members: List of `splitwise.user.Friend` objects participating in the split, used when `"All my groups"` is
            toggled off and no `group_id` is provided.
        group_id: Optional Splitwise group ID to scope the search when `"All my groups"` is toggled off. Defaults to
            `None`.

    Returns:
        None.
    """
    st.divider()
    col_header, col_scope, col_days, col_btn = st.columns(
        [2.5, 1.5, 1.1, 1.4], vertical_alignment="center"
    )

    with col_header:
        st.subheader("Duplicate Transaction Check")
    with col_scope:
        search_all_groups = st.toggle(
            "All my groups",
            value=True,
            key="dup_check_all_groups",
            help="ON checks across every group and friend you belong to; OFF checks only the currently selected group/friends.",
        )
    with col_days:
        day_window = st.number_input(
            "Date Range (± days)",
            min_value=0,
            max_value=30,
            value=3,
            step=1,
            key="dup_check_day_window",
        )
    with col_btn:
        if st.button("Check Similar Transactions", use_container_width=True):
            with st.spinner("Searching Splitwise history..."):
                st.session_state["duplicate_matches"] = find_similar_transactions(
                    splitwise_session=splitwise_session,
                    bill_name=bill_name,
                    total_amount=total_amount,
                    target_date=bill_date,
                    members=members,
                    group_id=group_id,
                    day_window=int(day_window),
                    search_all_user_groups=search_all_groups,
                )
                st.session_state["duplicate_check_ran"] = True

    if st.session_state.get("duplicate_check_ran"):
        matches = st.session_state.get("duplicate_matches", [])
        if matches:
            st.warning(
                f"Found **{len(matches)}** similar transaction(s) within ±{int(day_window)} day(s) of **{bill_date}**:"
            )
            for m in matches:
                st.markdown(
                    f"- **{m['description']}** — **${m['cost']:.2f} {m['currency']}** on `{m['date']}` "
                    f"in **{m['group_name']}** (Paid by: {m['paid_by']} · ID: `{m['id']}`) — *{m['reasons']}*"
                )
        else:
            st.success(
                f"No similar transactions found within ±{int(day_window)} day(s) of **{bill_date}**."
            )


def format_itemized_notes(
    item_rows: List[Dict[str, Any]],
    members: List[Friend],
) -> str:
    """Formats itemized transaction rows into a human-readable Splitwise note string.

    Args:
        item_rows: A list of item row dictionaries (as produced by `render_transaction_items_table`), each containing
            `"name"` (`str`), `"cost"` (`float`), and `"splits"` mapping stringified member IDs to `{"included": bool,
            "shares": Optional[int]}`.
        members: A list of `splitwise.user.Friend` (or compatible user) objects used to resolve stringified member IDs
            to full display names.

    Returns:
        A newline-delimited itemized breakdown string suitable for Splitwise expense details/notes, or an empty string
            `""` if `item_rows` is empty.
    """
    member_names = {
        str(m.getId()): f"{m.getFirstName()} {m.getLastName() or ''}".strip()
        for m in members
    }
    lines = ["Itemized Breakdown:"]
    for idx, row in enumerate(item_rows, start=1):
        name = (row.get("name") or f"Item {idx}").strip()
        cost = float(row.get("cost") or 0.0)
        participants = [
            (
                f"{member_names[mid]} (x{split['shares']})"
                if int(split.get("shares") or 1) > 1
                else member_names[mid]
            )
            for mid, split in row.get("splits", {}).items()
            if split.get("included") and mid in member_names
        ]
        who = ", ".join(participants) if participants else "Unassigned"
        lines.append(f"{idx}. {name} (${cost:.2f}) — {who}")

    return "\n".join(lines) if len(lines) > 1 else ""
