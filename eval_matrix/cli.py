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
@click.option("--no-cache", is_flag=True, help="Disable model output caching")
@click.option("--no-deploy", is_flag=True, help="Skip Vercel deployment")
@click.option("--no-sheets", is_flag=True, help="Skip Google Sheets update")
def run(variant, evals, model, config_path, limit, no_cache, no_deploy, no_sheets):
    """Run evaluations and update the matrix."""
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

    # Run the matrix
    total = len(variants_to_run) * len(evals_to_run)
    current = 0

    for var in variants_to_run:
        for ev in evals_to_run:
            current += 1
            click.echo(f"\n[{current}/{total}] {var.name} × {ev.name}")

            try:
                # Run the eval
                result = run_eval(
                    model=var.model,
                    task=ev.task,
                    task_args=ev.args,
                    epochs=cfg.epochs,
                    log_dir=cfg.log_dir,
                    limit=limit,
                    cache=not no_cache,
                )
                click.echo(f"  ✅ {result.ci_text}")

                # Generate HTML report
                deployer.generate(result.log_path, result.eval_id)
                click.echo(f"  📄 Report generated")

                # Deploy if enabled
                report_url = None
                if not no_deploy:
                    try:
                        urls = deployer.deploy(result.eval_id)
                        report_url = urls.get(result.eval_id)
                        if report_url:
                            click.echo(f"  🚀 Deployed: {report_url}")
                    except Exception as err:
                        click.echo(f"  ⚠️  Deploy failed: {err}", err=True)

                # Update sheet
                if sheet:
                    try:
                        sheet.update(var.name, ev.name, result, report_url)
                        click.echo(f"  📊 Sheet updated")
                    except Exception as err:
                        click.echo(f"  ⚠️  Sheet update failed: {err}", err=True)

            except Exception as err:
                click.echo(f"  ❌ Failed: {err}", err=True)

    click.echo(f"\n✨ Done! {current} evaluation(s) completed.")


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
                report_url = deployer.get_url(result.eval_id)
                sheet.update(var.name, ev.name, result, report_url)
                click.echo(f"  ✅ {var.name} × {ev.name}: {result.ci_text}")
        except Exception as err:
            click.echo(f"  ⚠️  {log_path.name}: {err}", err=True)

    click.echo(f"\n📊 Sheet: {sheet.get_url()}")


@cli.command()
@click.option("--eval-id", "-e", help="Specific eval ID to deploy")
@click.option("--config", "-c", "config_path", default="config.yaml", help="Config file")
def deploy(eval_id, config_path):
    """Deploy pending HTML reports to Vercel."""
    cfg = load_config(config_path)
    deployer = ReportDeployer(vercel_project=cfg.vercel_project)

    click.echo("🚀 Deploying reports...")
    urls = deployer.deploy(eval_id)

    if urls:
        for eid, url in urls.items():
            click.echo(f"  ✅ {eid[:8]}: {url}")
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
