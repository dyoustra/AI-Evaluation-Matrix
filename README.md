# AI Evaluation Matrix

CLI tool for running AI model evaluations with [Inspect AI](https://inspect.aisi.org.uk/), tracking results in Google Sheets with 95% confidence intervals, and deploying interactive HTML reports to Vercel.

## Quick Start

```bash
# Install
pip install -e .

# Run setup for Google Cloud credentials
ai-eval-matrix setup

# Initialize your spreadsheet
ai-eval-matrix init

# Run evaluations
ai-eval-matrix run
```

## Commands

```
ai-eval-matrix run      Run evaluations and update the matrix
ai-eval-matrix sync     Sync existing logs to spreadsheet
ai-eval-matrix deploy   Deploy HTML reports to Vercel
ai-eval-matrix init     Initialize spreadsheet headers
ai-eval-matrix setup    Google Cloud setup instructions
```

### Run Options

```bash
# Run all variants × all evals
ai-eval-matrix run

# Run specific variant(s) and eval(s)
ai-eval-matrix run -v "Claude 3 Haiku" -e "GPQA Diamond"

# Override model for ad-hoc testing
ai-eval-matrix run -m "anthropic/claude-3-opus-20240229" -e "GPQA Diamond"

# Limit samples (for testing)
ai-eval-matrix run --limit 10

# Skip deployment/sheets
ai-eval-matrix run --no-deploy --no-sheets
```

## Configuration

Edit `config.yaml`:

```yaml
sheets:
  spreadsheet_id: "your-sheet-id"  # From Google Sheets URL
  worksheet_name: "Eval Results"

vercel:
  project_name: "ai-eval-matrix"

defaults:
  epochs: 4      # More epochs = tighter CIs
  log_dir: "./logs"

variants:
  - name: "Claude 3.5 Sonnet"
    model: "anthropic/claude-3-5-sonnet-20241022"
  - name: "GPT-4o"
    model: "openai/gpt-4o"

evals:
  - name: "GPQA Diamond"
    task: "inspect_evals/gpqa_diamond"
    args:
      cot: true
```

## Setup

### Google Sheets

1. Go to [Google Cloud Console](https://console.cloud.google.com/)
2. Create a project and enable **Google Sheets API**
3. Create a **Service Account** (IAM & Admin → Service Accounts)
4. Download JSON key → save as `credentials/service_account.json`
5. Share your Google Sheet with the service account email

### Vercel

```bash
npm i -g vercel
vercel login
```

## Output

The spreadsheet shows results as:

```
|                    | GPQA Diamond           |        | MMLU                   |        |
|--------------------|------------------------|--------|------------------------|--------|
| Claude 3.5 Sonnet  | 72.5%                  | [68.2%, 76.8%] | 85.3%          | [82.1%, 88.5%] |
| Claude 3 Haiku     | 45.2%                  | [40.1%, 50.3%] | 68.9%          | [65.2%, 72.6%] |
```

- Score column: **bold**, hyperlinked to HTML report
- CI column: gray text

Each eval header spans both columns (merged cells).

## Project Structure

```
eval_matrix/
├── cli.py        # Click CLI commands
├── config.py     # YAML config loader
├── runner.py     # Inspect AI wrapper
├── sheets.py     # Google Sheets integration
└── deployer.py   # Vercel deployment
```
