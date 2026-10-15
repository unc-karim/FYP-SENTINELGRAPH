# FYP: multi-agent security research

This repository contains the full FYP workspace:

- [Research and architecture survey](FYP_SECURITY_PROVENANCE_RESEARCH.md)
- [Implementation, experiments and setup](fyp-security/README.md)
- [Project handoff](fyp-security/docs/project-handoff.md)
- [Documentation index](fyp-security/docs/README.md)
- [Experiment 002 shopping memory handoff](fyp-security/docs/experiment-002-shopping-memory-handoff.md)

The runnable project is inside `fyp-security/`. Run commands from the implementation
documentation in that directory:

```powershell
Set-Location .\fyp-security
```

Source, configuration, synthetic fixtures, documentation and saved evidence are
versioned. Downloaded models, runtime binaries, caches, live conversation state
and the application's working SQLite database are excluded by the ignore rules.
