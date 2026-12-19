#!/usr/bin/env python3
"""Reproducible custom-wake-word build wrapper for m5stack/stackchan.

Reads the baseline m5stack/stackchan board config and a gitignored private env
file (default: private/stackchan-device.env), writes an explicit sdkconfig
fragment enabling CONFIG_USE_CUSTOM_WAKE_WORD=y with the configured phrase and
private OTA URL, runs ESP-IDF build + merge-bin, and verifies both sdkconfig
and assets.bin before printing the resulting firmware SHA-256.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import zipfile
from pathlib import Path
from typing import Optional

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import build as base_build  # noqa: E402


DEFAULT_ENV_PATH = ROOT / "private" / "stackchan-device.env"
BOARD_DIR = ROOT / "main" / "boards" / "m5stack" / "stackchan"


def parse_env_file(path: Path) -> dict[str, str]:
    """Parse KEY=VALUE lines from a private .env file without shell execution."""
    if not path.is_file():
        raise FileNotFoundError(f"Private device env file not found: {path}")
    values: dict[str, str] = {}
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, val = line.partition("=")
        key = key.strip()
        val = val.strip()
        if len(val) >= 2 and ((val[0] == val[-1] == '"') or (val[0] == val[-1] == "'")):
            val = val[1:-1]
        if key:
            values[key] = val
    return values


def build_stackchan_sdkconfig_lines(env: dict[str, str]) -> list[str]:
    """Compute the full sdkconfig fragment for m5stack/stackchan custom wake word."""
    cfg = json.loads((BOARD_DIR / "config.json").read_text(encoding="utf-8"))
    variant = next(
        b for b in cfg.get("builds", []) if b.get("name") == "stackchan"
    )
    board_options = list(variant.get("sdkconfig_append", []))
    board_symbol = base_build._resolve_board_config(
        "m5stack/stackchan",
        cfg["target"],
        board_options,
        variant_name="stackchan",
    )

    language = env.get("STACKCHAN_LANGUAGE", "zh-CN")
    _, lang_option = base_build._language_sdkconfig_option(language)

    wake_word = env.get("STACKCHAN_WAKE_WORD", "").strip()
    wake_display = env.get("STACKCHAN_WAKE_WORD_DISPLAY", "").strip()
    if not wake_word or not wake_display:
        raise ValueError(
            "Both STACKCHAN_WAKE_WORD and STACKCHAN_WAKE_WORD_DISPLAY are required"
        )
    threshold = int(env.get("STACKCHAN_WAKE_WORD_THRESHOLD", "20"))
    if not 1 <= threshold <= 99:
        raise ValueError("STACKCHAN_WAKE_WORD_THRESHOLD must be in 1..99")

    mn_symbol = env.get("STACKCHAN_MN_SYMBOL", "CONFIG_SR_MN_CN_MULTINET7_QUANT").strip()
    if not mn_symbol.startswith("CONFIG_SR_MN_"):
        raise ValueError(f"Invalid MultiNet Kconfig symbol: {mn_symbol!r}")

    ota_url = env.get("STACKCHAN_OTA_URL", "").strip()
    if not ota_url.startswith(("http://", "https://")):
        raise ValueError(f"STACKCHAN_OTA_URL must be an http(s) URL, got {ota_url!r}")

    custom_options = [
        f"{board_symbol}=y",
        lang_option,
        "CONFIG_WAKE_WORD_DISABLED=n",
        "CONFIG_USE_ESP_WAKE_WORD=n",
        "CONFIG_USE_AFE_WAKE_WORD=n",
        "CONFIG_USE_CUSTOM_WAKE_WORD=y",
        base_build._kconfig_string_option("CONFIG_CUSTOM_WAKE_WORD", wake_word),
        base_build._kconfig_string_option("CONFIG_CUSTOM_WAKE_WORD_DISPLAY", wake_display),
        base_build._kconfig_string_option("CONFIG_WAKE_WORD_DISPLAY_NAME", wake_display),
        f"CONFIG_CUSTOM_WAKE_WORD_THRESHOLD={threshold}",
        f"{mn_symbol}=y",
        base_build._kconfig_string_option("CONFIG_OTA_URL", ota_url),
    ]
    return base_build._merge_sdkconfig_options(board_options, custom_options)


def verify_generated_sdkconfig(sdkconfig_path: Path, env: dict[str, str]) -> None:
    """Ensure scripts/build.py defaults did not overwrite custom wake word settings."""
    text = sdkconfig_path.read_text(encoding="utf-8")
    assignments = {}
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("CONFIG_") and "=" in line:
            k, _, v = line.partition("=")
            assignments[k] = v

    expected_word = f'"{env["STACKCHAN_WAKE_WORD"].strip()}"'
    expected_disp = f'"{env["STACKCHAN_WAKE_WORD_DISPLAY"].strip()}"'
    expected_ota = f'"{env["STACKCHAN_OTA_URL"].strip()}"'
    mn_symbol = env.get("STACKCHAN_MN_SYMBOL", "CONFIG_SR_MN_CN_MULTINET7_QUANT").strip()

    checks = [
        ("CONFIG_BOARD_TYPE_STACKCHAN", "y"),
        ("CONFIG_USE_CUSTOM_WAKE_WORD", "y"),
        ("CONFIG_CUSTOM_WAKE_WORD", expected_word),
        ("CONFIG_CUSTOM_WAKE_WORD_DISPLAY", expected_disp),
        (mn_symbol, "y"),
        ("CONFIG_OTA_URL", expected_ota),
    ]
    missing = [
        f"{key}: expected {val}, got {assignments.get(key)!r}"
        for key, val in checks
        if assignments.get(key) != val
    ]
    if missing:
        raise RuntimeError("Generated sdkconfig verification failed:\n  " + "\n  ".join(missing))


def verify_assets_multinet(build_dir: Path, wake_word: str, wake_display: str) -> None:
    """Verify packaged assets contain the expected custom wake-word command entry."""
    index_candidates = [
        build_dir / "assets" / "index.json",
        build_dir / "generated_assets" / "index.json",
    ]
    for index_path in index_candidates:
        if not index_path.is_file():
            continue
        data = json.loads(index_path.read_text(encoding="utf-8"))
        commands = (data.get("multinet_model") or {}).get("commands") or []
        if any(
            cmd.get("command") == wake_word
            and cmd.get("text") == wake_display
            and cmd.get("action") == "wake"
            for cmd in commands
        ):
            return
        raise RuntimeError(
            f"{index_path} multinet_model.commands does not match {wake_word!r} / {wake_display!r}"
        )


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def run_build(
    env_path: Path,
    *,
    dry_run: bool = False,
    create_zip: bool = False,
) -> dict[str, object]:
    env = parse_env_file(env_path)
    lines = build_stackchan_sdkconfig_lines(env)

    if dry_run:
        return {"sdkconfig_lines": lines, "env_path": str(env_path)}

    os.chdir(ROOT)
    idf_cmd = base_build._get_idf_command()
    base_build._configure_build("esp32s3", lines, "stackchan", preview=False)
    verify_generated_sdkconfig(ROOT / "sdkconfig", env)

    if subprocess.run([*idf_cmd, "build"], check=False).returncode != 0:
        raise RuntimeError("idf.py build failed")
    if subprocess.run([*idf_cmd, "merge-bin"], check=False).returncode != 0:
        raise RuntimeError("idf.py merge-bin failed")

    verify_generated_sdkconfig(ROOT / "sdkconfig", env)
    verify_assets_multinet(
        ROOT / "build",
        env["STACKCHAN_WAKE_WORD"].strip(),
        env["STACKCHAN_WAKE_WORD_DISPLAY"].strip(),
    )

    merged = ROOT / "build" / "merged-binary.bin"
    digest = sha256_file(merged)
    version = base_build.get_project_version() or "0.0.0"
    if create_zip:
        out_dir = ROOT / "releases"
        out_dir.mkdir(exist_ok=True)
        zip_path = out_dir / f"v{version}_m5stack-stackchan-custom.zip"
        with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.write(merged, arcname="merged-binary.bin")

    return {
        "sdkconfig_lines": lines,
        "merged_binary": str(merged),
        "sha256": digest,
    }


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Build m5stack/stackchan firmware with private custom wake word config."
    )
    parser.add_argument(
        "--env-file",
        type=Path,
        default=DEFAULT_ENV_PATH,
        help="Path to private device env file (default: private/stackchan-device.env)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print computed sdkconfig fragment without invoking idf.py",
    )
    parser.add_argument(
        "--zip",
        action="store_true",
        help="Also archive merged-binary.bin under releases/",
    )
    args = parser.parse_args(argv)
    result = run_build(args.env_file, dry_run=args.dry_run, create_zip=args.zip)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
