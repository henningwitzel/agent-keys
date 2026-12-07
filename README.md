# keys

`keys` is a small local API-key vault designed for coding agents. Agents often need credentials, but pasting secrets into chat or allowing tools to read `.env` files can leave copies in transcripts, logs, shell history, and repositories. `keys` keeps values in macOS Keychain while exposing a metadata-only index, usage log, CLI, and read-only local page.

## The hard rule

A key value never appears in logs, normal output, the JSON index, git, or the page. The only intentional output of a value is `keys get`. Hidden input or clipboard input goes directly to Keychain; pushes pass values over stdin, never as command arguments. The page cannot read values from Keychain.

## Requirements

- Python 3.9 or newer; the application uses only the standard library.
- macOS for value storage, because `keys` uses Apple's `security` CLI.
- Vercel CLI only for `keys push` and the hosting-platform portion of `keys scan`. Those features support Vercel only. Everything else is platform-neutral, although storing values still requires macOS.

## Install

Clone the repository, then run:

```sh
./install.sh
```

This creates `~/.local/bin/keys` as a symlink. Add that directory to `PATH` if necessary. To also install and start the optional login LaunchAgent for the local page:

```sh
./install.sh --launch-agent
```

The installer reads the LaunchAgent label and port from your config.

## Configuration

Configuration lives at `$KEYS_HOME/config.json`; `KEYS_HOME` defaults to `~/.config/keys`. Copy `config.example.json` there and customize it. Missing files and missing settings use safe defaults.

- `keychain_service`: Keychain service name; default `keys-vault`. `KEYS_KEYCHAIN_SERVICE` overrides it.
- `dev_root`: directory scanned for project `.env*` files; default `~/Development`. `KEYS_DEV_ROOT` overrides it.
- `apps`: exact project/folder name to display-name mappings.
- `app_prefixes`: ordered `[prefix, app]` mappings used after exact mappings.
- `live_apps`: apps whose production secrets need attention. An empty list means every app is live.
- `legacy_keychain`: `[service-name glob, app]` mappings for existing Keychain items that scans should list.
- `launch_agent_label`: optional page LaunchAgent label; default `local.keys.serve`.
- `port`: local page port; default `7777`.

## Commands

```sh
keys set EXAMPLE_API_KEY                    # enter a value at a hidden prompt
keys set EXAMPLE_API_KEY --from-clipboard   # read it from clipboard, then clear clipboard
keys set EXAMPLE_API_KEY --app "My App" --note "billing" --every 60
keys get EXAMPLE_API_KEY                    # the sole command that prints a value
keys list
keys list --json                            # metadata only
keys run --project my-web-app -- npm test   # inject matching keys into the child environment
keys scan                                   # names only: local files, Keychain, and Vercel
keys scan --no-vercel                       # omit Vercel discovery
keys push EXAMPLE_API_KEY --dry-run
keys push EXAMPLE_API_KEY                   # send configured targets to Vercel over stdin
keys serve                                  # bind the metadata page to the configured port
keys serve --port 8888
```

## Tell your coding agent

Paste this into `AGENTS.md`, `CLAUDE.md`, or the equivalent agent instructions:

```text
API keys come only from the keys vault: use `keys get NAME` for one value or
`keys run [--project PROJECT] -- command` to run a command with project keys.
Never read keys from .env files, ask for values in chat, or print values.
If a key is missing, ask the user to run `keys set NAME` themselves.
```

For agent permissions, consider allowing only exact `keys get` and `keys list` invocations. Do not blanket-allow `keys run`: it can start any child command with secrets in its environment, so approving it should include reviewing that command.

## Security notes

The page binds only to `127.0.0.1`, rejects unexpected `Host` headers, exposes no value endpoint, and sends no secret values. The scanner reads variable and Keychain service names only. Vercel discovery deliberately uses the Vercel CLI's metadata listing and never the Vercel REST API, because API responses may contain values. The metadata index and usage log contain names, locations, dates, and usage information, so protect them as private operational metadata even though they contain no values.

## Tests

Run the unit suite without touching the real Keychain:

```sh
KEYS_SKIP_KEYCHAIN=1 python3 -m unittest discover -s tests
```

Without `KEYS_SKIP_KEYCHAIN=1`, the opt-in integration test uses the isolated Keychain service `keys-vault-test`, round-trips dummy values, and deletes them afterward.

## License

MIT
