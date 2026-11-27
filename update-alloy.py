#!/usr/bin/env -S uv run --python 3.13 --script
# /// script
# requires-python = "==3.13.*"
# dependencies = []
# ///
"""Check for the latest grafana/alloy release and update the Dockerfile.

Version bump policy (for a.b.c):
    a (major): warn and exit with error; requires --force
    b (minor): warn and exit with error; requires --agree
    c (patch): update automatically, printing before/after versions

Usage:
    uv run update-alloy.py             # check and update the Dockerfile
    uv run update-alloy.py --check     # check only; exit 1 if an update exists
    uv run update-alloy.py --dry-run   # print the diff without writing (no gating)
    uv run update-alloy.py --agree     # update a minor bump after compatibility review
    uv run update-alloy.py --force     # force a major bump after reviewing changes
    uv run update-alloy.py --commit    # commit the update following repo convention
    uv run update-alloy.py --commit --push  # commit and push (triggers CI build)
"""

import argparse
import difflib
import json
import re
import shutil
import subprocess
import sys
import urllib.request
from pathlib import Path

ALLOY_REPO = "grafana/alloy"
DOCKERFILE = Path(__file__).resolve().parent / "Dockerfile"
STABLE_TAG = re.compile(r"^v(\d+\.\d+\.\d+)$")


