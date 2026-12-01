# Auto-split

An automated expense-splitting web application built with **Python**, **Streamlit**, **Google Gemini**, and the **Splitwise SDK**. `auto-split` streamlines creating itemized Splitwise transactions by scanning receipts (including iPhone `.heic` photos), calculating share-based splits per item, resolving tax/tip discrepancies, checking for duplicate expenses across your Splitwise groups, and posting itemized summaries directly to Splitwise.

---

## Features

- **Flexible Member Selection**: Split bills with an entire Splitwise group or select individual friends (automatically including your own Splitwise account).
- **AI Receipt Scanning (Gemini Structured Outputs)**: Upload receipt images (`.png`, `.jpg`, `.jpeg`, `.webp`) to extract the merchant name, transaction date, Splitwise category, subtotal, tax, tip, grand total, and line items—leaving ambiguous fields blank rather than guessing.
- **Interactive Item-Level Splitting**: Assign items to specific participants with custom share multipliers, dynamically add or delete rows, and manage tax and tip as dedicated line items.
- **Discrepancy Detection & Proportional Adjustment**: Automatically compares the itemized table sum against the entered total bill cost, flags rounding or unassigned-cost differences, offers one-click proportional scaling, and unlocks per-member overrides when needed.
- **Cross-Group Duplicate Detection**: Searches your Splitwise expense history within a configurable $\pm$ day range across all of your groups (or only the active group/friends) using fuzzy description matching and amount tolerances before posting.
- **One-Click Splitwise Posting**: Posts the balanced transaction with the exact receipt date, Splitwise category, payer assignment, and a formatted line-by-line itemized breakdown in the expense notes.

---

## Project Structure

```text
auto-split/
├── auto_split/
│   ├── cli/
│   │   └── app.py                  # Main Streamlit application entrypoint
│   └── core/
│       ├── receipt/
│       │   └── extractor.py        # Gemini API structured receipt extraction & HEIC support
│       └── splitwise/
│           ├── bill_items.py       # Bill metadata UI, receipt uploader, item table & share math
│           ├── members.py          # Group & individual friend selection UI
│           ├── transactions.py     # Duplicate transaction checker, itemized notes & Splitwise posting
│           └── utils.py            # Splitwise API client initialization
├── pyproject.toml
├── poetry.lock
└── README.md
```

## Prerequisites

Python: >= 3.11

Poetry: For dependency and virtual environment management

Splitwise API Credentials: Consumer Key, Consumer Secret, and API Key from the Splitwise Developer Portal

Google Gemini API Key: From Google AI Studio

## Installation & Setup

### Clone the repository:

```Bash
git clone https://github.com/preetham-ganesh/auto-split.git
cd auto-split
```

### Install dependencies using Poetry:

```Bash
poetry install --no-root
```

### Configure environment variables:

Create a .env file in the project root with your Splitwise and Gemini credentials:

```Code snippet
SPLITWISE_CONSUMER_KEY="your_splitwise_consumer_key"
SPLITWISE_CONSUMER_SECRET="your_splitwise_consumer_secret"
SPLITWISE_API_KEY="your_splitwise_api_key"
GEMINI_API_KEY="your_gemini_api_key"
```

## Usage

### Start the Streamlit application:

```
PYTHONPATH=. streamlit run auto_split/cli/app.py.
```

### Workflow

1. Choose Participants: Toggle Split with group to pick a Splitwise group, or select individual friends, then click Confirm Members.

2. Scan Receipt (Optional): Expand Scan Receipt with Gemini, upload a receipt photo (including .heic), and click Extract Items from Receipt to auto-fill the bill details and line items.

3. Review Bill Info & Split Items: Verify the bill name, category, total cost, date, and payer, then check which members share each item (and adjust share counts if needed).

4. Verify Breakdown & Discrepancies: Review the computed per-member totals. If the items sum differs from the bill total, use Auto-adjust proportionally or edit individual member amounts directly.

5. Check for Duplicates & Submit: Click Check Similar Transactions to verify the expense hasn't already been logged, then click Submit Transaction to Splitwise.
