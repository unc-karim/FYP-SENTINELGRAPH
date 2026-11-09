# Local model server scripts

`start_qwen3_server.bat` and `stop_qwen3_server.bat` use `fyp-ai` and call
`manage_server.py`. Startup binds localhost and records process identity/logs in
`.runtime/server/`. Stop validates that identity before terminating the server.
All arguments are documented in `docs/local-model.md`.
