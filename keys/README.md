# Signing Key Setup

The package index (`index.json`) is signed in GitHub Actions with an Ed25519 minisign key (`G80_INDEX_SEED`). The private seed never enters any git repository; only the public key (`keys/g80-source.pub`) is committed here and embedded in `g80-installer`.

Follow these steps **once** on your own machine:

1. Generate the real signing keypair from inside your local `g80-source` checkout (with `g80-platform` checked out alongside it). This writes the 64-hex seed to `~/.config/g80/g80-source.seed` (outside any repo, permissions `0600`) and writes the minisign public key to `keys/g80-source.pub`:

   ```bash
   PYTHONPATH=../g80-platform/g80card python3 -c 'import os, pathlib, g80card.minisign as ms; seed = os.urandom(32); sp = pathlib.Path.home() / ".config/g80/g80-source.seed"; sp.parent.mkdir(parents=True, exist_ok=True); fd = os.open(sp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600); f = os.fdopen(fd, "w", encoding="utf-8"); f.write(seed.hex() + "\n"); f.close(); pathlib.Path("keys/g80-source.pub").write_text(ms.pubkey_text(seed), encoding="utf-8"); print("seed:", sp); print("pub: keys/g80-source.pub")'
   ```

2. Print the seed once and copy the 64-hex line into your GitHub repository secret named `G80_INDEX_SEED` (**Settings → Secrets and variables → Actions → New repository secret**):

   ```bash
   cat ~/.config/g80/g80-source.seed
   ```

3. Commit and push **only** `keys/g80-source.pub` (never commit any `.seed` or `.key` file):

   ```bash
   git add keys/g80-source.pub
   git commit -m "keys: add g80-source public signing key"
   git push
   ```

4. Delete `~/.config/g80/g80-source.seed` from disk (or move it to an encrypted offline backup such as a password manager):

   ```bash
   rm -P ~/.config/g80/g80-source.seed
   ```
