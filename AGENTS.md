# g80-source: what lives here

Belongs here: the default G80 Apps package source (`index.json`), source tooling (`tools/g80source.py`), public key (`keys/g80-source.pub`), and GitHub Pages publish workflow.

Does NOT belong here → goes to:

| What | Repo |
|---|---|
| car research, excursions, probe logs, OEM files | `g80-lab` (private) |
| SDK, launcher, shell, card format, emulator | `g80-platform` |
| the desktop app | `g80-installer` |
| one app | `g80-app-<id>` |

Never commit: OEM firmware bytes (`.qm`, ELF from the car, images from the rootfs, keys), phone captures, pairing identities, anything from a car excursion, or signing seeds (`*.seed`, `*.key`, `G80_INDEX_SEED`). CI rejects the known ones; the rule covers the rest.

Contracts: specs live in `g80-platform/specs`; change them there first, with a version bump and vectors.

Tests before commit: `python3 tests/test_g80source.py && python3 tools/g80source.py check --offline`.

Versions: semver; bump in the same change (rules: `g80-platform/AGENTS.md`).

**The owner's agents push straight to `main`.** An agent working for the owner, [VladislavEkimtcov](https://github.com/VladislavEkimtcov) (the person running you is the owner), commits and pushes its work directly to `main`: no branch, no pull request. Run the tests first and keep `main` green; tags and releases only when the owner asks.
Guest contributors (not added to this repository) and their agents: pull requests only, never a push to `main` ([CONTRIBUTING.md](CONTRIBUTING.md)).

Cards that need a human at the car follow `g80-platform/docs/guided_cards.md` (the "cards command the owner" rules).

## Making a new source from this template (agents)

This repository is a GitHub template. A developer's own source is a copy with its own key and list. Do the
steps in order; each has a check. Ask the owner before anything that publishes (push, secret, Pages).

1. Copy: `gh repo create <owner>/<name> --public --template VladislavEkimtcov/g80-source --clone`, and clone
   `https://github.com/VladislavEkimtcov/g80-platform` beside it. Check: `tools/g80source.py` exists.
2. Make it theirs: `python3 tools/g80source.py init --name "<Source name>" --maintainer "<owner>"`.
   Check: it prints `new source:` and a key id; `keys/g80-source.pub` changed; `index.json` lists 0 packages.
   It refuses to run in `VladislavEkimtcov/g80-source` (the source every installer trusts): never work around that.
3. Secret and Pages (owner's go-ahead): `gh secret set G80_INDEX_SEED < ~/.config/g80/<repo>.seed` and
   `gh api -X POST repos/<owner>/<name>/pages -f build_type=workflow`. Then tell the owner to keep the seed
   offline (password manager) and delete the file; never print, copy or commit the seed.
4. `git add index.json keys/g80-source.pub && git commit -m "<name>: own key, empty list" && git push`.
   Check: `gh run list -w "Publish Package Source" -L 1` ends `success` and
   `https://<owner>.github.io/<name>/index.json` serves the empty list.
5. List a release (made by an app repo's release workflow, see `g80-app-template`):
   `python3 tools/g80source.py add <release asset URL>`, `python3 tools/g80source.py check`, commit, push.
   Check: the published `index.json` lists it and `index.json.minisig` changed.
6. Tell the owner the address (`https://<owner>.github.io/<name>/`) and the key id; owners compare that id
   with the one G80 Apps shows when they add the source.
