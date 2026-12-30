#!/usr/bin/env python3
"""Offline unit tests for tools/g80source.py."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Dict, List, Optional

REPO_ROOT = Path(__file__).resolve().parent.parent


def _resolve_platform_root() -> Path:
    env_val = os.environ.get("G80_PLATFORM", "").strip()
    if env_val:
        return Path(env_val).resolve()
    return (REPO_ROOT.parent / "g80-platform").resolve()


PLATFORM_ROOT = _resolve_platform_root()
G80CARD_ROOT = PLATFORM_ROOT / "g80card"
if str(G80CARD_ROOT) not in sys.path:
    sys.path.insert(0, str(G80CARD_ROOT))

import g80card  # type: ignore[import-not-found]  # noqa: E402


def _read_test_seed_hex() -> str:
    seed_file = PLATFORM_ROOT / "tests" / "vectors" / "index" / "test.seed.hex"
    for line in seed_file.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if stripped and not stripped.startswith("#"):
            return stripped
    raise AssertionError(f"no seed hex found in {seed_file}")


def _read_test_pub_text() -> str:
    pub_file = PLATFORM_ROOT / "tests" / "vectors" / "index" / "test.pub"
    return pub_file.read_text(encoding="utf-8")


class G80SourceTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="test-g80source.")
        self.tmp_path = Path(self._tmp.name)
        self.repo_copy = self.tmp_path / "g80-source"
        shutil.copytree(
            REPO_ROOT,
            self.repo_copy,
            ignore=shutil.ignore_patterns(".git", "__pycache__", "_site", "*.pyc"),
        )
        self.pkgs_dir = self.tmp_path / "pkgs"
        self.pkgs_dir.mkdir()

        self.alpha_pkg = self._pack_synthetic_app(
            app_id="alpha",
            name="Alpha App",
            version="1.0.0",
            description="Synthetic alpha app",
            requires={"core": ">=1.5.0"},
            cars=["DH.USA.SOP.10.031"],
            media=["sd", "usb"],
            filename="alpha-1.0.0.g80pkg",
        )
        self.beta_pkg = self._pack_synthetic_app(
            app_id="beta",
            name="Beta App",
            version="2.1.0",
            description="Synthetic beta app",
            requires=None,
            cars=[],
            media=["sd"],
            filename="beta-2.1.0.g80pkg",
        )
        # these tests are about the tool: they start from an empty list, whatever the real one holds
        for listed in (self.repo_copy / "community").glob("*.json"):
            listed.unlink()
        index_path = self.repo_copy / "index.json"
        index = json.loads(index_path.read_text(encoding="utf-8"))
        index["packages"] = []
        index_path.write_text(json.dumps(index, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _pack_synthetic_app(
        self,
        *,
        app_id: str,
        name: str,
        version: str,
        description: str,
        requires: Optional[Dict[str, str]],
        cars: List[str],
        media: List[str],
        filename: str,
    ) -> Path:
        build_dir = self.tmp_path / f"build_{app_id}_{version}"
        (build_dir / "bin").mkdir(parents=True)
        (build_dir / "data").mkdir(parents=True)

        app_meta = {
            "id": app_id,
            "name": name,
            "version": version,
            "description": description,
            "cars": cars,
            "media": media,
        }
        if requires is not None:
            app_meta["requires"] = requires
        (build_dir / "app.json").write_text(json.dumps(app_meta, indent=2) + "\n", encoding="utf-8")

        bin_path = build_dir / "bin" / app_id
        bin_path.write_text(f"#!/bin/sh\necho {app_id} {version}\n", encoding="utf-8")
        os.chmod(bin_path, 0o755)
        (build_dir / "data" / "icon.png").write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 8)

        out_pkg = self.pkgs_dir / filename
        env = os.environ.copy()
        env["PYTHONPATH"] = str(G80CARD_ROOT)
        proc = subprocess.run(
            [sys.executable, "-m", "g80card", "pack-app", str(build_dir), str(out_pkg)],
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, msg=f"pack-app failed: {proc.stderr}\n{proc.stdout}")
        return out_pkg

    def _run_cli(
        self, *args: str, extra_env: Optional[Dict[str, str]] = None
    ) -> subprocess.CompletedProcess:
        env = os.environ.copy()
        env["G80_PLATFORM"] = str(PLATFORM_ROOT)
        if extra_env:
            env.update(extra_env)
        return subprocess.run(
            [sys.executable, str(self.repo_copy / "tools" / "g80source.py"), *args],
            cwd=str(self.repo_copy),
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )

    def _read_index(self) -> Dict[str, object]:
        return json.loads((self.repo_copy / "index.json").read_text(encoding="utf-8"))

    def test_init_makes_a_new_source(self) -> None:
        seed_out = self.tmp_path / "my.seed"
        proc = subprocess.run(
            [sys.executable, str(self.repo_copy / "tools" / "g80source.py"), "init", "--name", "Sam's Apps",
             "--maintainer", "Sam", "--seed-out", str(seed_out)],
            capture_output=True, text=True, env={**os.environ, "G80_PLATFORM": str(PLATFORM_ROOT)},
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(oct(seed_out.stat().st_mode & 0o777), "0o600")
        seed = bytes.fromhex(seed_out.read_text(encoding="utf-8").strip())
        pub = (self.repo_copy / "keys" / "g80-source.pub").read_text(encoding="utf-8")
        self.assertEqual(pub, g80card.pubkey_text(seed))
        self.assertNotEqual(pub, (REPO_ROOT / "keys" / "g80-source.pub").read_text(encoding="utf-8"))
        index = json.loads((self.repo_copy / "index.json").read_text(encoding="utf-8"))
        self.assertEqual((index["name"], index["maintainer"], index["packages"]), ("Sam's Apps", "Sam", []))
        g80card.parse_index((self.repo_copy / "index.json").read_bytes())
        self.assertEqual(list((self.repo_copy / "community").glob("*.json")), [])
        # a second init never overwrites the seed
        again = subprocess.run(
            [sys.executable, str(self.repo_copy / "tools" / "g80source.py"), "init", "--name", "x",
             "--seed-out", str(seed_out)],
            capture_output=True, text=True, env={**os.environ, "G80_PLATFORM": str(PLATFORM_ROOT)},
        )
        self.assertEqual(again.returncode, 1)
        self.assertEqual(bytes.fromhex(seed_out.read_text(encoding="utf-8").strip()), seed)

    def test_init_refuses_the_default_source(self) -> None:
        subprocess.run(["git", "init", "-q", str(self.repo_copy)], check=True)
        subprocess.run(["git", "-C", str(self.repo_copy), "remote", "add", "origin",
                        "https://github.com/VladislavEkimtcov/g80-source.git"], check=True)
        before = (self.repo_copy / "keys" / "g80-source.pub").read_text(encoding="utf-8")
        proc = subprocess.run(
            [sys.executable, str(self.repo_copy / "tools" / "g80source.py"), "init", "--name", "x",
             "--seed-out", str(self.tmp_path / "x.seed")],
            capture_output=True, text=True, env={**os.environ, "G80_PLATFORM": str(PLATFORM_ROOT)},
        )
        self.assertEqual(proc.returncode, 1)
        self.assertIn("default source", proc.stderr)
        self.assertEqual((self.repo_copy / "keys" / "g80-source.pub").read_text(encoding="utf-8"), before)
        self.assertFalse((self.tmp_path / "x.seed").exists())

    def _their_source(self, app_id: str = "weather") -> Path:
        """A third party's published folder: signed index, key, package."""
        d = self.tmp_path / f"their-{app_id}"
        d.mkdir()
        pkg = d / f"{app_id}-3.0.0.g80pkg"
        shutil.copyfile(self._pack_synthetic_app(
            app_id=app_id, name="Their App", version="3.0.0", description="x", requires=None,
            cars=[], media=["sd"], filename=f"their-{app_id}.g80pkg"), pkg)
        seed = bytes(range(32))
        raw = json.dumps({"format": 1, "name": "Sam's Apps", "maintainer": "Sam", "updated": "2026-12-30T00:00:00Z",
                          "packages": [{"id": app_id, "version": "3.0.0", "type": "app",
                                        "url": f"https://example.invalid/{pkg.name}",
                                        "sha256": g80card.sha256_file(pkg), "size": pkg.stat().st_size}]}).encode()
        (d / "index.json").write_bytes(raw)
        (d / "index.json.minisig").write_text(g80card.sign_minisig(seed, raw), encoding="utf-8")
        (d / "g80-source.pub").write_text(g80card.pubkey_text(seed), encoding="utf-8")
        return d

    def _enroll(self, d: Path, url: str = "https://sam.github.io/my-g80-source") -> "subprocess.CompletedProcess[str]":
        return self._run_cli("enroll", url, "--repo", "https://github.com/sam/app", "--description", "Weather.",
                             "--local-dir", str(d))

    def test_enroll_check_sign_a_third_party_source(self) -> None:
        d = self._their_source()
        proc = self._enroll(d)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        f = self.repo_copy / "community" / "sam-my-g80-source.json"
        entry = json.loads(f.read_text(encoding="utf-8"))
        self.assertEqual((entry["name"], entry["maintainer"], entry["url"]),
                         ("Sam's Apps", "Sam", "https://sam.github.io/my-g80-source/"))
        proc = self._run_cli("sign", extra_env={"G80_INDEX_SEED": _read_test_seed_hex()})
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        listed = g80card.verify_and_parse_community(
            (self.repo_copy / "community.json").read_bytes(),
            (self.repo_copy / "community.json.minisig").read_text(encoding="utf-8"), _read_test_pub_text())
        self.assertEqual(listed["sources"], [entry])
        # signed by another key than the listed one: refused
        (d / "index.json.minisig").write_text(
            g80card.sign_minisig(bytes(32), (d / "index.json").read_bytes()), encoding="utf-8")
        proc = self._run_cli("community-check", f.name, "--local-dir", str(d))
        self.assertEqual(proc.returncode, 1)
        self.assertIn("key id mismatch", proc.stdout)
        # a broken file fails even the offline check, which guards publishing
        f.write_text("{}", encoding="utf-8")
        self.assertEqual(self._run_cli("community-check", "--offline").returncode, 1)

    def test_a_listed_source_cannot_use_an_id_of_the_default_source(self) -> None:
        proc = self._run_cli("add", str(self.alpha_pkg), "--url", "https://example.invalid/alpha-1.0.0.g80pkg")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        proc = self._enroll(self._their_source("alpha"))
        self.assertEqual(proc.returncode, 1)
        self.assertIn("belongs to the default source", proc.stdout)

    def test_the_default_source_cannot_be_enrolled(self) -> None:
        proc = self._enroll(self._their_source(), "https://VladislavEkimtcov.github.io/g80-source/")
        self.assertEqual(proc.returncode, 1)
        self.assertIn("default source", proc.stdout)

    def test_empty_check_offline(self) -> None:
        proc = self._run_cli("check", "--offline")
        self.assertEqual(proc.returncode, 0, msg=proc.stderr + proc.stdout)
        self.assertIn("0 packages", proc.stdout)

    def test_add_check_tamper_sign_replace_remove(self) -> None:
        # Local add without --url must fail cleanly.
        bad_add = self._run_cli("add", str(self.alpha_pkg))
        self.assertNotEqual(bad_add.returncode, 0)

        # Add beta first, then alpha, to verify id/semver sorting puts alpha before beta.
        beta_url = "https://example.invalid/g80-app-beta/releases/download/v2.1.0/beta-2.1.0.g80pkg"
        alpha_url = "https://example.invalid/g80-app-alpha/releases/download/v1.0.0/alpha-1.0.0.g80pkg"

        res_beta = self._run_cli("add", str(self.beta_pkg), "--url", beta_url)
        self.assertEqual(res_beta.returncode, 0, msg=res_beta.stderr)
        res_alpha = self._run_cli("add", str(self.alpha_pkg), "--url", alpha_url)
        self.assertEqual(res_alpha.returncode, 0, msg=res_alpha.stderr)

        # Verify JSON formatting (2-space indent, trailing newline) and sorted order.
        index_text = (self.repo_copy / "index.json").read_text(encoding="utf-8")
        self.assertTrue(index_text.endswith("\n"))
        self.assertIn('\n  "packages": [\n    {\n', index_text)

        index_data = self._read_index()
        packages = index_data["packages"]
        self.assertEqual([(p["id"], p["version"]) for p in packages], [("alpha", "1.0.0"), ("beta", "2.1.0")])
        self.assertEqual(packages[0]["requires"], {"core": ">=1.5.0"})
        self.assertEqual(packages[0]["cars"], ["DH.USA.SOP.10.031"])
        self.assertEqual(packages[0]["media"], ["sd", "usb"])
        self.assertEqual(packages[0]["description"], "Synthetic alpha app")
        self.assertEqual(packages[1]["media"], ["sd"])

        # check --offline passes.
        ck_off = self._run_cli("check", "--offline")
        self.assertEqual(ck_off.returncode, 0, msg=ck_off.stderr + ck_off.stdout)

        # check --local-dir passes when files match.
        ck_local = self._run_cli("check", "--local-dir", str(self.pkgs_dir))
        self.assertEqual(ck_local.returncode, 0, msg=ck_local.stderr + ck_local.stdout)
        self.assertEqual(len(ck_local.stdout.strip().splitlines()), 2)

        # Sign using the platform's TEST seed (env var in test subprocess only) and verify signature.
        seed_hex = _read_test_seed_hex()
        pub_text = _read_test_pub_text()
        sign_proc = self._run_cli("sign", extra_env={"G80_INDEX_SEED": seed_hex})
        self.assertEqual(sign_proc.returncode, 0, msg=sign_proc.stderr + sign_proc.stdout)

        sig_path = self.repo_copy / "index.json.minisig"
        self.assertTrue(sig_path.is_file())
        parsed = g80card.verify_and_parse_index(
            (self.repo_copy / "index.json").read_bytes(),
            sig_path.read_text(encoding="utf-8"),
            pub_text,
        )
        self.assertEqual(len(parsed["packages"]), 2)

        # Tamper sha256 -> check --local-dir must fail.
        tampered = self._read_index()
        tampered["packages"][0]["sha256"] = "0" * 64
        (self.repo_copy / "index.json").write_text(json.dumps(tampered, indent=2) + "\n", encoding="utf-8")
        ck_bad = self._run_cli("check", "--local-dir", str(self.pkgs_dir))
        self.assertEqual(ck_bad.returncode, 1, msg=ck_bad.stdout)
        self.assertIn("FAIL alpha 1.0.0", ck_bad.stdout)

        # Re-add same (alpha, 1.0.0) -> replaces tampered entry without duplicating.
        new_alpha_url = "https://example.invalid/g80-app-alpha/releases/download/v1.0.0-r2/alpha-1.0.0.g80pkg"
        res_replace = self._run_cli(
            "add",
            str(self.alpha_pkg),
            "--url",
            new_alpha_url,
            "--description",
            "Updated alpha description",
        )
        self.assertEqual(res_replace.returncode, 0, msg=res_replace.stderr)
        after_replace = self._read_index()["packages"]
        self.assertEqual(len(after_replace), 2)
        self.assertEqual(after_replace[0]["url"], new_alpha_url)
        self.assertEqual(after_replace[0]["description"], "Updated alpha description")
        ck_fixed = self._run_cli("check", "--local-dir", str(self.pkgs_dir))
        self.assertEqual(ck_fixed.returncode, 0, msg=ck_fixed.stderr + ck_fixed.stdout)

        # Add alpha 1.10.0 and 1.2.0 to verify semver sort order (1.0.0 < 1.2.0 < 1.10.0).
        alpha_1_10 = self._pack_synthetic_app(
            app_id="alpha",
            name="Alpha App",
            version="1.10.0",
            description="Alpha 1.10",
            requires=None,
            cars=[],
            media=["sd", "usb"],
            filename="alpha-1.10.0.g80pkg",
        )
        alpha_1_2 = self._pack_synthetic_app(
            app_id="alpha",
            name="Alpha App",
            version="1.2.0",
            description="Alpha 1.2",
            requires=None,
            cars=[],
            media=["sd", "usb"],
            filename="alpha-1.2.0.g80pkg",
        )
        self.assertEqual(
            self._run_cli(
                "add",
                str(alpha_1_10),
                "--url",
                "https://example.invalid/alpha-1.10.0.g80pkg",
            ).returncode,
            0,
        )
        self.assertEqual(
            self._run_cli(
                "add",
                str(alpha_1_2),
                "--url",
                "https://example.invalid/alpha-1.2.0.g80pkg",
            ).returncode,
            0,
        )
        self.assertEqual(
            [(p["id"], p["version"]) for p in self._read_index()["packages"]],
            [("alpha", "1.0.0"), ("alpha", "1.2.0"), ("alpha", "1.10.0"), ("beta", "2.1.0")],
        )

        # Remove a single version, then remove all remaining versions of alpha.
        rm_one = self._run_cli("remove", "alpha", "1.2.0")
        self.assertEqual(rm_one.returncode, 0, msg=rm_one.stderr)
        self.assertEqual(
            [(p["id"], p["version"]) for p in self._read_index()["packages"]],
            [("alpha", "1.0.0"), ("alpha", "1.10.0"), ("beta", "2.1.0")],
        )

        rm_all = self._run_cli("remove", "alpha")
        self.assertEqual(rm_all.returncode, 0, msg=rm_all.stderr)
        self.assertEqual(
            [(p["id"], p["version"]) for p in self._read_index()["packages"]],
            [("beta", "2.1.0")],
        )

        # Removing nonexistent id fails.
        rm_missing = self._run_cli("remove", "alpha")
        self.assertNotEqual(rm_missing.returncode, 0)


if __name__ == "__main__":
    unittest.main()
