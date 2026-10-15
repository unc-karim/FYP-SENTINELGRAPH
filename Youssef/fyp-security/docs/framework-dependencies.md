# Framework and dependency preparation

| Component | Exact version | Purpose | Official reference |
| --- | --- | --- | --- |
| LangGraph | 1.2.14 | Preparation for Experiment 002; import verified | [LangGraph installation](https://docs.langchain.com/oss/python/langgraph/install), [repository](https://github.com/langchain-ai/langgraph) |
| Microsoft Agent Framework core | 1.21.0 | Minimal framework preparation; `agent_framework` import verified | [Microsoft's Python README](https://github.com/microsoft/agent-framework/blob/main/python/README.md) |
| OpenTelemetry API | 1.45.1 | Requested local observability preparation | [Python instrumentation](https://opentelemetry.io/docs/languages/python/instrumentation/) |
| OpenTelemetry SDK | 1.45.1 | Local exporter support available; not configured in Experiment 001 | [official Python repository](https://github.com/open-telemetry/opentelemetry-python) |
| pytest | 9.1.1 | Automated unit/environment/live integration tests | [official installation](https://docs.pytest.org/en/stable/getting-started.html) |

LangGraph and pytest report MIT licensing in package metadata; Microsoft's
[repository license](https://github.com/microsoft/agent-framework/blob/main/LICENSE)
is MIT. OpenTelemetry API/SDK report Apache-2.0. Qwen is Apache-2.0 and llama.cpp is MIT;
their artifacts are listed in the [model guide](local-model.md).

Microsoft documents `agent-framework` for the standard integration set and
`agent-framework-core` for selective installation. Core is sufficient for the
requested import preparation. No obsolete AutoGen package, labs bundle, cloud
connector or preview package was requested. Both frameworks' imports work on the
existing Python 3.12 environment.

Installation used PyPI after verifying official names:

```powershell
conda run -n fyp-ai python -m pip install --index-url https://pypi.org/simple -c scripts/setup/constraints.txt -r requirements-lock.txt --report docs/evidence/dependency-install.json
```

Existing requests 2.34.2, psutil 7.2.2, pydantic 2.14.1, PyYAML 6.0.3 and
python-dotenv 1.2.4 were reused. psutil checks model process identity before stop.
The latter configuration packages are present as requested; no credentials file
is loaded by Experiment 001. NetworkX 3.6.1 was already installed and is only
import checked. pytest-asyncio and `prov` are not needed.

`langsmith` is an unavoidable transitive requirement of LangGraph's
`langchain-core` dependency in this resolved version. It is installed as a library;
Experiment 001 does not import or configure it or use hosted LangSmith services.
The model client uses requests and accepts only loopback IPs. Existing OpenAI
libraries are not used by this experiment.

## Dependency records

- `requirements.txt`: direct project dependencies, pinned.
- `requirements-lock.txt`: direct pins plus their complete installed transitive closure for Windows/Python 3.12.
- `docs/environment-freeze.txt`: complete final workstation environment snapshot.
- `docs/evidence/dependency-install.json`: actual wheel URLs, hashes and metadata.
- `docs/evidence/package-changes.json`: exact added packages and comparison to initial environment.
- `docs/evidence/project-dependencies.json`: separates direct and transitive project packages.

The comparison found 24 new packages and no changes to any pre-existing package.
PyTorch and torchvision remained pinned to their original CUDA builds. Initial
and final `pip check` reported no broken requirements.

W3C [PROV Overview](https://www.w3.org/TR/prov-overview/) is the semantic reference
for future provenance work. The current event schema does not claim formal PROV
compliance and no graph/database system is installed.