def http_get(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "update-alloy"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return resp.read()


def version_tuple(ver: str) -> tuple[int, ...]:
    return tuple(int(p) for p in ver.split("."))


def latest_version() -> str:
    if shutil.which("gh"):
        try:
            tag = subprocess.run(
                ["gh", "api", f"repos/{ALLOY_REPO}/releases/latest", "--jq", ".tag_name"],
                capture_output=True, text=True, check=True,
            ).stdout.strip()
            if STABLE_TAG.match(tag):
                return tag.lstrip("v")
        except Exception as exc:
            print(f"gh call failed ({exc}), falling back to GitHub API", file=sys.stderr)
    try:
        data = json.loads(http_get(f"https://api.github.com/repos/{ALLOY_REPO}/releases/latest"))
        tag = data["tag_name"]
        if STABLE_TAG.match(tag):
            return tag.lstrip("v")
    except Exception as exc:
        print(f"GitHub API unavailable ({exc}), falling back to git ls-remote", file=sys.stderr)
    try:
        out = subprocess.run(
            ["git", "ls-remote", "--tags", f"https://github.com/{ALLOY_REPO}.git"],
            capture_output=True, text=True, check=True,
        ).stdout
    except (subprocess.CalledProcessError, OSError) as exc:
        sys.exit(f"Error: failed to list remote tags ({exc})")
    versions = [m.group(1) for line in out.splitlines()
                if (m := STABLE_TAG.match(line.split("refs/tags/")[-1]))]
    if not versions:
        sys.exit("Error: no stable version tags found")
    return max(versions, key=version_tuple)


def go_version(tag: str) -> str | None:
    try:
        mod = http_get(f"https://raw.githubusercontent.com/{ALLOY_REPO}/v{tag}/go.mod").decode()
        if m := re.search(r"(?m)^go (\d+\.\d+)", mod):
            return m.group(1)
    except Exception as exc:
        print(f"Warning: failed to fetch go.mod ({exc}), keeping golang version unchanged", file=sys.stderr)
    return None


def node_lts_major() -> int | None:
    try:
        index = json.loads(http_get("https://nodejs.org/dist/index.json"))
        for entry in index:
            if entry["lts"]:
                return int(entry["version"].lstrip("v").split(".")[0])
    except Exception as exc:
        print(f"Warning: failed to fetch Node.js LTS info ({exc}), keeping node version unchanged", file=sys.stderr)
    return None


def render(text: str, alloy: str, go: str | None, node: int | None) -> str:
    text = re.sub(r"(?m)^ARG VERSION=.*$", f"ARG VERSION={alloy}", text)
    if go:
        text = re.sub(r"(?m)^(FROM golang:)\d+\.\d+", rf"\g<1>{go}", text)
    if node:
        text = re.sub(r"(?m)^(FROM node:)\d+", rf"\g<1>{node}", text)
    return text


def main() -> None:
    parser = argparse.ArgumentParser(description="Check for the latest grafana/alloy release and update the Dockerfile")
    parser.add_argument("--check", action="store_true", help="only check for a new version")
    parser.add_argument("--dry-run", action="store_true", help="print the diff without modifying files")
    parser.add_argument("--version", metavar="X.Y.Z", help="target version (default: latest stable)")
    parser.add_argument("--agree", action="store_true", help="acknowledge compatibility for minor (b) bumps")
    parser.add_argument("--force", action="store_true", help="force update after reviewing major (a) breaking changes")
    parser.add_argument("--commit", action="store_true", help="create a git commit after updating")
    parser.add_argument("--push", action="store_true", help="push after committing (requires --commit)")
    args = parser.parse_args()

    if args.push and not args.commit:
        parser.error("--push requires --commit")
    if args.dry_run and (args.commit or args.push):
        parser.error("--dry-run cannot be combined with --commit or --push")
    if args.version and not STABLE_TAG.match(f"v{args.version}"):
        parser.error(f"invalid version: {args.version} (expected X.Y.Z)")

    try:
        original = DOCKERFILE.read_text()
    except OSError as exc:
        sys.exit(f"Error: cannot read {DOCKERFILE} ({exc})")
    if m := re.search(r"(?m)^ARG VERSION=(\d+\.\d+\.\d+)$", original):
        current = m.group(1)
    else:
        sys.exit("Error: ARG VERSION not found in Dockerfile")

    target = args.version or latest_version()
    print(f"Current: v{current}  Target: v{target}")

    cur, tgt = version_tuple(current), version_tuple(target)
    if tgt == cur:
        print("Already up to date")
        return
    if tgt < cur:
        sys.exit(f"Error: target v{target} is older than current v{current}")

    if args.check:
        print(f"New version available: v{current} -> v{target}")
        sys.exit(1)

    release_url = f"https://github.com/{ALLOY_REPO}/releases/tag/v{target}"
    if not args.dry_run:
        if tgt[0] > cur[0] and not args.force:
            print(f"Major version bump: v{current} -> v{target}")
            print("Major releases may contain breaking changes. Review the release notes first:")
            print(f"  {release_url}")
            print("Re-run with --force to update (use --dry-run to preview the diff)")
            sys.exit(2)
        if tgt[1] > cur[1] and not (args.agree or args.force):
            print(f"Minor version bump: v{current} -> v{target}")
            print("Check compatibility (config/component changes) before updating:")
            print(f"  {release_url}")
            print("Re-run with --agree to update (use --dry-run to preview the diff)")
            sys.exit(2)
    if tgt[0] == cur[0] and tgt[1] == cur[1]:
        print(f"Patch version bump: v{current} -> v{target}, updating automatically")

    updated = render(original, target, go_version(target), node_lts_major())
    if updated == original:
        sys.exit("Error: no changes after update")

    diff = "".join(difflib.unified_diff(
        original.splitlines(keepends=True), updated.splitlines(keepends=True),
        fromfile="a/Dockerfile", tofile="b/Dockerfile",
    ))
    print(diff, end="")

    if args.dry_run:
        return

    try:
        DOCKERFILE.write_text(updated)
    except OSError as exc:
        sys.exit(f"Error: cannot write {DOCKERFILE} ({exc})")
    print(f"Dockerfile updated: v{current} -> v{target}")

    if args.commit:
        try:
            subprocess.run(["git", "add", str(DOCKERFILE)], check=True)
            # commit body follows the repo's existing convention
            subprocess.run(["git", "commit", "-m", "Update", "-m", f"- 升级至 v{target}"], check=True)
            if args.push:
                subprocess.run(["git", "push"], check=True)
        except (subprocess.CalledProcessError, OSError) as exc:
            sys.exit(f"Error: git operation failed ({exc})")
        if args.push:
            print("Pushed. CI will build the image automatically")


if __name__ == "__main__":
    main()