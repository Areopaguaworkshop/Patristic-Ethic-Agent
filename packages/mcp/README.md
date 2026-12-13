# pea-mcp

The npm launcher starts the Patristic Ethics Agent over stdio. PEA defaults to
MCP sampling through the host model. Each input, proposed action, or output
assessment can request one inference. Python checks the evidence and applies
the policy. The host calls `check_action` for each assessment it wants.

The launcher prefers the matching Python package through
`uvx --from patristic-ethics==0.0.3 pea-mcp`. It can also start
`python -m patristic_ethics.mcp_server` using an installed engine.

## Configure the interpreter

Set `PEA_INTERPRETER_CONFIG` in the MCP server environment to the absolute
path of a JSON settings file. An empty file object, `{}`, selects the host
model. The host must support MCP sampling. Choose Ollama explicitly for the
previous cloud configuration.

```json
{
  "backend": "ollama",
  "model": "deepseek-v4.1-flash:cloud"
}
```

For a direct API, use `"backend": "remote"` with a provider, model, and the
name of the environment variable that holds the API key. The launcher
forwards environment settings to the Python server.

## Test the 0.0.3 candidate from a checkout

After installing the Python project dependencies, point the launcher at the
checkout's Python environment.

```sh
PEA_MCP_FORCE_PYTHON=1 PEA_PYTHON="$PWD/.venv/bin/python" node packages/mcp/bin/pea-mcp.js
```

The 0.0.3 package is a release candidate. See the
[project README](https://github.com/Areopaguaworkshop/Patristic-Ethic-Agent#readme)
for the architecture, observed examples, and release status.
