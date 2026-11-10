# Repository development rule

For significant modifications, run `.agents/skills/premortem/SKILL.md` before
implementation. Inspect current behavior; identify failure modes, teammate
overlap, risks to old experiments, and persistence/logging risks; define a
rollback/recovery plan; write the findings in chat before touching code.

This applies especially to architecture, agent permissions, memory, resources,
logging schemas, attacks, graphs, forecasting, and persistent state. Preserve
existing experiment evidence. Keep Leen's graphs, Hassan's compromise labeling,
and Karim's forecasting outside another task's scope unless explicitly requested.
