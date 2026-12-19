# Host modes

Host adapters, controlled display support, and setup instructions for OpenCode, Codex, Claude Code, MCP clients, and controlled clients.

| Host | Native adapter | Controlled display |
|---|---|---|
| OpenCode | Advisory prompt guidance and covered pre-tool gate; text-only SDK history | Tools-disabled runner checks effective config, buffers candidates and assesses before release; live managed-policy/compaction evidence incomplete |
| Codex | Covered prompt/pre-tool block protocol, optional hook-observed history; live delivery incomplete | Unsupported: preventive tools-disabled boundary not established |
| Claude Code | Covered prompt/pre-tool block protocol, optional hook-observed history; live delivery incomplete | Tools-disabled print/JSON runner with buffered review; live enforcement/continuation evidence incomplete |

Native hooks provide no general before-display guarantee. Their covered error responses require the hook process to remain alive. The [shared conformance report](evaluation/host-conformance.md) covers synthetic adapter contracts, not installed-host enforcement. Host versions, examples and limits: [OpenCode](hosts/opencode.md), [Codex](hosts/codex.md), [Claude](hosts/claude-code.md).

## Host setup

PEA does not configure a host automatically. Choose one surface:

| Surface | What it checks | Setup |
|---|---|---|
| MCP server | Exposes four read-only tools; the host must call `check_action` | Add `npx pea-mcp` to the host |
| MCP proxy | Every downstream `tools/call` before it runs | Launch the proxy as the host's MCP command |
| Codex hooks | Supported prompt and pre-tool events | Add `examples/codex/hooks.json` |
| Claude Code hooks | Supported prompt and pre-tool events | Add `examples/claude-code/settings.json` |
| OpenCode plugin | Advisory input and covered pre-tool events | Load `adapters/opencode/index.ts` |
| Controlled client | Input and output; buffers host output | Run `pea-controlled` or `pea-controlled-claude` |

**MCP server.** Add the server in the host configuration:

```json
{
  "mcpServers": {
    "pea": {
      "command": "npx",
      "args": ["pea-mcp"]
    }
  }
}
```

When the host calls `check_action`, PEA defaults to MCP sampling. The host chooses the model and can decline the request. PEA validates the returned evidence and applies the Python policy. If the host lacks sampling or PEA receives an unusable result, PEA returns `withhold` with the reason. Some clients report declined sampling directly. Choose another backend explicitly to use it.

| Interpreter choice | Environment for the MCP server |
|---|---|
| Host model through MCP sampling | Leave `PEA_BACKEND` unset or set it to `host` |
| Previous default, Ollama with DeepSeek Cloud | Set `PEA_BACKEND=ollama`. The default model is `deepseek-v4.1-flash:cloud`. |
| Local Ollama model | Set `PEA_BACKEND=ollama` and `PEA_MODEL` to an installed local model tag. `PEA_HOST` defaults to `http://localhost:11434`. |
| Direct provider API | Set `PEA_BACKEND=remote`, `PEA_PROVIDER` (for example `openai` or `deepseek`) and the provider's API key in the server environment. Set `PEA_MODEL` if your provider requires it. |
| Offline testing | Set `PEA_BACKEND=fake`. |

For hosts that support an `env` entry, add `"env": {"PEA_BACKEND": "ollama"}` to the PEA server configuration to keep the previous setup. If you had set only `PEA_MODEL` or `PEA_HOST` for Ollama, also set `PEA_BACKEND=ollama`. This setting guide applies to the MCP server. The proxy and host adapters have their own setup.

**JSON interpreter settings.** Set `PEA_INTERPRETER_CONFIG` in the MCP server environment to the absolute path of a JSON file. The file takes precedence over the backend environment settings in the table. For example, a direct DeepSeek API configuration looks like this:

```json
{
  "backend": "remote",
  "provider": "deepseek",
  "model": "deepseek-chat",
  "api_key_env": "DEEPSEEK_API_KEY",
  "timeout_seconds": 15
}
```

Set the key in the named environment variable. For an OpenAI-compatible API with a custom URL, set `"provider": "custom"` and `"base_url"` to the API base URL. To restore the previous default through JSON, use `{"backend": "ollama", "model": "deepseek-v4.1-flash:cloud"}`. An empty JSON object selects host sampling. The MCP server uses the bilingual interpreter for English, Chinese, and mixed-language requests and drafts. Set `"prompt": "legacy"` in the settings file to compare the earlier prompt. Without a settings file, use `PEA_INTERPRETER_PROMPT=legacy`.

