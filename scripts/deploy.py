#!/usr/bin/env python3
"""
deploy.py — Distill 知萃 CI/CD-style deploy script.

Flow:
  1. SCP changed files to server
  2. Restart test container (port 8768)
  3. Wait for health check
  4. Run smoke tests on test container
  5. If passed → prompt to promote to production (port 8767)
  6. If confirmed → restart production container

Usage:
  python scripts/deploy.py                        # deploy all, with promote prompt
  python scripts/deploy.py --skip-smoke           # deploy but skip smoke test
  python scripts/deploy.py --promote              # auto-promote (no prompt)
  python scripts/deploy.py --only-smoke [port]    # just run smoke tests against given port

Requires: ssh + scp with SSH key configured in SSH_KEY variable above.
"""
import sys
import os
import subprocess
import time
import argparse

# Fix Windows console encoding
if sys.platform == "win32":
    sys.stdout = open(sys.stdout.fileno(), mode="w", encoding="utf-8", buffering=1)

# ── Config ─────────────────────────────────────────────────────────────────
SSH_KEY = "C:/Users/Administrator/.ssh/id_ed25519_distill"
SSH_USER = "ubuntu"
SSH_HOST = "43.129.244.66"
REMOTE_DIR = "/home/ubuntu/backend"
LOCAL_BACKEND = os.path.join(os.path.dirname(os.path.dirname(__file__)), "backend")
LOCAL_PROJECT = os.path.dirname(os.path.dirname(__file__))

TEST_PORT = 8768
PROD_PORT = 8767
PROJECT_NAME = "infogarden"

# Files to deploy (relative to backend/)
DEPLOY_FILES = [
    "main.py",
    "extractor.py",
    "infographic.py",
    "transcriber.py",
    "template.html",
    "requirements.txt",
    "sources/__init__.py",
    "sources/base.py",
    "sources/youtube.py",
    "sources/bilibili.py",
    "formats/__init__.py",
    "formats/base.py",
    "formats/garden_html.py",
    "formats/infographic_html.py",
    "templates/infographic/og.html",
    "templates/infographic/long.html",
]

REMOTE_FILES = [
    f"{REMOTE_DIR}/main.py",
    f"{REMOTE_DIR}/extractor.py",
    f"{REMOTE_DIR}/infographic.py",
    f"{REMOTE_DIR}/transcriber.py",
    f"{REMOTE_DIR}/template.html",
    f"{REMOTE_DIR}/requirements.txt",
    f"{REMOTE_DIR}/sources/__init__.py",
    f"{REMOTE_DIR}/sources/base.py",
    f"{REMOTE_DIR}/sources/youtube.py",
    f"{REMOTE_DIR}/sources/bilibili.py",
    f"{REMOTE_DIR}/formats/__init__.py",
    f"{REMOTE_DIR}/formats/base.py",
    f"{REMOTE_DIR}/formats/garden_html.py",
    f"{REMOTE_DIR}/formats/infographic_html.py",
    f"{REMOTE_DIR}/templates/infographic/og.html",
    f"{REMOTE_DIR}/templates/infographic/long.html",
]


def run_cmd(cmd: str, timeout: int = 30) -> tuple[int, str]:
    """Run a shell command, return (returncode, stdout+stderr)."""
    proc = subprocess.run(
        cmd, shell=True, capture_output=True, text=True, timeout=timeout
    )
    out = (proc.stdout or "") + (proc.stderr or "")
    return proc.returncode, out.strip()


def ssh(remote_cmd: str, timeout: int = 15) -> tuple[int, str]:
    """Run command on the remote server via SSH."""
    full = (
        f'ssh -i {SSH_KEY} -o StrictHostKeyChecking=no '
        f'{SSH_USER}@{SSH_HOST} "{remote_cmd}"'
    )
    return run_cmd(full, timeout)


def scp(local_path: str, remote_path: str, timeout: int = 15) -> tuple[int, str]:
    """SCP a file to the server."""
    cmd = (
        f'scp -i {SSH_KEY} -o StrictHostKeyChecking=no '
        f'"{local_path}" {SSH_USER}@{SSH_HOST}:{remote_path}'
    )
    return run_cmd(cmd, timeout)


def deploy_files():
    """SCP all backend files to server."""
    print("[Deploy] Deploying files...")
    local_backend = LOCAL_BACKEND
    for local_rel, remote_abs in zip(DEPLOY_FILES, REMOTE_FILES):
        local_path = os.path.join(local_backend, local_rel)
        if not os.path.exists(local_path):
            print(f"  [SKIP] Not found: {local_rel}")
            continue
        rc, out = scp(local_path, remote_abs)
        if rc != 0:
            print(f"  [FAIL] {local_rel} — {out[:200]}")
            return False
        print(f"  [OK] {local_rel}")
    return True


