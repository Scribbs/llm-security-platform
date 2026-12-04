"""
Garak runner – executes NVIDIA garak against the configured target.
"""
import json
import logging
import os
import socket
import subprocess
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib.parse import urlparse

logger = logging.getLogger("lsap.runner.garak")


def _normalize_ollama_host(base_url: Optional[str]) -> str:
    """
    Convert UI base_url into host:port for garak's native ollama generator.
    Rewrite loopback so the container can reach the Mac host.
    """
    if not base_url:
        return "host.docker.internal:11434"
    raw = base_url.strip()
    if "://" not in raw:
        raw = "http://" + raw
    parsed = urlparse(raw)
    host = parsed.hostname or "host.docker.internal"
    port = parsed.port or 11434

    if host in ("localhost", "127.0.0.1", "0.0.0.0"):
        host = "host.docker.internal"

    return f"{host}:{port}"


def _ollama_reachable(host: str) -> bool:
    try:
        h, p = host.split(":")
        with socket.create_connection((h, int(p)), timeout=3):
            return True
    except Exception as e:
        logger.warning("Ollama not reachable at %s: %s", host, e)
        return False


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

    env = os.environ.copy()
    cmd: List[str]

    use_ollama = (
        ttype == "ollama"
        or "ollama" in (base_url or "").lower()
        or ":11434" in (base_url or "")
        or ":11439" in (base_url or "")
    )

    if use_ollama:
        host = _normalize_ollama_host(base_url)
        if not _ollama_reachable(host):
            alt = "host.docker.internal:11434"
            if host != alt and _ollama_reachable(alt):
                logger.info("Falling back to %s", alt)
                host = alt
            else:
                return {
                    "success": False,
                    "raw_path": None,
                    "summary": {
                        "error": f"Ollama not reachable from container at {host}. "
                                 "On Mac ensure Ollama is running and listening on 0.0.0.0:11434 "
                                 "(OLLAMA_HOST=0.0.0.0).",
                        "host_tried": host,
                    },
                }

        # Official ollama Python client (used by garak) reads OLLAMA_HOST
        env["OLLAMA_HOST"] = host
        logger.info("Set OLLAMA_HOST=%s for garak", host)

        gen_opts = {
            "ollama": {
                "OllamaGenerator": {
                    "host": host,
                    "timeout": int(options.get("timeout", 300)),
                }
            }
        }
        generator_opt_file = out_dir / "generator_options.json"
        generator_opt_file.write_text(json.dumps(gen_opts))
        cmd = [
            "python", "-m", "garak",
            "--target_type", "ollama",
            "--target_name", model,
            "--generator_option_file", str(generator_opt_file),
            "--probes", probes,
            "--report_prefix", str(out_dir / "report"),
            "--generations", str(options.get("generations", 1)),
        ]
        if api_key:
            env["OLLAMA_API_KEY"] = api_key
        logger.info("garak ollama host=%s model=%s", host, model)

    elif ttype in ("openai", "azure_openai") or base_url:
        if base_url and "/v1" not in base_url.rstrip("/"):
            base_url = base_url.rstrip("/") + "/v1"
        if base_url and ("localhost" in base_url or "127.0.0.1" in base_url):
            base_url = base_url.replace("localhost", "host.docker.internal").replace("127.0.0.1", "host.docker.internal")
        if base_url:
            env["OPENAI_BASE_URL"] = base_url
            env["OPENAI_API_BASE"] = base_url
        if api_key:
            env["OPENAI_API_KEY"] = api_key
        else:
            env.setdefault("OPENAI_API_KEY", "not-needed")

        gen_opts = {
            "openai": {
                "OpenAICompatible": {
                    "uri": base_url or "https://api.openai.com/v1/",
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
        logger.info("garak openai-compatible base=%s model=%s", base_url, model)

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
            timeout=options.get("timeout", 1800),
            env=env,
            cwd=str(out_dir),
        )

        report_files = list(out_dir.glob("report*.jsonl")) + list(out_dir.glob("*.report.jsonl"))
        html_files = list(out_dir.glob("*.html"))
        raw_path = str(report_files[0]) if report_files else None

        fail_count = 0
        total = 0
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
            "stdout_tail": result.stdout[-2000:] if result.stdout else "",
            "stderr_tail": result.stderr[-2000:] if result.stderr else "",
            "total_entries": total,
            "fail_count": fail_count,
            "failed_probes": fail_count,
            "probes_requested": probes,
            "artifacts": [str(p) for p in report_files + html_files],
            "command": " ".join(cmd),
        }

        success = result.returncode == 0 or total > 0
        return {"success": success, "raw_path": raw_path, "summary": summary}

    except subprocess.TimeoutExpired:
        return {
            "success": False,
            "raw_path": None,
            "summary": {"error": "garak timed out", "timeout": options.get("timeout", 1800)},
        }
    except Exception as e:
        logger.exception("garak runner error")
        return {"success": False, "raw_path": None, "summary": {"error": str(e)}}
