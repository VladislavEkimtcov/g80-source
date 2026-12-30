# g80-source

The default package source for **G80 Apps** (`index.json` + `index.json.minisig`, spec 91 in `g80-platform`).

## What a source is

A G80 Apps source is a static HTTPS directory (here, GitHub Pages) serving two files:

- `index.json`: the list of available `.g80pkg` releases (`g80.core` and apps), their sizes, SHA-256 hashes, compatibility metadata, and release asset URLs.
- `index.json.minisig`: an Ed25519 minisign signature over `index.json`, verified by **G80 Apps Installer** before any package is shown or installed.

The default source and its public key (`keys/g80-source.pub`) ship with the installer. Other people's sources are off by default. An owner turns on one from the list of
third-party sources (`community.json`, spec 91 §5; its key is pinned from the list) or adds one by address
(trust on first use):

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

## Get your source listed

G80 Apps shows a list of **third-party sources** in its Sources screen, so owners can find your apps without
typing an address. Everything on that list is off until an owner turns it on, and the app tells them that the
code has not been reviewed and should be read first. The list is the [`community/`](community/) folder of
**this** repository, one file per source.

1. Have your own source published with at least one app (the steps above), and the apps' code in a public
   repository.
2. Fork `VladislavEkimtcov/g80-source`, clone the fork next to `g80-platform`, make a branch, and run:

   ```bash
   python3 tools/g80source.py enroll https://<you>.github.io/my-g80-source/ \
     --repo https://github.com/<you>/<your-app> --description "One plain sentence about your apps."
   ```

   It takes the name, maintainer and key from your published source, writes `community/<you>-my-g80-source.json`
   and checks what an owner would get.
3. Commit that one file and open a pull request against `main`. The same check runs there, and the maintainer
   decides.

What is checked: the source is signed by the listed key, lists only apps (never `g80.core`), every package
downloads and matches its hash, and no app id is one the default source already uses. Later releases need no
new pull request: publish them in your own source. A new key or address does.

Listing is a convenience, not an endorsement, and the maintainer may remove a source at any time. Owners who
already turned it on keep it until they remove it themselves.

## CLI & Tests

```bash
python3 tools/g80source.py check [--offline]
python3 tools/g80source.py add <url-or-local-path> [--url <public-url>] [--description <text>]
python3 tools/g80source.py remove <id> [<version>]
python3 tools/g80source.py sign          # index.json, and community.json built from community/
python3 tools/g80source.py enroll <source-url> --repo <url> --description <text>   # community/<name>.json
python3 tools/g80source.py community-check [--offline] [<file>...]
python3 tools/g80source.py init --name <name> [--maintainer <you>] [--seed-out <file>]   # your own copy only
python3 tests/test_g80source.py
```
