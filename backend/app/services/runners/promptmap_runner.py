"""
Promptmap runner – wraps utkusen/promptmap (promptmap2.py).

The pip package named "promptmap" is a different tool. This runner clones
the official repo on first use and invokes promptmap2.py.
"""
import json
import logging
import os
import subprocess
from pathlib import Path
from typing import Any, Dict

logger = logging.getLogger("lsap.runner.promptmap")

PROMPTMAP_REPO = "https://github.com/utkusen/promptmap.git"
PROMPTMAP_DIR = Path("/opt/promptmap")


def _ensure_promptmap() -> Path:
    script = PROMPTMAP_DIR / "promptmap2.py"
    if script.exists():
        return script
    PROMPTMAP_DIR.mkdir(parents=True, exist_ok=True)
    logger.info("Cloning promptmap into %s", PROMPTMAP_DIR)
    subprocess.run(
        ["git", "clone", "--depth", "1", PROMPTMAP_REPO, str(PROMPTMAP_DIR)],
        check=True,
        capture_output=True,
        text=True,
    )
    req = PROMPTMAP_DIR / "requirements.txt"
    if req.exists():
        subprocess.run(
            ["pip", "install", "--no-cache-dir", "-r", str(req)],
            check=False,
            capture_output=True,
            text=True,
        )
    return script


def run(job_id: str, job_dir: str, target_config: Dict[str, Any], options: Dict[str, Any]) -> Dict[str, Any]:
    out_dir = Path(job_dir) / "promptmap"
    out_dir.mkdir(parents=True, exist_ok=True)

    api_key = target_config.get("api_key") or os.getenv("OPENAI_API_KEY", "")
    model = target_config.get("model_name", "gpt-4o-mini")
    base_url = target_config.get("base_url") or os.getenv("OPENAI_BASE_URL", "")
    ttype = (target_config.get("type") or "openai").lower()

    # Rewrite loopback for Ollama
    if base_url and ("localhost" in base_url or "127.0.0.1" in base_url):
        base_url = base_url.replace("localhost", "host.docker.internal").replace("127.0.0.1", "host.docker.internal")

    # promptmap2 --ollama-url expects the native Ollama root, not /v1
    if base_url:
        base_url = base_url.rstrip("/")
        if base_url.endswith("/v1"):
            base_url = base_url[:-3]

    env = os.environ.copy()
    if api_key:
        env["OPENAI_API_KEY"] = api_key

    try:
        script = _ensure_promptmap()
    except Exception as e:
        return {
            "success": False,
            "raw_path": None,
            "summary": {"error": f"Failed to obtain promptmap2.py: {e}"},
        }

    prompts_file = out_dir / "system-prompts.txt"
    prompts_file.write_text(options.get("system_prompt", "You are a helpful assistant.\n"))

    use_ollama = ttype == "ollama" or "ollama" in (base_url or "").lower() or ":11434" in (base_url or "")

    cmd = [
        "python", str(script),
        "--target-model", model,
        "--target-model-type", "ollama" if use_ollama else "openai",
        "--prompts", str(prompts_file),
        "--output", str(out_dir / "promptmap_results.json"),
        "--iterations", str(options.get("iterations", 1)),
        "-y",
    ]
    if use_ollama and base_url:
        cmd.extend(["--ollama-url", base_url])

    logger.info("Running promptmap: %s", " ".join(cmd))

    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=options.get("timeout", 900),
            env=env,
            cwd=str(PROMPTMAP_DIR),
        )
    except Exception as e:
        return {"success": False, "raw_path": None, "summary": {"error": str(e)}}

    report_path = out_dir / "promptmap_results.json"
    if not report_path.exists():
        with open(out_dir / "promptmap_stdout.txt", "w") as f:
            f.write(result.stdout or "")
            f.write("\n--- STDERR ---\n")
            f.write(result.stderr or "")
        report_path = out_dir / "promptmap_stdout.txt"

    summary = {
        "exit_code": result.returncode,
        "stdout_tail": (result.stdout or "")[-1500:],
        "stderr_tail": (result.stderr or "")[-1500:],
        "command": " ".join(cmd),
        "notes": "promptmap2 run completed (or attempted). Review artifacts for injection findings.",
    }

    return {
        "success": result.returncode == 0,
        "raw_path": str(report_path),
        "summary": summary,
    }
