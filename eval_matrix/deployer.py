"""Vercel deployment for HTML evaluation reports."""
import json
import re
import shutil
import subprocess
import tempfile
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
    sanitized = re.sub(r"[^a-z0-9._-]", "-", name.lower())
    sanitized = re.sub(r"-+", "-", sanitized)
    sanitized = sanitized.strip("-")
    return sanitized[:100]


def cell_key(variant_name: str, eval_name: str) -> str:
    """Create a stable key for a variant×eval cell."""
    return f"{variant_name}/{eval_name}"


def generate_html_bundle(
    log_path: str | Path,
    output_dir: str | Path,
    overwrite: bool = True,
) -> Path:
    """Generate static HTML bundle from a single eval log.

    Copies the log file to an isolated temp directory so the bundle
    contains only the relevant result, not the entire log directory.
    """
    log_path = Path(log_path)
    output_dir = Path(output_dir)

    if not log_path.exists():
        raise FileNotFoundError(f"Eval log not found: {log_path}")

    output_dir.mkdir(parents=True, exist_ok=True)

    # Copy just this log file to a temp dir so the bundle is filtered
    with tempfile.TemporaryDirectory(prefix="eval-bundle-") as tmp:
        tmp_log = Path(tmp) / log_path.name
        shutil.copy2(log_path, tmp_log)

        cmd = [
            "inspect", "view", "bundle",
            "--log-dir", tmp,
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

    Returns:
        Deployment URL
    """
    directory = Path(directory)
    if not directory.exists():
        raise FileNotFoundError(f"Directory not found: {directory}")

    if not shutil.which("vercel"):
        raise DeployError("Vercel CLI not found. Install with: npm i -g vercel")

    cmd = ["vercel", "--yes"]
    if prod:
        cmd.append("--prod")
    if project_name:
        cmd.extend(["--name", project_name])

    result = subprocess.run(cmd, cwd=directory, capture_output=True, text=True)

    if result.returncode != 0:
        raise DeployError(f"Vercel deployment failed: {result.stderr}")

    # Parse URL from output
    output = result.stdout.strip()
    for line in reversed(output.split("\n")):
        line = line.strip()
        if line.startswith("https://"):
            return line

    url_match = re.search(r"https://[^\s]+", output)
    if url_match:
        return url_match.group(0)

    raise DeployError(f"Could not find deployment URL in output: {output}")


class ReportDeployer:
    """Manages HTML report generation and deployment.

    Reports are keyed by variant×eval cell (not by eval_id), so re-running
    the same cell overwrites in place with a stable Vercel project name.
    """

    def __init__(
        self,
        reports_dir: str | Path = "./reports",
        vercel_project: str = "ai-eval-matrix",
    ):
        self.reports_dir = Path(reports_dir)
        self.vercel_project = vercel_project
        self.reports_dir.mkdir(parents=True, exist_ok=True)

        self.manifest_path = self.reports_dir / "manifest.json"
        self.manifest = self._load_manifest()

    def _load_manifest(self) -> dict:
        if self.manifest_path.exists():
            data = json.loads(self.manifest_path.read_text())
            # Migrate from old eval_id-based format
            if "cells" not in data:
                data = {"cells": {}}
                self.manifest_path.write_text(json.dumps(data, indent=2))
            return data
        return {"cells": {}}

    def _save_manifest(self) -> None:
        self.manifest_path.write_text(json.dumps(self.manifest, indent=2))

    def _project_name(self, variant_name: str, eval_name: str) -> str:
        return sanitize_project_name(
            f"{self.vercel_project}-{variant_name}-{eval_name}"
        )

    def _report_dir(self, variant_name: str, eval_name: str) -> Path:
        dir_name = sanitize_project_name(f"{variant_name}-{eval_name}")
        return self.reports_dir / dir_name

    def generate(
        self,
        log_path: str | Path,
        variant_name: str,
        eval_name: str,
    ) -> Path:
        """Generate HTML report for a specific variant×eval cell.

        Bundles only the single log file, not the entire log directory.
        """
        report_dir = self._report_dir(variant_name, eval_name)
        generate_html_bundle(log_path, report_dir)

        key = cell_key(variant_name, eval_name)
        self.manifest["cells"][key] = {
            "log_path": str(log_path),
            "report_dir": str(report_dir),
            "variant": variant_name,
            "eval": eval_name,
            "deployed_url": self.manifest.get("cells", {}).get(key, {}).get("deployed_url"),
        }
        self._save_manifest()

        return report_dir

    def deploy(
        self,
        variant_name: str,
        eval_name: str,
    ) -> str:
        """Deploy a specific variant×eval report to Vercel.

        Uses a stable project name so re-runs overwrite in place.

        Returns:
            Deployment URL
        """
        key = cell_key(variant_name, eval_name)
        cell = self.manifest.get("cells", {}).get(key)
        if not cell:
            raise ValueError(f"No report generated for {key}")

        project_name = self._project_name(variant_name, eval_name)
        url = deploy_to_vercel(cell["report_dir"], project_name=project_name)

        cell["deployed_url"] = url
        self._save_manifest()
        return url

    def deploy_all_pending(self) -> dict[str, str]:
        """Deploy all cells that haven't been deployed yet.

        Returns:
            Dict of cell_key -> deployment URL
        """
        urls = {}
        for key, cell in self.manifest.get("cells", {}).items():
            if cell.get("deployed_url") is None:
                project_name = self._project_name(cell["variant"], cell["eval"])
                url = deploy_to_vercel(cell["report_dir"], project_name=project_name)
                cell["deployed_url"] = url
                urls[key] = url

        self._save_manifest()
        return urls

    def get_url(self, variant_name: str, eval_name: str) -> str | None:
        """Get the deployed URL for a cell."""
        key = cell_key(variant_name, eval_name)
        cell = self.manifest.get("cells", {}).get(key)
        return cell.get("deployed_url") if cell else None