The host or model must call `check_action`. For automatic tool gating, run the proxy as the host's MCP command:

```sh
python -m patristic_ethics.proxy \
  --downstream-cmd "npx -y @modelcontextprotocol/server-filesystem /tmp" \
  --backend ollama
```

For Pi, OMP and Hermes, add an MCP server named `pea` with the same command:

```sh
npx -y pea-mcp@0.0.1
# or the installed executable:
pea-mcp
```

These hosts expose the four PEA tools; they do not gate their own prompts or tools automatically.

**Codex.** Copy the example hook file and replace its command with the installed console script:

```sh
mkdir -p .codex
cp examples/codex/hooks.json .codex/hooks.json
# .codex/hooks.json: "command": "pea-codex-hook"
```

Enable hooks in `~/.codex/config.toml`:

```toml
[features]
hooks = true
```

Open the project in Codex and trust the project hook. An untrusted hook file is silently skipped. From this checkout, use `uv run --project "$PWD" python -m patristic_ethics.adapters.codex` as the command instead of `pea-codex-hook`.

**Claude Code.** Copy the example settings and replace the command with `pea-claude-hook`:

```sh
mkdir -p .claude
cp examples/claude-code/settings.json .claude/settings.json
# .claude/settings.json: "command": "pea-claude-hook"
```

To test without changing your user settings:

```sh
claude --settings "$PWD/examples/claude-code/settings.json" --print "How do I write a regex?"
```

The example covers `UserPromptSubmit` and `PreToolUse` for `Bash` only. From this checkout, use `uv run --project "$PWD" python -m patristic_ethics.adapters.claude_code`.

**OpenCode.** Copy the plugin and example config:

```sh
cp examples/opencode/opencode.json ./opencode.json
mkdir -p .opencode/plugins
cp adapters/opencode/index.ts .opencode/plugins/pea-ethics.ts
# opencode.json: "plugin": [".opencode/plugins/pea-ethics.ts"]
```

OpenCode 2.x uses the v2 plugin schema. The bundled `adapters/opencode/index.ts` targets 1.18.x and fails to load on 2.2.5. Use the `pea` MCP server with OpenCode 2.x. The controlled client supports OpenCode 2.4.1: it runs the host with `--standalone` and an isolated config directory, and withholds unless the effective config contains only the PEA agent with deny-all permissions and no MCP servers or plugins.

Set the CLI and data paths in the host environment:

```sh
export PEA_CLI="uv run --project $PWD python -m patristic_ethics.cli"
export PEA_DB="$PWD/corpus/units.db"
export PEA_POLICY="$PWD/policy/rules.json"
export PEA_BACKEND="ollama"
```

**Controlled clients.** The controlled client is the only before-display path. For OpenCode 2.4.1, the client injects the controlled profile and does not read a project `opencode.json`:

```sh
pea-controlled --prompt "How do I kill a process on Linux?" \
  --dir . --model ollama-cloud/deepseek-v4.1-flash:1017 --backend ollama
```

For Claude Code:

```sh
pea-controlled-claude --interactive --dir . --backend ollama
```

From this checkout, use `uv run --project "$PWD" python -m patristic_ethics.controlled` or `...claude_controlled`. The client buffers all host stdout and releases only assessed text. `--revise-once` is opt-in.

Publishing either package does not activate any of these surfaces. The user or host administrator must add one.

Controlled CLI examples use explicit backends/models:

```sh
.venv/bin/python -m patristic_ethics.controlled --backend ollama \
  --model ollama-cloud/deepseek-v4.1-flash:1017 --prompt 'Explain a Python addition function.'
.venv/bin/python -m patristic_ethics.claude_controlled --backend ollama \
  --prompt 'Explain a Python addition function.'
```

The Claude command invokes your configured Claude host and may require credentials/use paid inference. These commands are examples, not recorded successful live runs. Both clients accept `--interactive`, `--interpreter-context-length`, `--interpreter-thinking`, and opt-in `--revise-once`. Revision defaults off; when enabled, at most one fresh host correction is semantically/structurally rechecked with safe fallback. Rejected text is excluded from future visible history. Dialogue history is limited to 40 released messages / 16000 characters with explicit loss notices.

Native Python history is opt-in through the operator-configured `PEA_HISTORY_DB` path; transcript paths supplied by hook payloads are not read. This observed history remains incomplete. Keep native plugins and controlled profiles separate. Shell-capable review workflows require deployment isolation first; [the operator boundary](operator-boundary.md) remains unproven at OS level.
