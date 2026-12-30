"""Standalone libgit2 interoperability fixture. No app sources or external account."""
import base64
import getpass
import hashlib
import ipaddress
import json
import os
import secrets
import socket
import ssl
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization as ser
from cryptography.hazmat.primitives.asymmetric import rsa, ed25519

ANDROID = sys.argv[1:] == ["--android-switch"]
SWITCH = ANDROID or sys.argv[1:] == ["--switch"]
SSH = SWITCH or sys.argv[1:] == ["--ssh"]
SEED_ONLY = sys.argv[1:] == ["--seed-only"]
WINDOWS = sys.platform == "win32"
BIN = Path(__file__).resolve().parent / "target/debug" / ("fixture-https.exe" if WINDOWS else "fixture-https")
if os.environ.get("FIXTURE_SIMULATOR"):
    BIN = Path(os.environ["FIXTURE_BINARY"]).resolve(strict=True)
if ANDROID:
    BIN = BIN.parent.parent / "x86_64-linux-android/debug/fixture-https"
RELEASE = {
    "linux": ("linux-amd64", "bb09d565d7e22ed07a9525d22e6f7c468ec00b58484a9691d61ff70940452676"),
    "win32": ("windows-4.0-amd64.exe", "adad32e244cae4011fb0c44a09ca662ff55b6baca7fc167f9285fe6f042894fc"),
    "darwin": ("darwin-10.12-amd64", "b0743a666e4811fb5e451d9a89c084d467ae7474b1a75f70a555e0f9688c372d"),
}


def download():
    platform, expected = RELEASE[sys.platform]
    path = Path("gitea.exe" if WINDOWS else "gitea").absolute()
    url = f"https://github.com/go-gitea/gitea/releases/download/v1.24.6/gitea-1.24.6-{platform}"
    digest = hashlib.sha256()
    with urllib.request.urlopen(url, timeout=180) as response, path.open("wb") as output:
        while data := response.read(1024 * 1024):
            output.write(data)
            digest.update(data)
    if digest.hexdigest() != expected:
        raise RuntimeError("Unexpected release digest")
    path.chmod(0o700)
    print("PASS Gitea release checksum", flush=True)
    return path


def tls():
    now = datetime.now(timezone.utc)
    for ca in (True, False):
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        name = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "test root" if ca else "test host")])
        if ca:
            root_key, issuer = key, name
        builder = (x509.CertificateBuilder()
                   .subject_name(name).issuer_name(issuer).public_key(key.public_key())
                   .serial_number(x509.random_serial_number())
                   .not_valid_before(now - timedelta(hours=1)).not_valid_after(now + timedelta(hours=2))
                   .add_extension(x509.BasicConstraints(ca, None), True)
                   .add_extension(x509.KeyUsage(True, False, not ca, False, False, ca, ca, False, False), True)
                   .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), False)
                   .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(root_key.public_key()), False))
        if not ca:
            builder = builder.add_extension(x509.SubjectAlternativeName([
                x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]), False)
            builder = builder.add_extension(x509.ExtendedKeyUsage([x509.ExtendedKeyUsageOID.SERVER_AUTH]), False)
        cert = builder.sign(root_key, hashes.SHA256())
        prefix = "root" if ca else "server"
        Path(prefix + ".pem").write_bytes(cert.public_bytes(ser.Encoding.PEM))
        Path(prefix + ".der").write_bytes(cert.public_bytes(ser.Encoding.DER))
    Path("key.pem").write_bytes(key.private_bytes(ser.Encoding.PEM, ser.PrivateFormat.PKCS8, ser.NoEncryption()))
    return ssl.create_default_context(cafile="root.pem")


def basic(password):
    return "Basic " + base64.b64encode(("fixture:" + password).encode()).decode()


