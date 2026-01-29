"""Vercel deployment for HTML evaluation reports."""
import json
import re
import shutil
import subprocess
from pathlib import Path


class DeployError(Exception):
    """Error deploying to Vercel."""
    pass


def sanitize_project_name(name: str) -> str:
    """Sanitize a string for use as a Vercel project name.

    Vercel project names must be:
    - Lowercase
    - Only letters, digits, '.', '_', '-'
    - No '---' sequence
    - Max 100 characters
    """
    # Lowercase and replace invalid chars with hyphens
    sanitized = re.sub(r"[^a-z0-9._-]", "-", name.lower())
    # Collapse multiple hyphens (and avoid ---)
    sanitized = re.sub(r"-+", "-", sanitized)
    # Strip leading/trailing hyphens
    sanitized = sanitized.strip("-")
    # Truncate to 100 chars
    return sanitized[:100]


def generate_html_bundle(
    log_path: str | Path,
    output_dir: str | Path,
    overwrite: bool = True,
) -> Path:
    """Generate static HTML bundle from an eval log.

    Args:
        log_path: Path to the .eval file
        output_dir: Directory to write the HTML bundle
        overwrite: Whether to overwrite existing files

    Returns:
        Path to the output directory
    """
    log_path = Path(log_path)
    output_dir = Path(output_dir)

    if not log_path.exists():
        raise FileNotFoundError(f"Eval log not found: {log_path}")

    output_dir.mkdir(parents=True, exist_ok=True)

    cmd = [
        "inspect", "view", "bundle",
        "--log-dir", str(log_path.parent),
        "--output-dir", str(output_dir),
    ]
    if overwrite:
        cmd.append("--overwrite")

    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        raise DeployError(f"Failed to generate HTML bundle: {result.stderr}")

    return output_dir


def deploy_to_vercel(
    directory: str | Path,
    project_name: str | None = None,
    prod: bool = True,
) -> str:
    """Deploy a directory to Vercel.

    Args:
        directory: Directory to deploy
        project_name: Vercel project name (optional)
        prod: Deploy to production (vs preview)

    Returns:
        Deployment URL
    """
    directory = Path(directory)
    if not directory.exists():
        raise FileNotFoundError(f"Directory not found: {directory}")

    # Check if vercel CLI is available
    if not shutil.which("vercel"):
        raise DeployError(
            "Vercel CLI not found. Install with: npm i -g vercel"
        )

    cmd = ["vercel", "--yes"]
    if prod:
        cmd.append("--prod")
    if project_name:
        cmd.extend(["--name", project_name])

    result = subprocess.run(
        cmd,
        cwd=directory,
        capture_output=True,
        text=True,
    )

    if result.returncode != 0:
        raise DeployError(f"Vercel deployment failed: {result.stderr}")

    # Parse URL from output (last line usually)
    output = result.stdout.strip()
    lines = output.split("\n")

    # Look for URL in output
    for line in reversed(lines):
        line = line.strip()
        if line.startswith("https://"):
            return line

    # Fallback: try to extract any URL
    url_match = re.search(r"https://[^\s]+", output)
    if url_match:
        return url_match.group(0)

    raise DeployError(f"Could not find deployment URL in output: {output}")


def get_report_url(base_url: str, eval_id: str) -> str:
    """Construct the report URL for a specific eval.

    Args:
        base_url: Base Vercel deployment URL
        eval_id: Evaluation ID

    Returns:
        Full URL to the report
    """
    # Inspect bundles create index.html at root
    return f"{base_url.rstrip('/')}/index.html"


class ReportDeployer:
    """Manages HTML report generation and deployment."""

    def __init__(
        self,
        reports_dir: str | Path = "./reports",
        vercel_project: str = "ai-eval-matrix",
    ):
        self.reports_dir = Path(reports_dir)
        self.vercel_project = vercel_project
        self.reports_dir.mkdir(parents=True, exist_ok=True)

        # Track generated reports
        self.manifest_path = self.reports_dir / "manifest.json"
        self.manifest = self._load_manifest()

    def _load_manifest(self) -> dict:
        """Load or create the reports manifest."""
        if self.manifest_path.exists():
            return json.loads(self.manifest_path.read_text())
        return {"reports": {}}

    def _save_manifest(self) -> None:
        """Save the reports manifest."""
        self.manifest_path.write_text(json.dumps(self.manifest, indent=2))

    def generate(self, log_path: str | Path, eval_id: str) -> Path:
        """Generate HTML report for an eval.

        Args:
            log_path: Path to the .eval file
            eval_id: Unique identifier for this eval

        Returns:
            Path to the generated report directory
        """
        report_dir = self.reports_dir / eval_id
        generate_html_bundle(log_path, report_dir)

        self.manifest["reports"][eval_id] = {
            "log_path": str(log_path),
            "report_dir": str(report_dir),
            "deployed_url": None,
        }
        self._save_manifest()

        return report_dir

    def deploy(self, eval_id: str | None = None) -> dict[str, str]:
        """Deploy report(s) to Vercel.

        Args:
            eval_id: Specific eval to deploy, or None for all pending

        Returns:
            Dict of eval_id -> deployment URL
        """
        urls = {}

        if eval_id:
            # Deploy specific report
            if eval_id not in self.manifest["reports"]:
                raise ValueError(f"Report not found: {eval_id}")

            report = self.manifest["reports"][eval_id]
            project_name = sanitize_project_name(f"{self.vercel_project}-{eval_id[:8]}")
            url = deploy_to_vercel(
                report["report_dir"],
                project_name=project_name,
            )
            report["deployed_url"] = url
            urls[eval_id] = url
        else:
            # Deploy all pending reports
            for eid, report in self.manifest["reports"].items():
                if report.get("deployed_url") is None:
                    project_name = sanitize_project_name(f"{self.vercel_project}-{eid[:8]}")
                    url = deploy_to_vercel(
                        report["report_dir"],
                        project_name=project_name,
                    )
                    report["deployed_url"] = url
                    urls[eid] = url

        self._save_manifest()
        return urls

    def get_url(self, eval_id: str) -> str | None:
        """Get the deployed URL for a report."""
        report = self.manifest["reports"].get(eval_id)
        return report.get("deployed_url") if report else None
