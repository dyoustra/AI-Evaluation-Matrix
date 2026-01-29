# AI Evaluation Matrix

CLI tool for running AI model evaluations with [Inspect AI](https://inspect.aisi.org.uk/), tracking results in Google Sheets with 95% confidence intervals, and deploying interactive HTML reports to Vercel.

## Quick Start

```bash
# Install
pip install -e .

# Set your OpenRouter API key
export OPENROUTER_API_KEY=your-key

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

## Run Options

```bash
# Run all variants × all evals (variants run in parallel per eval)
ai-eval-matrix run

# Run specific variant(s) and eval(s)
ai-eval-matrix run -v "Claude 3 Haiku" -e "GPQA Diamond"

# Override model for ad-hoc testing
ai-eval-matrix run -m "openrouter/anthropic/claude-3-haiku" -e "GPQA Diamond"

# Limit samples (for testing)
ai-eval-matrix run --limit 10

# Skip deployment/sheets
ai-eval-matrix run --no-deploy --no-sheets
```

### Concurrency

By default, all model variants run in parallel for each eval (different providers don't contend for resources):

```bash
# Default: all 4 variants run concurrently per eval
ai-eval-matrix run

# Run variants one at a time
ai-eval-matrix run --sequential

# Run multiple evals concurrently (if samples per eval are small)
ai-eval-matrix run --max-tasks 3
```

### Batch Processing

Use batch mode for ~50% cost savings on production runs. Results take hours (up to 24h) instead of minutes:

```bash
# Enable batch mode
ai-eval-matrix run --batch

# Specify batch size
ai-eval-matrix run --batch 200
```

**When to use batch mode:**
- Full matrix runs (overnight)
- QA evals like GPQA, MMLU, HumanEval

**When NOT to use:**
- Quick testing/iteration
- Agentic tasks with many turns

### All Options

| Option | Short | Description |
|--------|-------|-------------|
| `--variant` | `-v` | Variant name(s) to run (repeatable) |
| `--eval` | `-e` | Eval name(s) to run (repeatable) |
| `--model` | `-m` | Override model (ad-hoc variant) |
| `--config` | `-c` | Config file (default: config.yaml) |
| `--limit` | `-l` | Limit samples per eval |
| `--max-tasks` | `-t` | Max evals to run in parallel |
| `--batch` | `-b` | Enable batch processing (~50% cost) |
| `--sequential` | `-s` | Run variants sequentially |
| `--no-cache` | | Disable model output caching |
| `--no-deploy` | | Skip Vercel deployment |
| `--no-sheets` | | Skip Google Sheets update |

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

# Model variants (rows in spreadsheet)
# Using OpenRouter for unified API access
variants:
  - name: "Claude 3.5 Sonnet"
    model: "openrouter/anthropic/claude-3.5-sonnet"
  - name: "Claude 3 Haiku"
    model: "openrouter/anthropic/claude-3-haiku"
  - name: "GPT-4o"
    model: "openrouter/openai/gpt-4o"
  - name: "GPT-4o-mini"
    model: "openrouter/openai/gpt-4o-mini"

# Evaluations (columns in spreadsheet)
evals:
  - name: "GPQA Diamond"
    task: "inspect_evals/gpqa_diamond"
    args:
      cot: true
  - name: "MMLU"
    task: "inspect_evals/mmlu"
    args:
      subjects: ["astronomy", "physics"]
  - name: "HumanEval"
    task: "inspect_evals/humaneval"
```

### Model Providers

You can use any provider supported by Inspect AI:

```yaml
# OpenRouter (unified API, recommended)
model: "openrouter/anthropic/claude-3.5-sonnet"

# Direct providers
model: "anthropic/claude-3-5-sonnet-20241022"
model: "openai/gpt-4o"
model: "google/gemini-1.5-pro"
```

See [OpenRouter models](https://openrouter.ai/models) for available models.

## Setup

### OpenRouter

1. Get an API key from [OpenRouter](https://openrouter.ai/keys)
2. Set the environment variable:
   ```bash
   export OPENROUTER_API_KEY=your-key
   ```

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
