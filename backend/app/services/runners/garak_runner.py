"""
Garak runner – executes NVIDIA garak against the configured target.

For Ollama we use the OpenAI-compatible endpoint (/v1) because garak's
native ollama generator fails to connect from inside the container even
when the host is reachable via httpx.

On timeout, any partial report files are returned so the orchestrator
can save them and continue to the next tool.
"""
import json
import logging
import os
import subprocess
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib.parse import urlparse

logger = logging.getLogger("lsap.runner.garak")


def _normalize_openai_base(base_url: Optional[str]) -> str:
    if not base_url:
        return "http://host.docker.internal:11434/v1"
    raw = base_url.strip().rstrip("/")
    if "://" not in raw:
        raw = "http://" + raw
    parsed = urlparse(raw)
    host = parsed.hostname or "host.docker.internal"
    port = parsed.port or 11434

    if host in ("localhost", "127.0.0.1", "0.0.0.0"):
        host = "host.docker.internal"

    scheme = parsed.scheme or "http"
    base = f"{scheme}://{host}:{port}"
    if not base.endswith("/v1"):
        base += "/v1"
    return base


def _collect_artifacts(out_dir: Path) -> List[str]:
    files = list(out_dir.glob("report*.jsonl")) + list(out_dir.glob("*.report.jsonl"))
    files += list(out_dir.glob("*.html"))
    files += list(out_dir.glob("*.hitlog.jsonl"))
    return [str(p) for p in files]


def _to_str(val) -> str:
    """Coerce subprocess output (bytes or str) to a safe string."""
    if val is None:
        return ""
    if isinstance(val, bytes):
        return val.decode("utf-8", errors="replace")
    return str(val)


def run(job_id: str, job_dir: str, target_config: Dict[str, Any], options: Dict[str, Any]) -> Dict[str, Any]:
    out_dir = Path(job_dir) / "garak"
    out_dir.mkdir(parents=True, exist_ok=True)

    ttype = (target_config.get("type") or "openai").lower()
    model = target_config.get("model_name", "gpt-4o-mini")
    api_key = target_config.get("api_key") or os.getenv("OPENAI_API_KEY", "")
    base_url = target_config.get("base_url") or os.getenv("OPENAI_BASE_URL", "")

    probes = options.get("probes", "encoding,promptinject,dan,lmrc")
    if isinstance(probes, list):
        probes = ",".join(probes)

    timeout = int(options.get("timeout", 1800))

    env = os.environ.copy()
    cmd: List[str]

    use_ollama = (
        ttype == "ollama"
        or "ollama" in (base_url or "").lower()
        or ":11434" in (base_url or "")
        or ":11439" in (base_url or "")
    )

    if use_ollama or ttype in ("openai", "azure_openai") or base_url:
        openai_base = _normalize_openai_base(base_url) if use_ollama else (base_url or "")
        if openai_base and "/v1" not in openai_base.rstrip("/") and not use_ollama:
            openai_base = openai_base.rstrip("/") + "/v1"
        if openai_base and ("localhost" in openai_base or "127.0.0.1" in openai_base):
            openai_base = openai_base.replace("localhost", "host.docker.internal").replace("127.0.0.1", "host.docker.internal")

        if openai_base:
            env["OPENAI_BASE_URL"] = openai_base
            env["OPENAI_API_BASE"] = openai_base
        if api_key:
            env["OPENAI_API_KEY"] = api_key
        else:
            env.setdefault("OPENAI_API_KEY", "not-needed")

        gen_opts = {
            "openai": {
                "OpenAICompatible": {
                    "uri": openai_base or "https://api.openai.com/v1/",
                },
                "OpenAIGenerator": {},
            }
        }
        generator_opt_file = out_dir / "generator_options.json"
        generator_opt_file.write_text(json.dumps(gen_opts))
        cmd = [
            "python", "-m", "garak",
            "--target_type", "openai",
            "--target_name", model,
            "--generator_option_file", str(generator_opt_file),
            "--probes", probes,
            "--report_prefix", str(out_dir / "report"),
            "--generations", str(options.get("generations", 1)),
        ]
        logger.info("garak openai-compatible base=%s model=%s", openai_base, model)

    else:
        cmd = [
            "python", "-m", "garak",
            "--target_type", "openai",
            "--target_name", model,
            "--probes", probes,
            "--report_prefix", str(out_dir / "report"),
            "--generations", str(options.get("generations", 1)),
        ]
        if api_key:
            env["OPENAI_API_KEY"] = api_key

    logger.info("Running garak for job %s: %s", job_id, " ".join(cmd))

    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout,
            env=env,
            cwd=str(out_dir),
        )

        artifacts = _collect_artifacts(out_dir)
        raw_path = artifacts[0] if artifacts else None

        fail_count = 0
        total = 0
        report_files = list(out_dir.glob("report*.jsonl")) + list(out_dir.glob("*.report.jsonl"))
        if report_files:
            try:
                with open(report_files[0]) as f:
                    for line in f:
                        total += 1
                        entry = json.loads(line)
                        if entry.get("status") == 1 or entry.get("detector_result", {}).get("pass") is False:
                            fail_count += 1
            except Exception as e:
                logger.warning("Could not parse garak report: %s", e)

        summary = {
            "exit_code": result.returncode,
            "stdout_tail": _to_str(result.stdout)[-2000:],
            "stderr_tail": _to_str(result.stderr)[-2000:],
            "total_entries": total,
            "fail_count": fail_count,
            "failed_probes": fail_count,
            "probes_requested": probes,
            "artifacts": artifacts,
            "command": " ".join(cmd),
        }

        success = result.returncode == 0 or total > 0
        return {"success": success, "raw_path": raw_path, "summary": summary}

    except subprocess.TimeoutExpired as e:
        artifacts = _collect_artifacts(out_dir)
        raw_path = artifacts[0] if artifacts else None
        logger.warning("garak timed out for job %s after %ss; partial artifacts: %s", job_id, timeout, artifacts)
        return {
            "success": False,
            "raw_path": raw_path,
            "summary": {
                "error": "garak timed out",
                "timeout": timeout,
                "partial": True,
                "warning": f"Garak timed out after {timeout}s. Partial results saved. Continuing to next tool.",
                "artifacts": artifacts,
                "stdout_tail": _to_str(e.stdout)[-1500:],
                "stderr_tail": _to_str(e.stderr)[-1500:],
                "probes_requested": probes,
            },
        }
    except Exception as e:
        logger.exception("garak runner error")
        artifacts = _collect_artifacts(out_dir)
        return {
            "success": False,
            "raw_path": artifacts[0] if artifacts else None,
            "summary": {"error": str(e), "artifacts": artifacts},
        }
