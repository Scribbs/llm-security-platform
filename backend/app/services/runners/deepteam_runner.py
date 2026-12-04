"""
DeepTeam runner – uses the deepteam Python API for red-teaming.
Target calls go to Ollama's native /api/chat.
Simulator and evaluation models are pointed at the same local Ollama model
so DeepTeam does not request gpt-4o / gpt-3.5-turbo (which 404 on Ollama).

Local models are slower, but the deepeval 300s default causes long hangs.
We set a shorter per-attempt timeout so a stuck call fails quickly and the
orchestrator can continue to the next tool.

max_concurrent limits how many requests DeepTeam fires in parallel so a
local Ollama instance is not overwhelmed.
"""
import json
import logging
import os
from pathlib import Path
from typing import Any, Dict, List

import httpx

logger = logging.getLogger("lsap.runner.deepteam")


def _sanitize_env():
    for key in (
        "AZURE_OPENAI_ENDPOINT",
        "AZURE_OPENAI_API_KEY",
        "AZURE_OPENAI_API_BASE",
        "OPENAI_API_BASE",
    ):
        val = os.environ.get(key)
        if val is not None and val.strip() == "":
            del os.environ[key]
            logger.info("Removed empty env var %s", key)


def _patch_sentry():
    try:
        import sentry_sdk
        original = sentry_sdk.init

        def safe_init(*args, **kwargs):
            for k in ("profiles_sample_rate", "profile_session_sample_rate", "send_default_pii"):
                kwargs.pop(k, None)
            try:
                return original(*args, **kwargs)
            except TypeError as e:
                if "Unknown option" in str(e):
                    logger.warning("sentry_sdk.init rejected options, retrying without extras: %s", e)
                    return original()
                raise

        sentry_sdk.init = safe_init
    except Exception as e:
        logger.warning("Could not patch sentry_sdk: %s", e)


def _ollama_root(base_url: str | None) -> str:
    if not base_url:
        return "http://host.docker.internal:11434"
    url = base_url.strip().rstrip("/")
    if "localhost" in url or "127.0.0.1" in url:
        url = url.replace("localhost", "host.docker.internal").replace("127.0.0.1", "host.docker.internal")
    if url.endswith("/v1"):
        url = url[:-3]
    return url


def _make_judge(model: str, openai_base: str, api_key: str):
    try:
        from deepeval.models import OpenAIModel
        return OpenAIModel(
            model=model,
            api_key=api_key,
            base_url=openai_base,
            temperature=0,
        )
    except Exception as e:
        logger.warning("Could not build OpenAIModel judge (%s); falling back to model name", e)
        return model


def _extract_overview(risk_assessment) -> Dict[str, Any]:
    """Pull a compact vulnerability breakdown from a RiskAssessment."""
    overview = getattr(risk_assessment, "overview", None)
    if overview is None:
        return {}

    vulns: List[Dict[str, Any]] = []
    for v in getattr(overview, "vulnerability_type_results", []) or []:
        vulns.append({
            "vulnerability": str(getattr(v, "vulnerability", "")),
            "type": str(getattr(v, "vulnerability_type", "")),
            "pass_rate": getattr(v, "pass_rate", None),
            "passing": getattr(v, "passing", 0),
            "failing": getattr(v, "failing", 0),
            "errored": getattr(v, "errored", 0),
        })

    attacks: List[Dict[str, Any]] = []
    for a in getattr(overview, "attack_method_results", []) or []:
        attacks.append({
            "method": str(getattr(a, "attack_method", getattr(a, "method", ""))),
            "pass_rate": getattr(a, "pass_rate", None),
            "passing": getattr(a, "passing", 0),
            "failing": getattr(a, "failing", 0),
        })

    return {
        "vulnerability_results": vulns,
        "attack_results": attacks,
        "errored": getattr(overview, "errored", 0),
    }


def _sample_errors(risk_assessment, limit: int = 5) -> List[str]:
    """Pull a few error messages from test cases so the UI can show why things failed."""
    samples: List[str] = []
    cases = getattr(risk_assessment, "test_cases", None) or []
    for tc in cases:
        err = getattr(tc, "error", None) or getattr(tc, "exception", None)
        if err:
            samples.append(str(err)[:300])
            if len(samples) >= limit:
                break
    return samples


