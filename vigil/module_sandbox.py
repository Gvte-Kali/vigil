"""Minimal isolated Python worker launcher (Linux, no privileged fallback).

Trust boundary: Core and installed system Python are trusted. The worker
receives only a bounded input prefix over stdin, never an evidence path or
database descriptor. This is a namespace isolation layer, not a VM.
"""
import json
import os
import selectors
import shutil
import signal
import subprocess
import time
from pathlib import Path

MAX_INPUT = 1024 * 1024
MAX_OUTPUT = 65536
TIMEOUT = 15
PYTHON = "/usr/bin/python3"

# Fixed, reviewed diagnostic only. No user-provided code or command.
PROBE = r"""
import json, os, socket, hashlib, resource, sys
resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
data = sys.stdin.buffer.read(1048577)
if len(data) > 1048576:
    raise ValueError("input limit")
def denied(action):
    try:
        action()
    except OSError:
        return True
    return False
def connect():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(1)
        s.connect(("192.0.2.1", 443))
print(json.dumps({
    "sha256": hashlib.sha256(data).hexdigest(),
    "size": len(data),
    "home_hidden": not os.path.exists("/home"),
    "case_hidden": not os.path.exists("/case"),
    "host_path_hidden": not os.path.exists(sys.argv[1]),
    "system_readonly": denied(lambda: os.open("/usr/vigil-probe", os.O_WRONLY | os.O_CREAT, 0o600)),
    "network_isolated": {name for _, name in socket.if_nameindex()} <= {"lo"},
    "external_connect_denied": denied(connect),
    "environment_clean": "VIGIL_STATE_DIR" not in os.environ,
    "no_host_descriptors": all(int(fd) <= 2 or not os.path.exists("/proc/self/fd/" + fd)
                               for fd in os.listdir("/proc/self/fd")),
    "no_effective_caps": any(line.split()[1] == "0000000000000000"
                             for line in open("/proc/self/status") if line.startswith("CapEff:")),
}))
"""


def sandbox_command(bwrap):
    """Expose system runtime only; do not bind /, /etc, /home or case paths."""
    args = [bwrap, "--unshare-all", "--die-with-parent", "--new-session",
            "--cap-drop", "ALL", "--clearenv", "--setenv", "PATH", "/usr/bin:/bin",
            "--setenv", "LANG", "C.UTF-8", "--setenv", "HOME", "/nonexistent",
            "--ro-bind", "/usr", "/usr", "--proc", "/proc", "--dev", "/dev",
            "--tmpfs", "/tmp", "--chdir", "/tmp"]
    for path in ("/bin", "/lib", "/lib64", "/lib32"):
        if os.path.islink(path):
            args.extend(["--symlink", os.readlink(path), path])
        elif os.path.isdir(path):
            args.extend(["--ro-bind", path, path])
    return args


def run_probe(data, hidden_path):
    """Run a bounded diagnostic with no evidence, no production engine."""
    output = _run_fixed(data, PROBE, (str(hidden_path),))
    return validate_probe(output, data)


def _run_fixed(data, code, arguments=()):
    """Private launcher for reviewed Core-owned code only."""
    if type(data) is not bytes or len(data) > MAX_INPUT:
        raise ValueError("invalid probe input budget")
    return _launch_fixed(code, arguments, lambda proc: bounded_exchange(proc, data))


def _launch_fixed(code, arguments, exchange, *, cpu_seconds=5):
    if type(cpu_seconds) is not int or not 1 <= cpu_seconds <= 300:
        raise ValueError("invalid worker CPU budget")
    if os.geteuid() == 0:
        raise ValueError("sandbox must run without root")
    bwrap = shutil.which("bwrap", path="/usr/bin:/bin")
    if not bwrap or not Path(PYTHON).is_file():
        raise ValueError("Bubblewrap or system Python unavailable")
    args = sandbox_command(bwrap) + ["--", PYTHON, "-I", "-B", "-c", code, *arguments]
    # Resource limits apply to the launcher and all descendants. prlimit is
    # a trusted system executable; no preexec_fn in a multithreaded GUI.
    prlimit = shutil.which("prlimit", path="/usr/bin:/bin")
    if not prlimit:
        raise ValueError("prlimit unavailable")
    args = [prlimit, "--as=536870912:536870912", f"--cpu={cpu_seconds}:{cpu_seconds}",
            "--fsize=0:0", "--core=0:0", "--nofile=64:64", "--"] + args
    with subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, close_fds=True, start_new_session=True,
                          env={"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8"}) as proc:
        try:
            output = exchange(proc)
        finally:
            if proc.poll() is None:
                # Bubblewrap's PID namespace and die-with-parent prevent a
                # surviving worker; kill launcher and reap on every failure.
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                proc.wait()
    return output


def validate_probe(output, data):
    result = json.loads(output)
    import hashlib
    checks = ("home_hidden", "case_hidden", "host_path_hidden", "system_readonly",
              "network_isolated", "external_connect_denied", "environment_clean",
              "no_host_descriptors", "no_effective_caps")
    if (not isinstance(result, dict) or result.get("sha256") != hashlib.sha256(data).hexdigest()
            or result.get("size") != len(data) or any(result.get(key) is not True for key in checks)):
        raise ValueError("sandbox probe failed: " + repr(result)[:2000])
    return result


