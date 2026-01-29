"""Google Sheets integration."""
import os
from pathlib import Path

import gspread
from google.oauth2 import service_account

from .runner import EvalResult

# Gray color for CI text
GRAY_COLOR = {"red": 0.5, "green": 0.5, "blue": 0.5}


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
            "Set GOOGLE_APPLICATION_CREDENTIALS or run 'ai-eval-matrix setup'"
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
        return spreadsheet.add_worksheet(worksheet_name, rows=100, cols=52)


def col_letter(col_idx: int) -> str:
    """Convert 0-indexed column to letter(s) (0='A', 25='Z', 26='AA')."""
    result = ""
    while col_idx >= 0:
        result = chr(ord("A") + (col_idx % 26)) + result
        col_idx = col_idx // 26 - 1
    return result


def setup_headers(
    worksheet: gspread.Worksheet,
    spreadsheet_id: str,
    variant_names: list[str],
    eval_names: list[str],
) -> None:
    """Set up the matrix headers with merged cells for eval names.

    Each eval gets 2 columns: score (bold, hyperlinked) and CI (gray).
    Header cells are merged to span both columns.
    """
    # Build header row: empty cell + eval names (each spanning 2 cols)
    header_row = [""]
    for eval_name in eval_names:
        header_row.extend([eval_name, ""])  # Name in first col, empty in second

    worksheet.update("A1", [header_row])

    # Column A: variant names (starting at row 2)
    variant_col = [[name] for name in variant_names]
    if variant_col:
        worksheet.update(f"A2:A{len(variant_names) + 1}", variant_col)

    # Format variant names column (bold)
    worksheet.format("A1:A100", {"textFormat": {"bold": True}})

    # Merge header cells and format for each eval
    spreadsheet = worksheet.spreadsheet
    sheet_id = worksheet.id
    requests = []

    for i, eval_name in enumerate(eval_names):
        # Each eval starts at column B + (i * 2), so column index 1 + (i * 2)
        start_col = 1 + (i * 2)
        end_col = start_col + 2

        # Merge the two header cells
        requests.append({
            "mergeCells": {
                "range": {
                    "sheetId": sheet_id,
                    "startRowIndex": 0,
                    "endRowIndex": 1,
                    "startColumnIndex": start_col,
                    "endColumnIndex": end_col,
                },
                "mergeType": "MERGE_ALL",
            }
        })

        # Format header (bold, centered)
        requests.append({
            "repeatCell": {
                "range": {
                    "sheetId": sheet_id,
                    "startRowIndex": 0,
                    "endRowIndex": 1,
                    "startColumnIndex": start_col,
                    "endColumnIndex": end_col,
                },
                "cell": {
                    "userEnteredFormat": {
                        "textFormat": {"bold": True},
                        "horizontalAlignment": "CENTER",
                    }
                },
                "fields": "userEnteredFormat(textFormat,horizontalAlignment)",
            }
        })

        # Format CI column (gray text) for all data rows
        ci_col = start_col + 1
        requests.append({
            "repeatCell": {
                "range": {
                    "sheetId": sheet_id,
                    "startRowIndex": 1,
                    "endRowIndex": 100,
                    "startColumnIndex": ci_col,
                    "endColumnIndex": ci_col + 1,
                },
                "cell": {
                    "userEnteredFormat": {
                        "textFormat": {"foregroundColorStyle": {"rgbColor": GRAY_COLOR}},
                    }
                },
                "fields": "userEnteredFormat(textFormat)",
            }
        })

        # Format score column (bold) for all data rows
        requests.append({
            "repeatCell": {
                "range": {
                    "sheetId": sheet_id,
                    "startRowIndex": 1,
                    "endRowIndex": 100,
                    "startColumnIndex": start_col,
                    "endColumnIndex": start_col + 1,
                },
                "cell": {
                    "userEnteredFormat": {
                        "textFormat": {"bold": True},
                    }
                },
                "fields": "userEnteredFormat(textFormat)",
            }
        })

    if requests:
        spreadsheet.batch_update({"requests": requests})


def update_result_cell(
    worksheet: gspread.Worksheet,
    variant_idx: int,  # 0-indexed
    eval_idx: int,  # 0-indexed
    result: EvalResult,
    report_url: str | None = None,
) -> None:
    """Update score and CI cells for a result.

    Args:
        worksheet: The worksheet to update
        variant_idx: 0-indexed row (variant 0 = row 2 in sheet)
        eval_idx: 0-indexed eval (eval 0 = columns B-C in sheet)
        result: The evaluation result
        report_url: Optional URL to link the score cell to
    """
    # Row 2+ for variants (row 1 is header)
    row = variant_idx + 2

    # Each eval takes 2 columns, starting at column B (index 1)
    score_col = 1 + (eval_idx * 2)  # 0-indexed
    ci_col = score_col + 1

    # Score cell (bold, hyperlinked)
    score_text = f"{result.accuracy:.1%}"
    score_addr = f"{col_letter(score_col)}{row}"

    if report_url:
        formula = f'=HYPERLINK("{report_url}","{score_text}")'
        worksheet.update(score_addr, [[formula]], raw=False)
    else:
        worksheet.update(score_addr, [[score_text]])

    # CI cell (gray)
    ci_text = f"[{result.ci_lower:.1%}, {result.ci_upper:.1%}]"
    ci_addr = f"{col_letter(ci_col)}{row}"
    worksheet.update(ci_addr, [[ci_text]])


def find_variant_row(worksheet: gspread.Worksheet, variant_name: str) -> int | None:
    """Find the row index (0-indexed, excluding header) for a variant."""
    col_a = worksheet.col_values(1)  # Column A
    for i, name in enumerate(col_a[1:], start=0):  # Skip header
        if name == variant_name:
            return i
    return None


def find_eval_col(worksheet: gspread.Worksheet, eval_name: str) -> int | None:
    """Find the eval index (0-indexed) for an eval name."""
    row_1 = worksheet.row_values(1)  # Row 1
    # Eval names are at positions 1, 3, 5, ... (every other cell starting at B)
    eval_idx = 0
    for i, name in enumerate(row_1[1:], start=1):  # Skip column A
        if name == eval_name:
            return eval_idx
        if i % 2 == 1:  # Odd positions (B, D, F, ...) are where eval names are
            eval_idx += 1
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
        setup_headers(self.worksheet, self.spreadsheet_id, variant_names, eval_names)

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
