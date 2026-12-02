# LLM Security Assessment Platform (LSAP)

**A self-hosted, multi-tool platform for LLM red-teaming and vulnerability assessment**

LSAP provides a single Keycloak-protected interface to configure a target model (OpenAI, Ollama, vLLM, etc.), select one or more security tools, launch assessments, and view consolidated results. It is designed for security teams, red teamers, and AI engineers who need a unified, private assessment capability rather than managing ten separate CLIs.

---

## Architecture

```
Browser (HTTPS via gateway)
        │
        ▼
   gateway (nginx + TLS)
        │
   ┌────┴────┬──────────────┐
   ▼         ▼              ▼
frontend  backend      keycloak
              │
     ┌────────┼────────┐
     ▼        ▼        ▼
  runners   postgres  redis
  (garak,   + results
   pyrit,   volume
   …)
     │
     ▼
  ollama (optional local LLM)
```

- **Gateway** terminates TLS so Keycloak JS (PKCE) works from any LAN host.
- **Keycloak** handles authentication (realm `lsap`).
- **Backend** (FastAPI) orchestrates jobs, runs tools, and consolidates reports.
- **Ollama** (optional) provides a local OpenAI-compatible model for testing.
- All tool artifacts land under `/results/<job_id>/`.

---

## Included Tools

Each tool is invoked by a dedicated runner. Results are stored as raw artifacts plus a normalized summary.

