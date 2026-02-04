"""CLI entry point for eval-matrix."""
import click
from pathlib import Path

from .config import load_config, get_variant, get_eval, Config, Variant, Eval
from .runner import run_eval, load_eval_result, find_eval_logs, EvalResult
from .sheets import MatrixSheet
from .deployer import ReportDeployer


@click.group(context_settings={"help_option_names": ["-h", "--help"]})
@click.version_option()
def cli():
    """AI Evaluation Matrix - Run evals, track results in Google Sheets."""
    pass


@cli.command()
@click.option("--variant", "-v", multiple=True, help="Variant name(s) to run")
@click.option("--eval", "-e", "evals", multiple=True, help="Eval name(s) to run")
@click.option("--model", "-m", help="Override model (creates ad-hoc variant)")
@click.option("--config", "-c", "config_path", default="config.yaml", help="Config file")
@click.option("--limit", "-l", type=int, help="Limit samples per eval")
@click.option("--max-tasks", "-t", type=int, help="Max evals to run in parallel")
@click.option("--batch", "-b", is_flag=False, flag_value=True, default=None, type=int,
              help="Enable batch processing (~50% cost, hours to complete). Optionally specify batch size.")
@click.option("--no-cache", is_flag=True, help="Disable model output caching")
@click.option("--no-deploy", is_flag=True, help="Skip Vercel deployment")
@click.option("--no-sheets", is_flag=True, help="Skip Google Sheets update")
@click.option("--sequential", "-s", is_flag=True, help="Run variants sequentially (not in parallel)")
def run(variant, evals, model, config_path, limit, max_tasks, batch, no_cache, no_deploy, no_sheets, sequential):
    """Run evaluations and update the matrix.

    By default, all variants run in parallel for each eval (models don't
    contend for resources). Use --sequential to run one variant at a time.

    Use --max-tasks to run multiple evals concurrently.

    Use --batch for ~50% cost savings (but results take hours, up to 24h).
    Good for overnight/production runs. Not recommended for testing.
    """
    cfg = load_config(config_path)

    # Determine which variants to run
    if model:
        # Ad-hoc variant from CLI
        variants_to_run = [Variant(name=model, model=model)]
    elif variant:
        variants_to_run = [v for v in cfg.variants if v.name in variant]
        if not variants_to_run:
            raise click.ClickException(f"No matching variants found: {variant}")
    else:
        variants_to_run = cfg.variants

    # Determine which evals to run
    if evals:
        evals_to_run = [e for e in cfg.evals if e.name in evals]
        if not evals_to_run:
            raise click.ClickException(f"No matching evals found: {evals}")
    else:
        evals_to_run = cfg.evals

    # Initialize deployer
    deployer = ReportDeployer(vercel_project=cfg.vercel_project)

    # Initialize sheets (if enabled)
    sheet = None
    if not no_sheets and cfg.sheets_id:
        try:
            sheet = MatrixSheet(cfg.sheets_id, cfg.worksheet_name)
            sheet.setup(
                [v.name for v in cfg.variants],
                [e.name for e in cfg.evals],
            )
            click.echo(f"📊 Sheet: {sheet.get_url()}")
        except Exception as err:
            click.echo(f"⚠️  Sheets disabled: {err}", err=True)
            sheet = None

    # Build model list for parallel execution
    models = [v.model for v in variants_to_run]
    model_to_variant = {v.model: v for v in variants_to_run}

    total_evals = len(evals_to_run)
    total_cells = len(variants_to_run) * len(evals_to_run)

    if batch:
        batch_size = batch if isinstance(batch, int) else "default"
        click.echo(f"⏳ Batch mode enabled (size: {batch_size}) - results may take hours")

    for eval_idx, ev in enumerate(evals_to_run, 1):
        n_variants = len(variants_to_run)
        click.echo(f"\n[{eval_idx}/{total_evals}] {ev.name} ({n_variants} variant{'s' if n_variants > 1 else ''})")

        try:
            # Run eval with all models in parallel (or sequential if requested)
            if sequential:
                # Run one model at a time
                results = []
                for var in variants_to_run:
                    result = run_eval(
                        model=var.model,
                        task=ev.task,
                        task_args=ev.args,
                        epochs=cfg.epochs,
                        log_dir=cfg.log_dir,
                        limit=limit,
                        cache=not no_cache,
                        batch=batch,
                    )
                    results.append(result)
            else:
                # Run all models in parallel
                results = run_eval(
                    model=models if len(models) > 1 else models[0],
                    task=ev.task,
                    task_args=ev.args,
                    epochs=cfg.epochs,
                    log_dir=cfg.log_dir,
                    limit=limit,
                    cache=not no_cache,
                    max_tasks=max_tasks,
                    batch=batch,
                )
                # Ensure results is always a list
                if not isinstance(results, list):
                    results = [results]

            # Process each result
            for result in results:
                var = model_to_variant.get(result.model)
                var_name = var.name if var else result.model
                click.echo(f"  ✅ {var_name}: {result.ci_text}")

                # Generate HTML report (filtered to this single log)
                deployer.generate(result.log_path, var_name, ev.name)

                # Deploy if enabled
                report_url = None
                if not no_deploy:
                    try:
                        report_url = deployer.deploy(var_name, ev.name)
                        click.echo(f"     🚀 {report_url}")
                    except Exception as err:
                        click.echo(f"     ⚠️  Deploy failed: {err}", err=True)

                # Update sheet
                if sheet and var:
                    try:
                        sheet.update(var.name, ev.name, result, report_url)
                    except Exception as err:
                        click.echo(f"     ⚠️  Sheet update failed: {err}", err=True)

        except Exception as err:
            click.echo(f"  ❌ Failed: {err}", err=True)

    click.echo(f"\n✨ Done! {total_cells} evaluation(s) completed.")


