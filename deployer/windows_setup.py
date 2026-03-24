"""Windows-native Node.js + OpenClaw installation.

Downloads Node.js from npmmirror (Chinese mirror), installs it,
configures npm to use the taobao registry, and installs openclaw.
"""

import hashlib
import os
import platform
import re
import shutil
import socket
import subprocess
import tempfile
import time
import urllib.request
import zipfile
from pathlib import Path
from typing import Callable

from deployer.logger import DeployerLogger
from deployer.skill_catalog import export_catalog_json, export_managed_catalog_json

# ── Mirror URLs ──
MIRRORS = {
    "npmmirror": {
        "node_download_base": "https://registry.npmmirror.com/-/binary/node",
        "git_mirror_base": "https://registry.npmmirror.com/-/binary/git-for-windows",
        "npm_registry": "https://registry.npmmirror.com",
    },
    "tencent": {
        "node_download_base": "https://mirrors.cloud.tencent.com/nodejs-release",
        "git_mirror_base": "https://registry.npmmirror.com/-/binary/git-for-windows",  # tencent has no Git mirror
        "npm_registry": "http://mirrors.cloud.tencent.com/npm/",
    },
}
DEFAULT_MIRROR = "npmmirror"

# Legacy constants (kept for reference, use self._mirror_* instead)
NODE_DOWNLOAD_BASE = MIRRORS["npmmirror"]["node_download_base"]
NPM_REGISTRY = MIRRORS["npmmirror"]["npm_registry"]
GIT_MIRROR_BASE = MIRRORS["npmmirror"]["git_mirror_base"]

# Default install location
DEFAULT_NODE_DIR = Path(os.environ.get(
    "OPENCLAW_NODE_DIR",
    str(Path.home() / ".openclaw-node"),
))

DEFAULT_DESKTOP_DIR = Path(os.environ.get(
    "MICROCLAW_DIR",
    str(Path.home() / ".microclaw"),
))

DEFAULT_PERMISSIONS_DIR = Path(os.environ.get(
    "MICROCLAW_PERMISSIONS_DIR",
    str(Path.home() / ".microclaw-permissions"),
))

# Strict pattern for version strings interpolated into URLs/commands
_VERSION_RE = re.compile(r'^\d+(\.\d+){0,2}$')

# Hide console windows spawned by subprocess on Windows
_CREATE_NO_WINDOW = 0x08000000


