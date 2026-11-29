# Development

[Back to the README](../README.md)

## What you need

- Node.js 20 or newer
- [pnpm 9](https://pnpm.io)
- Python 3.10 or newer. Decky Loader currently runs plugins on Python 3.14, and CI tests 3.10 and 3.14.

> [!IMPORTANT]
> Decky loads `main.py` without registering it as a module, so dataclasses defined in `main.py` fail to load. Keep them in `py_modules/awaken/`. A test loads `main.py` the way Decky does to catch this.

## Commands

```bash
pnpm install          # install dependencies
pnpm run build        # build the frontend into dist/
pnpm run typecheck    # check the TypeScript
pnpm test             # run the Python tests
pnpm run package      # build out/Awaken.zip
```

Python linting uses [Ruff](https://docs.astral.sh/ruff/), configured in `pyproject.toml`:

```bash
pipx run --spec ruff==0.17.6 ruff check . && pipx run --spec ruff==0.17.6 ruff format --check .
```

## Try a build on your Steam Deck

1. Build the zip: `pnpm run package`.
2. Serve it on your local network:

   ```bash
   cd out && python3 -m http.server 8000
   ```

3. On the Deck, open Decky's **Developer** tab, select **Install Plugin from URL**, and enter `http://<your computer's IP>:8000/Awaken.zip`.

Backend logs are in `~/homebrew/logs/awaken/` on the Deck.

## Project layout

| Path | Contents |
| --- | --- |
| `src/` | Frontend (React and TypeScript), built with Rollup into `dist/index.js` |
| `src/backend.ts` | Typed calls to the Python backend |
| `main.py` | Backend entry point: the methods the frontend calls |
| `py_modules/awaken/wol.py` | Magic packets |
| `py_modules/awaken/status.py` | Deciding whether each PC is on |
| `py_modules/awaken/mdns.py` | Finding PCs by name |
| `py_modules/awaken/probe.py` | Checking a PC by IP address |
| `py_modules/awaken/discovery.py` | Searching the network and Find details |
| `py_modules/awaken/tailscale.py` | Waking through a Tailscale device |
| `py_modules/awaken/network.py` | The Deck's own network: routes, router, neighbours |
| `py_modules/awaken/storage.py`, `validation.py` | Saved PCs and input checks |
| `tests/` | Unit tests for the backend |
| `scripts/package.sh` | Builds the installable zip |
| `docs/` | User guides |

The backend uses only the Python standard library and never imports `decky` outside `main.py`, so its logic can be tested on any computer.

## Releasing

1. Update `version` in `package.json`, add the changes to [CHANGELOG.md](../CHANGELOG.md), and commit.
2. Tag the commit with the same version and push the tag:

   ```bash
   git tag v0.1.0 && git push origin v0.1.0
   ```

3. GitHub Actions runs all the checks, builds the plugin and publishes a release with `Awaken.zip` and its SHA-256 checksum. The release notes are the version's section of the changelog. The tag must be on `main`. A tag with a hyphen, like `v1.1.0-rc.1`, becomes a pre-release, so the install link (which always points to the latest full release) doesn't pick it up.

Published releases can't be changed (release immutability is on), so to fix one, release a new version.

The zip is named after the plugin (`"name"` in `plugin.json`) on purpose: Decky takes the plugin's name from the file name when installing from a link, and only replaces the old version when the two match.
