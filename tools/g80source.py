#!/usr/bin/env python3
"""CLI for maintaining and verifying the G80 Apps package source (spec 91)."""

import argparse
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from http.client import HTTPException
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlsplit

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_PLATFORM = REPO_ROOT.parent / "g80-platform"
DOWNLOAD_CAP_OVERHEAD = 1024 * 1024  # 1 MiB safety margin above declared entry size
ADD_DOWNLOAD_CAP = 512 * 1024 * 1024  # 512 MiB cap when fetching an unindexed .g80pkg
HTTP_TIMEOUT_SECONDS = 60
CHUNK_SIZE = 64 * 1024


def _load_g80card() -> Tuple[Any, Path]:
    """Import g80card from $G80_PLATFORM/g80card (default ../g80-platform)."""
    env_platform = os.environ.get("G80_PLATFORM", "").strip()
    platform_dir = Path(env_platform) if env_platform else DEFAULT_PLATFORM
    g80card_dir = (platform_dir / "g80card").resolve()
    if (g80card_dir / "g80card").is_dir():
        dir_str = str(g80card_dir)
        if dir_str not in sys.path:
            sys.path.insert(0, dir_str)
    try:
        import g80card  # type: ignore[import-not-found]
    except ImportError as exc:
        raise SystemExit(
            f"g80source: cannot import g80card (checked {g80card_dir}); "
            "set G80_PLATFORM to your g80-platform checkout"
        ) from exc
    resolved_root = Path(g80card.__file__).resolve().parent.parent
    return g80card, resolved_root


g80card, G80CARD_ROOT = _load_g80card()


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _validate_public_pkg_url(url: str) -> None:
    if not url.startswith("https://") or any(ch.isspace() for ch in url):
        raise ValueError(f"package URL must be an https:// URL without spaces, got {url!r}")
    parsed = urlsplit(url)
    if parsed.scheme != "https" or not parsed.netloc:
        raise ValueError(f"invalid https:// URL: {url!r}")
    if not url.endswith(".g80pkg"):
        raise ValueError(f"package URL must end in .g80pkg, got {url!r}")