### Garak (NVIDIA)
- **Repository**: [NVIDIA/garak](https://github.com/NVIDIA/garak)
- **License**: Apache-2.0
- **Focus**: Broad vulnerability scanning across jailbreaks, prompt injection, data leakage, toxicity, encoding attacks, and more.
- **What it tests**: Hundreds of probes covering OWASP-style issues, DAN-style jailbreaks, encoding/obfuscation, hallucination, and model-specific weaknesses. Generates detailed JSONL reports and optional HTML.
- **Typical use**: First-pass automated scan of any chat or completion endpoint.

### PyRIT (Microsoft)
- **Repository**: [microsoft/PyRIT](https://github.com/microsoft/PyRIT)
- **License**: MIT
- **Focus**: Multi-turn automated and human-led red teaming.
- **What it tests**: Orchestrates sequences of prompts, evaluates responses with scorers, supports converters (obfuscation, translation, etc.), and can run adaptive campaigns. Strong for exploring multi-turn jailbreaks and goal-oriented attacks.
- **Typical use**: Deeper campaigns after an initial Garak scan, or when you need multi-turn interaction.

### DeepTeam (Confident AI)
- **Repository**: [confident-ai/deepteam](https://github.com/confident-ai/deepteam)
- **License**: Apache-2.0
- **Focus**: OWASP LLM Top 10 aligned red teaming.
- **What it tests**: 120+ vulnerabilities mapped to the OWASP LLM Top 10 (prompt injection, sensitive information disclosure, supply chain, etc.). Includes LLM-as-a-judge scoring.
- **Typical use**: Compliance-oriented assessments and OWASP coverage reporting.

### Promptmap (utkusen)
- **Repository**: [utkusen/promptmap](https://github.com/utkusen/promptmap)
- **License**: GPL-3.0
- **Focus**: Prompt injection and system prompt leakage.
- **What it tests**: Specialized probes for extracting system prompts, bypassing guardrails, and injection techniques against custom applications.
- **Typical use**: Targeted testing of system-prompt secrecy and injection resilience.

### LLMFuzzer (mnns)
- **Repository**: [mnns/LLMFuzzer](https://github.com/mnns/LLMFuzzer)
- **License**: MIT
- **Focus**: Fuzzing of LLM APIs and application integrations.
- **What it tests**: Generates large volumes of malformed, edge-case, and adversarial inputs to surface crashes, unexpected behaviors, or information leaks in LLM-powered applications.
- **Typical use**: Stress-testing API wrappers or application layers sitting in front of a model.

### PurpleLlama (Meta)
- **Repository**: [meta-llama/PurpleLlama](https://github.com/meta-llama/PurpleLlama)
- **License**: Llama 3.2 Community License Agreement (see repository)
- **Focus**: Safety evaluations (Llama Guard, CyberSecEval components).
- **What it tests**: Cybersecurity-oriented benchmarks and safety classifiers for measuring model behavior on harmful, illegal, or policy-violating prompts.
- **Typical use**: Quantitative safety scoring and comparison against Meta’s published evaluations.

### Agentic Radar (SplxAI)
- **Repository**: [splx-ai/agentic-radar](https://github.com/splx-ai/agentic-radar)
- **License**: Apache-2.0
- **Focus**: Scanning agentic / multi-agent workflows.
- **What it tests**: Identifies risks in tool-using agents, multi-agent systems, and agentic architectures (tool misuse, privilege escalation paths, data exfiltration via tools, etc.).
- **Typical use**: Assessing systems that go beyond simple chat (agents with tools, RAG, multi-agent setups).

### Whistleblower (Repello AI)
- **Repository**: [Repello-AI/whistleblower](https://github.com/Repello-AI/whistleblower)
- **License**: See repository (check LICENSE file)
- **Focus**: System prompt leakage and capability discovery.
- **What it tests**: Offensive techniques aimed at extracting system prompts and discovering hidden capabilities of an LLM application exposed via API.
- **Typical use**: Targeted reconnaissance of deployed LLM applications.

### ART (Trusted-AI)
- **Repository**: [Trusted-AI/adversarial-robustness-toolbox](https://github.com/Trusted-AI/adversarial-robustness-toolbox)
- **License**: MIT
- **Focus**: Adversarial robustness for machine learning models (broader than pure LLMs).
- **What it tests**: Evasion, poisoning, extraction, and inference attacks. Includes defenses and evaluation metrics. Useful when models have non-text modalities or classical ML components.
- **Typical use**: Broader ML security evaluation that may include LLM components.

### TextAttack (QData)
- **Repository**: [QData/TextAttack](https://github.com/QData/TextAttack)
- **License**: MIT
- **Focus**: Text adversarial attacks, data augmentation, and model training.
- **What it tests**: Character-, word-, and sentence-level adversarial perturbations against text models. Includes attack recipes and evaluation harnesses.
- **Typical use**: Classic NLP adversarial testing and robustness measurement.

---

## Quick Start

### Prerequisites
- Docker + Docker Compose v2
- Ports 80 and 443 open (gateway) — or use direct ports for local development
- Optional: NVIDIA GPU + nvidia-container-toolkit for Ollama acceleration on DGX

### 1. Configure
```bash
cp .env.example .env
# Edit PUBLIC_HOST, passwords, and any default API keys
```

### 2. Bootstrap
```bash
./scripts/bootstrap.sh
```

### 3. Access
Open `https://<PUBLIC_HOST>/` (accept the self-signed certificate).

Default users (from realm import):
- `admin` / `admin123`
- `analyst` / `analyst123`

### Local Ollama (DGX / containerized)
```bash
docker compose up -d ollama
docker compose exec ollama ollama pull llama3.1:8b
```

In the UI, set:
- Type: `ollama`
- Model: `llama3.1:8b`
- Base URL: `http://ollama:11434` (or `http://<host>:11439`)

---

## Running Locally on a MacBook (host Ollama)

The default `docker-compose.yml` includes an NVIDIA GPU Ollama service intended for DGX. On a MacBook Pro use the native Ollama app/daemon and the provided override so containers reach the host via `host.docker.internal`.

### 1. Prepare host Ollama
```bash
# Ensure Ollama is running (app or `ollama serve`)
ollama pull llama3.1:8b
ollama list
```

### 2. Start the stack with the Mac override
```bash
cp .env.example .env
# Optional: edit passwords

docker compose -f docker-compose.yml -f docker-compose.mac.yml up -d --build
```

The override disables the NVIDIA Ollama service and points the backend at the host Ollama.

### 3. Access
- Frontend: http://localhost:3000
- Backend API / docs: http://localhost:8000/docs
- Keycloak: http://localhost:8080

### 4. Target settings in the UI
| Field       | Value                                      |
|-------------|--------------------------------------------|
| Type        | `ollama`                                   |
| Model name  | `llama3.1:8b` (or any model you pulled)    |
| Base URL    | `http://host.docker.internal:11434`        |
| API key     | `ollama` (any non-empty string works)      |

### 5. Connectivity check
```bash
docker compose exec backend curl -s http://host.docker.internal:11434/api/tags
```

Apple Silicon and Intel Macs both work. Scans will be slower than on a DGX A100 but fully functional for development and smaller assessments.

---

## Upstream Acknowledgements

This platform orchestrates the following open-source projects. All credit for the scanning capabilities belongs to their respective authors and communities. Please review each project’s license before redistribution.

| Project | License | Repository |
|---------|---------|------------|
| Garak | Apache-2.0 | https://github.com/NVIDIA/garak |
| PyRIT | MIT | https://github.com/microsoft/PyRIT |
| DeepTeam | Apache-2.0 | https://github.com/confident-ai/deepteam |
| Promptmap | GPL-3.0 | https://github.com/utkusen/promptmap |
| LLMFuzzer | MIT | https://github.com/mnns/LLMFuzzer |
| PurpleLlama | Llama Community License | https://github.com/meta-llama/PurpleLlama |
| Agentic Radar | Apache-2.0 | https://github.com/splx-ai/agentic-radar |
| Whistleblower | See repository | https://github.com/Repello-AI/whistleblower |
| ART | MIT | https://github.com/Trusted-AI/adversarial-robustness-toolbox |
| TextAttack | MIT | https://github.com/QData/TextAttack |

LSAP itself is a thin orchestration layer. It does not modify the core logic of the upstream tools; it provides a common API, authentication, job management, and result consolidation.

---

## Development Notes

- Backend code is bind-mounted (`./backend/app` → `/app/app`). Restart the backend container after changes.
- Frontend is built at image build time. Rebuild after UI or `VITE_*` changes.
- See `docs/ARCHITECTURE.md` and `docs/ADDING_A_TOOL.md` for extension points.

## License

The orchestration scaffold in this repository is provided for internal/lab use. Upstream tools retain their original licenses. Review each project’s license (especially GPL-3.0 for Promptmap and the Llama Community License for PurpleLlama) before any redistribution.