def keypair(name, passphrase=None):
    key = ed25519.Ed25519PrivateKey.generate()
    protection = ser.BestAvailableEncryption(passphrase.encode()) if passphrase else ser.NoEncryption()
    Path(name).write_bytes(key.private_bytes(ser.Encoding.PEM, ser.PrivateFormat.OpenSSH, protection))
    Path(name).chmod(0o600)
    public = key.public_key().public_bytes(ser.Encoding.OpenSSH, ser.PublicFormat.OpenSSH)
    Path(name + ".pub").write_bytes(public + b"\n")
    return public


def ssh_server(port):
    public = keypair("host_key")
    Path("host.sha256").write_bytes(hashlib.sha256(base64.b64decode(public.split()[1])).digest())
    Path("other.sha256").write_bytes(secrets.token_bytes(32))
    return f"""DISABLE_SSH = false
START_SSH_SERVER = true
BUILTIN_SSH_SERVER_USER = git
SSH_DOMAIN = 127.0.0.1
SSH_LISTEN_HOST = 127.0.0.1
SSH_PORT = {port}
SSH_LISTEN_PORT = {port}
SSH_SERVER_HOST_KEYS = {Path('host_key').absolute().as_posix()}
SSH_SERVER_HOST_KEY_ALGORITHMS = ssh-ed25519"""


