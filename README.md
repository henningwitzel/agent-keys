# keys

`keys` is a small local API-key vault designed for coding agents. Agents often need credentials, but pasting secrets into chat or allowing tools to read `.env` files can leave copies in transcripts, logs, shell history, and repositories. `keys` keeps values in macOS Keychain while exposing a metadata-only index, usage log, CLI, and read-only local page.

## What it is and what it isn't

`keys` is a convenience for building with agents. It gives every key one home, shows you which keys exist, how old they are and where they are used, makes rotating a key two commands (`keys set`, then `keys push`), and leaves a line in a log whenever a key is fetched through it. Agents stop guessing where a key lives, and you stop finding copies you forgot about.

It is **not** a security boundary against anything that runs as your user:

- Values are written with Apple's `security` tool, so any process running as you can read them through that same tool without a prompt. The login Keychain stays unlocked for as long as you are logged in.
- The usage log is written by `keys` itself. A process that reads the Keychain directly leaves no line in it. Treat the log as a record of well-behaved agents, not as a lock.
- A misbehaving agent, a compromised dependency or a stolen login session can reach your keys with `keys` installed just as it could reach your `.env` files without it. The single point of failure is your user account, and it was there before `keys`.

If you want a check on every fetch, a password manager with a command-line tool and biometric unlock (1Password's `op`, for example) does that. The trade-off is that agents stop the moment you are not there to approve.

## Where your security actually comes from

These protect your keys; `keys` doesn't replace any of them:

1. **Your macOS account.** FileVault, a strong login password, and care about who and what gets remote access (SSH, screen sharing, remote agent sessions). Whoever has the login has every key.
2. **The provider side.** Two-factor sign-in on every service the keys come from, restricted or scoped keys wherever the provider offers them, a spending limit on every AI key, and a separate key per product, so that a leaked key does limited damage.
3. **Fewer copies.** Until you delete the old `.env` files, exported settings and shell history that hold values, the vault is one more copy rather than the only one. `keys scan` shows you where they are.
4. **Agent permissions.** Allow only `keys get` and `keys list` without a prompt. Never blanket-allow `keys run`, because it starts any command with secrets in its environment. For real isolation, run agents in a sandbox without Keychain access and hand each one only its project's keys at start; `keys` does not do that for you.
5. **The metadata.** The index and the usage log hold no values, but they are a map of what you have and where. Keep them private.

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
Never let a value reach your output: pass it straight into the command
(KEY=$(keys get NAME) command) or use `keys run`. Never run `keys get` on its
own, echo a value or write it to a file, because output ends up in the transcript.
Never read keys from .env files and never ask for values in chat.
If a key is missing, ask the user to run `keys set NAME` themselves.
```

For agent permissions, consider allowing only exact `keys get` and `keys list` invocations. Do not blanket-allow `keys run`: it can start any child command with secrets in its environment, so approving it should include reviewing that command.

## What the code guarantees

The page binds only to `127.0.0.1`, rejects unexpected `Host` headers, exposes no value endpoint, and sends no secret values. The scanner reads variable and Keychain service names only. Vercel discovery deliberately uses the Vercel CLI's metadata listing and never the Vercel REST API, because API responses may contain values. The metadata index and usage log contain names, locations, dates, and usage information, so protect them as private operational metadata even though they contain no values.

## Tests

Run the unit suite without touching the real Keychain:

```sh
KEYS_SKIP_KEYCHAIN=1 python3 -m unittest discover -s tests
```

Without `KEYS_SKIP_KEYCHAIN=1`, the opt-in integration test uses the isolated Keychain service `keys-vault-test`, round-trips dummy values, and deletes them afterward.

## License

MIT
