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

Commit to main only when the owner asks. Never push unless told.

Cards that need a human at the car follow `g80-platform/docs/guided_cards.md` (the "cards command the owner" rules).