@cli.command()
@click.option("--config", "-c", "config_path", default="config.yaml", help="Config file")
def sync(config_path):
    """Sync existing eval logs to the spreadsheet."""
    cfg = load_config(config_path)

    if not cfg.sheets_id:
        raise click.ClickException("No spreadsheet_id in config")

    sheet = MatrixSheet(cfg.sheets_id, cfg.worksheet_name)
    sheet.setup(
        [v.name for v in cfg.variants],
        [e.name for e in cfg.evals],
    )

    deployer = ReportDeployer(vercel_project=cfg.vercel_project)

    # Find all eval logs
    logs = find_eval_logs(cfg.log_dir)
    click.echo(f"Found {len(logs)} eval logs")

    for log_path in logs:
        try:
            result = load_eval_result(log_path)

            # Find matching variant and eval
            var = next(
                (v for v in cfg.variants if v.model == result.model),
                None,
            )
            ev = next(
                (e for e in cfg.evals if e.task == result.task),
                None,
            )

            if var and ev:
                report_url = deployer.get_url(var.name, ev.name)
                sheet.update(var.name, ev.name, result, report_url)
                click.echo(f"  ✅ {var.name} × {ev.name}: {result.ci_text}")
        except Exception as err:
            click.echo(f"  ⚠️  {log_path.name}: {err}", err=True)

    click.echo(f"\n📊 Sheet: {sheet.get_url()}")


@cli.command()
@click.option("--variant", "-v", help="Variant name to deploy")
@click.option("--eval", "-e", "eval_name", help="Eval name to deploy")
@click.option("--config", "-c", "config_path", default="config.yaml", help="Config file")
def deploy(variant, eval_name, config_path):
    """Deploy HTML reports to Vercel.

    Specify --variant and --eval to deploy a specific cell,
    or run with no options to deploy all pending reports.
    """
    cfg = load_config(config_path)
    deployer = ReportDeployer(vercel_project=cfg.vercel_project)

    click.echo("🚀 Deploying reports...")

    if variant and eval_name:
        url = deployer.deploy(variant, eval_name)
        click.echo(f"  ✅ {variant} × {eval_name}: {url}")
    else:
        urls = deployer.deploy_all_pending()
        if urls:
            for key, url in urls.items():
                click.echo(f"  ✅ {key}: {url}")
        else:
            click.echo("  No pending reports to deploy")


@cli.command()
def setup():
    """Interactive setup for Google Cloud credentials."""
    click.echo("🔧 Google Cloud Setup\n")
    click.echo("1. Go to: https://console.cloud.google.com/")
    click.echo("2. Create a project (or select existing)")
    click.echo("3. Enable the Google Sheets API:")
    click.echo("   - Search for 'Google Sheets API' and enable it")
    click.echo("4. Create a Service Account:")
    click.echo("   - Go to IAM & Admin → Service Accounts")
    click.echo("   - Click 'Create Service Account'")
    click.echo("   - Give it a name, click Create")
    click.echo("   - Skip permissions, click Done")
    click.echo("   - Click on the service account email")
    click.echo("   - Go to Keys → Add Key → Create new key → JSON")
    click.echo("   - Save the file as: credentials/service_account.json")
    click.echo("5. Share your Google Sheet with the service account email")
    click.echo("   (found in the JSON file as 'client_email')")
    click.echo()

    # Create credentials directory
    creds_dir = Path("credentials")
    creds_dir.mkdir(exist_ok=True)
    click.echo(f"✅ Created credentials directory: {creds_dir.absolute()}")

    # Check for credentials
    creds_file = creds_dir / "service_account.json"
    if creds_file.exists():
        click.echo(f"✅ Credentials found: {creds_file}")
    else:
        click.echo(f"⏳ Waiting for: {creds_file}")
        click.echo("   Download your service account JSON key and save it there")


@cli.command()
@click.option("--config", "-c", "config_path", default="config.yaml", help="Config file")
def init(config_path):
    """Initialize the spreadsheet with headers."""
    cfg = load_config(config_path)

    if not cfg.sheets_id:
        raise click.ClickException(
            "No spreadsheet_id in config. Create a Google Sheet and add its ID."
        )

    sheet = MatrixSheet(cfg.sheets_id, cfg.worksheet_name)
    sheet.setup(
        [v.name for v in cfg.variants],
        [e.name for e in cfg.evals],
    )

    click.echo(f"✅ Spreadsheet initialized: {sheet.get_url()}")


if __name__ == "__main__":
    cli()
