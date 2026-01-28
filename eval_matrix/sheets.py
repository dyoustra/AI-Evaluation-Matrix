"""Google Sheets integration."""
import os
from pathlib import Path

import gspread
from google.oauth2 import service_account

from .runner import EvalResult


def get_client(credentials_path: str | Path | None = None) -> gspread.Client:
    """Get authenticated gspread client.

    Looks for credentials in order:
    1. credentials_path argument
    2. GOOGLE_APPLICATION_CREDENTIALS env var
    3. credentials/service_account.json
    """
    if credentials_path:
        creds_file = Path(credentials_path)
    elif os.environ.get("GOOGLE_APPLICATION_CREDENTIALS"):
        creds_file = Path(os.environ["GOOGLE_APPLICATION_CREDENTIALS"])
    else:
        creds_file = Path("credentials/service_account.json")

    if not creds_file.exists():
        raise FileNotFoundError(
            f"Credentials not found at {creds_file}. "
            "Set GOOGLE_APPLICATION_CREDENTIALS or run 'eval-matrix setup'"
        )

    scopes = [
        "https://www.googleapis.com/auth/spreadsheets",
        "https://www.googleapis.com/auth/drive",
    ]
    credentials = service_account.Credentials.from_service_account_file(
        str(creds_file), scopes=scopes
    )
    return gspread.authorize(credentials)


def get_or_create_worksheet(
    client: gspread.Client,
    spreadsheet_id: str,
    worksheet_name: str,
) -> gspread.Worksheet:
    """Get or create a worksheet in the spreadsheet."""
    spreadsheet = client.open_by_key(spreadsheet_id)

    try:
        return spreadsheet.worksheet(worksheet_name)
    except gspread.exceptions.WorksheetNotFound:
        return spreadsheet.add_worksheet(worksheet_name, rows=100, cols=26)


def setup_headers(
    worksheet: gspread.Worksheet,
    variant_names: list[str],
    eval_names: list[str],
) -> None:
    """Set up the matrix headers (variant names in col A, eval names in row 1)."""
    # Row 1: empty cell + eval names
    header_row = [""] + eval_names
    worksheet.update("A1", [header_row])

    # Column A: variant names (starting at row 2)
    variant_col = [[name] for name in variant_names]
    if variant_col:
        worksheet.update(f"A2:A{len(variant_names) + 1}", variant_col)

    # Format headers
    worksheet.format("A1:Z1", {"textFormat": {"bold": True}})
    worksheet.format("A1:A100", {"textFormat": {"bold": True}})


def get_cell_address(row_idx: int, col_idx: int) -> str:
    """Convert 0-indexed row/col to cell address (e.g., 'B2')."""
    col_letter = chr(ord("A") + col_idx)
    return f"{col_letter}{row_idx + 1}"


def update_result_cell(
    worksheet: gspread.Worksheet,
    variant_idx: int,  # 0-indexed
    eval_idx: int,  # 0-indexed
    result: EvalResult,
    report_url: str | None = None,
) -> None:
    """Update a cell with score + CI, optionally hyperlinked to report.

    Args:
        worksheet: The worksheet to update
        variant_idx: 0-indexed row (variant 0 = row 2 in sheet)
        eval_idx: 0-indexed column (eval 0 = column B in sheet)
        result: The evaluation result
        report_url: Optional URL to link the cell to
    """
    # Row 2+ for variants (row 1 is header), Col B+ for evals (col A is labels)
    row = variant_idx + 2
    col = eval_idx + 2  # 1-indexed for gspread

    cell_text = result.ci_text

    if report_url:
        # Use HYPERLINK formula
        formula = f'=HYPERLINK("{report_url}","{cell_text}")'
        cell_addr = get_cell_address(row - 1, col - 1)
        worksheet.update(cell_addr, formula, raw=False)
    else:
        # Plain text
        worksheet.update_cell(row, col, cell_text)


def find_variant_row(worksheet: gspread.Worksheet, variant_name: str) -> int | None:
    """Find the row index (0-indexed, excluding header) for a variant."""
    col_a = worksheet.col_values(1)  # Column A
    for i, name in enumerate(col_a[1:], start=0):  # Skip header
        if name == variant_name:
            return i
    return None


def find_eval_col(worksheet: gspread.Worksheet, eval_name: str) -> int | None:
    """Find the column index (0-indexed, excluding label col) for an eval."""
    row_1 = worksheet.row_values(1)  # Row 1
    for i, name in enumerate(row_1[1:], start=0):  # Skip label column
        if name == eval_name:
            return i
    return None


class MatrixSheet:
    """High-level interface for the evaluation matrix spreadsheet."""

    def __init__(
        self,
        spreadsheet_id: str,
        worksheet_name: str = "Eval Results",
        credentials_path: str | Path | None = None,
    ):
        self.client = get_client(credentials_path)
        self.worksheet = get_or_create_worksheet(
            self.client, spreadsheet_id, worksheet_name
        )
        self.spreadsheet_id = spreadsheet_id
        self.worksheet_name = worksheet_name

    def setup(self, variant_names: list[str], eval_names: list[str]) -> None:
        """Initialize the matrix with headers."""
        setup_headers(self.worksheet, variant_names, eval_names)

    def update(
        self,
        variant_name: str,
        eval_name: str,
        result: EvalResult,
        report_url: str | None = None,
    ) -> None:
        """Update a cell in the matrix."""
        variant_idx = find_variant_row(self.worksheet, variant_name)
        eval_idx = find_eval_col(self.worksheet, eval_name)

        if variant_idx is None:
            raise ValueError(f"Variant not found in sheet: {variant_name}")
        if eval_idx is None:
            raise ValueError(f"Eval not found in sheet: {eval_name}")

        update_result_cell(
            self.worksheet, variant_idx, eval_idx, result, report_url
        )

    def get_url(self) -> str:
        """Get the URL of the spreadsheet."""
        return f"https://docs.google.com/spreadsheets/d/{self.spreadsheet_id}"
