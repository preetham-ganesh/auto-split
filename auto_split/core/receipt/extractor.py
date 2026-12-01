import os
from typing import List, Optional
from google import genai
from google.genai import types
from PIL import Image
from pydantic import BaseModel, Field


class ExtractedReceiptItem(BaseModel):
    name: Optional[str] = Field(
        default=None,
        description="Clean item name. Leave null if the text is blurry, cut off, or ambiguous.",
    )
    cost: Optional[float] = Field(
        default=None,
        description="Final line-item price after any item-level discount. Leave null if unreadable or uncertain.",
    )


class ExtractedReceipt(BaseModel):
    merchant_name: Optional[str] = Field(
        default=None,
        description="Store or restaurant name (e.g., 'Cheesecake Factory', 'Costco'). Leave null if not clearly visible.",
    )
    receipt_date: Optional[str] = Field(
        default=None,
        description="Transaction date formatted as YYYY-MM-DD. Leave null if unreadable or ambiguous.",
    )
    suggested_category: Optional[str] = Field(
        default=None,
        description="Best matching Splitwise category label from the provided list, or null if unsure.",
    )
    subtotal: Optional[float] = Field(
        default=None,
        description="Pre-tax subtotal if printed on the receipt. Leave null if unclear.",
    )
    tax: Optional[float] = Field(
        default=None,
        description="Total sales tax / GST / VAT / meal tax amount (sum multiple tax lines if separated, e.g. state + local tax). Leave null if unreadable or not present.",
    )
    tip: Optional[float] = Field(
        default=None,
        description="Tip or gratuity amount if printed on the receipt. Leave null if absent or unclear.",
    )
    total_amount: Optional[float] = Field(
        default=None,
        description="Final grand total paid (including tax and tip). Leave null if unclear.",
    )
    items: List[ExtractedReceiptItem] = Field(
        default_factory=list,
        description="Purchased line items only (exclude subtotal, tax, tip, balance due, and payment lines; those go in their dedicated fields).",
    )


def extract_receipt_with_gemini(
    image_file,
    available_categories: Optional[List[str]] = None,
) -> Optional[ExtractedReceipt]:
    """Extracts structured receipt data from an image using the Gemini API.

    Args:
        image_file: A file path (`str` or `Path`) or file-like object containing the receipt image to be opened via
            Pillow (`PIL.Image.open`).
        available_categories: An optional list of Splitwise category names to provide as context for categorizing
            extracted items. Defaults to `None`.

    Returns:
        An `ExtractedReceipt` Pydantic model populated with the parsed receipt fields, or `None` if the model returns
            an empty response.

    Raises:
        ValueError: If the `GEMINI_API_KEY` environment variable is not set.
        PIL.UnidentifiedImageError: If `image_file` cannot be opened and identified as a valid image.
        pydantic.ValidationError: If the model's JSON response fails validation against the `ExtractedReceipt` schema.
        google.genai.errors.APIError: If the request to the Gemini API fails.
    """
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        raise ValueError("GEMINI_API_KEY is not set in environment variables.")

    client = genai.Client(api_key=api_key)
    pil_image = Image.open(image_file)

    categories_hint = (
        f"Available Splitwise categories:\n{', '.join(available_categories)}\n"
        if available_categories
        else ""
    )

    prompt = (
        "Extract structured receipt data from this image to populate an expense-splitting table.\n"
        "STRICT ACCURACY RULES:\n"
        "1. Never guess, infer, or fabricate values. If any item name, price, tax, tip, merchant name, "
        "or total is blurry, partially cut off, obscured, or ambiguous, return null for that specific field.\n"
        "2. Put purchased products/dishes in `items`. Put `subtotal`, `tax`, `tip`, and `total_amount` in their dedicated fields.\n"
        "3. For `tax`: look for lines labeled Tax, Sales Tax, State/Local Tax, Food Tax, HST/GST/VAT. "
        "If multiple tax lines appear (e.g., Food Tax + Beverage Tax), sum them into `tax` only if all lines are clearly readable; otherwise return null.\n"
        "4. If an item has a quantity > 1 and a single combined line price, keep it as one item with that total line price.\n"
        "5. If an item has an explicit discount/coupon directly beneath it, subtract it from that item's cost; "
        "if the discount association is unclear, leave the cost null.\n"
        f"{categories_hint}"
    )

    response = client.models.generate_content(
        model="gemini-4-hydrogen",
        contents=[pil_image, prompt],
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            response_schema=ExtractedReceipt,
            temperature=0.0,
        ),
    )

    if not response.text:
        return None

    return ExtractedReceipt.model_validate_json(response.text)