def bounded_exchange(proc, data):
    deadline = time.monotonic() + TIMEOUT
    output = {"stdout": bytearray(), "stderr": bytearray()}
    offset = 0
    with selectors.DefaultSelector() as selector:
        for name in output:
            stream = getattr(proc, name)
            os.set_blocking(stream.fileno(), False)
            selector.register(stream, selectors.EVENT_READ, name)
        os.set_blocking(proc.stdin.fileno(), False)
        if data:
            selector.register(proc.stdin, selectors.EVENT_WRITE, "stdin")
        else:
            proc.stdin.close()
        while selector.get_map():
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError("sandbox timed out")
            for key, _ in selector.select(remaining):
                if key.data == "stdin":
                    try:
                        offset += os.write(key.fd, data[offset:offset+16384])
                    except BrokenPipeError:
                        offset = len(data)
                    except BlockingIOError:
                        continue
                    if offset == len(data):
                        selector.unregister(key.fileobj)
                        key.fileobj.close()
                else:
                    try:
                        block = os.read(key.fd, 16384)
                    except BlockingIOError:
                        continue
                    if not block:
                        selector.unregister(key.fileobj)
                        continue
                    target = output[key.data]
                    target.extend(block)
                    if len(target) > MAX_OUTPUT:
                        raise ValueError("sandbox output limit exceeded")
    status = proc.wait(timeout=max(0.001, deadline-time.monotonic()))
    if status:
        raise ValueError("sandbox failed: " + output["stderr"].decode("utf-8", "replace")[:2000])
    return bytes(output["stdout"])


# Fixed transport fixture; not a production module or arbitrary code loader.
TRANSPORT = r"""
import json, sys
data = sys.stdin.buffer.read(1048577)
if len(data) > 1048576:
    raise ValueError("input limit")
print(json.dumps({"size": len(data)}))
"""


def run_transport_fixture(data):
    result = json.loads(_run_fixed(data, TRANSPORT))
    if (not isinstance(result, dict) or set(result) != {"size"}
            or type(result["size"]) is not int or result["size"] != len(data)):
        raise ValueError("invalid isolated transport response")
    return result["size"]


# Fixed fault-injection worker for physical acceptance only. It terminates
# itself after consuming synthetic input, never another process.
TERMINATION_FIXTURE = r"""
import os, signal, sys
data = sys.stdin.buffer.read(1048577)
if len(data) > 1048576:
    raise ValueError("input limit")
print("VIGIL_FIXTURE_WORKER_STARTED", file=sys.stderr, flush=True)
os.kill(os.getpid(), signal.SIGKILL)
"""


def run_termination_fixture(data):
    _run_fixed(data, TERMINATION_FIXTURE)
    raise ValueError("termination fixture unexpectedly returned")


def _run_fixed_stream(read, total, code, *, deadline):
    """Stream a bounded byte count from a trusted reader, without fd inheritance."""
    if type(total) is not int or not 0 <= total < 2**63:
        raise ValueError("invalid stream length")
    return _launch_fixed(code, (str(total),),
                         lambda proc: bounded_stream_exchange(proc, read, total, deadline),
                         cpu_seconds=300)


def bounded_stream_exchange(proc, read, total, deadline):
    """Multiplex pipes with at most one input chunk resident in the Core."""
    outputs = {"stdout": bytearray(), "stderr": bytearray()}
    sent = 0
    pending = b""
    early_close = False
    with selectors.DefaultSelector() as selector:
        for name in outputs:
            stream = getattr(proc, name)
            os.set_blocking(stream.fileno(), False)
            selector.register(stream, selectors.EVENT_READ, name)
        os.set_blocking(proc.stdin.fileno(), False)
        if total:
            selector.register(proc.stdin, selectors.EVENT_WRITE, "stdin")
        else:
            proc.stdin.close()
        while selector.get_map():
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError("sandbox stream timed out")
            for key, _ in selector.select(remaining):
                if time.monotonic() >= deadline:
                    raise TimeoutError("sandbox stream timed out")
                if key.data == "stdin":
                    if not pending:
                        count = min(MAX_INPUT, total-sent)
                        pending = read(count, sent)
                        if type(pending) is not bytes or not 0 < len(pending) <= count:
                            raise ValueError("invalid or truncated stream input")
                    try:
                        written = os.write(key.fd, memoryview(pending)[:65536])
                    except BlockingIOError:
                        continue
                    except BrokenPipeError:
                        early_close = True
                        selector.unregister(key.fileobj)
                        key.fileobj.close()
                        continue
                    sent += written
                    pending = pending[written:]
                    if sent == total:
                        selector.unregister(key.fileobj)
                        key.fileobj.close()
                else:
                    try:
                        block = os.read(key.fd, 16384)
                    except BlockingIOError:
                        continue
                    if not block:
                        selector.unregister(key.fileobj)
                        continue
                    outputs[key.data].extend(block)
                    if len(outputs[key.data]) > MAX_OUTPUT:
                        raise ValueError("sandbox output limit exceeded")
    status = proc.wait(timeout=max(0.001, deadline-time.monotonic()))
    if status:
        raise ValueError("sandbox failed: " + outputs["stderr"].decode("utf-8", "replace")[:2000])
    if early_close or sent != total:
        raise ValueError("worker closed input before consuming stream")
    return bytes(outputs["stdout"])