class WindowsSetup:
    """Handles Node.js + OpenClaw installation on Windows natively."""

    def __init__(self, config, logger: DeployerLogger):
        self.cfg = config
        self.log = logger
        self.node_version = config.get("node.version", "22")
        # Re-read env var at construction time (UI may have set it)
        self.node_dir = Path(os.environ.get("OPENCLAW_NODE_DIR", str(DEFAULT_NODE_DIR)))
        self._node_bin: Path | None = None
        self._git_bin: str | None = None  # path to git bin directory
        self._rollback_actions: list[tuple[str, Callable]] = []
        self.sandboxie_enabled = False  # Set by installer UI
        self.weixin_plugin_enabled = True  # Install by default

        # Select mirror based on npm.registry config
        registry = config.get("npm.registry", "")
        if "tencent" in registry.lower():
            mirror = MIRRORS["tencent"]
        else:
            mirror = MIRRORS["npmmirror"]
        self._node_download_base = mirror["node_download_base"]
        self._git_mirror_base = mirror["git_mirror_base"]
        mirror_name = "tencent" if "tencent" in registry.lower() else "npmmirror"
        self._mirror_name = mirror_name

    # ────────────────────── Subprocess helper ──────────────────────

    @staticmethod
    def _run(cmd, **kwargs):
        """Wrapper around subprocess.run that hides console windows on Windows."""
        kwargs.setdefault("creationflags", _CREATE_NO_WINDOW)
        return subprocess.run(cmd, **kwargs)

    # ────────────────────── Rollback ──────────────────────

    def _register_rollback(self, label: str, fn):
        """Push a cleanup action onto the rollback stack."""
        self._rollback_actions.append((label, fn))

    def rollback(self):
        """Execute all registered rollback actions in reverse order."""
        if not self._rollback_actions:
            return
        self.log.step("正在清理已安装的组件…")
        for label, fn in reversed(self._rollback_actions):
            try:
                self.log.info(f"  回滚: {label}")
                fn()
            except Exception as e:
                self.log.warn(f"  回滚 '{label}' 失败: {e}")
        self._rollback_actions.clear()
        self.log.info("清理完成")

    # ────────────────────── Git ──────────────────────

    def ensure_git(self) -> bool:
        """Install Git if not already available."""
        git_path = shutil.which("git")
        if git_path:
            self._git_bin = str(Path(git_path).parent)
            self.log.info("git already in PATH")
            return True

        self.log.step(f"Installing Git for Windows ({self._mirror_name})…")
        arch = self._get_arch()
        # Resolve latest Git version from npmmirror
        git_version = self._resolve_git_version()
        if not git_version:
            self.log.error("Could not resolve Git version")
            return False

        # Git for Windows release naming (verified against actual releases):
        #   x64:   PortableGit-{ver}-64-bit.7z.exe   (self-extracting)
        #   arm64: PortableGit-{ver}-arm64.7z.exe     (self-extracting)
        #   x86:   MinGit-{ver}-32-bit.zip            (zip — no 32-bit PortableGit since ~v2.50)
        use_mingit_zip = (arch == "x86")
        if arch == "arm64":
            filename = f"PortableGit-{git_version}-arm64.7z.exe"
        elif arch == "x86":
            filename = f"MinGit-{git_version}-32-bit.zip"
        else:
            filename = f"PortableGit-{git_version}-64-bit.7z.exe"
        url = f"{self._git_mirror_base}/v{git_version}.windows.1/{filename}"

        git_dir = Path.home() / ".openclaw-git"
        try:
            tmp_dir = Path(tempfile.mkdtemp(prefix="openclaw_git_"))
            dl_path = tmp_dir / filename

            self.log.info(f"Downloading: {url}")
            self._download_with_progress(url, dl_path)

            self.log.step("Extracting Git…")
            git_dir.mkdir(parents=True, exist_ok=True)

            if use_mingit_zip:
                # MinGit is a plain zip — extract directly
                with zipfile.ZipFile(dl_path, "r") as zf:
                    zf.extractall(git_dir)
            else:
                # PortableGit self-extracts with -o flag
                self._run(
                    [str(dl_path), "-o" + str(git_dir), "-y"],
                    capture_output=True, text=True, timeout=120,
                )

            shutil.rmtree(tmp_dir, ignore_errors=True)

            git_exe = git_dir / "bin" / "git.exe"
            if not git_exe.exists():
                # Some versions use cmd/git.exe
                git_exe = git_dir / "cmd" / "git.exe"

            if git_exe.exists():
                # Add to current process PATH
                git_bin = str(git_exe.parent)
                self._git_bin = git_bin
                os.environ["PATH"] = git_bin + os.pathsep + os.environ.get("PATH", "")
                # Add to system PATH permanently
                self._add_to_system_path(git_bin)
                self.log.success(f"Git installed to {git_dir}")
                # Register rollback
                def _rollback_git(d=str(git_dir), b=git_bin):
                    shutil.rmtree(d, ignore_errors=True)
                    self._remove_from_system_path(b)
                self._register_rollback("删除 Git", _rollback_git)
                return True

            self.log.error("Git extraction failed — git.exe not found")
            return False
        except Exception as e:
            self.log.error(f"Git install failed: {e}")
            return False

    def _resolve_git_version(self) -> str | None:
        """Resolve latest Git for Windows version from npmmirror."""
        import json
        try:
            url = "https://api.github.com/repos/git-for-windows/git/releases/latest"
            req = urllib.request.Request(url, headers={"User-Agent": "OpenClawDeployer/1.0"})
            with urllib.request.urlopen(req, timeout=15) as resp:
                data = json.loads(resp.read())
            tag = data.get("tag_name", "")  # e.g. "v2.47.1.windows.1"
            ver = tag.lstrip("v").split(".windows")[0]  # "2.47.1"
            return ver
        except Exception:
            pass
        # Fallback: hardcoded recent version
        return "2.53.0"

    def _add_to_system_path(self, directory: str):
        """Add a directory to system PATH via registry (persistent)."""
        try:
            import winreg
            key = winreg.OpenKey(
                winreg.HKEY_LOCAL_MACHINE,
                r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment",
                0, winreg.KEY_ALL_ACCESS,
            )
            current, _ = winreg.QueryValueEx(key, "Path")
            if directory.lower() not in current.lower():
                new_path = current.rstrip(";") + ";" + directory
                winreg.SetValueEx(key, "Path", 0, winreg.REG_EXPAND_SZ, new_path)
                self.log.info(f"  Added to system PATH: {directory}")
            winreg.CloseKey(key)
        except Exception as e:
            self.log.warn(f"  Could not update system PATH: {e}")

    def _remove_from_system_path(self, directory: str):
        """Remove a directory from both system and user PATH via registry.

        For system PATH, tries direct registry access first; if that fails
        (no admin), elevates via UAC to run a PowerShell snippet.
        For user PATH, no elevation is needed.
        """
        import winreg

        # ── User PATH (no elevation needed) ──
        try:
            key = winreg.OpenKey(
                winreg.HKEY_CURRENT_USER,
                r"Environment",
                0, winreg.KEY_READ | winreg.KEY_WRITE,
            )
            current, _ = winreg.QueryValueEx(key, "Path")
            parts = [p for p in current.split(";") if p.strip().lower() != directory.lower()]
            winreg.SetValueEx(key, "Path", 0, winreg.REG_EXPAND_SZ, ";".join(parts))
            winreg.CloseKey(key)
        except Exception:
            pass

        # ── System PATH (requires admin) ──
        try:
            key = winreg.OpenKey(
                winreg.HKEY_LOCAL_MACHINE,
                r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment",
                0, winreg.KEY_ALL_ACCESS,
            )
            current, _ = winreg.QueryValueEx(key, "Path")
            parts = [p for p in current.split(";") if p.strip().lower() != directory.lower()]
            winreg.SetValueEx(key, "Path", 0, winreg.REG_EXPAND_SZ, ";".join(parts))
            winreg.CloseKey(key)
        except PermissionError:
            # Elevate via UAC
            self._remove_from_system_path_elevated(directory)
        except Exception:
            pass

    def _remove_from_system_path_elevated(self, directory: str):
        """Remove a directory from system PATH via an elevated PowerShell script."""
        # Escape for PowerShell — use single quotes around the directory
        safe_dir = directory.replace("'", "''")
        ps_script = (
            f"$regPath = 'HKLM:\\SYSTEM\\CurrentControlSet\\Control\\Session Manager\\Environment';"
            f"$cur = (Get-ItemProperty -Path $regPath -Name Path).Path;"
            f"$parts = $cur -split ';' | Where-Object {{ $_.Trim().ToLower() -ne '{safe_dir.lower()}' }};"
            f"Set-ItemProperty -Path $regPath -Name Path -Value ($parts -join ';');"
        )
        try:
            self._run(
                ["powershell", "-NoProfile", "-Command",
                 f"Start-Process powershell -Verb RunAs -Wait -WindowStyle Hidden "
                 f"-ArgumentList '-NoProfile','-Command','{ps_script}'"],
                capture_output=True, timeout=30,
            )
        except Exception:
            pass

    def _prepend_before_system_nodejs(self, directory: str):
        """Insert *directory* before any ``…\\nodejs\\`` entry in the system PATH.

        On Windows the effective PATH = system PATH + user PATH, so a
        ``C:\\Program Files\\nodejs\\`` entry in the system PATH always
        shadows anything the user PATH provides.  This method ensures our
        managed node directory is evaluated first.
        """
        try:
            import winreg
            key = winreg.OpenKey(
                winreg.HKEY_LOCAL_MACHINE,
                r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment",
                0, winreg.KEY_ALL_ACCESS,
            )
            current, _ = winreg.QueryValueEx(key, "Path")
            parts = [p for p in current.split(";") if p]
            dir_lower = directory.lower()

            # Already present – nothing to do
            if dir_lower in (p.lower() for p in parts):
                winreg.CloseKey(key)
                return

            # Find the first …\nodejs\ entry and insert before it
            insert_idx = None
            for idx, p in enumerate(parts):
                if "nodejs" in p.lower():
                    insert_idx = idx
                    break

            if insert_idx is not None:
                parts.insert(insert_idx, directory)
            else:
                # No nodejs in system PATH – just prepend
                parts.insert(0, directory)

            winreg.SetValueEx(key, "Path", 0, winreg.REG_EXPAND_SZ, ";".join(parts))
            winreg.CloseKey(key)
            self.log.info(f"  Inserted {directory} before system nodejs in machine PATH")
        except PermissionError:
            # Elevate via UAC to update system PATH
            self._prepend_before_system_nodejs_elevated(directory)
        except Exception as e:
            self.log.warn(f"  Could not update system PATH: {e}")

    # ────────────────────── Node.js ──────────────────────

    def _prepend_before_system_nodejs_elevated(self, directory: str):
        """Insert directory before nodejs in system PATH via an elevated PowerShell script."""
        safe_dir = directory.replace("'", "''")
        ps_script = (
            f"$regPath = 'HKLM:\\SYSTEM\\CurrentControlSet\\Control\\Session Manager\\Environment';"
            f"$cur = (Get-ItemProperty -Path $regPath -Name Path).Path;"
            f"$parts = $cur -split ';' | Where-Object {{ $_ }};"
            f"$dirLower = '{safe_dir.lower()}';"
            f"if ($parts.ToLower() -contains $dirLower) {{ exit 0 }};"
            f"$idx = -1; for ($i=0; $i -lt $parts.Count; $i++) {{ if ($parts[$i] -match 'nodejs') {{ $idx = $i; break }} }};"
            f"if ($idx -ge 0) {{ $parts = $parts[0..($idx-1)] + '{safe_dir}' + $parts[$idx..($parts.Count-1)] }}"
            f"else {{ $parts = @('{safe_dir}') + $parts }};"
            f"Set-ItemProperty -Path $regPath -Name Path -Value ($parts -join ';');"
        )
        try:
            self._run(
                ["powershell", "-NoProfile", "-Command",
                 f"Start-Process powershell -Verb RunAs -Wait -WindowStyle Hidden "
                 f"-ArgumentList '-NoProfile','-Command','{ps_script}'"],
                capture_output=True, timeout=30,
            )
            self.log.info(f"  Inserted {directory} before system nodejs in machine PATH (elevated)")
        except Exception as e:
            self.log.warn(f"  Could not update system PATH (elevated): {e}")

    def _get_arch(self) -> str:
        """Return 'x64', 'x86', or 'arm64' based on platform."""
        machine = platform.machine().lower()
        if machine in ("amd64", "x86_64", "x64"):
            return "x64"
        if machine in ("arm64", "aarch64"):
            return "arm64"
        if machine in ("x86", "i386", "i686"):
            return "x86"
        return "x64"

    def _get_node_download_url(self, version: str) -> str:
        """Build the download URL for Node.js Windows zip from npmmirror."""
        arch = self._get_arch()
        # npmmirror hosts Node binaries at:
        # https://registry.npmmirror.com/-/binary/node/v22.x.x/node-v22.x.x-win-x64.zip
        return f"{self._node_download_base}/v{version}/node-v{version}-win-{arch}.zip"

    def _resolve_latest_version(self, major: str) -> str:
        """Resolve '22' to the latest specific version like '22.14.0'."""
        self.log.debug(f"Resolving latest Node.js {major}.x version…")
        import re
        import json
        import ssl

        # Method 1: Use nodejs.org version index (most reliable)
        try:
            url = "https://nodejs.org/dist/index.json"
            req = urllib.request.Request(url, headers={"User-Agent": "OpenClawDeployer/1.0"})
            # Try normal SSL first, fall back to unverified if cert fails
            # (common in China due to corporate proxies / missing CA certs)
            try:
                resp = urllib.request.urlopen(req, timeout=15)
            except urllib.error.URLError:
                ctx = ssl.create_default_context()
                ctx.check_hostname = False
                ctx.verify_mode = ssl.CERT_NONE
                resp = urllib.request.urlopen(req, timeout=15, context=ctx)
            with resp:
                data = json.loads(resp.read())
            for entry in data:
                ver = entry.get("version", "").lstrip("v")
                if ver.startswith(f"{major}."):
                    self.log.debug(f"Resolved from nodejs.org: {ver}")
                    return ver
        except Exception as e:
            self.log.debug(f"nodejs.org resolve failed: {e}")

        # Method 2: Scrape npmmirror directory listing
        try:
            url = f"{self._node_download_base}/latest-v{major}.x/"
            req = urllib.request.Request(url, headers={"User-Agent": "OpenClawDeployer/1.0"})
            with urllib.request.urlopen(req, timeout=15) as resp:
                html = resp.read().decode("utf-8", errors="replace")
            arch = self._get_arch()
            pattern = rf'node-v({major}\.\d+\.\d+)-win-{arch}\.zip'
            matches = re.findall(pattern, html)
            if matches:
                best = max(matches, key=lambda v: tuple(int(x) for x in v.split(".")))
                self.log.debug(f"Resolved from npmmirror: {best}")
                return best
        except Exception as e:
            self.log.debug(f"npmmirror resolve failed: {e}")

        # Fallback — must satisfy OpenClaw's v22.12+ requirement
        fallback = f"{major}.20.0"
        self.log.warn(f"Could not resolve version, using fallback: {fallback}")
        return fallback

    def check_node_windows(self) -> bool:
        """Check if a suitable Node.js is available on Windows.

        Only the managed install (inside node_dir) counts as a pass.
        A system-level node is logged for diagnostics but never accepted,
        because its version/PATH-priority is outside our control.
        """
        # Check our managed install first — only this is authoritative
        managed_node = self.node_dir / "node.exe"
        if managed_node.exists():
            ver = self._get_node_version(str(managed_node))
            if ver and self._version_ok(ver):
                self.log.info(f"Node.js (managed) found: {ver}")
                self._node_bin = managed_node.parent
                # Verify npm is also available — a partial install (e.g. after
                # uninstall + reinstall with AV interference) may leave node.exe
                # but no npm.  _get_npm_path will auto-regenerate the shim if
                # the npm module exists but npm.cmd is missing.
                if not self._get_npm_path():
                    self.log.warn("Node.js found but npm is missing — will reinstall")
                    return False
                return True
            elif ver:
                self.log.info(f"Managed Node.js {ver} is outdated (need ≥22.16.0), will reinstall")

        # Log system node for diagnostics, but don't accept it
        node_path = shutil.which("node")
        if node_path:
            ver = self._get_node_version(node_path)
            if ver:
                self.log.info(f"Node.js (system) found: {ver} at {node_path} (will install managed copy)")

        return False

    def install_node_windows(self) -> bool:
        """Download and install Node.js on Windows from npmmirror."""
        self.log.step(f"Installing Node.js on Windows ({self._mirror_name})…")

        version = self._resolve_latest_version(self.node_version)
        if not _VERSION_RE.match(version):
            self.log.error(f"Invalid resolved version: {version!r}")
            return False
        self.log.info(f"Resolved version: v{version}")

        url = self._get_node_download_url(version)
        self.log.info(f"Downloading: {url}")

        try:
            # Download to temp
            tmp_dir = Path(tempfile.mkdtemp(prefix="openclaw_node_"))
            zip_path = tmp_dir / "node.zip"

            self._download_with_progress(url, zip_path)

            # Verify SHA256 integrity against official SHASUMS256.txt
            if not self._verify_node_sha256(version, zip_path):
                self.log.error("SHA256 verification FAILED — download may be tampered")
                shutil.rmtree(tmp_dir, ignore_errors=True)
                return False

            # Extract
            self.log.step("Extracting Node.js…")
            with zipfile.ZipFile(zip_path, "r") as zf:
                zf.extractall(tmp_dir)

            # Find the extracted folder (e.g., node-v22.14.0-win-x64/)
            arch = self._get_arch()
            extracted = tmp_dir / f"node-v{version}-win-{arch}"
            if not extracted.exists():
                # Try to find it
                for d in tmp_dir.iterdir():
                    if d.is_dir() and d.name.startswith("node-v"):
                        extracted = d
                        break

            if not extracted.exists() or not (extracted / "node.exe").exists():
                self.log.error(f"Extraction failed: node.exe not found in {extracted}")
                return False

            # Move to install dir
            self.node_dir.mkdir(parents=True, exist_ok=True)
            for item in extracted.iterdir():
                dest = self.node_dir / item.name
                if dest.exists():
                    if dest.is_dir():
                        shutil.rmtree(dest)
                    else:
                        dest.unlink()
                shutil.move(str(item), str(dest))

            self._node_bin = self.node_dir

            # Cleanup
            shutil.rmtree(tmp_dir, ignore_errors=True)

            # Verify
            ver = self._get_node_version(str(self.node_dir / "node.exe"))
            if ver:
                self.log.success(f"Node.js {ver} installed to {self.node_dir}")
                # Register rollback
                def _rollback_node(d=str(self.node_dir)):
                    shutil.rmtree(d, ignore_errors=True)
                self._register_rollback("删除 Node.js", _rollback_node)

                return True

            self.log.error("Node.js installed but verification failed")
            return False

        except Exception as e:
            self.log.error(f"Node.js install failed: {e}")
            return False

    def _download_with_progress(self, url: str, dest: Path):
        """Download a URL with progress logging."""
        req = urllib.request.Request(url, headers={"User-Agent": "OpenClawDeployer/1.0"})
        with urllib.request.urlopen(req, timeout=120) as resp:
            total = int(resp.headers.get("Content-Length", 0))
            total_mb = total / (1024 * 1024) if total else 0
            downloaded = 0
            last_pct = -1

            with open(dest, "wb") as f:
                while True:
                    chunk = resp.read(256 * 1024)  # 256KB chunks
                    if not chunk:
                        break
                    f.write(chunk)
                    downloaded += len(chunk)
                    if total:
                        pct = int(downloaded * 100 / total)
                        if pct >= last_pct + 10:
                            self.log.info(
                                f"  Downloading… {downloaded // (1024*1024):.0f}"
                                f" / {total_mb:.0f} MB ({pct}%)")
                            last_pct = pct

        self.log.info(f"  Download complete: {downloaded // (1024*1024):.0f} MB")

    def _verify_node_sha256(self, version: str, zip_path: Path) -> bool:
        """Verify downloaded Node.js zip against official SHASUMS256.txt."""
        import json
        arch = self._get_arch()
        filename = f"node-v{version}-win-{arch}.zip"

        # Compute local hash
        sha = hashlib.sha256()
        with open(zip_path, "rb") as f:
            for chunk in iter(lambda: f.read(256 * 1024), b""):
                sha.update(chunk)
        local_hash = sha.hexdigest()

        # Fetch official SHASUMS256.txt (try nodejs.org first, then npmmirror)
        shasums_urls = [
            f"https://nodejs.org/dist/v{version}/SHASUMS256.txt",
            f"{self._node_download_base}/v{version}/SHASUMS256.txt",
        ]
        for url in shasums_urls:
            try:
                import ssl
                req = urllib.request.Request(url, headers={"User-Agent": "OpenClawDeployer/1.0"})
                try:
                    resp = urllib.request.urlopen(req, timeout=15)
                except urllib.error.URLError:
                    ctx = ssl.create_default_context()
                    ctx.check_hostname = False
                    ctx.verify_mode = ssl.CERT_NONE
                    resp = urllib.request.urlopen(req, timeout=15, context=ctx)
                with resp:
                    shasums = resp.read().decode("utf-8")
                for line in shasums.splitlines():
                    parts = line.strip().split()
                    if len(parts) >= 2 and parts[1].strip() == filename:
                        expected = parts[0].strip()
                        if local_hash == expected:
                            self.log.success(f"SHA256 verified: {local_hash[:16]}…")
                            return True
                        else:
                            self.log.error(
                                f"SHA256 mismatch!\n"
                                f"  Expected: {expected}\n"
                                f"  Got:      {local_hash}")
                            return False
                self.log.warn(f"Filename {filename} not found in SHASUMS256 from {url}")
            except Exception as e:
                self.log.debug(f"SHASUMS256 fetch from {url} failed: {e}")
                continue

        self.log.warn("Could not fetch SHASUMS256.txt — skipping integrity check")
        return True  # Fail-open: don't block install if verification servers are down

    # ────────────────────── npm config ──────────────────────

    def setup_npm_mirror(self) -> bool:
        """Set npm registry and global prefix.

        Redirects npm's global config path via npm_config_globalconfig env var
        so that npm never touches the system npmrc (which may be under
        C:\\Program Files and need admin privileges).
        """
        registry = self.cfg.get("npm.registry", NPM_REGISTRY)
        self.log.step(f"Configuring npm registry ({registry})…")
        npm = self._get_npm_path()
        if not npm:
            self.log.error("npm not found")
            return False
        try:
            env = self._get_env()

            # Set prefix so `npm install -g` puts openclaw.cmd in our dir
            try:
                self._run(
                    [npm, "config", "set", "prefix", str(self.node_dir)],
                    capture_output=True, timeout=30, env=env,
                )
            except Exception:
                pass

            r = self._run(
                [npm, "config", "set", "registry", registry],
                capture_output=True, text=True, encoding="utf-8", errors="replace",
                timeout=30, env=env,
            )
            if r.returncode != 0:
                self.log.error(f"npm config set failed: {r.stderr.strip()}")
                return False

            # Verify
            r2 = self._run(
                [npm, "config", "get", "registry"],
                capture_output=True, text=True, encoding="utf-8", errors="replace",
                timeout=10, env=env,
            )
            actual = r2.stdout.strip().rstrip("/")
            expected = registry.rstrip("/")
            if actual == expected:
                self.log.success(f"npm registry → {actual}  ✓")
            else:
                self.log.warn(f"npm registry set to {actual} (expected {expected})")

            # Register rollback
            def _rollback_npm_mirror(npm_path=npm, env_copy=env.copy()):
                try:
                    WindowsSetup._run(
                        [npm_path, "config", "set", "registry", "https://registry.npmjs.org/"],
                        capture_output=True, timeout=30, env=env_copy,
                    )
                except Exception:
                    pass
            self._register_rollback("重置 npm 镜像源", _rollback_npm_mirror)
            return True
        except Exception as e:
            self.log.error(f"npm config failed: {e}")
            self.log.info(f"  node_dir: {self.node_dir}")
            self.log.info(f"  node_dir exists: {self.node_dir.exists()}")
            self.log.info(f"  npm_config_globalconfig: {env.get('npm_config_globalconfig', 'NOT SET')}")
            return False

    # ────────────────────── OpenClaw ──────────────────────

    def check_openclaw_windows(self) -> bool:
        """Check if openclaw is installed **inside our managed node_dir**.

        A system-level openclaw (e.g. via Node v24 in Program Files) does
        NOT count — the Electron desktop app resolves the entry point from
        node_dir/node_modules/openclaw/, so the package must live there.
        """
        # Primary check: the actual entry file that Electron uses
        entry = self.node_dir / "node_modules" / "openclaw" / "openclaw.mjs"
        if not entry.exists():
            entry = self.node_dir / "node_modules" / "openclaw" / "dist" / "index.js"
        if not entry.exists():
            # Also check npm v10+ lib/ layout
            entry = self.node_dir / "lib" / "node_modules" / "openclaw" / "openclaw.mjs"
        if not entry.exists():
            entry = self.node_dir / "lib" / "node_modules" / "openclaw" / "dist" / "index.js"
        if not entry.exists():
            return False

        # Verify version via npm list (using our managed npm)
        npm = self._get_npm_path()
        if not npm:
            return False
        try:
            env = self._get_env()
            r = self._run(
                [npm, "list", "-g", "openclaw", "--depth=0"],
                capture_output=True, text=True, encoding="utf-8", errors="replace",
                timeout=30, env=env,
            )
            if "openclaw@" in r.stdout:
                version = r.stdout.strip().split("openclaw@")[-1].split()[0]
                self.log.info(f"OpenClaw found on Windows: {version}")
                return True
        except Exception:
            pass
        return False

    def ensure_execution_policy(self) -> bool:
        """Set PowerShell ExecutionPolicy to RemoteSigned for current user.

        Without this, npm.ps1 / npx.ps1 scripts cannot execute on fresh
        Windows installs where the default policy is Restricted.
        """
        self.log.step("Checking PowerShell execution policy…")
        try:
            r = self._run(
                ["powershell", "-NoProfile", "-Command",
                 "Get-ExecutionPolicy -Scope CurrentUser"],
                capture_output=True, text=True, timeout=10,
            )
            policy = r.stdout.strip()
            if policy in ("RemoteSigned", "Unrestricted", "Bypass"):
                self.log.info(f"ExecutionPolicy already OK: {policy}")
                return True
        except Exception:
            pass

        try:
            self._run(
                ["powershell", "-NoProfile", "-Command",
                 "Set-ExecutionPolicy -Scope CurrentUser -ExecutionPolicy RemoteSigned -Force"],
                capture_output=True, text=True, timeout=10,
            )
            self.log.success("ExecutionPolicy set to RemoteSigned")
            return True
        except Exception as e:
            self.log.warn(f"Could not set ExecutionPolicy: {e}")
            return False

    def _configure_git_https(self):
        """Rewrite git SSH URLs to HTTPS to avoid SSH key issues.

        Many npm packages reference git dependencies via ssh://git@github.com/
        which fails on machines without GitHub SSH keys (common in China).
        """
        git = shutil.which("git")
        if not git:
            return
        for pattern in [
            "ssh://git@github.com/",
            "git@github.com:",
        ]:
            try:
                self._run(
                    [git, "config", "--global",
                     f"url.https://github.com/.insteadOf", pattern],
                    capture_output=True, text=True, timeout=10,
                )
            except Exception:
                pass
        self.log.info("Configured git to use HTTPS instead of SSH for GitHub")

    def install_openclaw_windows(self) -> bool:
        """Install openclaw via npm on Windows."""
        channel = self.cfg.get("openclaw.channel", "stable")
        tag = "2026.3.12" if channel == "stable" else channel
        # Validate tag before passing to subprocess
        if not re.match(r'^[a-zA-Z0-9][a-zA-Z0-9._-]{0,60}$', tag):
            self.log.error(f"Invalid npm tag: {tag!r}")
            return False
        self.log.step(f"Installing OpenClaw on Windows (npm, tag={tag})…")

        npm = self._get_npm_path()
        if not npm:
            self.log.error("npm not found — install Node.js first")
            return False

        try:
            env = self._get_env()
            # Skip llama.cpp binary download (avoids build failures on Windows)
            env["NODE_LLAMA_CPP_SKIP_DOWNLOAD"] = "true"
            self.log.info("Set NODE_LLAMA_CPP_SKIP_DOWNLOAD=true")

            # Stream npm output line-by-line so the UI stays responsive
            proc = subprocess.Popen(
                [npm, "install", "-g", f"openclaw@{tag}",
                 "--prefix", str(self.node_dir),
                 "--loglevel", "info", "--no-progress"],
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, encoding="utf-8", errors="replace",
                bufsize=1,
                env=env, creationflags=_CREATE_NO_WINDOW,
            )
            collected = []
            for line in proc.stdout:
                stripped = line.rstrip()
                if stripped:
                    collected.append(stripped)
                    # Show fetch/reify lines as concise progress
                    self.log.info(f"  npm: {stripped}")
            proc.wait(timeout=900)

            if proc.returncode == 0:
                self.log.success("OpenClaw installed on Windows")
                # Verify the entry file actually landed where we expect
                for _p in [
                    self.node_dir / "node_modules" / "openclaw" / "openclaw.mjs",
                    self.node_dir / "lib" / "node_modules" / "openclaw" / "openclaw.mjs",
                    self.node_dir / "node_modules" / "openclaw" / "dist" / "index.js",
                    self.node_dir / "lib" / "node_modules" / "openclaw" / "dist" / "index.js",
                ]:
                    if _p.exists():
                        self.log.debug(f"  Entry verified: {_p}")
                        break
                else:
                    self.log.warn(f"  openclaw entry file not found under {self.node_dir} — npm may have used a different prefix")
                    # Log npm prefix for diagnostics
                    try:
                        _r = self._run(
                            [npm, "config", "get", "prefix"],
                            capture_output=True, text=True, timeout=10, env=env,
                        )
                        self.log.warn(f"  npm prefix = {_r.stdout.strip()}")
                    except Exception:
                        pass
                self._register_rollback_openclaw(npm, env)
                return True
            # npm warnings (EBADENGINE etc.) may still succeed
            all_output = "\n".join(collected).lower()
            if "added" in all_output or "openclaw" in all_output:
                self.log.warn(f"npm exited with code {proc.returncode} but packages were added")
                self.log.success("OpenClaw installed on Windows (with warnings)")
                self._register_rollback_openclaw(npm, env)
                return True
            # Log the TAIL of output (actual error is at the end)
            err_out = "\n".join(collected)
            self.log.error(f"npm install failed (exit {proc.returncode}):\n{err_out[-1000:]}")
            return False
        except Exception as e:
            self.log.error(f"OpenClaw install failed: {e}")
            return False

    def warmup_compile_cache(self) -> bool:
        """Warm up Node.js compile cache by briefly starting the gateway.

        Node 22's NODE_COMPILE_CACHE stores V8 compiled bytecode so that
        subsequent starts skip JS parsing.  We run the gateway for a few
        seconds during install so the cache is pre-populated and the user's
        first real launch is fast.
        """
        self.log.step("Warming up compile cache for faster startup…")

        node = self.node_dir / "node.exe"
        entry = self.node_dir / "node_modules" / "openclaw" / "openclaw.mjs"
        if not entry.exists():
            entry = self.node_dir / "node_modules" / "openclaw" / "dist" / "index.js"
        if not entry.exists():
            entry = self.node_dir / "lib" / "node_modules" / "openclaw" / "openclaw.mjs"
        if not entry.exists():
            entry = self.node_dir / "lib" / "node_modules" / "openclaw" / "dist" / "index.js"
        if not node.exists() or not entry.exists():
            self.log.info("  Node or openclaw entry not found — skipping warmup")
            return True

        state_dir = Path.home() / ".openclaw"
        cache_dir = state_dir / "compile-cache"
        cache_dir.mkdir(parents=True, exist_ok=True)

        env = self._get_env()
        env["NODE_COMPILE_CACHE"] = str(cache_dir)
        env["NODE_OPTIONS"] = "--dns-result-order=ipv4first"
        env["NODE_ENV"] = "production"
        env["OPENCLAW_STATE_DIR"] = str(state_dir)

        try:
            # Start gateway, let it initialize (populates compile cache), then stop it
            proc = subprocess.Popen(
                [str(node), str(entry), "gateway", "run",
                 "--port", "18789", "--bind", "loopback",
                 "--force", "--allow-unconfigured"],
                env=env, cwd=str(entry.parent),
                stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                creationflags=0x08000000,  # CREATE_NO_WINDOW
            )
            # Wait enough time for Node to parse and compile all modules
            time.sleep(8)
            # Kill the entire process tree (terminate alone may leave child node processes)
            proc.kill()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                pass
            # Also kill any node processes still listening on the warmup port
            try:
                subprocess.run(
                    ["cmd", "/c", f"for /f \"tokens=5\" %a in ('netstat -ano ^| findstr LISTENING ^| findstr :18789') do taskkill /PID %a /T /F >nul 2>&1"],
                    shell=True, timeout=10, creationflags=0x08000000,
                )
            except Exception:
                pass

            cached = sum(1 for _ in cache_dir.glob("**/*") if _.is_file())
            self.log.success(f"Compile cache warmed up ({cached} files in {cache_dir})")
            return True
        except Exception as e:
            self.log.warn(f"Compile cache warmup failed (non-fatal): {e}")
            return True  # non-fatal

    def launch_gateway_preview(self) -> bool:
        """Launch the gateway in a visible PowerShell window for 5 minutes.

        Gives the user immediate visual feedback that the gateway is working
        after installation, and pre-warms the compile cache more thoroughly.
        The window auto-closes after 5 minutes.
        """
        self.log.step("启动网关预览（5 分钟后自动关闭）…")

        openclaw_cmd = self._find_openclaw_cmd()
        if not openclaw_cmd:
            self.log.info("  openclaw 未找到，跳过网关预览")
            return True

        state_dir = Path.home() / ".openclaw"
        cache_dir = state_dir / "compile-cache"
        cache_dir.mkdir(parents=True, exist_ok=True)

        # Build a PowerShell script that runs the gateway and kills it after 5 min
        openclaw_path = openclaw_cmd[0].replace("'", "''")
        ps_lines = [
            "$host.UI.RawUI.WindowTitle = 'OpenClaw Gateway (5 min preview)'",
            "Write-Host '=====================================' -ForegroundColor Cyan",
            "Write-Host '  OpenClaw Gateway - 安装后预览' -ForegroundColor Cyan",
            "Write-Host '  5 分钟后自动关闭' -ForegroundColor Yellow",
            "Write-Host '=====================================' -ForegroundColor Cyan",
            "Write-Host ''",
            f"$env:OPENCLAW_STATE_DIR = '{str(state_dir).replace(chr(39), chr(39)*2)}'",
            f"$env:NODE_COMPILE_CACHE = '{str(cache_dir).replace(chr(39), chr(39)*2)}'",
            "$env:NODE_OPTIONS = '--dns-result-order=ipv4first'",
            "$env:NODE_ENV = 'production'",
            f"$proc = Start-Process -FilePath '{openclaw_path}' "
            f"-ArgumentList 'gateway','run','--port','18789','--bind','loopback','--force','--allow-unconfigured' "
            f"-PassThru -NoNewWindow",
            "Start-Sleep -Seconds 300",
            "if (!$proc.HasExited) { Stop-Process -Id $proc.Id -Force -ErrorAction SilentlyContinue }",
            "Write-Host '' ",
            "Write-Host '网关预览已结束。' -ForegroundColor Yellow",
        ]
        ps_script = "; ".join(ps_lines)

        try:
            # Launch in a NEW visible PowerShell window (not hidden)
            subprocess.Popen(
                ["powershell", "-NoProfile", "-Command", ps_script],
                creationflags=0x00000010,  # CREATE_NEW_CONSOLE
            )
            self.log.success("网关预览窗口已启动")
            return True
        except Exception as e:
            self.log.warn(f"网关预览启动失败（非致命）: {e}")
            return True  # non-fatal

    def _register_rollback_openclaw(self, npm: str, env: dict):
        """Register rollback action for OpenClaw npm uninstall."""
        def _rollback_openclaw():
            try:
                WindowsSetup._run(
                    [npm, "uninstall", "-g", "openclaw"],
                    capture_output=True, timeout=120, env=env,
                )
            except Exception:
                pass
        self._register_rollback("卸载 OpenClaw", _rollback_openclaw)

    # ────────────────────── Managed Skills ──────────────────────

    def _get_bundled_skills_dir(self) -> Path | None:
        """Locate the skills/ directory bundled with the deployer.

        Searches (in order):
          1. PyInstaller _MEIPASS (frozen exe)
          2. Next to the running script / exe
          3. Repo root (parent of deployer/)
        Returns None if not found.
        """
        import sys
        candidates: list[Path] = []
        if getattr(sys, 'frozen', False) and hasattr(sys, '_MEIPASS'):
            candidates.append(Path(sys._MEIPASS) / "skills")
        if getattr(sys, 'frozen', False):
            candidates.append(Path(sys.executable).parent / "skills")
        # Repo layout: deployer/ is a sibling of skills/
        candidates.append(Path(__file__).resolve().parent.parent / "skills")
        for p in candidates:
            if p.is_dir():
                return p
        return None

    @staticmethod
    def _find_edge_executable() -> Path | None:
        """Locate Microsoft Edge on Windows, checking common install paths."""
        local_app = os.environ.get("LOCALAPPDATA", "")
        prog_files = os.environ.get("ProgramFiles", r"C:\Program Files")
        prog_x86 = os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")

        candidates = []
        if local_app:
            candidates.append(Path(local_app, "Microsoft", "Edge", "Application", "msedge.exe"))
        candidates.append(Path(prog_files, "Microsoft", "Edge", "Application", "msedge.exe"))
        candidates.append(Path(prog_x86, "Microsoft", "Edge", "Application", "msedge.exe"))

        for p in candidates:
            if p.exists():
                return p
        return None

    def _deploy_managed_skills(self, openclaw_dir: Path) -> None:
        """Copy bundled managed skills into ~/.openclaw/skills/.

        Only copies skills that exist in MANAGED_SKILL_CATALOG.
        Existing skill directories are overwritten to ensure updates propagate.
        """
        from deployer.skill_catalog import MANAGED_SKILL_CATALOG

        src_dir = self._get_bundled_skills_dir()
        if src_dir is None:
            self.log.info("  No bundled skills directory found — skipping managed skill deployment")
            return

        dest_dir = openclaw_dir / "skills"
        deployed = 0
        for skill_name in MANAGED_SKILL_CATALOG:
            skill_src = src_dir / skill_name
            if not skill_src.is_dir():
                continue
            skill_dest = dest_dir / skill_name
            try:
                if skill_dest.exists():
                    shutil.rmtree(skill_dest)
                shutil.copytree(skill_src, skill_dest)
                deployed += 1
                self.log.info(f"  Deployed managed skill: {skill_name}")
            except Exception as e:
                self.log.warn(f"  Failed to deploy skill '{skill_name}': {e}")

        if deployed:
            self.log.success(f"Deployed {deployed} managed skill(s) to {dest_dir}")
        else:
            self.log.info("  No managed skills to deploy")

    # ────────────────────── Configure + Gateway ──────────────────────

    def write_config(self) -> bool:
        """Write ~/.openclaw/openclaw.json with custom model provider.

        Uses models.providers with openai-completions API type so OpenClaw
        routes through the configured endpoint instead of direct Anthropic API.
        Also migrates any legacy config keys.
        """
        self.log.step("Writing OpenClaw configuration…")
        import json

        base_url = self.cfg.get("model.base_url", "")
        api_key = self.cfg.get("model.api_key", "")
        model_name = self.cfg.get("model.model_name", "claude-opus-4-6")
        port = self.cfg.get("gateway.port", 18789)
        bind = self.cfg.get("gateway.bind", "loopback")

        # Extract bare model id (strip provider prefix if present)
        bare_model = model_name.split("/")[-1] if "/" in model_name else model_name
        provider_model = f"custom/{bare_model}"

        openclaw_dir = Path.home() / ".openclaw"
        openclaw_dir.mkdir(parents=True, exist_ok=True)
        config_path = openclaw_dir / "openclaw.json"

        # Load existing config if present (preserve user's other settings)
        existing = {}
        if config_path.exists():
            try:
                existing = json.loads(config_path.read_text(encoding="utf-8"))
            except Exception:
                existing = {}

        # ── Migrate legacy keys ──
        migrated = []
        if "agent" in existing:
            existing.pop("agent")
            migrated.append("removed legacy 'agent' key")
        # Remove old providers key from previous attempts
        if "providers" in existing:
            existing.pop("providers")
            migrated.append("removed invalid 'providers' key")

        if migrated:
            for m in migrated:
                self.log.info(f"  Config migration: {m}")

        # ── Gateway ──
        gw = existing.get("gateway", {})
        gw["port"] = port
        gw["bind"] = bind
        gw["mode"] = "local"
        # Ensure auth token exists (generate if missing)
        import secrets
        auth = gw.get("auth", {})
        if not auth.get("token"):
            auth["mode"] = "token"
            auth["token"] = secrets.token_hex(24)
            self.log.info(f"  Generated gateway auth token")
        gw["auth"] = auth
        existing["gateway"] = gw

        # ── Browser: default to Edge on Windows ──
        browser_cfg = existing.get("browser", {})
        if "executablePath" not in browser_cfg:
            edge_exe = self._find_edge_executable()
            if edge_exe:
                browser_cfg["executablePath"] = str(edge_exe)
                self.log.info(f"  Browser: Edge at {edge_exe}")
            else:
                self.log.info("  Browser: Edge not found — using openclaw auto-detection")
        browser_cfg.setdefault("enabled", True)
        existing["browser"] = browser_cfg

        # ── Model + provider: only write when api_key is configured ──
        if api_key and base_url:
            existing["agents"] = {
                "defaults": {
                    "model": {
                        "primary": provider_model,
                    },
                },
            }

            # apiKey uses ${ENV_VAR} syntax so secrets stay in .env
            api_url = base_url.rstrip("/")
            if not api_url.endswith("/v1"):
                api_url += "/v1"

            existing["models"] = {
                "mode": "merge",
                "providers": {
                    "custom": {
                        "baseUrl": api_url,
                        "apiKey": "${OPENCLAW_MODEL_API_KEY}",
                        "api": "openai-completions",
                        "models": [
                            {
                                "id": bare_model,
                                "name": bare_model,
                                "reasoning": True,
                                "input": ["text", "image"],
                                "contextWindow": 200000,
                                "maxTokens": 16384,
                                "compat": {
                                    "supportsUsageInStreaming": True,
                                },
                            }
                        ],
                    }
                },
            }
        else:
            self.log.info("  No API key/base URL configured — skipping model provider")
            # Remove any existing invalid model provider entries to prevent
            # startup errors like "Invalid option" for api field
            VALID_API_TYPES = {
                "openai-completions", "openai-responses", "openai-codex-responses",
                "anthropic-messages", "google-generative-ai", "github-copilot",
                "bedrock-converse-stream", "ollama",
            }
            providers = existing.get("models", {}).get("providers", {})
            invalid = [
                name for name, cfg in providers.items()
                if isinstance(cfg, dict) and cfg.get("api") not in VALID_API_TYPES
            ]
            for name in invalid:
                self.log.warn(f"  Removing invalid model provider '{name}' "
                              f"(api: {providers[name].get('api', '<missing>')})")
                del providers[name]
            if invalid and not providers:
                existing.pop("models", None)

        # ── Brave Search API ──
        brave_api_key = self.cfg.get("brave.api_key", "")
        if brave_api_key:
            tools = existing.setdefault("tools", {})
            web = tools.setdefault("web", {})
            web["search"] = {
                "provider": "brave",
                "apiKey": "${BRAVE_API_KEY}",
            }
            self.log.info("  Brave Search API configured")

        # ── Skill whitelist ──
        # Only applied when skills.enable is true in deployer config.
        if self.cfg.get("skills.enable", False):
            allow_bundled = self.cfg.get("skills.allowBundled", [])
            allow_managed = self.cfg.get("skills.allowManaged", [])

            skills_cfg = existing.get("skills", {})

            # Bundled skill restriction: allowBundled=[...] limits which built-in skills load.
            if allow_bundled:
                skills_cfg["allowBundled"] = allow_bundled
            else:
                self.log.warn("  Skill whitelist: allowBundled is empty — all bundled skills will load")

            # Managed/workspace skill restriction: OpenClaw has no native allowlist for these,
            # so we enumerate any currently known managed skills and disable the ones not
            # on the whitelist via entries.<name>.enabled=false in openclaw.json.
            # An empty allowManaged list with enable=true disables ALL managed/workspace skills.
            if allow_managed is not None:
                entries = skills_cfg.get("entries", {})
                # Skills in the whitelist: ensure enabled=true.
                for name in allow_managed:
                    entry = entries.get(name, {})
                    entry["enabled"] = True
                    entries[name] = entry
                # Skills already tracked in entries that are NOT in the whitelist: disable.
                for name in list(entries.keys()):
                    if name not in allow_managed:
                        entries[name]["enabled"] = False
                skills_cfg["entries"] = entries

            existing["skills"] = skills_cfg
            self.log.info(
                f"  Skill whitelist: bundled={allow_bundled or 'all'}, "
                f"managed={allow_managed if allow_managed else 'none allowed'}"
            )
        else:
            self.log.info("  Skill whitelist: disabled (skills.enable=false in deployer config)")

        try:
            config_path.write_text(json.dumps(existing, indent=2), encoding="utf-8")
            self.log.success(f"Config written to {config_path}")
            if api_key and base_url:
                self.log.info(f"  Model: {provider_model}")
                self.log.info(f"  Provider: custom → {api_url}")
                self.log.info(f"  API type: openai-completions")
            else:
                self.log.info("  Model provider not configured — configure later in desktop app")
        except Exception as e:
            self.log.error(f"Config write failed: {e}")
            return False

        # ── Skill catalog (certification metadata for desktop app) ──
        catalog_path = openclaw_dir / "skill_catalog.json"
        try:
            catalog_path.write_text(
                json.dumps(export_catalog_json(), indent=2, ensure_ascii=False),
                encoding="utf-8",
            )
            self.log.success(f"Skill catalog written to {catalog_path}")
        except Exception as e:
            self.log.warn(f"Skill catalog write failed (non-fatal): {e}")

        # ── Managed skill catalog (certification metadata for managed/workspace skills) ──
        managed_catalog_path = openclaw_dir / "managed_skill_catalog.json"
        try:
            managed_catalog_path.write_text(
                json.dumps(export_managed_catalog_json(), indent=2, ensure_ascii=False),
                encoding="utf-8",
            )
            self.log.success(f"Managed skill catalog written to {managed_catalog_path}")
        except Exception as e:
            self.log.warn(f"Managed skill catalog write failed (non-fatal): {e}")

        # ── Deploy bundled managed skills to ~/.openclaw/skills/ ──
        self._deploy_managed_skills(openclaw_dir)

        # ── Skill integrity snapshot (SHA-256 hashes + Ed25519 signature) ──
        # Must run AFTER deploying managed skills so the snapshot includes them.
        self._generate_skill_snapshot(openclaw_dir)

        # ── .env file (secrets) — write API keys ──
        env_path = openclaw_dir / ".env"
        brave_api_key = self.cfg.get("brave.api_key", "")
        env_lines = []
        if api_key:
            env_lines.append(f"OPENCLAW_MODEL_API_KEY={api_key}")
        if brave_api_key:
            env_lines.append(f"BRAVE_API_KEY={brave_api_key}")
        if env_lines:
            try:
                env_path.write_text(
                    "\n".join(env_lines) + "\n",
                    encoding="utf-8",
                )
                self.log.success(f"Environment written to {env_path}")
            except Exception as e:
                self.log.warn(f"Env file write: {e}")

        # Register rollback
        def _rollback_config(cp=str(config_path), ep=str(env_path)):
            for p in (cp, ep):
                try:
                    Path(p).unlink(missing_ok=True)
                except Exception:
                    pass
        self._register_rollback("删除配置文件", _rollback_config)

        return True

    def _generate_skill_snapshot(self, openclaw_dir: Path) -> None:
        """Run the Node.js script to generate skill integrity snapshot."""
        node_exe = self.node_dir / "node.exe"
        if not node_exe.exists():
            self.log.warn("Node.js not found — skipping skill integrity snapshot")
            return

        # Locate the snapshot script (bundled in PyInstaller or in project root)
        import sys as _sys
        if getattr(_sys, 'frozen', False) and hasattr(_sys, '_MEIPASS'):
            script = Path(_sys._MEIPASS) / "scripts" / "generate-skill-snapshot.js"
        else:
            script = Path(__file__).resolve().parent.parent / "scripts" / "generate-skill-snapshot.js"

        if not script.exists():
            self.log.warn(f"Snapshot script not found at {script} — skipping")
            return

        try:
            result = subprocess.run(
                [str(node_exe), str(script), "--state-dir", str(openclaw_dir)],
                capture_output=True, text=True, timeout=60,
            )
            if result.returncode == 0:
                self.log.success("Skill integrity snapshot generated")
                for line in result.stdout.strip().splitlines():
                    self.log.info(f"  {line}")
            else:
                self.log.warn(f"Snapshot generation failed: {result.stderr.strip()}")
        except Exception as e:
            self.log.warn(f"Snapshot generation failed (non-fatal): {e}")

    def run_onboard(self) -> bool:
        """Install gateway scheduled task via openclaw daemon install (elevated)."""
        self.log.step("Installing gateway service…")
        cmd = self._find_openclaw_cmd()
        if not cmd:
            self.log.error("openclaw not found")
            return False

        env = self._get_env()
        api_key = self.cfg.get("model.api_key", "")
        if api_key:
            env["OPENCLAW_MODEL_API_KEY"] = api_key

        # Always elevate — schtasks create requires admin
        # Remove + install are combined into one elevated script to avoid double UAC prompt
        try:
            openclaw_path = cmd[0]
            tmp_script = Path(tempfile.mktemp(suffix=".ps1", prefix="openclaw_gw_"))
            lines = [
                "# Remove existing scheduled task to avoid conflicts",
                "try {",
                "    $existing = Get-ScheduledTask -TaskName 'OpenClaw Gateway' -ErrorAction SilentlyContinue",
                "    if ($existing) {",
                "        Unregister-ScheduledTask -TaskName 'OpenClaw Gateway' -Confirm:$false",
                "    }",
                "} catch {}",
                "",
            ]
            if api_key:
                lines.append(f'$env:OPENCLAW_MODEL_API_KEY = "{api_key}"')
            lines += [
                f'& "{openclaw_path}" daemon install',
                '',
                '# Set scheduled task to run in background (no cmd window)',
                "try {",
                "    $task = Get-ScheduledTask -TaskName 'OpenClaw Gateway' -ErrorAction Stop",
                "    $task.Principal.LogonType = 'S4U'",
                "    $task.Settings.Hidden = $true",
                "    Set-ScheduledTask -InputObject $task | Out-Null",
                "} catch {}",
                'exit 0',
            ]
            tmp_script.write_text("\n".join(lines), encoding="utf-8")

            self.log.info('  请在 UAC 弹窗中点击「是」以授权安装…')
            self._run(
                ["powershell", "-Command",
                 f'Start-Process powershell -Verb RunAs -Wait -WindowStyle Hidden '
                 f'-ArgumentList \'-ExecutionPolicy\', \'Bypass\', \'-File\', \'"{tmp_script}"\''],
                capture_output=True, timeout=90,
            )
            tmp_script.unlink(missing_ok=True)
            self.log.success("Gateway service installed")
            # Register rollback
            def _rollback_gateway_task():
                try:
                    WindowsSetup._run(
                        ["powershell", "-Command",
                         "Start-Process powershell -Verb RunAs -Wait -WindowStyle Hidden "
                         "-ArgumentList '-Command', 'Unregister-ScheduledTask -TaskName ''OpenClaw Gateway'' -Confirm:$false'"],
                        capture_output=True, timeout=30,
                    )
                except Exception:
                    pass
            self._register_rollback("删除网关计划任务", _rollback_gateway_task)
            return True
        except Exception as e:
            self.log.error(f"Gateway install failed: {e}")
            return False

    def _remove_existing_gateway_task(self):
        """Delete existing 'OpenClaw Gateway' scheduled task if present."""
        try:
            r = self._run(
                ["powershell", "-Command",
                 "Get-ScheduledTask -TaskName 'OpenClaw Gateway' -ErrorAction SilentlyContinue"],
                capture_output=True, text=True, timeout=15,
            )
            if not r.stdout.strip():
                return  # task does not exist
        except Exception:
            return

        self.log.info("  Removing existing 'OpenClaw Gateway' scheduled task…")
        try:
            self._run(
                ["powershell", "-Command",
                 "Start-Process powershell -Verb RunAs -Wait -WindowStyle Hidden "
                 "-ArgumentList '-Command', 'Unregister-ScheduledTask -TaskName ''OpenClaw Gateway'' -Confirm:$false'"],
                capture_output=True, timeout=30,
            )
        except Exception:
            pass

    def _fix_gateway_task_background(self):
        """Set the OpenClaw Gateway scheduled task to run in background."""
        try:
            self._run(
                ["powershell", "-Command",
                 "$task = Get-ScheduledTask -TaskName 'OpenClaw Gateway' -ErrorAction Stop; "
                 "$task.Principal.LogonType = 'S4U'; "
                 "$task.Settings.Hidden = $true; "
                 "Set-ScheduledTask -InputObject $task | Out-Null"],
                capture_output=True, timeout=15,
            )
            self.log.info("  Scheduled task set to background mode")
        except Exception:
            pass

    def start_gateway(self) -> bool:
        """Start gateway via daemon stop + daemon start and open dashboard."""
        self.log.step("Starting OpenClaw gateway…")
        cmd = self._find_openclaw_cmd()
        if not cmd:
            self.log.error("openclaw not found")
            return False

        env = self._get_env()
        api_key = self.cfg.get("model.api_key", "")
        if api_key:
            env["OPENCLAW_MODEL_API_KEY"] = api_key

        port = self.cfg.get("gateway.port", 18789)

        # Read token from config
        import json
        config_path = Path.home() / ".openclaw" / "openclaw.json"
        self._gateway_token = ""
        try:
            cfg_data = json.loads(config_path.read_text(encoding="utf-8"))
            self._gateway_token = cfg_data.get("gateway", {}).get("auth", {}).get("token", "")
        except Exception:
            pass

        try:
            # Stop any running gateway first
            try:
                self._run(
                    cmd + ["daemon", "stop"],
                    capture_output=True, timeout=10, env=env,
                )
            except Exception:
                pass

            time.sleep(1)

            # Try daemon start first (works if scheduled task exists)
            # Fall back to direct gateway process if no task installed
            started = False
            r = self._run(
                cmd + ["daemon", "start"],
                capture_output=True, text=True, encoding="utf-8",
                errors="replace", timeout=30, env=env,
            )
            if r.returncode == 0:
                self.log.info("  Gateway started via daemon")
                started = True
            else:
                self.log.info("  daemon start failed, starting gateway directly…")

            # Check if gateway is reachable after daemon start
            if started:
                time.sleep(3)
                try:
                    with socket.create_connection(("127.0.0.1", port), timeout=2):
                        pass  # reachable
                except (ConnectionRefusedError, OSError):
                    started = False
                    self.log.info("  daemon started but gateway not reachable, trying direct start…")

            # Direct start as background process (no scheduled task needed)
            if not started:
                import subprocess as _sp
                gw_proc = _sp.Popen(
                    cmd + ["gateway"],
                    env=env,
                    stdout=_sp.DEVNULL, stderr=_sp.DEVNULL,
                    creationflags=_sp.CREATE_NO_WINDOW | _sp.DETACHED_PROCESS,
                )
                self.log.info(f"  Gateway started directly (pid={gw_proc.pid})")

            dashboard_url = f"http://127.0.0.1:{port}/"
            self._dashboard_url = dashboard_url
            open_url = dashboard_url
            if self._gateway_token:
                open_url = f"{dashboard_url}#token={self._gateway_token}"

            # Wait for gateway to be reachable
            self.log.info("  Waiting for gateway to be ready…")
            ready = False
            for i in range(15):
                try:
                    with socket.create_connection(("127.0.0.1", port), timeout=1):
                        ready = True
                        break
                except (ConnectionRefusedError, OSError):
                    time.sleep(1)

            if ready:
                self.log.success("Gateway is ready!")
                self.log.info(f"  ★ Dashboard: {open_url}")
                import webbrowser
                webbrowser.open(open_url)
            else:
                self.log.warn("Gateway did not become reachable in 15s")
                self.log.info(f"  Try manually: {open_url}")

            # Register rollback
            def _rollback_gateway_stop(c=cmd, e=env):
                try:
                    WindowsSetup._run(c + ["daemon", "stop"], capture_output=True, timeout=10, env=e)
                except Exception:
                    pass
            self._register_rollback("停止网关", _rollback_gateway_stop)

            return ready
        except Exception as e:
            self.log.error(f"Gateway start failed: {e}")
            return False

    # ────────────────────── Desktop Client ──────────────────────

    def _find_local_desktop_zip(self) -> Path | None:
        """Look for a bundled desktop zip in _MEIPASS, next to exe, or project root."""
        import sys
        candidates = []
        # Bundled inside PyInstaller exe (_MEIPASS)
        if getattr(sys, 'frozen', False) and hasattr(sys, '_MEIPASS'):
            candidates.append(Path(sys._MEIPASS) / "microclaw-portable.zip")
        # Next to the exe (distribution scenario)
        if getattr(sys, 'frozen', False):
            candidates.append(Path(sys.executable).parent / "microclaw-portable.zip")
        # Project root (development scenario)
        project_root = Path(__file__).resolve().parent.parent
        candidates.append(project_root / "microclaw-portable.zip")
        candidates.append(project_root / "dist" / "microclaw-portable.zip")
        for p in candidates:
            if p.exists():
                return p
        return None

    def install_desktop_client(self) -> bool:
        """Install MicroClawDesktop (Electron portable).

        Priority: local zip next to exe > network download.
        """
        install_dir = DEFAULT_DESKTOP_DIR

        # If already installed, overwrite with bundled version
        exe_path = install_dir / "MicroClawDesktop.exe"
        if exe_path.exists():
            self.log.info("检测到已有桌面客户端，将覆盖更新…")
            # Kill running MicroClawDesktop.exe to release file locks
            try:
                self._run(
                    ["taskkill", "/F", "/IM", "MicroClawDesktop.exe"],
                    capture_output=True, timeout=10,
                )
                time.sleep(1)
            except Exception:
                pass
            shutil.rmtree(install_dir, ignore_errors=True)

        # 1. Try local bundled zip
        local_zip = self._find_local_desktop_zip()
        if local_zip:
            self.log.step(f"从本地安装桌面客户端 ({local_zip.name})…")
            return self._extract_desktop_zip(local_zip, install_dir)

        # 2. Try network download
        download_url = self.cfg.get("desktop.download_url", "")
        if not download_url:
            self.log.warn("未找到本地桌面客户端包，也未配置下载地址，跳过客户端安装")
            return True  # Non-fatal

        if not download_url.startswith(("https://", "http://")):
            self.log.error(f"Invalid desktop download URL: {download_url!r}")
            return False

        self.log.step("下载 MicroClawDesktop 桌面客户端…")
        try:
            tmp_dir = Path(tempfile.mkdtemp(prefix="microclaw_"))
            zip_path = tmp_dir / "microclaw.zip"
            self._download_with_progress(download_url, zip_path)
            result = self._extract_desktop_zip(zip_path, install_dir)
            shutil.rmtree(tmp_dir, ignore_errors=True)
            return result
        except Exception as e:
            self.log.error(f"桌面客户端下载失败: {e}")
            return False

    def _extract_desktop_zip(self, zip_path: Path, install_dir: Path) -> bool:
        """Extract a desktop client zip to install_dir."""
        if not zipfile.is_zipfile(zip_path):
            self.log.error("文件不是有效的 zip 包")
            return False

        self.log.step("解压桌面客户端…")
        install_dir.mkdir(parents=True, exist_ok=True)

        try:
            with zipfile.ZipFile(zip_path, "r") as zf:
                zf.extractall(install_dir)
        except Exception as e:
            self.log.error(f"解压失败: {e}")
            return False

        exe_path = install_dir / "MicroClawDesktop.exe"

        # electron-builder portable may nest inside a subfolder
        # e.g. "win-unpacked/" — detect and flatten if needed
        subdirs = [d for d in install_dir.iterdir() if d.is_dir()]
        if not exe_path.exists() and len(subdirs) == 1:
            nested_exe = subdirs[0] / "MicroClawDesktop.exe"
            if nested_exe.exists():
                for item in subdirs[0].iterdir():
                    dest = install_dir / item.name
                    if dest.exists():
                        if dest.is_dir():
                            shutil.rmtree(dest)
                        else:
                            dest.unlink()
                    shutil.move(str(item), str(dest))
                subdirs[0].rmdir()

        if exe_path.exists():
            self.log.success(f"桌面客户端安装到 {install_dir}")
            def _rollback_desktop(d=str(install_dir)):
                shutil.rmtree(d, ignore_errors=True)
            self._register_rollback("删除桌面客户端", _rollback_desktop)
            return True

        # Try to find exe with different name
        exes = list(install_dir.glob("*.exe"))
        if exes:
            self.log.success(f"桌面客户端安装到 {install_dir} (exe: {exes[0].name})")
            def _rollback_desktop(d=str(install_dir)):
                shutil.rmtree(d, ignore_errors=True)
            self._register_rollback("删除桌面客户端", _rollback_desktop)
            return True

        self.log.error("解压后未找到可执行文件")
        shutil.rmtree(install_dir, ignore_errors=True)
        return False

    def _find_desktop_exe(self) -> Path | None:
        """Find the desktop client exe."""
        install_dir = DEFAULT_DESKTOP_DIR
        # Primary name
        exe = install_dir / "MicroClawDesktop.exe"
        if exe.exists():
            return exe
        # Fallback: any exe in the directory
        exes = list(install_dir.glob("*.exe"))
        return exes[0] if exes else None

    # ── Permissions Manager ────────────────────────────────────────────

    def _find_local_permissions_zip(self) -> Path | None:
        """Locate the permissions-manager portable zip."""
        import sys
        candidates: list[Path] = []
        if getattr(sys, 'frozen', False) and hasattr(sys, '_MEIPASS'):
            candidates.append(Path(sys._MEIPASS) / "permissions-manager-portable.zip")
        if getattr(sys, 'frozen', False):
            candidates.append(Path(sys.executable).parent / "permissions-manager-portable.zip")
        project_root = Path(__file__).resolve().parent.parent
        candidates.append(project_root / "permissions-manager-portable.zip")
        candidates.append(project_root / "dist" / "permissions-manager-portable.zip")
        for p in candidates:
            if p.exists():
                return p
        return None

    def install_permissions_manager(self) -> bool:
        """Install MicroClaw Permissions Manager (Electron portable)."""
        install_dir = DEFAULT_PERMISSIONS_DIR

        exe_path = install_dir / "MicroClawPermissions.exe"
        if exe_path.exists():
            self.log.info("检测到已有权限管理工具，将覆盖更新…")
            try:
                self._run(
                    ["taskkill", "/F", "/IM", "MicroClawPermissions.exe"],
                    capture_output=True, timeout=10,
                )
                time.sleep(1)
            except Exception:
                pass
            shutil.rmtree(install_dir, ignore_errors=True)

        local_zip = self._find_local_permissions_zip()
        if local_zip:
            self.log.step(f"从本地安装权限管理工具 ({local_zip.name})…")
            return self._extract_permissions_zip(local_zip, install_dir)

        self.log.warn("未找到权限管理工具安装包，跳过安装")
        return True  # Non-fatal

    def _extract_permissions_zip(self, zip_path: Path, install_dir: Path) -> bool:
        """Extract permissions manager zip to install_dir."""
        if not zipfile.is_zipfile(zip_path):
            self.log.error("文件不是有效的 zip 包")
            return False

        self.log.step("解压权限管理工具…")
        install_dir.mkdir(parents=True, exist_ok=True)

        try:
            with zipfile.ZipFile(zip_path, "r") as zf:
                zf.extractall(install_dir)
        except Exception as e:
            self.log.error(f"解压失败: {e}")
            return False

        exe_path = install_dir / "MicroClawPermissions.exe"

        # electron-builder portable may nest inside a subfolder
        subdirs = [d for d in install_dir.iterdir() if d.is_dir()]
        if not exe_path.exists() and len(subdirs) == 1:
            nested_exe = subdirs[0] / "MicroClawPermissions.exe"
            if nested_exe.exists():
                for item in subdirs[0].iterdir():
                    dest = install_dir / item.name
                    if dest.exists():
                        if dest.is_dir():
                            shutil.rmtree(dest)
                        else:
                            dest.unlink()
                    shutil.move(str(item), str(dest))
                subdirs[0].rmdir()

        if exe_path.exists():
            self.log.success(f"权限管理工具安装到 {install_dir}")
            def _rollback(d=str(install_dir)):
                shutil.rmtree(d, ignore_errors=True)
            self._register_rollback("删除权限管理工具", _rollback)
            return True

        exes = list(install_dir.glob("*.exe"))
        if exes:
            self.log.success(f"权限管理工具安装到 {install_dir} (exe: {exes[0].name})")
            def _rollback(d=str(install_dir)):
                shutil.rmtree(d, ignore_errors=True)
            self._register_rollback("删除权限管理工具", _rollback)
            return True

        self.log.error("解压后未找到可执行文件")
        shutil.rmtree(install_dir, ignore_errors=True)
        return False

    def _find_permissions_exe(self) -> Path | None:
        """Find the permissions manager exe."""
        install_dir = DEFAULT_PERMISSIONS_DIR
        exe = install_dir / "MicroClawPermissions.exe"
        if exe.exists():
            return exe
        exes = list(install_dir.glob("*.exe"))
        return exes[0] if exes else None

    # ────────────────────── Weixin Plugin ──────────────────────

    def _find_bundled_weixin_plugin(self) -> Path | None:
        """Find the bundled openclaw-weixin plugin directory."""
        import sys
        candidates = []
        # Bundled inside PyInstaller exe (_MEIPASS)
        if getattr(sys, 'frozen', False) and hasattr(sys, '_MEIPASS'):
            candidates.append(Path(sys._MEIPASS) / "plugins" / "openclaw-weixin")
        # Next to the exe (distribution scenario)
        if getattr(sys, 'frozen', False):
            candidates.append(Path(sys.executable).parent / "plugins" / "openclaw-weixin")
        # Project root (development scenario)
        project_root = Path(__file__).resolve().parent.parent
        candidates.append(project_root / "plugins" / "openclaw-weixin")
        for p in candidates:
            if p.is_dir() and (p / "package.json").exists():
                return p
        return None

    def _enable_weixin_in_config(self):
        """Enable openclaw-weixin plugin in openclaw.json after installation.

        Also fixes the ``sourcePath`` recorded by ``openclaw plugins install``:
        the original value points to a PyInstaller temp directory that is
        deleted after the installer exits.  We rewrite it to match the
        permanent ``installPath`` so the gateway can resolve the plugin on
        any machine.
        """
        import json
        config_path = Path.home() / ".openclaw" / "openclaw.json"
        try:
            config = json.loads(config_path.read_text(encoding="utf-8")) if config_path.exists() else {}
            plugins = config.setdefault("plugins", {})
            entries = plugins.setdefault("entries", {})
            entries.setdefault("openclaw-weixin", {})["enabled"] = True

            # Fix sourcePath → installPath so it survives across machines
            installs = plugins.get("installs", {})
            wx_install = installs.get("openclaw-weixin")
            if isinstance(wx_install, dict):
                install_path = wx_install.get("installPath", "")
                if install_path:
                    wx_install["source"] = "path"
                    wx_install["sourcePath"] = install_path
                    self.log.info(f"  已将 sourcePath 修正为 {install_path}")

            config_path.write_text(json.dumps(config, indent=2), encoding="utf-8")
            self.log.info("  已在配置中启用插件")
        except Exception as e:
            self.log.warn(f"  无法在配置中启用插件: {e}")

    def install_weixin_plugin(self) -> bool:
        """Install the openclaw-weixin plugin via 'openclaw plugins install'."""
        self.log.step("正在安装插件…")

        plugin_dir = self._find_bundled_weixin_plugin()
        if not plugin_dir:
            self.log.error("未找到插件安装包")
            return False

        openclaw_cmd = self._find_openclaw_cmd()
        if not openclaw_cmd:
            self.log.error("未找到 openclaw 命令，无法安装插件")
            return False

        env = self._get_env()
        # Enable V8 compile cache so the openclaw CLI cold-start is fast
        state_dir = Path.home() / ".openclaw"
        cache_dir = state_dir / "compile-cache"
        cache_dir.mkdir(parents=True, exist_ok=True)
        env["NODE_COMPILE_CACHE"] = str(cache_dir)
        env["OPENCLAW_STATE_DIR"] = str(state_dir)
        try:
            proc = subprocess.Popen(
                openclaw_cmd + ["plugins", "install", str(plugin_dir)],
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, encoding="utf-8", errors="replace",
                bufsize=1,
                env=env, creationflags=_CREATE_NO_WINDOW,
            )
            for line in proc.stdout:
                stripped = line.rstrip()
                if stripped:
                    self.log.info(f"  plugin: {stripped}")
            proc.wait(timeout=120)

            if proc.returncode == 0:
                self.log.success("插件安装成功")
                # Enable the plugin in openclaw.json
                self._enable_weixin_in_config()
                return True
            else:
                self.log.error(f"插件安装失败 (exit {proc.returncode})")
                return False
        except subprocess.TimeoutExpired:
            self.log.error("插件安装超时")
            return False
        except Exception as e:
            self.log.error(f"插件安装失败: {e}")
            return False

    def create_permissions_shortcut(self) -> bool:
        """Create a desktop shortcut for the Permissions Manager.

        This shortcut always launches directly (outside sandbox).
        """
        self.log.step("Creating permissions manager shortcut…")

        desktop = self._get_desktop_path()
        perm_exe = self._find_permissions_exe()

        if not perm_exe:
            self.log.info("权限管理工具未安装，跳过快捷方式创建")
            return True

        return self._create_permissions_lnk(desktop, perm_exe)

    def _create_permissions_lnk(self, desktop: Path, target_exe: Path) -> bool:
        """Create a .lnk shortcut for the permissions manager."""
        shortcut_path = desktop / "MicroClaw Permissions.lnk"

        try:
            # Use the exe's own embedded icon (shield) instead of main app icon
            ico_arg = f'$s.IconLocation = "{target_exe},0";'

            ps_script = (
                f'$ws = New-Object -ComObject WScript.Shell;'
                f'$s = $ws.CreateShortcut("{shortcut_path}");'
                f'$s.TargetPath = "{target_exe}";'
                f'$s.WorkingDirectory = "{target_exe.parent}";'
                f'$s.Description = "MicroClaw Permissions Manager";'
                f'{ico_arg}'
                f'$s.Save()'
            )
            import base64
            encoded = base64.b64encode(
                ps_script.encode("utf-16-le")
            ).decode("ascii")
            self._run(
                ["powershell", "-NoProfile", "-EncodedCommand", encoded],
                capture_output=True, timeout=15,
            )

            if shortcut_path.exists():
                self.log.success(f"Permissions shortcut created: {shortcut_path}")
                def _rollback(p=str(shortcut_path)):
                    try:
                        Path(p).unlink(missing_ok=True)
                    except Exception:
                        pass
                self._register_rollback("删除权限管理快捷方式", _rollback)
                return True

            self.log.warn("快捷方式创建失败")
            return True  # Non-fatal
        except Exception as e:
            self.log.warn(f"快捷方式创建失败: {e}")
            return True  # Non-fatal

    def create_desktop_shortcut(self) -> bool:
        """Create a desktop shortcut for the MicroClawDesktop client.

        If Sandboxie is installed and enabled, the shortcut launches
        MicroClaw inside the sandbox automatically.
        Otherwise, creates a direct shortcut to the Electron app.
        """
        self.log.step("Creating desktop shortcut…")

        desktop = self._get_desktop_path()
        desktop_exe = self._find_desktop_exe()

        if desktop_exe and self.sandboxie_enabled and self.is_sandboxie_installed():
            ok = self._create_sandboxed_lnk_shortcut(desktop, desktop_exe)
        elif desktop_exe:
            ok = self._create_lnk_shortcut(desktop, desktop_exe)
        else:
            self.log.info("桌面客户端未安装，创建浏览器快捷方式作为备选")
            ok = self._create_url_shortcut(desktop)

        # Also create uninstall shortcut
        self._create_uninstall_shortcut(desktop)
        return ok

    def _create_uninstall_shortcut(self, desktop: Path) -> bool:
        """Copy installer to ~/.openclaw/ and create an uninstall shortcut on desktop."""
        import sys
        shortcut_path = desktop / "Uninstall MicroClaw.lnk"

        # Copy installer exe to a persistent location
        openclaw_dir = Path.home() / ".openclaw"
        openclaw_dir.mkdir(parents=True, exist_ok=True)
        installer_dest = openclaw_dir / "MicroClawInstaller.exe"

        if getattr(sys, 'frozen', False):
            src = Path(sys.executable)
            if src.exists() and src != installer_dest:
                try:
                    shutil.copy2(src, installer_dest)
                    self.log.info(f"安装程序已复制到 {installer_dest}")
                except Exception as e:
                    self.log.warn(f"无法复制安装程序: {e}")
                    return False
        elif not installer_dest.exists():
            self.log.info("非打包模式，跳过卸载快捷方式创建")
            return True

        try:
            ico_path = self._resolve_uninstall_icon()
            ico_arg = ""
            if ico_path:
                ico_arg = f'$s.IconLocation = "{ico_path},0";'

            # Use single-quoted paths in PowerShell to avoid interpolation issues,
            # then cast to [string] for CreateShortcut which expects a string argument.
            ps_script = (
                f"$ws = New-Object -ComObject WScript.Shell;"
                f"$s = $ws.CreateShortcut([string]'{shortcut_path}');"
                f"$s.TargetPath = [string]'{installer_dest}';"
                f'$s.Arguments = "--uninstall";'
                f"$s.WorkingDirectory = [string]'{installer_dest.parent}';"
                f"$s.Description = 'Uninstall MicroClaw';"
                f"{ico_arg}"
                f"$s.Save()"
            )
            import base64
            encoded = base64.b64encode(
                ps_script.encode("utf-16-le")
            ).decode("ascii")
            r = self._run(
                ["powershell", "-NoProfile", "-EncodedCommand", encoded],
                capture_output=True, text=True, encoding="utf-8", errors="replace",
                timeout=15,
            )

            if shortcut_path.exists():
                self.log.success(f"卸载快捷方式已创建: {shortcut_path}")
                return True

            self.log.warn(f"卸载快捷方式创建失败 (stdout={r.stdout.strip()}, stderr={r.stderr.strip()}, rc={r.returncode})")
            return False
        except Exception as e:
            self.log.warn(f"创建卸载快捷方式异常: {e}")
            return False

    def _get_desktop_path(self) -> Path:
        """Resolve the user's Desktop folder path."""
        desktop = Path.home() / "Desktop"
        if not desktop.exists():
            try:
                import winreg
                key = winreg.OpenKey(
                    winreg.HKEY_CURRENT_USER,
                    r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders",
                )
                desktop_val, _ = winreg.QueryValueEx(key, "Desktop")
                winreg.CloseKey(key)
                desktop = Path(os.path.expandvars(desktop_val))
            except Exception:
                pass
        return desktop

    def _create_lnk_shortcut(self, desktop: Path, target_exe: Path) -> bool:
        """Create a proper .lnk shortcut to the Electron app via PowerShell."""
        shortcut_path = desktop / "MicroClawDesktop.lnk"
        # Remove stale .url shortcut if exists
        stale_url = desktop / "OpenClaw.url"
        stale_url.unlink(missing_ok=True)
        stale_lnk = desktop / "OpenClaw.lnk"
        stale_lnk.unlink(missing_ok=True)

        try:
            # Find icon
            ico_path = self._resolve_icon()
            ico_arg = ""
            if ico_path:
                ico_arg = f'$s.IconLocation = "{ico_path},0";'

            ps_script = (
                f'$ws = New-Object -ComObject WScript.Shell;'
                f'$s = $ws.CreateShortcut("{shortcut_path}");'
                f'$s.TargetPath = "{target_exe}";'
                f'$s.WorkingDirectory = "{target_exe.parent}";'
                f'$s.Description = "MicroClawDesktop";'
                f'{ico_arg}'
                f'$s.Save()'
            )
            # Use -EncodedCommand to avoid encoding/escaping issues with
            # non-ASCII characters (e.g. Chinese Desktop folder names) and
            # spaces in paths.
            import base64
            encoded = base64.b64encode(
                ps_script.encode("utf-16-le")
            ).decode("ascii")
            self._run(
                ["powershell", "-NoProfile", "-EncodedCommand", encoded],
                capture_output=True, timeout=15,
            )

            if shortcut_path.exists():
                self.log.success(f"Desktop shortcut created: {shortcut_path}")
                def _rollback_shortcut(p=str(shortcut_path)):
                    try:
                        Path(p).unlink(missing_ok=True)
                    except Exception:
                        pass
                self._register_rollback("删除桌面快捷方式", _rollback_shortcut)
                return True

            self.log.warn("PowerShell shortcut creation returned but .lnk not found")
            return self._create_url_shortcut(desktop)

        except Exception as e:
            self.log.warn(f"LNK shortcut failed ({e}), falling back to URL shortcut")
            return self._create_url_shortcut(desktop)

    def _create_url_shortcut(self, desktop: Path) -> bool:
        """Fallback: create a .url shortcut to the gateway dashboard."""
        port = self.cfg.get("gateway.port", 18789)

        import json
        config_path = Path.home() / ".openclaw" / "openclaw.json"
        token = ""
        try:
            cfg_data = json.loads(config_path.read_text(encoding="utf-8"))
            token = cfg_data.get("gateway", {}).get("auth", {}).get("token", "")
        except Exception:
            pass

        url = f"http://127.0.0.1:{port}/"
        if token:
            url += f"#token={token}"

        shortcut_path = desktop / "MicroClawDesktop.url"
        try:
            content = f"[InternetShortcut]\nURL={url}\nIconIndex=0\n"
            ico_path = self._resolve_icon()
            if ico_path:
                content = f"[InternetShortcut]\nURL={url}\nIconFile={ico_path}\nIconIndex=0\n"
            shortcut_path.write_text(content, encoding="utf-8")
            self.log.success(f"Desktop shortcut created: {shortcut_path}")
            def _rollback_shortcut(p=str(shortcut_path)):
                try:
                    Path(p).unlink(missing_ok=True)
                except Exception:
                    pass
            self._register_rollback("删除桌面快捷方式", _rollback_shortcut)
            return True
        except Exception as e:
            self.log.warn(f"Could not create desktop shortcut: {e}")
            return True  # Non-fatal

    # ────────────────────── Sandboxie ──────────────────────

    @staticmethod
    def is_sandboxie_installed() -> bool:
        """Check if Sandboxie-Plus is already installed."""
        program_files = os.environ.get("ProgramFiles", r"C:\Program Files")
        return Path(program_files, "Sandboxie-Plus", "SandMan.exe").exists()

    def install_sandboxie(self) -> bool:
        """Install Sandboxie-Plus silently from the bundled installer."""
        if self.is_sandboxie_installed():
            self.log.info("Sandboxie-Plus 已安装，跳过")
            return True

        installer_path = self._find_bundled_sandboxie()
        if not installer_path:
            self.log.error("未找到 Sandboxie-Plus 安装包")
            return False

        self.log.step("正在安装 Sandboxie-Plus…")
        try:
            # Sandboxie-Plus uses Inno Setup / standard installer conventions
            # Try /VERYSILENT first (Inno Setup), fall back to /S (NSIS)
            result = subprocess.run(
                [str(installer_path), "/VERYSILENT", "/SUPPRESSMSGBOXES",
                 "/NORESTART", "/SP-"],
                capture_output=True, text=True, timeout=120,
                creationflags=_CREATE_NO_WINDOW,
            )
            if result.returncode != 0:
                self.log.warn(f"Sandboxie 安装返回代码 {result.returncode}，尝试备用参数…")
                result = subprocess.run(
                    [str(installer_path), "/S"],
                    capture_output=True, text=True, timeout=120,
                    creationflags=_CREATE_NO_WINDOW,
                )

            if self.is_sandboxie_installed():
                self.log.success("Sandboxie-Plus 安装成功")
                return True
            else:
                self.log.error("Sandboxie-Plus 安装后未检测到，可能需要手动安装")
                return False
        except subprocess.TimeoutExpired:
            self.log.error("Sandboxie-Plus 安装超时")
            return False
        except Exception as e:
            self.log.error(f"Sandboxie-Plus 安装失败: {e}")
            return False

    def configure_sandboxie_for_microclaw(self) -> bool:
        """Create a Sandboxie sandbox configured for MicroClaw."""
        if not self.is_sandboxie_installed():
            self.log.warn("Sandboxie 未安装，跳过沙箱配置")
            return True

        self.log.step("为 MicroClaw 配置 Sandboxie 沙箱…")
        self._disable_sandman_notifications()

        # Check if sandbox already exists
        ini_path = Path(r"C:\Windows\Sandboxie.ini")
        if ini_path.exists():
            try:
                # Sandboxie.ini is UTF-16 LE with BOM
                raw = ini_path.read_bytes()
                if raw[:2] == b'\xff\xfe':
                    content = raw[2:].decode("utf-16-le")
                else:
                    content = raw.decode("utf-16-le")
                if "[MicroClaw]" in content:
                    self.log.info("沙箱 'MicroClaw' 已存在，跳过配置")
                    return True
            except Exception:
                pass

        # Use SbieIni.exe to safely modify config through SbieSvc service
        # This avoids file locking issues with direct file writes
        program_files = os.environ.get("ProgramFiles", r"C:\Program Files")
        sbie_ini_exe = Path(program_files, "Sandboxie-Plus", "SbieIni.exe")

        if sbie_ini_exe.exists():
            result = self._configure_sandbox_via_sbie_ini(sbie_ini_exe)
        else:
            # Fallback: try direct file write
            result = self._configure_sandbox_direct(ini_path)

        return result

    def _disable_sandman_notifications(self) -> None:
        """Set ShowNotifications=false in Sandboxie-Plus.ini to suppress popups."""
        ini_candidates = [
            Path(os.environ.get("ProgramFiles", r"C:\Program Files"),
                 "Sandboxie-Plus", "PlusData", "Sandboxie-Plus.ini"),
            Path(os.environ.get("LOCALAPPDATA", ""),
                 "Xanasoft", "Sandboxie-Plus", "Sandboxie-Plus.ini"),
        ]
        ini_path = None
        for p in ini_candidates:
            if p.exists():
                ini_path = p
                break
        if ini_path is None:
            return

        try:
            lines = ini_path.read_text(encoding="utf-8").splitlines()
        except Exception:
            return

        # Check if already set
        in_options = False
        for line in lines:
            stripped = line.strip()
            if stripped.lower().startswith("["):
                in_options = stripped.lower() == "[options]"
            elif in_options and stripped.lower().startswith("shownotifications="):
                if stripped.lower() == "shownotifications=false":
                    return  # already disabled
                # Replace true with false
                break

        new_lines = []
        in_options = False
        replaced = False
        for line in lines:
            stripped = line.strip()
            if stripped.lower().startswith("["):
                in_options = stripped.lower() == "[options]"
            if in_options and stripped.lower().startswith("shownotifications=") and not replaced:
                new_lines.append("ShowNotifications=false")
                replaced = True
            else:
                new_lines.append(line)

        if not replaced:
            # Key not found — insert under [Options] section
            final = []
            inserted = False
            for line in new_lines:
                final.append(line)
                if not inserted and line.strip().lower() == "[options]":
                    final.append("ShowNotifications=false")
                    inserted = True
            if not inserted:
                # No [Options] section — append one
                final.append("[Options]")
                final.append("ShowNotifications=false")
            new_lines = final

        try:
            ini_path.write_text("\n".join(new_lines) + "\n", encoding="utf-8")
            self.log.info("已禁用 Sandboxie-Plus 弹窗通知")
        except Exception:
            pass

    def _run_sbie_ini(self, sbie_ini_exe: Path, *args: str) -> bool:
        """Run a single SbieIni.exe command."""
        try:
            r = subprocess.run(
                [str(sbie_ini_exe)] + list(args),
                capture_output=True, text=True, timeout=10,
                creationflags=_CREATE_NO_WINDOW,
            )
            return r.returncode == 0
        except Exception:
            return False

    def _configure_sandbox_via_sbie_ini(self, sbie_ini_exe: Path) -> bool:
        """Configure sandbox using SbieIni.exe (communicates with SbieSvc)."""
        box = "MicroClaw"
        settings = [
            ("set", box, "Enabled", "y"),
            ("set", box, "BlockNetworkFiles", "y"),
            ("set", box, "ConfigLevel", "10"),
            ("set", box, "BorderColor", "#02f6f6,ttl"),
            ("append", box, "Template", "AutoRecoverIgnore"),
            ("append", box, "Template", "LingerPrograms"),
            ("set", box, "UseFileDeleteV2", "y"),
            ("set", box, "UseRegDeleteV2", "y"),
        ]

        all_ok = True
        for cmd, section, key, val in settings:
            if not self._run_sbie_ini(sbie_ini_exe, cmd, section, key, val):
                self.log.warn(f"SbieIni {cmd} {section}/{key} 失败")
                all_ok = False

        if all_ok:
            self.log.success("已通过 SbieIni.exe 创建沙箱 'MicroClaw'")
        else:
            self.log.warn("部分沙箱配置失败，但不影响基本功能")
        return True  # Non-fatal even if partial

    def _configure_sandbox_direct(self, ini_path: Path) -> bool:
        """Fallback: write sandbox config directly to Sandboxie.ini (UTF-16 LE)."""
        sandbox_config = "\n[MicroClaw]\nEnabled=y\nBlockNetworkFiles=y\nBorderColor=#02f6f6,ttl\nTemplate=AutoRecoverIgnore\nTemplate=LingerPrograms\nConfigLevel=10\nUseFileDeleteV2=y\nUseRegDeleteV2=y\n"
        try:
            if ini_path.exists():
                raw = ini_path.read_bytes()
                if raw[:2] == b'\xff\xfe':
                    content = raw[2:].decode("utf-16-le")
                else:
                    content = raw.decode("utf-16-le")
                content = content.rstrip() + "\n" + sandbox_config.strip() + "\n"
            else:
                content = sandbox_config.strip() + "\n"
            # Write with UTF-16 LE BOM
            bom = b'\xff\xfe'
            body = content.encode("utf-16-le")
            ini_path.write_bytes(bom + body)
            self.log.success("已直接写入沙箱配置")
            return True
        except PermissionError:
            self.log.warn("无法写入 Sandboxie 配置文件（权限不足）")
            return self._create_sandbox_via_start()
        except Exception as e:
            self.log.warn(f"沙箱配置失败: {e}")
            return True

    def _create_sandbox_via_start(self) -> bool:
        """Create sandbox by running Start.exe which auto-creates the box."""
        program_files = os.environ.get("ProgramFiles", r"C:\Program Files")
        start_exe = Path(program_files, "Sandboxie-Plus", "Start.exe")
        if not start_exe.exists():
            return True
        try:
            # /box:MicroClaw /hide_window /silent — creates the sandbox entry if it doesn't exist
            subprocess.run(
                [str(start_exe), "/box:MicroClaw", "/silent", "cmd.exe", "/C", "exit"],
                capture_output=True, timeout=15,
                creationflags=_CREATE_NO_WINDOW,
            )
            self.log.info("已通过 Start.exe 初始化沙箱")
            return True
        except Exception:
            return True  # Non-fatal

    def _find_bundled_sandboxie(self) -> Path | None:
        """Find the Sandboxie installer bundled with this installer."""
        import sys
        candidates = []
        if getattr(sys, 'frozen', False):
            candidates.append(Path(sys._MEIPASS) / "Sandboxie-Plus-x64-v1.17.2.exe")
            candidates.append(Path(sys.executable).parent / "Sandboxie-Plus-x64-v1.17.2.exe")
        # Development: look in Downloads
        candidates.append(Path.home() / "Downloads" / "Sandboxie-Plus-x64-v1.17.2.exe")
        # Also search for any Sandboxie installer
        candidates.append(Path(__file__).parent.parent / "Sandboxie-Plus-x64-v1.17.2.exe")

        for p in candidates:
            if p.exists():
                return p
        return None

    def _create_sandboxed_lnk_shortcut(self, desktop: Path, desktop_exe: Path) -> bool:
        """Create the main desktop shortcut that launches MicroClaw via Sandboxie."""
        program_files = os.environ.get("ProgramFiles", r"C:\Program Files")
        start_exe = Path(program_files, "Sandboxie-Plus", "Start.exe")
        if not start_exe.exists():
            self.log.warn("Sandboxie Start.exe 未找到，创建普通快捷方式")
            return self._create_lnk_shortcut(desktop, desktop_exe)

        shortcut_path = desktop / "MicroClawDesktop.lnk"
        # Clean stale shortcuts
        for stale in ("OpenClaw.url", "OpenClaw.lnk", "MicroClaw (Sandboxed).lnk"):
            (desktop / stale).unlink(missing_ok=True)

        try:
            ico_path = self._resolve_icon()

            # Launch via: Start.exe /box:MicroClaw "path\to\MicroClawDesktop.exe"
            args_val = f'/box:MicroClaw "{desktop_exe}"'

            ps_script = (
                f"$ws = New-Object -ComObject WScript.Shell;"
                f"$s = $ws.CreateShortcut('{shortcut_path}');"
                f"$s.TargetPath = '{start_exe}';"
                f"$s.Arguments = '{args_val}';"
                f"$s.WorkingDirectory = '{desktop_exe.parent}';"
                f"$s.Description = 'MicroClaw (Sandboxie)';"
            )
            if ico_path:
                ps_script += f"$s.IconLocation = '{ico_path},0';"
            ps_script += "$s.Save()"

            import base64
            encoded = base64.b64encode(
                ps_script.encode("utf-16-le")
            ).decode("ascii")
            self._run(
                ["powershell", "-NoProfile", "-EncodedCommand", encoded],
                capture_output=True, timeout=15,
            )

            if shortcut_path.exists():
                self.log.success(f"沙箱快捷方式已创建: {shortcut_path}")
                def _rollback_shortcut(p=str(shortcut_path)):
                    try:
                        Path(p).unlink(missing_ok=True)
                    except Exception:
                        pass
                self._register_rollback("删除桌面快捷方式", _rollback_shortcut)
                return True

            self.log.warn("沙箱快捷方式创建失败，回退至普通快捷方式")
            return self._create_lnk_shortcut(desktop, desktop_exe)
        except Exception as e:
            self.log.warn(f"沙箱快捷方式创建失败 ({e})，回退至普通快捷方式")
            return self._create_lnk_shortcut(desktop, desktop_exe)

    # ────────────────────── Uninstall ──────────────────────

    def _uninstall_sandboxie(self) -> None:
        """Silently uninstall Sandboxie-Plus and clean up its config/sandboxes."""
        if not self.is_sandboxie_installed():
            self.log.info("  Sandboxie-Plus 未安装，跳过")
            return

        self.log.step("正在卸载 Sandboxie-Plus…")

        # Stop Sandboxie service and UI before uninstall
        for proc_name in ("SandMan.exe", "SbieSvc.exe", "Start.exe"):
            try:
                self._run(
                    ["taskkill", "/F", "/IM", proc_name],
                    capture_output=True, timeout=10,
                )
            except Exception:
                pass

        program_files = os.environ.get("ProgramFiles", r"C:\Program Files")
        sandboxie_dir = Path(program_files, "Sandboxie-Plus")
        uninstaller = sandboxie_dir / "unins000.exe"

        if uninstaller.exists():
            try:
                # Inno Setup silent uninstall — /VERYSILENT skips all UI
                result = self._run(
                    [str(uninstaller), "/VERYSILENT", "/SUPPRESSMSGBOXES",
                     "/NORESTART"],
                    capture_output=True, text=True, timeout=120,
                )
                if result.returncode == 0:
                    self.log.success("Sandboxie-Plus 卸载程序已执行")
                else:
                    self.log.warn(f"Sandboxie 卸载返回代码 {result.returncode}")
            except subprocess.TimeoutExpired:
                self.log.warn("Sandboxie 卸载超时")
            except Exception as e:
                self.log.warn(f"Sandboxie 卸载失败: {e}")
            # Wait for uninstaller to finish cleaning up
            time.sleep(2)
        else:
            self.log.warn("未找到 Sandboxie 卸载程序 (unins000.exe)")

        # Clean up Sandboxie configuration file
        ini_path = Path(r"C:\Windows\Sandboxie.ini")
        if ini_path.exists():
            try:
                ini_path.unlink()
                self.log.info("  已删除 Sandboxie.ini")
            except Exception as e:
                self.log.warn(f"  无法删除 Sandboxie.ini: {e}")

        # Clean up Sandboxie-Plus user config
        plus_ini_dirs = [
            Path(program_files, "Sandboxie-Plus", "PlusData"),
            Path(os.environ.get("LOCALAPPDATA", ""),
                 "Xanasoft", "Sandboxie-Plus"),
        ]
        for d in plus_ini_dirs:
            if d.exists():
                shutil.rmtree(d, ignore_errors=True)
                self.log.info(f"  已删除 {d}")

        # Remove sandbox folders (default location)
        sandbox_dir = Path(r"C:\Sandbox")
        if sandbox_dir.exists():
            shutil.rmtree(sandbox_dir, ignore_errors=True)
            self.log.info("  已删除 C:\\Sandbox")

        # Remove residual Sandboxie-Plus directory if still present
        if sandboxie_dir.exists():
            shutil.rmtree(sandboxie_dir, ignore_errors=True)
            self.log.info(f"  已删除 {sandboxie_dir}")

    def _uninstall_stop_daemon(self) -> None:
        """Stop the openclaw daemon (scheduled task)."""
        self.log.step("停止守护进程…")

        # Fast path: check if the scheduled task even exists before invoking
        # the slow openclaw CLI (which takes 20-80s to cold-start via Node.js).
        try:
            r = self._run(
                ["schtasks", "/Query", "/TN", "OpenClaw Gateway"],
                capture_output=True, text=True, timeout=10,
            )
            if r.returncode != 0:
                self.log.info("  守护进程未安装，跳过")
                return
        except Exception:
            self.log.info("  守护进程未安装，跳过")
            return

        # Task exists — stop and unregister it directly via schtasks
        try:
            self._run(
                ["schtasks", "/End", "/TN", "OpenClaw Gateway"],
                capture_output=True, timeout=10,
            )
            self.log.info("  已停止守护进程任务")
        except Exception:
            pass
        try:
            self._run(
                ["schtasks", "/Delete", "/TN", "OpenClaw Gateway", "/F"],
                capture_output=True, timeout=10,
            )
            self.log.info("  已删除守护进程任务")
        except Exception:
            pass

    @staticmethod
    def _clean_gateway_lock_files(log=None) -> int:
        """Remove stale gateway lock files from %LOCALAPPDATA%/Temp/openclaw/.

        OpenClaw stores gateway locks at:
          <LOCALAPPDATA>/Temp/openclaw/gateway.<hash>.lock
        These locks persist after a force-kill and block the next gateway start.
        Returns the number of lock files removed.
        """
        import glob
        lock_dir = Path(os.environ.get("LOCALAPPDATA", "")) / "Temp" / "openclaw"
        removed = 0
        for lock_file in glob.glob(str(lock_dir / "gateway.*.lock")):
            try:
                Path(lock_file).unlink()
                removed += 1
                if log:
                    log.info(f"  已删除锁文件 {Path(lock_file).name}")
            except Exception:
                pass
        return removed

    def _uninstall_stop_gateway(self) -> None:
        """Stop the openclaw gateway process."""
        self.log.step("停止网关服务…")
        # Kill node.exe processes running the gateway directly — much faster
        # than invoking `openclaw gateway stop` which cold-starts Node.js CLI.
        try:
            r = self._run(
                ["taskkill", "/F", "/IM", "node.exe", "/T"],
                capture_output=True, text=True, timeout=10,
            )
            if r.returncode == 0:
                self.log.info("  已终止 node.exe 进程")
                time.sleep(2)
            else:
                self.log.info("  node.exe 未运行")
        except Exception:
            self.log.info("  node.exe 未运行")
        # Always clean stale lock files (they survive force-kill)
        self._clean_gateway_lock_files(self.log)

    def _uninstall_kill_desktop(self) -> None:
        """Kill desktop client and permissions manager processes."""
        self.log.step("关闭桌面客户端…")
        for exe in ("MicroClawDesktop.exe", "OpenClaw.exe", "MicroClawPermissions.exe"):
            try:
                r = self._run(["taskkill", "/F", "/IM", exe],
                              capture_output=True, text=True, timeout=10)
                if r.returncode == 0:
                    self.log.info(f"  已终止 {exe}")
                else:
                    self.log.info(f"  {exe} 未运行")
            except Exception:
                self.log.info(f"  {exe} 未运行")
        time.sleep(1)

    def _uninstall_openclaw(self) -> None:
        """Skip the slow openclaw CLI uninstall.

        The openclaw CLI cold-starts Node.js (20-80s) and then runs
        uninstall logic that is fully covered by the direct cleanup
        steps that follow (_uninstall_clean_node, _uninstall_clean_config,
        etc.).  Skipping this avoids a 120s timeout on slow machines.
        """
        self.log.info("  跳过 openclaw CLI 卸载（后续步骤直接清理文件）")

    def _uninstall_npx_fallback(self, env: dict) -> None:
        """Fallback uninstall via npx — no longer used (kept for API compat)."""
        pass

    def _uninstall_npm(self) -> None:
        """Uninstall openclaw from system-level npm global (if any).

        The managed .openclaw-node is deleted entirely by _uninstall_clean_node,
        but a system Node.js (e.g. C:\\Program Files\\nodejs) may also have
        openclaw installed globally.  Clean that up too.
        """
        self.log.step("清理系统全局 openclaw…")

        # 1. Try system npm (not our managed one — that gets rmtree'd later)
        system_npm = None
        for candidate in [
            Path("C:/Program Files/nodejs/npm.cmd"),
            Path("C:/Program Files (x86)/nodejs/npm.cmd"),
        ]:
            if candidate.exists():
                system_npm = str(candidate)
                break
        if not system_npm:
            # Search PATH but skip our managed dir
            for p in os.environ.get("PATH", "").split(os.pathsep):
                npm_cmd = Path(p) / "npm.cmd"
                if npm_cmd.exists() and str(self.node_dir) not in str(npm_cmd):
                    system_npm = str(npm_cmd)
                    break

        if system_npm:
            try:
                r = self._run(
                    [system_npm, "uninstall", "-g", "openclaw"],
                    capture_output=True, text=True, encoding="utf-8",
                    errors="replace", timeout=30,
                )
                if r.returncode == 0:
                    self.log.info(f"  已从系统 npm 卸载 openclaw ({system_npm})")
                else:
                    self.log.info(f"  系统 npm 无全局 openclaw")
            except Exception:
                self.log.info(f"  系统 npm uninstall 跳过")
        else:
            self.log.info("  未找到系统 npm")

        # 2. Direct cleanup: remove openclaw files from %APPDATA%\npm
        npm_global = Path(os.environ.get("APPDATA", "")) / "npm"
        if npm_global.exists():
            # Remove openclaw shims
            for name in ("openclaw", "openclaw.cmd", "openclaw.ps1"):
                p = npm_global / name
                if p.exists():
                    try:
                        p.unlink()
                        self.log.info(f"  已删除 {p}")
                    except Exception:
                        pass
            # Remove openclaw package dir
            pkg_dir = npm_global / "node_modules" / "openclaw"
            if pkg_dir.exists():
                shutil.rmtree(pkg_dir, ignore_errors=True)
                self.log.info(f"  已删除 {pkg_dir}")

    def _uninstall_clean_node(self) -> None:
        """Remove .openclaw-node directory and clean PATH."""
        self.log.step("清理 Node 环境…")
        node_dir = self.node_dir
        if node_dir.exists():
            self._remove_from_system_path(str(node_dir))
            self.log.info(f"  从 PATH 中移除 {node_dir}")
            # Log files being deleted
            try:
                count = sum(1 for _ in node_dir.rglob("*") if _.is_file())
                self.log.info(f"  正在删除 {count} 个文件…")
            except Exception:
                pass
            # Retry rmtree — Windows may still hold file handles briefly
            # after taskkill returns (especially for node.exe).
            for attempt in range(3):
                shutil.rmtree(node_dir, ignore_errors=True)
                if not node_dir.exists():
                    break
                remaining = [p.name for p in node_dir.iterdir()]
                self.log.info(f"  删除重试 {attempt + 1}/3，残留文件: {remaining}")
                time.sleep(2)
            if node_dir.exists():
                self.log.warn(f"  {node_dir} 未完全删除，残留文件将在下次安装时覆盖")
            else:
                self.log.info(f"  已删除 {node_dir}")
        else:
            self.log.info(f"  {node_dir} 不存在，跳过")

        # Also clean npm global bin from PATH (add_to_path adds this too)
        npm_global = Path.home() / "AppData" / "Roaming" / "npm"
        self._remove_from_system_path(str(npm_global))
        self.log.info(f"  从 PATH 中移除 {npm_global}")

        # Broadcast WM_SETTINGCHANGE so Explorer picks up PATH changes
        try:
            import ctypes
            HWND_BROADCAST = 0xFFFF
            WM_SETTINGCHANGE = 0x001A
            ctypes.windll.user32.SendMessageTimeoutW(
                HWND_BROADCAST, WM_SETTINGCHANGE, 0, "Environment", 0x0002, 5000, None)
        except Exception:
            pass

    def _uninstall_clean_official(self) -> None:
        """Remove official OpenClaw desktop app if present."""
        official_dir = Path.home() / "AppData" / "Local" / "Programs" / "OpenClaw"
        if not official_dir.exists():
            self.log.info("  未发现官方 OpenClaw 客户端")
            return
        self.log.step("清理官方 OpenClaw 客户端…")
        uninstaller = official_dir / "Uninstall OpenClaw.exe"
        if uninstaller.exists():
            try:
                self._run([str(uninstaller), "/S"], capture_output=True, timeout=60)
                self.log.success("官方 OpenClaw 卸载程序已执行")
                time.sleep(2)
            except Exception as e:
                self.log.warn(f"官方卸载程序执行失败: {e}")
        runtime_bin = official_dir / "resources" / "runtime" / "bin"
        if runtime_bin.exists():
            self._remove_from_system_path(str(runtime_bin))
        if official_dir.exists():
            shutil.rmtree(official_dir, ignore_errors=True)
            self.log.info(f"  已删除 {official_dir}")

    def _uninstall_clean_desktop(self) -> None:
        """Remove the MicroClaw desktop client directory and app data."""
        self.log.step("删除桌面客户端…")
        install_dir = DEFAULT_DESKTOP_DIR
        if install_dir.exists():
            try:
                count = sum(1 for _ in install_dir.rglob("*") if _.is_file())
                self.log.info(f"  正在删除 {count} 个文件…")
            except Exception:
                pass
            shutil.rmtree(install_dir, ignore_errors=True)
            self.log.info(f"  已删除 {install_dir}")
        else:
            self.log.info(f"  {install_dir} 不存在，跳过")

        # Clean Electron app data (Local Storage, chat history, caches)
        appdata = os.environ.get("APPDATA", "")
        if appdata:
            for name in ("microclaw", "MicroClawDesktop"):
                app_dir = Path(appdata) / name
                if app_dir.exists():
                    shutil.rmtree(app_dir, ignore_errors=True)
                    self.log.info(f"  已删除应用数据 {app_dir}")

    def _uninstall_clean_permissions(self) -> None:
        """Remove the permissions manager directory and app data."""
        self.log.step("删除权限管理工具…")
        install_dir = DEFAULT_PERMISSIONS_DIR
        if install_dir.exists():
            shutil.rmtree(install_dir, ignore_errors=True)
            self.log.info(f"  已删除 {install_dir}")
        else:
            self.log.info(f"  {install_dir} 不存在，跳过")

        appdata = os.environ.get("APPDATA", "")
        if appdata:
            for name in ("microclaw-permissions-manager", "MicroClawPermissions"):
                app_dir = Path(appdata) / name
                if app_dir.exists():
                    shutil.rmtree(app_dir, ignore_errors=True)
                    self.log.info(f"  已删除应用数据 {app_dir}")

    def _uninstall_clean_config(self) -> None:
        """Remove ~/.openclaw config directory."""
        self.log.step("清理配置目录…")
        openclaw_config = Path.home() / ".openclaw"
        if openclaw_config.exists():
            # List key files being removed
            for f in openclaw_config.iterdir():
                self.log.info(f"  删除 {f.name}")
            shutil.rmtree(openclaw_config, ignore_errors=True)
            self.log.info(f"  已删除 {openclaw_config}")
        else:
            self.log.info("  配置目录不存在，跳过")

    def _uninstall_clean_shortcuts(self) -> None:
        """Remove desktop shortcuts."""
        self.log.step("删除快捷方式…")
        desktop = self._get_desktop_path()
        removed = 0
        for name in ("MicroClawDesktop.lnk", "MicroClawDesktop.url",
                      "MicroClaw.lnk", "MicroClaw.url",
                      "OpenClaw.lnk", "OpenClaw.url",
                      "MicroClaw Permissions.lnk",
                      "Uninstall MicroClaw.lnk", "卸载 MicroClaw.lnk"):
            p = desktop / name
            if p.exists():
                p.unlink(missing_ok=True)
                self.log.info(f"  已删除 {p.name}")
                removed += 1
        if removed == 0:
            self.log.info("  未发现快捷方式")

        # Notify Windows Explorer to refresh the desktop so deleted icons disappear
        if removed > 0:
            try:
                import ctypes
                SHCNE_ASSOCCHANGED = 0x08000000
                SHCNF_IDLIST = 0x0000
                ctypes.windll.shell32.SHChangeNotify(
                    SHCNE_ASSOCCHANGED, SHCNF_IDLIST, None, None
                )
            except Exception:
                pass

    def uninstall(self) -> bool:
        """Full uninstall: stop services, clean up everything."""
        self._uninstall_stop_daemon()
        self._uninstall_stop_gateway()
        self._uninstall_kill_desktop()
        self._uninstall_openclaw()
        self._uninstall_npm()           # system-level global cleanup
        self._uninstall_clean_node()    # delete managed .openclaw-node
        self._uninstall_clean_official()
        self._uninstall_clean_desktop()
        self._uninstall_clean_permissions()
        self._uninstall_sandboxie()
        self._uninstall_clean_config()
        self._uninstall_clean_shortcuts()
        self.log.success("卸载完成")
        return True

    def _find_npx(self) -> list[str] | None:
        """Find npx executable."""
        for search_dir in filter(None, [self._node_bin, self.node_dir]):
            for name in ("npx.cmd", "npx"):
                p = search_dir / name
                if p.exists():
                    return [str(p)]
        found = shutil.which("npx")
        if found:
            return [found]
        return None

    def _resolve_packaged_icon(self, source_name: str, target_name: str) -> Path | None:
        """Find an installer-bundled icon and copy it to ~/.openclaw/."""
        import sys
        target_ico = Path.home() / ".openclaw" / target_name
        if target_ico.exists():
            return target_ico
        candidates = [
            Path(__file__).parent.parent / source_name,
        ]
        if getattr(sys, 'frozen', False):
            candidates.insert(0, Path(sys._MEIPASS) / source_name)
            candidates.insert(1, Path(sys.executable).parent / source_name)
        for ico in candidates:
            if ico.exists():
                target_ico.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(ico, target_ico)
                return target_ico
        return None

    def _resolve_icon(self) -> Path | None:
        """Find and ensure microclaw.ico is in ~/.openclaw/."""
        return self._resolve_packaged_icon("microclaw.ico", "microclaw.ico")

    def _resolve_uninstall_icon(self) -> Path | None:
        """Find and ensure the uninstall shortcut icon is in ~/.openclaw/."""
        return self._resolve_packaged_icon("uninstall_microclaw.ico", "uninstall_microclaw.ico")

    def ensure_defender_exclusions(self) -> bool:
        """Add Windows Defender exclusions for all managed directories.

        Real-time AV scanning thousands of JS/EXE files is the primary cause
        of slow plugin installs and gateway startup on Windows.  Runs as a
        standalone step so exclusions are applied regardless of whether Node.js
        was freshly installed or already present.
        """
        self.log.step("正在添加 Windows Defender 排除项…")
        local_appdata = Path(os.environ.get("LOCALAPPDATA", str(Path.home() / "AppData" / "Local")))
        dirs = [
            self.node_dir,                      # ~/.openclaw-node (node + node_modules)
            Path.home() / ".openclaw",          # config, skills, plugins, compile-cache
            Path.home() / ".openclaw-git",      # PortableGit
            Path.home() / ".microclaw",         # Electron desktop client
            local_appdata / "npm-cache",        # npm cache (heavy I/O during install)
            local_appdata / "Temp",             # %TEMP% (npm extracts packages here)
        ]
        self._add_defender_exclusions(dirs)
        return True

    def _add_defender_exclusions(self, dirs: list[Path]) -> None:
        """Best-effort: add Windows Defender exclusions for multiple directories.

        Real-time AV scanning thousands of JS/EXE files is the primary cause
        of slow gateway startup on Windows.  Batches all dirs into one
        elevated call to avoid multiple UAC prompts.

        Defender accepts paths that don't exist yet, so no need to filter.
        """
        if not dirs:
            return

        # Add-MpPreference always requires admin — elevate directly
        safe_paths = ",".join(f"''{str(d).replace(chr(39), chr(39)*2)}''" for d in dirs)
        try:
            self._run(
                ["powershell", "-NoProfile", "-Command",
                 f"Start-Process powershell -Verb RunAs -Wait -WindowStyle Hidden "
                 f"-ArgumentList '-NoProfile','-Command',"
                 f"'Add-MpPreference -ExclusionPath {safe_paths}'"],
                capture_output=True, timeout=30,
            )
            for d in dirs:
                self.log.info(f"  Defender exclusion added: {d}")
        except Exception as e:
            self.log.warning(f"  Defender 排除项添加失败（需要管理员权限）: {e}")
            self.log.warning("  提示: 手动在 Windows 安全中心 > 病毒防护 > 排除项 中添加上述目录可显著加速安装")

    def _find_openclaw_cmd(self) -> list[str] | None:
        """Find openclaw executable on Windows.

        Prefer .cmd over bare name to avoid .ps1 execution-policy issues.
        """
        # Managed node dir (always check, even if _node_bin not set)
        for search_dir in filter(None, [self._node_bin, self.node_dir]):
            for name in ("openclaw.cmd", "openclaw.exe", "openclaw"):
                p = search_dir / name
                if p.exists():
                    return [str(p)]
        # npm global
        npm_prefix = Path.home() / "AppData" / "Roaming" / "npm"
        for name in ("openclaw.cmd", "openclaw.exe", "openclaw"):
            p = npm_prefix / name
            if p.exists():
                return [str(p)]
        # System PATH — prefer .cmd to avoid .ps1
        for ext in (".cmd", ".exe", ""):
            found = shutil.which(f"openclaw{ext}")
            if found:
                return [found]
        return None

    # ────────────────────── helpers ──────────────────────

    def _get_env(self) -> dict:
        """Return env dict with our managed node + git in PATH.

        Also redirects npm's global config to our managed dir so npm never
        tries to read/write the system npmrc (avoids Access Denied on
        system Node.js installs under C:\\Program Files).
        """
        env = os.environ.copy()
        path_prefix = ""
        # Always put managed node dir first so our node.exe wins over system node
        if self.node_dir.exists():
            path_prefix += str(self.node_dir) + os.pathsep
        if self._node_bin and str(self._node_bin) != str(self.node_dir):
            path_prefix += str(self._node_bin) + os.pathsep
        if self._git_bin:
            path_prefix += self._git_bin + os.pathsep
        if path_prefix:
            env["PATH"] = path_prefix + env.get("PATH", "")

        # Redirect npm global config to our managed dir
        try:
            global_npmrc_dir = self.node_dir / "etc"
            global_npmrc_dir.mkdir(parents=True, exist_ok=True)
            env["npm_config_globalconfig"] = str(global_npmrc_dir / "npmrc")
        except Exception:
            # Fall back: use temp dir if node_dir/etc is not writable
            try:
                import tempfile
                fallback = Path(tempfile.gettempdir()) / "openclaw_npmrc"
                fallback.mkdir(parents=True, exist_ok=True)
                env["npm_config_globalconfig"] = str(fallback / "npmrc")
            except Exception:
                pass

        return env

    def _get_npm_path(self) -> str | None:
        """Find npm executable (prefer .cmd to avoid PS1 execution policy issues)."""
        # 1. Check managed node dir directly
        for search_dir in filter(None, [self._node_bin, self.node_dir]):
            for name in ("npm.cmd", "npm.exe", "npm"):
                p = search_dir / name
                if p.exists():
                    return str(p)

        # 2. Search using our modified PATH (includes managed node dir)
        env = self._get_env()
        modified_path = env.get("PATH", "")
        for ext in (".cmd", ".exe", ""):
            found = shutil.which(f"npm{ext}", path=modified_path)
            if found:
                return found

        # 3. Fallback: npm.cmd is missing but the module exists — regenerate shim
        #    Node ships npm as a bundled module; sometimes only node.exe survives
        #    a partial extraction or upgrade, leaving npm.cmd absent.
        for search_dir in filter(None, [self._node_bin, self.node_dir]):
            npm_cli = search_dir / "node_modules" / "npm" / "bin" / "npm-cli.js"
            node_exe = search_dir / "node.exe"
            if npm_cli.exists() and node_exe.exists():
                shim = search_dir / "npm.cmd"
                try:
                    shim.write_text(
                        '@ECHO off\r\n'
                        'SETLOCAL\r\n'
                        'SET "NODE_EXE=%~dp0\\node.exe"\r\n'
                        'SET "NPM_CLI_JS=%~dp0\\node_modules\\npm\\bin\\npm-cli.js"\r\n'
                        '"%NODE_EXE%" "%NPM_CLI_JS%" %*\r\n',
                        encoding="utf-8",
                    )
                    self.log.info(f"Regenerated missing npm.cmd shim at {shim}")
                    return str(shim)
                except Exception as e:
                    self.log.warn(f"Failed to regenerate npm.cmd: {e}")

        # 4. System PATH (unmodified)
        return shutil.which("npm")

    def _get_node_version(self, node_path: str) -> str | None:
        try:
            r = self._run(
                [node_path, "--version"],
                capture_output=True, text=True, encoding="utf-8",
                timeout=10,
            )
            ver = r.stdout.strip()
            return ver if ver.startswith("v") else None
        except Exception:
            return None

    def _version_ok(self, ver: str) -> bool:
        """Check if version is >= 22.16.0 (OpenClaw CLI minimum)."""
        try:
            parts = ver.lstrip("v").split(".")
            major = int(parts[0])
            minor = int(parts[1]) if len(parts) > 1 else 0
            if major > 22:
                return True
            if major == 22 and minor >= 16:
                return True
            return False
        except Exception:
            return False

    def add_to_path(self) -> bool:
        """Add managed node dir + npm global bin to the user's persistent PATH."""
        self.log.step("Adding Node.js & npm to system PATH…")
        import winreg

        dirs_to_add = []
        # Our managed node install
        if self.node_dir.exists():
            dirs_to_add.append(str(self.node_dir))
        # npm global bin (where openclaw.cmd lives)
        npm_global = Path.home() / "AppData" / "Roaming" / "npm"
        if npm_global.exists():
            dirs_to_add.append(str(npm_global))

        if not dirs_to_add:
            if self._node_bin and shutil.which("node"):
                self.log.info("Node.js already in PATH; no directories to add")
                return True
            self.log.warn("No directories to add to PATH")
            return False

        try:
            key = winreg.OpenKey(
                winreg.HKEY_CURRENT_USER,
                r"Environment",
                0, winreg.KEY_READ | winreg.KEY_WRITE,
            )
            current_path, _ = winreg.QueryValueEx(key, "Path")
            current_lower = current_path.lower()

            added = []
            for d in dirs_to_add:
                if d.lower() not in current_lower:
                    added.append(d)

            if not added:
                self.log.info("PATH already contains required directories")
                winreg.CloseKey(key)
                return True

            new_path = ";".join(added) + ";" + current_path.rstrip(";")
            winreg.SetValueEx(key, "Path", 0, winreg.REG_EXPAND_SZ, new_path)
            winreg.CloseKey(key)

            # Broadcast WM_SETTINGCHANGE so Explorer picks it up
            try:
                import ctypes
                HWND_BROADCAST = 0xFFFF
                WM_SETTINGCHANGE = 0x001A
                ctypes.windll.user32.SendMessageTimeoutW(
                    HWND_BROADCAST, WM_SETTINGCHANGE, 0, "Environment", 0x0002, 5000, None)
            except Exception:
                pass

            for d in added:
                self.log.info(f"  Added to PATH: {d}")

            # Also ensure our node_dir comes BEFORE system nodejs in
            # the machine-level PATH (system PATH is evaluated first).
            self._prepend_before_system_nodejs(str(self.node_dir))

            self.log.success("PATH updated (restart terminal to take effect)")

            # Register rollback
            def _rollback_path(dirs=list(added)):
                try:
                    import winreg
                    key = winreg.OpenKey(
                        winreg.HKEY_CURRENT_USER, r"Environment",
                        0, winreg.KEY_READ | winreg.KEY_WRITE,
                    )
                    current, _ = winreg.QueryValueEx(key, "Path")
                    parts = [p for p in current.split(";")
                             if p.strip().lower() not in {d.lower() for d in dirs}]
                    winreg.SetValueEx(key, "Path", 0, winreg.REG_EXPAND_SZ, ";".join(parts))
                    winreg.CloseKey(key)
                except Exception:
                    pass
            self._register_rollback("移除 PATH 条目", _rollback_path)

            return True

        except Exception as e:
            self.log.error(f"Failed to update PATH: {e}")
            return False