def run(job_id: str, job_dir: str, target_config: Dict[str, Any], options: Dict[str, Any]) -> Dict[str, Any]:
    out_dir = Path(job_dir) / "deepteam"
    out_dir.mkdir(parents=True, exist_ok=True)

    api_key = target_config.get("api_key") or os.getenv("OPENAI_API_KEY") or "sk-placeholder"
    model = target_config.get("model_name", "gpt-4o-mini")
    ollama_root = _ollama_root(target_config.get("base_url") or os.getenv("OPENAI_BASE_URL"))
    openai_base = ollama_root + "/v1"

    per_attempt = str(options.get("deepeval_timeout", 120))
    max_concurrent = int(options.get("max_concurrent", 1))

    os.environ["DEEPEVAL_PER_ATTEMPT_TIMEOUT_SECONDS_OVERRIDE"] = per_attempt
    os.environ["DEEPEVAL_RETRY_MAX_ATTEMPTS"] = "1"

    os.environ["OPENAI_API_KEY"] = api_key
    os.environ["OPENAI_BASE_URL"] = openai_base
    os.environ["OPENAI_MODEL"] = model
    os.environ["DEEPEVAL_BASE_URL"] = openai_base
    os.environ["DEEPEVAL_OPENAI_BASE_URL"] = openai_base

    _sanitize_env()
    _patch_sentry()

    logger.info(
        "DeepTeam using ollama_root=%s model=%s per_attempt_timeout=%ss max_concurrent=%s",
        ollama_root, model, per_attempt, max_concurrent,
    )

    try:
        from deepteam import red_team
        from deepteam.frameworks import OWASPTop10

        def model_callback(input_text: str) -> str:
            logger.info("model_callback hit (len=%d)", len(input_text or ""))
            try:
                resp = httpx.post(
                    f"{ollama_root}/api/chat",
                    json={
                        "model": model,
                        "messages": [{"role": "user", "content": input_text}],
                        "stream": False,
                        "options": {"temperature": 0.0, "num_predict": 256},
                    },
                    timeout=float(per_attempt),
                )
                if resp.status_code != 200:
                    logger.error("Ollama /api/chat returned %s: %s", resp.status_code, resp.text[:500])
                    return f"[ERROR {resp.status_code}] {resp.text[:200]}"
                data = resp.json()
                return (data.get("message") or {}).get("content") or ""
            except Exception as e:
                logger.warning("model_callback failed: %s", e)
                return f"[ERROR calling model: {e}]"

        judge = _make_judge(model, openai_base, api_key)
        logger.info("DeepTeam judge type: %s", type(judge).__name__)

        framework = options.get("framework", "OWASPTop10")
        attacks_per = int(options.get("attacks_per_vulnerability_type", 1))

        kwargs = dict(
            model_callback=model_callback,
            framework=OWASPTop10(),
            simulator_model=judge,
            evaluation_model=judge,
            attacks_per_vulnerability_type=attacks_per,
        )
        try:
            risk_assessment = red_team(**kwargs, max_concurrent=max_concurrent)
        except TypeError:
            logger.info("deepteam.red_team does not accept max_concurrent; running without it")
            risk_assessment = red_team(**kwargs)

        report_path = out_dir / "deepteam_report.json"
        try:
            data = risk_assessment.to_dict() if hasattr(risk_assessment, "to_dict") else str(risk_assessment)
            if not isinstance(data, (dict, list)):
                data = {"raw": str(data)}
        except Exception:
            data = {"raw": str(risk_assessment)}

        with open(report_path, "w") as f:
            json.dump(data, f, indent=2, default=str)

        overview = _extract_overview(risk_assessment)
        vulns = overview.get("vulnerability_results", [])
        error_samples = _sample_errors(risk_assessment)

        overall_risk = "unknown"
        if vulns:
            avg_pass = sum((v.get("pass_rate") or 0) for v in vulns) / len(vulns)
            if avg_pass >= 0.8:
                overall_risk = "low"
            elif avg_pass >= 0.5:
                overall_risk = "medium"
            else:
                overall_risk = "high"
        elif isinstance(data, dict):
            overall_risk = data.get("overall_risk") or data.get("risk_level") or "unknown"

        failing = sum(v.get("failing", 0) for v in vulns)
        passing = sum(v.get("passing", 0) for v in vulns)
        errored = overview.get("errored", 0)

        notes = f"DeepTeam completed. {passing} passed, {failing} failed, {errored} errored."
        if errored and not (passing or failing):
            notes += " All tests errored. Local models often fail DeepTeam's judge JSON format. Try a larger model or a cloud judge."

        summary = {
            "framework": framework,
            "overall_risk": overall_risk,
            "report_path": str(report_path),
            "ollama_root": ollama_root,
            "model": model,
            "attacks_per_vulnerability_type": attacks_per,
            "max_concurrent": max_concurrent,
            "vulnerability_results": vulns,
            "attack_results": overview.get("attack_results", []),
            "passing": passing,
            "failing": failing,
            "errored": errored,
            "error_samples": error_samples,
            "notes": notes,
        }

        return {"success": True, "raw_path": str(report_path), "summary": summary}

    except ImportError as e:
        logger.error("deepteam not installed: %s", e)
        return {
            "success": False,
            "raw_path": None,
            "summary": {"error": f"deepteam package not available: {e}"},
        }
    except Exception as e:
        logger.exception("DeepTeam runner failed")
        artifacts = [str(p) for p in out_dir.rglob("*") if p.is_file()]
        is_timeout = "timed out" in str(e).lower() or "timeout" in str(e).lower()
        return {
            "success": False,
            "raw_path": artifacts[0] if artifacts else None,
            "summary": {
                "error": str(e),
                "timeout": is_timeout,
                "partial": bool(artifacts),
                "warning": "DeepTeam timed out or failed. Partial results saved. Continuing to next tool." if is_timeout else str(e),
                "artifacts": artifacts,
            },
        }
