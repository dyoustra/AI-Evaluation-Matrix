"""Inspect AI evaluation runner."""
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from inspect_ai import eval as run_inspect_eval
from inspect_ai.log import EvalLog, read_eval_log


class EvalError(Exception):
    """Error running evaluation."""
    pass


@dataclass
class EvalResult:
    """Result of an evaluation with confidence intervals."""
    accuracy: float
    ci_lower: float
    ci_upper: float
    stderr: float
    log_path: Path
    eval_id: str
    model: str
    task: str
    status: str

    @property
    def ci_text(self) -> str:
        """Format as '72.5% [68.2%, 76.8%]'."""
        return f"{self.accuracy:.1%} [{self.ci_lower:.1%}, {self.ci_upper:.1%}]"


def extract_results(log: EvalLog) -> EvalResult:
    """Extract results with CI from an EvalLog."""
    if log.status != "success":
        raise EvalError(f"Eval status: {log.status}")

    if not log.results or not log.results.scores:
        raise EvalError("No results/scores in eval log")

    # Get the first scorer's results
    score = log.results.scores[0]
    metrics = score.metrics

    # Extract accuracy (mean) and stderr
    if "mean" not in metrics:
        # Try "accuracy" as fallback
        if "accuracy" in metrics:
            accuracy = metrics["accuracy"].value
        else:
            raise EvalError(f"No mean/accuracy metric. Available: {list(metrics.keys())}")
    else:
        accuracy = metrics["mean"].value

    stderr = metrics.get("stderr", None)
    if stderr:
        stderr_val = stderr.value
    else:
        stderr_val = 0.0

    # 95% CI = mean ± 1.96 * stderr
    ci_lower = accuracy - 1.96 * stderr_val
    ci_upper = accuracy + 1.96 * stderr_val

    return EvalResult(
        accuracy=accuracy,
        ci_lower=max(0.0, ci_lower),  # Clamp to [0, 1]
        ci_upper=min(1.0, ci_upper),
        stderr=stderr_val,
        log_path=Path(log.location) if log.location else Path("."),
        eval_id=log.eval.eval_id,
        model=log.eval.model,
        task=log.eval.task,
        status=log.status,
    )


def run_eval(
    model: str | list[str],
    task: str | list[str],
    task_args: dict[str, Any] | None = None,
    epochs: int = 4,
    log_dir: str | Path = "./logs",
    limit: int | None = None,
    cache: bool = True,
    max_tasks: int | None = None,
    batch: bool | int | None = None,
) -> EvalResult | list[EvalResult]:
    """Run an evaluation and return results with CIs.

    Args:
        model: Model identifier(s). If a list, models run in parallel.
        task: Task identifier(s). If a list, use max_tasks for parallelism.
        task_args: Additional arguments for the task
        epochs: Number of epochs (more = better CI estimation)
        log_dir: Directory to store eval logs
        limit: Max samples to run (None = all)
        cache: Enable model output caching (default: True)
        max_tasks: Max tasks to run in parallel (for multiple tasks)
        batch: Enable batch processing (True, or int for batch size).
               Reduces costs ~50% but takes hours to complete.

    Returns:
        EvalResult (single model/task) or list of EvalResults (multiple)
    """
    task_args = task_args or {}

    eval_kwargs = {
        "tasks": task,
        "model": model,
        "epochs": epochs,
        "log_dir": str(log_dir),
        "limit": limit,
        "cache": cache,
        **task_args,
    }
    if max_tasks is not None:
        eval_kwargs["max_tasks"] = max_tasks
    if batch is not None:
        eval_kwargs["batch"] = batch

    logs = run_inspect_eval(**eval_kwargs)

    if not logs:
        raise EvalError("No results returned from eval")

    # Extract results from all logs
    results = []
    errors = []
    for log in logs:
        try:
            results.append(extract_results(log))
        except EvalError as e:
            errors.append(f"{log.eval.model}: {e}")

    if errors and not results:
        raise EvalError(f"All evals failed: {'; '.join(errors)}")

    # Return single result if single model/task, else list
    if isinstance(model, str) and isinstance(task, str):
        return results[0]
    return results


def load_eval_result(log_path: str | Path) -> EvalResult:
    """Load results from an existing eval log file."""
    log = read_eval_log(str(log_path))
    return extract_results(log)


def find_eval_logs(
    log_dir: str | Path,
    model: str | None = None,
    task: str | None = None,
) -> list[Path]:
    """Find eval logs, optionally filtered by model/task."""
    log_dir = Path(log_dir)
    logs = list(log_dir.glob("*.eval"))

    if not model and not task:
        return sorted(logs, key=lambda p: p.stat().st_mtime, reverse=True)

    # Filter by reading headers
    filtered = []
    for log_path in logs:
        try:
            log = read_eval_log(str(log_path), header_only=True)
            if model and log.eval.model != model:
                continue
            if task and log.eval.task != task:
                continue
            filtered.append(log_path)
        except Exception:
            continue

    return sorted(filtered, key=lambda p: p.stat().st_mtime, reverse=True)