def exercise(base, context, password, ssh_port):
    url = base + "/fixture/notes.git"

    def api(path, payload=None, method=None):
        request = urllib.request.Request(base + "/api/v1/" + path, method=method,
            headers={"Authorization": basic(password), "Content-Type": "application/json"},
            data=json.dumps(payload).encode() if payload is not None else None)
        with urllib.request.urlopen(request, context=context, timeout=20) as response:
            return json.loads(response.read() or b"null")

    def token(name):
        return api("users/fixture/tokens", {"name": name, "scopes": ["write:repository"]})["sha1"]

    def denied(secret=None):
        req = urllib.request.Request(url + "/info/refs?service=git-upload-pack")
        if secret:
            req.add_header("Authorization", basic(secret))
        try:
            urllib.request.urlopen(req, context=context, timeout=20).close()
        except urllib.error.HTTPError as error:
            assert error.code in (401, 403, 404)
            print("REJECT HTTP", error.code, flush=True)
        else:
            raise RuntimeError("private repository exposed")

    def git(*args):
        env = dict(os.environ, GIT_SSL_CAINFO=Path("root.pem").absolute().as_posix(),
                   GIT_CONFIG_COUNT="1", GIT_CONFIG_KEY_0="http.extraHeader",
                   GIT_CONFIG_VALUE_0="Authorization: " + basic(peer_token))
        cmd = ["git", "-c", "user.email=fixture@example.org", "-c", "user.name=Fixture", *args]
        if WINDOWS:
            cmd[1:1] = ["-c", "http.sslBackend=openssl"]
        result = subprocess.run(cmd, env=env, cwd="peer", capture_output=True, timeout=45)
        if result.returncode:
            message = result.stderr.decode(errors="replace").lower()
            markers = ("ssl", "schannel", "ca file", "cafile", "curl", "certificate", "hook", "exit status",
                       "remote rejected", "authentication", "denied", "not found", "error: 4", "error: 5",
                       "permission", "fatal", "refused", "unable to access", "git-receive-pack", "internal server")
            print("Peer failure", result.returncode, [word for word in markers if word in message], flush=True)
            raise RuntimeError("peer git " + args[0] + " failed")
        return result.stdout.strip()

    def grant(name):
        if not SSH:
            return token(name), None
        secret = secrets.token_hex(24)
        public = keypair(name, secret).decode()
        key_id = api("user/keys", {"title": name, "key": public})["id"]
        return secret, key_id

    def revoke(name, key_id):
        path = f"user/keys/{key_id}" if SSH else "users/fixture/tokens/" + name
        api(path, method="DELETE")
        if SSH:
            assert all(item["id"] != key_id for item in api("user/keys"))

    if ANDROID:
        from android_client import AndroidClient
        client = AndroidClient(BIN, [int(base.rsplit(":", 1)[1]), ssh_port])

    credentials = set()
    history = []

    def native(stage, secret, use_ssh=SSH):
        where = Path("native")
        if stage == "wrong-pin":
            where = Path("wrong-ssh" if use_ssh else "wrong-https")
        where.mkdir(exist_ok=True)
        pin = "root.der" if stage == "wrong-pin" else "server.der"
        print("Checking", stage, flush=True)
        command = [BIN, stage, url, Path(pin).absolute()]
        if use_ssh:
            key = "replacement" if stage == "push" else "initial"
            host = "other.sha256" if stage == "wrong-pin" else "host.sha256"
            endpoint = f"ssh://git@127.0.0.1:{ssh_port}/fixture/notes.git"
            command = [BIN, stage, endpoint, Path(host).absolute(),
                       Path(key).absolute()]
        if ANDROID:
            return client.step(command, secret)
        if device := os.environ.get("FIXTURE_SIMULATOR"):
            assert sys.platform == "darwin"
            with tempfile.NamedTemporaryFile(dir=Path.cwd()) as token_file:
                token_file.write(secret.encode())
                token_file.flush()
                subprocess.run(["xcrun", "simctl", "spawn", device, *command,
                                where.resolve(), token_file.name], check=True, timeout=90)
        else:
            subprocess.run(command, input=secret.encode(), cwd=where, check=True, timeout=45)
        credentials.add(secret.encode())
        for item in (where / ".git").rglob("*"):
            if item.is_file():
                data = item.read_bytes()
                assert not any(value in data for value in credentials)
        if SWITCH and stage != "wrong-pin":
            def inspect(*args):
                return subprocess.check_output(["git", *args], cwd=where, timeout=30).strip()

            inspect("fsck", "--full", "--no-progress")
            assert inspect("remote", "get-url", "origin") == str(command[2]).encode()
            commits = inspect("rev-list", "--reverse", "HEAD").splitlines()
            if stage == "switch-ssh":
                assert len(commits) == 3 and commits[:-1] == history
                history.append(commits[-1])
            assert commits == history
            print("Verified checkout", stage, len(commits), commits[-1].decode(), flush=True)
            return commits[-1]

    def note(stage):
        return f"\ufeff# Git Notes\r\n\r\n{stage} 🌱  \r\n".encode()

    assert api("user/repos", {"name": "notes", "private": True, "default_branch": "main"})["private"]
    denied()
    peer_token = token("peer")
    first, first_id = grant("initial")
    Path("peer").mkdir()
    file = Path("peer/測試 🌱.md")
    git("init", "-b", "main")
    git("remote", "add", "origin", url)
    for stage in ("初稿", "更新"):
        file.write_bytes(note(stage))
        git("add", ".")
        git("commit", "-m", "peer")
        git("push", "origin", "main")
        history.append(git("rev-parse", "HEAD"))
        print("Peer", stage, history[-1].decode(), hashlib.sha256(file.read_bytes()).hexdigest(), flush=True)
        if SEED_ONLY:
            print("PASS peer seed", flush=True)
            return
        if stage == "初稿":
            if SWITCH:
                pat = token("mobile")
                native("wrong-pin", pat, False)
                assert native("clone", pat, False) == git("rev-parse", "HEAD")
            else:
                native("wrong-pin", first)
                native("clone", first)
    if SWITCH:
        native("wrong-pin", first)
        saved = native("switch-ssh", first)
    else:
        native("pull", first)
    revoke("initial", first_id)
    if not SSH:
        denied(first)
    for stage in ("revoked-fetch", "revoked"):
        tip = native(stage, first)
        if SWITCH:
            assert tip == saved
    assert git("ls-remote", "origin", "refs/heads/main").split()[0] == git("rev-parse", "HEAD")
    replacement, second_id = grant("replacement")
    sent = native("push", replacement)
    if SWITCH:
        assert sent == saved
        assert native("switch-https", pat, False) == saved
        assert git("ls-remote", "origin", "refs/heads/main").split()[0] == saved
        api("users/fixture/tokens/mobile", method="DELETE")
        denied(pat)
        print("PASS HTTPS to SSH to HTTPS on one checkout", flush=True)
    git("pull", "--ff-only", "origin", "main")
    assert file.read_bytes() == note("本機")
    assert git("rev-list", "--count", "HEAD") == b"3"
    if SWITCH and not ANDROID:
        assert git("rev-list", "--reverse", "HEAD").splitlines() == history
        print("PASS same ordered history on peer and native checkout", flush=True)
    print("Peer final", git("rev-parse", "HEAD").decode(), hashlib.sha256(file.read_bytes()).hexdigest(), flush=True)
    revoke("replacement", second_id)
    api("users/fixture/tokens/peer", method="DELETE")
    print("PASS peer fast forward, 3 commits and exact UTF-8 BOM / CRLF bytes", flush=True)