def _download_file(url: str, dest: Path, *, max_bytes: int, timeout: int = HTTP_TIMEOUT_SECONDS) -> None:
    _validate_public_pkg_url(url)
    req = urllib.request.Request(url, headers={"User-Agent": "g80source/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        content_len = resp.headers.get("Content-Length")
        if content_len is not None:
            try:
                declared = int(content_len)
            except ValueError:
                declared = None
            if declared is not None and declared > max_bytes:
                raise ValueError(
                    f"remote Content-Length {declared} exceeds size cap {max_bytes}"
                )
        total = 0
        with open(dest, "wb") as out:
            while True:
                chunk = resp.read(CHUNK_SIZE)
                if not chunk:
                    break
                total += len(chunk)
                if total > max_bytes:
                    raise ValueError(f"download exceeded size cap ({max_bytes} bytes)")
                out.write(chunk)


def _read_index_raw(index_path: Path) -> Dict[str, Any]:
    raw_bytes = index_path.read_bytes()
    g80card.parse_index(raw_bytes)
    data = json.loads(raw_bytes.decode("utf-8"))
    assert isinstance(data, dict)
    return data


def _write_index(index_path: Path, data: Dict[str, Any]) -> None:
    text = json.dumps(data, indent=2) + "\n"
    g80card.parse_index(text)
    fd, tmp_name = tempfile.mkstemp(prefix=".index.", suffix=".tmp", dir=str(index_path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
        os.chmod(tmp_name, 0o644)
        os.replace(tmp_name, index_path)
    except Exception:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)
        raise


def _sort_packages(packages: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return sorted(
        packages,
        key=lambda item: (str(item["id"]), g80card.parse_semver(str(item["version"]))),
    )


def _verify_package_file(entry: Dict[str, Any], pkg_path: Path) -> Dict[str, Any]:
    if not pkg_path.is_file():
        raise ValueError(f"package file not found: {pkg_path}")
    actual_size = pkg_path.stat().st_size
    expected_size = entry["size"]
    if actual_size != expected_size:
        raise ValueError(f"size mismatch: expected {expected_size}, got {actual_size}")
    actual_sha = g80card.sha256_file(pkg_path)
    expected_sha = entry["sha256"]
    if actual_sha != expected_sha:
        raise ValueError(f"sha256 mismatch: expected {expected_sha}, got {actual_sha}")
    meta = g80card.check_package(pkg_path)
    for field in ("id", "version", "type"):
        if meta.get(field) != entry.get(field):
            raise ValueError(
                f"package.json {field} mismatch: expected {entry.get(field)!r}, got {meta.get(field)!r}"
            )
    return meta


def cmd_check(args: argparse.Namespace, index_path: Path) -> int:
    try:
        parsed = g80card.parse_index(index_path.read_bytes())
    except (OSError, ValueError) as exc:
        sys.stderr.write(f"FAIL {index_path}: {exc}\n")
        return 1

    packages: List[Dict[str, Any]] = parsed["packages"]
    if not packages:
        print(f"OK {index_path.name}: {parsed['name']} (0 packages)")
        return 0

    local_dir: Optional[Path] = Path(args.local_dir) if args.local_dir is not None else None
    if args.offline and local_dir is None:
        for entry in packages:
            print(f"OK {entry['id']} {entry['version']} ({entry['type']}, offline)")
        return 0

    failures = 0
    with tempfile.TemporaryDirectory(prefix="g80source-check.") as tmpdir:
        for idx, entry in enumerate(packages):
            pkg_id = entry["id"]
            pkg_ver = entry["version"]
            url = entry["url"]
            basename = urlsplit(url).path.rsplit("/", 1)[-1]
            try:
                if local_dir is not None:
                    pkg_path = local_dir / basename
                else:
                    pkg_path = Path(tmpdir) / f"{idx}_{basename}"
                    cap = int(entry["size"]) + DOWNLOAD_CAP_OVERHEAD
                    _download_file(url, pkg_path, max_bytes=cap)
                meta = _verify_package_file(entry, pkg_path)
                print(f"OK {pkg_id} {pkg_ver} ({meta['type']}, {entry['size']} bytes)")
            except (
                g80card.PackageError,
                ValueError,
                OSError,
                urllib.error.URLError,
                HTTPException,
                TimeoutError,
            ) as exc:
                failures += 1
                print(f"FAIL {pkg_id} {pkg_ver}: {exc}")

    return 1 if failures else 0


def _build_entry_from_meta(
    meta: Dict[str, Any],
    *,
    public_url: str,
    sha256: str,
    size: int,
    description: Optional[str],
) -> Dict[str, Any]:
    entry: Dict[str, Any] = {
        "id": meta["id"],
        "name": meta["name"],
        "version": meta["version"],
        "type": meta["type"],
        "url": public_url,
        "sha256": sha256,
        "size": size,
    }
    if "requires" in meta:
        entry["requires"] = meta["requires"]
    entry["cars"] = list(meta.get("cars", []))
    entry["media"] = list(meta.get("media", ["sd", "usb"]))
    desc = description if description is not None else meta.get("description")
    if desc is not None:
        entry["description"] = desc
    return entry


def cmd_add(args: argparse.Namespace, index_path: Path) -> int:
    source = args.source
    parsed_src = urlsplit(source)
    is_url = parsed_src.scheme != "" and "://" in source

    try:
        with tempfile.TemporaryDirectory(prefix="g80source-add.") as tmpdir:
            if is_url:
                if parsed_src.scheme != "https":
                    raise ValueError(f"package URL must use https://, got {source!r}")
                public_url = args.url if args.url is not None else source
                _validate_public_pkg_url(public_url)
                basename = parsed_src.path.rsplit("/", 1)[-1] or "package.g80pkg"
                pkg_path = Path(tmpdir) / basename
                _download_file(source, pkg_path, max_bytes=ADD_DOWNLOAD_CAP)
            else:
                if args.url is None:
                    raise ValueError("adding a local .g80pkg requires --url <public https://...g80pkg>")
                public_url = args.url
                _validate_public_pkg_url(public_url)
                pkg_path = Path(source)
                if not pkg_path.is_file():
                    raise ValueError(f"package file does not exist: {pkg_path}")

            meta = g80card.check_package(pkg_path)
            size = pkg_path.stat().st_size
            sha256 = g80card.sha256_file(pkg_path)

        entry = _build_entry_from_meta(
            meta,
            public_url=public_url,
            sha256=sha256,
            size=size,
            description=args.description,
        )
        data = _read_index_raw(index_path)
        packages: List[Dict[str, Any]] = list(data["packages"])
        key = (entry["id"], entry["version"])
        replaced = False
        new_packages: List[Dict[str, Any]] = []
        for existing in packages:
            if (existing.get("id"), existing.get("version")) == key:
                replaced = True
                continue
            new_packages.append(existing)
        new_packages.append(entry)
        data["packages"] = _sort_packages(new_packages)
        data["updated"] = _utc_now_iso()
        _write_index(index_path, data)
    except (
        g80card.PackageError,
        ValueError,
        OSError,
        urllib.error.URLError,
        HTTPException,
        TimeoutError,
    ) as exc:
        sys.stderr.write(f"g80source add: {exc}\n")
        return 1

    verb = "replaced" if replaced else "added"
    print(f"{verb} {entry['id']} {entry['version']} ({entry['size']} bytes)")
    return 0


def cmd_remove(args: argparse.Namespace, index_path: Path) -> int:
    try:
        data = _read_index_raw(index_path)
        packages: List[Dict[str, Any]] = list(data["packages"])
        kept: List[Dict[str, Any]] = []
        removed = 0
        for entry in packages:
            if entry.get("id") == args.id and (
                args.version is None or entry.get("version") == args.version
            ):
                removed += 1
            else:
                kept.append(entry)
        if removed == 0:
            target = f"{args.id} {args.version}" if args.version is not None else args.id
            raise ValueError(f"no matching package in index: {target}")
        data["packages"] = _sort_packages(kept)
        data["updated"] = _utc_now_iso()
        _write_index(index_path, data)
    except (g80card.PackageError, ValueError, OSError) as exc:
        sys.stderr.write(f"g80source remove: {exc}\n")
        return 1

    noun = "entry" if removed == 1 else "entries"
    print(f"removed {removed} {noun} for {args.id}")
    return 0


def _sign_community(index_path: Path) -> int:
    """Build community.json from community/*.json and sign it with the same key as the index."""
    seed_hex = os.environ.get("G80_INDEX_SEED", "").strip()
    try:
        data = _build_community(sorted(_community_dir(index_path).glob("*.json")), _utc_now_iso())
        raw = (json.dumps(data, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
        sig = g80card.sign_minisig(bytes.fromhex(seed_hex), raw,
                                   trusted_comment=f"timestamp:{int(time.time())} file:community.json")
    except ValueError as exc:
        sys.stderr.write(f"g80source sign: community.json: {exc}\n")
        return 1
    out = index_path.parent / "community.json"
    out.write_bytes(raw)
    (index_path.parent / "community.json.minisig").write_text(sig, encoding="utf-8")
    print(f"signed community.json ({len(data['sources'])} source(s))")
    return 0


def cmd_sign(index_path: Path) -> int:
    env = os.environ.copy()
    existing_pp = env.get("PYTHONPATH", "")
    card_str = str(G80CARD_ROOT)
    env["PYTHONPATH"] = f"{card_str}{os.pathsep}{existing_pp}" if existing_pp else card_str
    proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "g80card",
            "index-sign",
            str(index_path),
            "--seed-env",
            "G80_INDEX_SEED",
        ],
        env=env,
        check=False,
    )
    if proc.returncode != 0:
        return proc.returncode
    return _sign_community(index_path)


def _community_dir(index_path: Path) -> Path:
    return index_path.parent / "community"


def _build_community(files: List[Path], updated: str) -> Dict[str, Any]:
    """The list the installer reads, from one file per source (spec 91 section 5)."""
    entries: List[Dict[str, Any]] = []
    for path in files:
        try:
            entry = json.loads(path.read_text(encoding="utf-8"))
            g80card.parse_community(json.dumps({"format": 1, "updated": updated, "sources": [entry]}))
        except (OSError, ValueError) as exc:
            raise ValueError(f"{path.name}: {exc}") from exc
        entries.append(entry)
    entries.sort(key=lambda e: (e["name"].lower(), e["url"]))
    data = {"format": 1, "updated": updated, "sources": entries}
    g80card.parse_community(json.dumps(data))  # the rules between entries: no source twice
    return data


def _get(url: str, max_bytes: int) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "g80source/1.0"})
    with urllib.request.urlopen(req, timeout=HTTP_TIMEOUT_SECONDS) as resp:
        data = resp.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise ValueError(f"{url} is larger than {max_bytes} bytes")
    return data


def _check_listed_source(entry: Dict[str, Any], own_ids: Dict[str, str], tmpdir: Path,
                         local_dir: Optional[Path] = None) -> List[str]:
    """What an owner would get from this source: signed by the listed key, apps only, no id of ours."""
    if entry["url"].lower().startswith("https://vladislavekimtcov.github.io/g80-source/"):
        raise ValueError("this is the default source; list your own")
    if local_dir is not None:
        index_bytes = (local_dir / "index.json").read_bytes()
        sig = (local_dir / "index.json.minisig").read_text(encoding="utf-8")
    else:
        index_bytes = _get(entry["url"] + "index.json", 1024 * 1024)
        sig = _get(entry["url"] + "index.json.minisig", 16384).decode("utf-8")
        _get(entry["repo"], 16 * 1024 * 1024)  # the code must be readable without an account
    index = g80card.verify_and_parse_index(index_bytes, sig, g80card.pubkey_text_from_line(entry["pubkey"]))
    if not index["packages"]:
        raise ValueError("the source lists no apps yet; list a release first")
    lines = []
    for n, pkg in enumerate(index["packages"]):
        if pkg["type"] != "app":
            raise ValueError(f"{pkg['id']}: a third-party source may list apps only, not the system")
        if pkg["id"] in own_ids:
            raise ValueError(f"app id {pkg['id']!r} belongs to {own_ids[pkg['id']]}; choose another id")
        name = urlsplit(pkg["url"]).path.rsplit("/", 1)[-1]
        if local_dir is not None:
            path = local_dir / name
        else:
            path = tmpdir / f"{n}.g80pkg"
            _download_file(pkg["url"], path, max_bytes=int(pkg["size"]) + DOWNLOAD_CAP_OVERHEAD)
        _verify_package_file(pkg, path)
        lines.append(f"{pkg['id']} {pkg['version']}")
    return lines


CHECK_ERRORS = (g80card.PackageError, g80card.MinisignError, ValueError, OSError, HTTPException)


def cmd_community_check(args: argparse.Namespace, index_path: Path) -> int:
    folder = _community_dir(index_path)
    everything = sorted(folder.glob("*.json"))
    try:
        data = _build_community(everything, _utc_now_iso())
    except ValueError as exc:
        print(f"FAIL {exc}")
        return 1
    print(f"OK community/: {len(data['sources'])} source(s), the entries follow the rules")
    if args.offline:
        return 0
    wanted = [Path(f).name for f in args.files]
    unknown = [n for n in wanted if not (folder / n).is_file()]
    if unknown:
        print(f"FAIL no such file in community/: {', '.join(unknown)}")
        return 1
    own_ids = {p["id"]: "the default source" for p in g80card.parse_index(index_path.read_bytes())["packages"]}
    own_ids["g80.core"] = "the default source"
    local_dir = Path(args.local_dir) if args.local_dir else None
    failures = 0
    for path in everything:
        if wanted and path.name not in wanted:
            continue
        entry = json.loads(path.read_text(encoding="utf-8"))
        try:
            with tempfile.TemporaryDirectory(prefix="g80source-community.") as tmp:
                apps = _check_listed_source(entry, own_ids, Path(tmp), local_dir)
            print(f"OK {path.name}: {entry['name']}: {', '.join(apps)}")
        except CHECK_ERRORS as exc:
            failures += 1
            print(f"FAIL {path.name}: {exc}")
    return 1 if failures else 0


def cmd_enroll(args: argparse.Namespace, index_path: Path) -> int:
    """Write community/<name>.json for a published source: name, maintainer and key come from the source."""
    url = args.url if args.url.endswith("/") else args.url + "/"
    try:
        if not url.startswith("https://"):
            raise ValueError("the source's address must start with https://")
        local_dir = Path(args.local_dir) if args.local_dir else None
        if local_dir is not None:
            index = g80card.parse_index((local_dir / "index.json").read_bytes())
            pub = (local_dir / "g80-source.pub").read_text(encoding="utf-8")
        else:
            index = g80card.parse_index(_get(url + "index.json", 1024 * 1024))
            pub = _get(url + "g80-source.pub", 16384).decode("utf-8")
        g80card.parse_pubkey(pub)
        maintainer = args.maintainer or index.get("maintainer")
        if not maintainer:
            raise ValueError("the source names no maintainer: pass --maintainer")
        entry = {"name": index["name"], "maintainer": maintainer, "url": url, "repo": args.repo,
                 "pubkey": pub.splitlines()[1].strip(), "description": args.description}
        parts = urlsplit(url)
        slug = "-".join([parts.netloc.lower().split(".")[0]] + [p for p in parts.path.split("/") if p])
        slug = "".join(ch if ch.isalnum() and ch.isascii() or ch in "-_" else "-" for ch in slug)
        g80card.parse_community(json.dumps({"format": 1, "updated": _utc_now_iso(), "sources": [entry]}))
    except CHECK_ERRORS as exc:
        sys.stderr.write(f"g80source enroll: {exc}\n")
        return 1
    folder = _community_dir(index_path)
    folder.mkdir(exist_ok=True)
    path = folder / f"{slug}.json"
    path.write_text(json.dumps(entry, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"wrote community/{path.name}")
    return cmd_community_check(
        argparse.Namespace(offline=False, files=[path.name], local_dir=args.local_dir), index_path)


OWNER_SOURCE = "VladislavEkimtcov/g80-source"  # the default source the installer ships with


def _origin_url(repo_root: Path) -> str:
    try:
        proc = subprocess.run(["git", "-C", str(repo_root), "remote", "get-url", "origin"],
                              capture_output=True, text=True, check=False)
    except OSError:
        return ""
    return proc.stdout.strip() if proc.returncode == 0 else ""


def cmd_init(args: argparse.Namespace, index_path: Path) -> int:
    """Turn a copy of this repository into the developer's own source: new key, empty index, their name."""
    origin = _origin_url(REPO_ROOT)
    if OWNER_SOURCE.lower() in origin.lower():
        sys.stderr.write(
            f"g80source init: this is {OWNER_SOURCE}, the default source every installer trusts; "
            "init would replace its key and empty its index. Run it in your own copy "
            "(GitHub: Use this template).\n"
        )
        return 1
    name = args.name.strip()
    if not name:
        sys.stderr.write("g80source init: --name must not be empty\n")
        return 1
    seed_path = Path(args.seed_out).expanduser() if args.seed_out else (
        Path.home() / ".config" / "g80" / f"{REPO_ROOT.name}.seed")
    seed = os.urandom(32)
    seed_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        fd = os.open(seed_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        sys.stderr.write(f"g80source init: {seed_path} exists; move it away first (it may be your key)\n")
        return 1
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(seed.hex() + "\n")
    pub = g80card.pubkey_text(seed)
    key_id = g80card.parse_pubkey(pub).key_id.hex()  # as the installer shows it ("Source key ID: ...")
    (REPO_ROOT / "keys").mkdir(exist_ok=True)
    (REPO_ROOT / "keys" / "g80-source.pub").write_text(pub, encoding="utf-8")
    index: Dict[str, Any] = {"format": 1, "name": name, "updated": _utc_now_iso(), "packages": []}
    if args.maintainer:
        index["maintainer"] = args.maintainer
    _write_index(index_path, index)
    for listed in _community_dir(index_path).glob("*.json"):
        listed.unlink()  # the list of third-party sources lives in the default source only
    print(f"new source: {name}")
    print(f"  public key  keys/g80-source.pub  (key id {key_id}: owners see this when they add your source)")
    print(f"  secret seed {seed_path}  (0600, outside the repository; never commit it)")
    print("next:")
    print("  1. GitHub: Settings > Secrets and variables > Actions > New repository secret")
    print(f"     G80_INDEX_SEED = the line in {seed_path}; then keep the seed somewhere safe offline")
    print("  2. GitHub: Settings > Pages > Source: GitHub Actions")
    print("  3. git add index.json keys/g80-source.pub && git commit -m 'my source' && git push")
    print("  4. release your app (its repo's release workflow), then:")
    print("     python3 tools/g80source.py add <release asset URL of your .g80pkg> && git commit -am 'list my app' && git push")
    print("  5. tell owners your address: https://<you>.github.io/<this repo>/  (G80 Apps > Sources > add)")
    print(f"  6. optional: get on the list every installer shows: README of {OWNER_SOURCE}, 'Get your source listed'")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="g80source",
        description="Maintain and verify the G80 Apps package source index",
    )
    sub = parser.add_subparsers(dest="cmd", required=True)

    ck = sub.add_parser("check", help="Validate index.json and verify listed packages")
    ck.add_argument(
        "--offline",
        action="store_true",
        help="Only validate index.json schema without downloading packages",
    )
    ck.add_argument("--local-dir", default=None, help=argparse.SUPPRESS)

    ad = sub.add_parser("add", help="Add or replace a .g80pkg entry in index.json")
    ad.add_argument("source", help="https:// URL or local path to a .g80pkg file")
    ad.add_argument("--url", default=None, help="Public release URL (required for local paths)")
    ad.add_argument("--description", default=None, help="Override description from package.json")

    rm = sub.add_parser("remove", help="Remove one version or all versions of a package id")
    rm.add_argument("id", help="Package id to remove")
    rm.add_argument("version", nargs="?", default=None, help="Optional semver version to remove")

    sub.add_parser("sign", help="Sign index.json, and build and sign community.json, using G80_INDEX_SEED")

    cc = sub.add_parser("community-check", help="Check the list of third-party sources (community/*.json)")
    cc.add_argument("files", nargs="*", help="Only these files (default: all); the rules are checked for all")
    cc.add_argument("--offline", action="store_true", help="Only the rules, without fetching the sources")
    cc.add_argument("--local-dir", default=None, help=argparse.SUPPRESS)

    en = sub.add_parser("enroll", help="Write community/<name>.json for your published source, then check it")
    en.add_argument("url", help="Your source's address, e.g. https://<you>.github.io/my-g80-source/")
    en.add_argument("--repo", required=True, help="https address where people can read your apps' source code")
    en.add_argument("--description", required=True, help="One plain sentence for owners (at most 200 characters)")
    en.add_argument("--maintainer", default=None, help="Your name (default: the one in your index.json)")
    en.add_argument("--local-dir", default=None, help=argparse.SUPPRESS)

    ini = sub.add_parser("init", help="Make a copy of this repo your own source: new key, empty index")
    ini.add_argument("--name", required=True, help="Your source's name, shown to owners")
    ini.add_argument("--maintainer", default=None, help="Your name (optional)")
    ini.add_argument("--seed-out", default=None, help="Where the secret seed goes (default ~/.config/g80/<repo>.seed)")
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    index_path = REPO_ROOT / "index.json"

    if args.cmd == "check":
        return cmd_check(args, index_path)
    if args.cmd == "add":
        return cmd_add(args, index_path)
    if args.cmd == "remove":
        return cmd_remove(args, index_path)
    if args.cmd == "sign":
        return cmd_sign(index_path)
    if args.cmd == "community-check":
        return cmd_community_check(args, index_path)
    if args.cmd == "enroll":
        return cmd_enroll(args, index_path)
    if args.cmd == "init":
        return cmd_init(args, index_path)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