def restart_container(container: str) -> bool:
    """Restart a Docker container."""
    print(f"  Restarting {container}...")
    rc, out = ssh(f"cd {REMOTE_DIR} && docker compose restart {container}", 30)
    if rc != 0:
        print(f"  [FAIL] {out[:200]}")
        return False
    return True


def wait_for_health(port: int, max_wait: int = 30) -> bool:
    """Wait for the API health check to pass."""
    import requests as req

    print(f"  Waiting for health on :{port}...", end="", flush=True)
    for i in range(max_wait):
        try:
            r = req.get(f"http://{SSH_HOST}:{port}/api/health", timeout=5)
            if r.json().get("status") == "ok":
                print(" [OK]")
                return True
        except Exception:
            pass
        print(".", end="", flush=True)
        time.sleep(1)
    print(" [FAIL]")
    return False


def run_smoke_test(port: int) -> bool:
    """Run the smoke test script against given port."""
    smoke_script = os.path.join(LOCAL_PROJECT, "scripts", "smoke_test.py")
    rc, out = run_cmd(f'python "{smoke_script}" {port}', 180)
    print(out)
    return rc == 0


def promote():
    """Promote test to prod — restart prod container."""
    print("\n[Promote] Promoting to production...")
    if not restart_container("infogarden-api"):
        print("[FAIL] Production restart failed!")
        return False
    if not wait_for_health(PROD_PORT, 30):
        print("[FAIL] Production health check failed!")
        return False
    print("[OK] Production is live!")
    return True


def ensure_test_container():
    """Ensure the test container exists (create dirs if needed)."""
    print("[Setup] Ensuring test container setup...")
    rc, out = ssh(
        f"mkdir -p {REMOTE_DIR}/outputs_test && "
        f"cd {REMOTE_DIR} && "
        f"docker compose up -d infogarden-api-test",
        30,
    )
    if rc != 0:
        print(f"  [WARN] Test container setup: {out[:200]}")
    else:
        print("  [OK] Test container ready")


def ensure_output_dirs():
    """Create test and prod output directories on server."""
    ssh(f"mkdir -p {REMOTE_DIR}/outputs_prod {REMOTE_DIR}/outputs_test", 10)


def main():
    parser = argparse.ArgumentParser(description="Distill 知萃 deploy tool")
    parser.add_argument("--skip-smoke", action="store_true", help="Skip smoke test")
    parser.add_argument("--promote", action="store_true", help="Auto-promote to prod")
    parser.add_argument(
        "--only-smoke", type=int, nargs="?", const=TEST_PORT, help="Run smoke tests only"
    )
    args = parser.parse_args()

    # Mode: only-smoke
    if args.only_smoke:
        print(f"[SMOKE] Running smoke tests against :{args.only_smoke}")
        ok = run_smoke_test(args.only_smoke)
        sys.exit(0 if ok else 1)

    # Full deploy flow
    print("=" * 50)
    print("  Distill 知萃 — Deploy Pipeline")
    print("=" * 50)
    print()

    # Step 0: Ensure output directories and test container
    ensure_output_dirs()
    ensure_test_container()

    # Step 1: Deploy files
    if not deploy_files():
        print("\n[FAIL] Deploy aborted: file transfer failed")
        sys.exit(1)

    # Step 2: Restart test container
    print("\n[Restart] Restarting test container...")
    if not restart_container("infogarden-api-test"):
        print("[FAIL] Deploy aborted: test container restart failed")
        sys.exit(1)

    # Step 3: Wait for health
    if not wait_for_health(TEST_PORT, 30):
        print("[FAIL] Deploy aborted: test health check failed")
        sys.exit(1)

    # Step 4: Smoke test
    if not args.skip_smoke:
        print("\n[SMOKE] Running smoke tests...")
        if not run_smoke_test(TEST_PORT):
            print("\n[FAIL] Smoke tests FAILED! Production NOT updated.")
            print("   Fix the issues and re-deploy.")
            sys.exit(1)
    else:
        print("\n[SKIP] Smoke test skipped")

    # Step 5: Promote?
    print("\n[OK] Test deployment verified successfully!")
    if args.promote:
        promote()
    else:
        ans = input("\n[Promote] Promote to production? (y/N): ").strip().lower()
        if ans == "y":
            promote()
        else:
            print("[HOLD] Production NOT updated. Test is live on :8768")

    print("\n[Done] All steps completed!")


if __name__ == "__main__":
    main()