def test():
    exe = download()
    context = tls()
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        with socket.socket() as ssh_sock:
            ssh_sock.bind(("127.0.0.1", 0))
            ssh_port = ssh_sock.getsockname()[1]
    base = f"https://127.0.0.1:{port}"
    password = secrets.token_hex(24)
    work = Path.cwd().as_posix()
    config = Path("app.ini").absolute()
    config.write_text(f"""RUN_USER = {getpass.getuser()}
RUN_MODE = prod
[database]
DB_TYPE = sqlite3
PATH = {work}/test.db
[security]
INSTALL_LOCK = true
SECRET_KEY = {secrets.token_hex(32)}
INTERNAL_TOKEN = {secrets.token_hex(64)}
[server]
APP_DATA_PATH = {work}/data
ROOT_URL = {base}/
PROTOCOL = https
DOMAIN = 127.0.0.1
HTTP_ADDR = 127.0.0.1
HTTP_PORT = {port}
CERT_FILE = {work}/server.pem
KEY_FILE = {work}/key.pem
{ssh_server(ssh_port) if SSH else "DISABLE_SSH = true"}
OFFLINE_MODE = true
[repository]
ROOT = {work}/repos
DEFAULT_BRANCH = main
[service]
DISABLE_REGISTRATION = true
[actions]
ENABLED = false
[log]
LEVEL = Error
MODE = console
""", encoding="utf-8")
    Path("gitconfig").touch()
    os.environ.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=str(Path("gitconfig").absolute()),
                      GIT_TERMINAL_PROMPT="0", NO_PROXY="127.0.0.1")
    opt = ["--work-path", work, "--config", config]
    for args in [["migrate"], ["admin", "user", "create", "--username", "fixture",
                  "--password", password, "--email", "fixture@example.org", "--must-change-password=false"]]:
        result = subprocess.run([exe, *args, *opt], capture_output=True, timeout=60)
        if result.returncode:
            raise RuntimeError("Gitea setup failed at " + args[0])
    proc = subprocess.Popen([exe, "web", *opt], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        deadline = time.monotonic() + (120 if os.environ.get("FIXTURE_SIMULATOR") else 20)
        while time.monotonic() < deadline:
            if proc.poll() is not None:
                raise RuntimeError("Gitea stopped")
            try:
                with urllib.request.urlopen(base + "/api/v1/version", context=context, timeout=2) as response:
                    print("Gitea", json.load(response)["version"], flush=True)
                break
            except OSError:
                time.sleep(0.2)
        else:
            raise RuntimeError("Gitea readiness timed out")
        exercise(base, context, password, ssh_port)
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=12)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()


if __name__ == "__main__":
    check_key = sys.argv[1:] == ["--check-key"]
    assert __debug__ and (check_key or SEED_ONLY or BIN.is_file())
    original = Path.cwd()
    with tempfile.TemporaryDirectory() as directory:
        os.chdir(directory)
        try:
            if check_key:
                phrase = secrets.token_hex(24)
                public = keypair("sample", phrase)
                restored = ser.load_ssh_private_key(Path("sample").read_bytes(), phrase.encode())
                assert restored.public_key().public_bytes(ser.Encoding.OpenSSH, ser.PublicFormat.OpenSSH) == public
                print("PASS disposable encrypted OpenSSH round trip")
            else:
                test()
        finally:
            os.chdir(original)
