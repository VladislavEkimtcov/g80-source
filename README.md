# g80-source

The default package source for **G80 Apps** (`index.json` + `index.json.minisig`, spec 91 in `g80-platform`).

## What a source is

A G80 Apps source is a static HTTPS directory (here, GitHub Pages) serving two files:

- `index.json`: the list of available `.g80pkg` releases (`g80.core` and apps), their sizes, SHA-256 hashes, compatibility metadata, and release asset URLs.
- `index.json.minisig`: an Ed25519 minisign signature over `index.json`, verified by **G80 Apps Installer** before any package is shown or installed.

The default source and its public key (`keys/g80-source.pub`) ship with the installer. Any additional source added by a car owner uses trust on first use:

> *"Apps from this source can change anything in your car. Only add sources you trust."*

## Listing an app release

1. Tag and publish a GitHub Release in the app's repository (for example `g80-app-<id>`) with the built `<id>-<version>.g80pkg` attached as a release asset.
2. Clone `g80-source` alongside `g80-platform` (or set `G80_PLATFORM=/path/to/g80-platform`) and add the release URL to `index.json`:

   ```bash
   python3 tools/g80source.py add https://github.com/<owner>/g80-app-<id>/releases/download/v<version>/<id>-<version>.g80pkg
   ```

   (Or test with a local `.g80pkg` file before/while staging by passing `--url <public-release-url>`.)
3. Verify the index and release downloads locally:

   ```bash
   python3 tools/g80source.py check
   ```

4. Commit `index.json` and push to `main`. GitHub Actions runs `check`, signs `index.json` using the `G80_INDEX_SEED` repository secret, and publishes `index.json`, `index.json.minisig`, and `g80-source.pub` to GitHub Pages.

## Hosting your own source

Anyone can publish an independent package source:

1. Create a repository with the same layout (`index.json`, `tools/g80source.py`, `.github/workflows/publish.yml`, `keys/`).
2. Generate your own Ed25519 signing key following [keys/README.md](keys/README.md), save the 64-hex seed as the `G80_INDEX_SEED` Actions secret, and commit only your `.pub` file.
3. Enable GitHub Pages (source: **GitHub Actions**) in repository settings.
4. Add your packages with `tools/g80source.py add` and share your Pages base URL (`https://<owner>.github.io/<repo>/`). Owners can add the URL in **G80 Apps Installer** and verify the key fingerprint on first use.

## CLI & Tests

```bash
python3 tools/g80source.py check [--offline]
python3 tools/g80source.py add <url-or-local-path> [--url <public-url>] [--description <text>]
python3 tools/g80source.py remove <id> [<version>]
python3 tools/g80source.py sign
python3 tests/test_g80source.py
```
