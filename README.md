# RefineKey

RefineKey is a Windows and Linux utility that transforms selected text with OpenAI. A
configuration can define any number of prompt-based actions. Each action may
have a global keyboard shortcut, a name shown in a contextual menu, or both.
The original clipboard is restored after RefineKey pastes the result, and the
target application's normal `Ctrl+Z` usually undoes the replacement.

## Requirements and installation

RefineKey requires Windows 10/11 or a Linux desktop, Python 3.10 or newer, and
an OpenAI API key with API billing/credits for live rewrites. Dry-run mode does
not require a key. On Linux, install a clipboard helper for your display server
and Tk for the contextual menu (package names vary):

```bash
# Debian/Ubuntu, Wayland (use xclip instead of wl-clipboard for X11)
sudo apt install python3-tk wl-clipboard
python3 -m venv .venv
source .venv/bin/activate
pip install .
export OPENAI_API_KEY="sk-your-key-here"
```

After the first PyPI release, install the published package with
`pip install refinekey` instead of `pip install .`.

Global hotkeys and synthetic copy/paste require a graphical session. Native
Wayland compositors may restrict global input; run under X11/XWayland when the
compositor does not permit it.

On Windows:

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install .
$env:OPENAI_API_KEY = "sk-your-key-here"
```

The installed `refinekey` command uses the GUI executable launcher and does
not open a console while running the daemon. `python -m refinekey` uses the
regular console executable.

## Configuration and maintenance

Create `%APPDATA%\RefineKey\config.toml` on Windows or
`${XDG_CONFIG_HOME:-~/.config}/refinekey/config.toml` on Linux from the bundled
template:

```powershell
refinekey copy-config
```

Use `refinekey copy-config --force` to replace an existing file, or add
`--config C:\path\config.toml` before the command to choose another destination.
The format is:

```toml
# Optional fallback; OPENAI_API_KEY takes precedence when it is set.
[openai]
api_key = "sk-your-key-here"

[menu]
hotkey = "<ctrl>+<alt>+m"

[[entries]]
name = "Improve writing"
hotkey = "<ctrl>+<alt>+r"
prompt = "Improve the text while preserving its meaning. Return only the text."

[[entries]]
name = "Make concise" # menu-only action
prompt = "Make the text concise. Return only the text."

[[entries]]
hotkey = "<ctrl>+<alt>+t" # shortcut-only action
prompt = "Translate the text to English. Return only the translation."
```

Every entry requires a non-empty `prompt` and at least one of `name` or
`hotkey`. Named entries appear in the contextual menu. Entries with a `hotkey`
can be invoked directly. `[menu].hotkey` is the distinct global shortcut that
opens the menu at the mouse pointer. All shortcuts must be unique and use
`pynput` syntax, such as `<ctrl>+<shift>+f8`.

Validate both the TOML structure and live OpenAI key/model access with:

```powershell
refinekey check
```

`OPENAI_API_KEY` is the preferred credential source and takes precedence over
`[openai].api_key`. The configuration value is optional; if you use it, remember
that the TOML file contains a plaintext secret, restrict access to it, and do
not commit it to version control. The check command is cross-platform.

## Run and workflow

Start the daemon with `refinekey` and leave it running. Only one instance may
run at once.

1. Select text in any application.
2. Press an entry shortcut, or press the menu shortcut and click an action.
   The menu's final, separated **Cancel** entry dismisses it without changing anything.
3. RefineKey backs up the clipboard and sends `Ctrl+C`.
4. It calls the OpenAI Responses API with that entry's prompt.
5. It puts the response on the clipboard and sends `Ctrl+V`.
6. It restores the previous clipboard after the application consumes the paste.

Whitespace-only selections do nothing. An individual API or input error is
reported and the daemon continues monitoring shortcuts. RefineKey uses
`pynput` for global shortcuts and simulated input, and Tk's native menu widget
for action selection.

## Logs and dry runs

RefineKey writes logs to the terminal/stderr by default when one is available,
and also keeps a rotating log file. At the default level, only registered
shortcuts and errors are reported. The current file is at
`%LOCALAPPDATA%\RefineKey\refinekey.log` on Windows and
`${XDG_STATE_HOME:-~/.local/state}/refinekey/refinekey.log` on Linux. Up to
three 1 MB backups are retained. Choose another location with:

```powershell
refinekey --log-file C:\path\refinekey.log
```

Use `--verbose` (or `-v`) to additionally record startup, detected hotkeys,
action execution, and skipped actions:

```powershell
refinekey --verbose
```

For custom services, verbose logs include the POST target, endpoint family, and
fully redacted authorization details, but not the request payload or response
text. For the default OpenAI client, verbose logs include the request payload
and response text. Logs can therefore contain selected text and should be
treated as sensitive data.

Use dry-run mode to exercise selection, menu, and shortcut handling without an
API key, OpenAI request, credit use, or replacement/paste:

```powershell
refinekey --dry-run
```

`--dry-mode` is accepted as an alias. Each selected action logs confirmation
that the request was not sent. For custom services it also logs request
metadata; for the default OpenAI client it logs the would-be payload.
`refinekey --dry-run check` validates only the local configuration and skips
the live OpenAI access check.

## Development and releases

Install development tools with `python -m pip install ".[dev]"`, then run
`python -m ruff check .` and `python -m pytest`. GitHub Actions runs these checks
on pushes and pull requests, testing Python 3.10–3.14 on Linux and Windows.
It also builds and checks the source distribution and wheel.

Publishing requires a GitHub repository at
[`aerospeace/RefineKey`](https://github.com/aerospeace/RefineKey) and a PyPI
account. Before the first release:

1. Create the repository and push this project to its default branch.
2. Create a GitHub Actions environment named `pypi`. Restrict who can push
   release tags and configure environment protection as appropriate.
3. In [PyPI publishing settings](https://pypi.org/manage/account/publishing/),
   add a pending GitHub publisher for project `refinekey`, owner `aerospeace`,
   repository `RefineKey`, workflow `ci.yml`, and environment `pypi`.
   A pending publisher does not reserve the project name.

For each release, update the version in `pyproject.toml` and
`src/refinekey/__init__.py`, commit and push it, then create and push a matching
tag, for example `v1.0.0`. The workflow checks the tag against the project
version and publishes the built distributions to PyPI only after lint, tests,
and package checks pass. PyPI Trusted Publishing uses GitHub's short-lived
identity tokens; no PyPI API token is needed. A published PyPI version cannot
be overwritten; use a new version for subsequent releases.

## License

RefineKey is licensed under the [MIT License](LICENSE).
