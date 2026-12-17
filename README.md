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

## Start your own source (developers)

This repository is a **template**: your own source is a copy of it with your key and your list. Owners add
your source's address in **G80 Apps → Sources**, see its name and key ID, and tick "I trust this source".

1. On GitHub, **Use this template → Create a new repository** (public, any name, e.g. `my-g80-source`). Clone
   it next to `g80-platform`:

   ```bash
   git clone https://github.com/<you>/my-g80-source && git clone https://github.com/VladislavEkimtcov/g80-platform
   cd my-g80-source
   ```

2. Make it yours: a new signing key and an empty list under your name.

   ```bash
   python3 tools/g80source.py init --name "Sam's G80 Apps" --maintainer "Sam"
   ```

   The public key goes to `keys/g80-source.pub`; the secret seed to `~/.config/g80/<repo>.seed` (outside the
   repository). `init` refuses to run in `VladislavEkimtcov/g80-source` itself.
3. On GitHub: **Settings → Secrets and variables → Actions → New repository secret** `G80_INDEX_SEED` = the
   seed's one line; then keep the seed offline (password manager) and delete the file. **Settings → Pages →
   Source: GitHub Actions.**
4. `git add index.json keys/g80-source.pub && git commit -m "my source" && git push`. The workflow checks,
   signs and publishes `https://<you>.github.io/my-g80-source/`.
5. Release your app the way the `g80-app-*` repositories do (tag `v<version>`; their release workflow
   builds the `.g80pkg` and attaches it), then list it:

   ```bash
   python3 tools/g80source.py add https://github.com/<you>/<your-app>/releases/download/v1.0.0/<id>-1.0.0.g80pkg
   git commit -am "list <id> 1.0.0" && git push
   ```

6. Tell owners the address and your key ID (`init` prints it; the installer shows the same string).

Everything runs on Python 3.9+ with the standard library and a `g80-platform` checkout; nothing to install.

## CLI & Tests

```bash
python3 tools/g80source.py check [--offline]
python3 tools/g80source.py add <url-or-local-path> [--url <public-url>] [--description <text>]
python3 tools/g80source.py remove <id> [<version>]
python3 tools/g80source.py sign
python3 tools/g80source.py init --name <name> [--maintainer <you>] [--seed-out <file>]   # your own copy only
python3 tests/test_g80source.py
```
