"""Private workflow render client. Failures are presentation-only."""
import errno
import io
import json
import os
import socket
import sys
import time


def endpoint():
    if os.environ.get("VIGIL_SCAN_VERBOSE") == "1" or os.environ.get("VIGIL_EMBEDDED_TERMINAL") == "1":
        return None
    return os.environ.get("VIGIL_RENDER_SOCKET")


def send(event, path=None):
    path = path or endpoint()
    if not path:
        return False
    try:
        payload = (json.dumps({"version": 1, "workflow_phase": os.environ.get("VIGIL_WORKFLOW_PHASE", ""), **event}, ensure_ascii=False) + "\n").encode()
        if len(payload) > 1024 * 1024:
            return False
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
            client.settimeout(3)
            for attempt in range(5):
                try:
                    client.connect(path)
                    break
                except OSError as error:
                    if error.errno not in {errno.ENOENT, errno.ECONNREFUSED} or attempt == 4:
                        raise
                    time.sleep(.025)
            client.sendall(payload)
            with client.makefile("rb") as incoming:
                return incoming.readline(32).strip() == b"OK"
    except (OSError, ValueError, TypeError):
        return False


def send_renderable(renderable):
    from rich.console import Console
    output = io.StringIO()
    width = max(20, min(160, int(os.environ.get("VIGIL_RENDER_WIDTH", "100")) - 1))
    console = Console(file=output, width=width, force_terminal=True,
                      color_system=None if "NO_COLOR" in os.environ else "standard",
                      markup=False, highlight=False)
    console.print(renderable)
    return send({"type": "rendered", "lines": output.getvalue().splitlines()})


def workflow_event(kind, **fields):
    """Optional presentation transport; never changes forensic return codes."""
    return send({"type": "workflow-" + kind, **fields})


def main():
    if len(sys.argv) == 2 and sys.argv[1] == "stream":
        # Raw diagnostics remain in existing operation logs. Preserve each visible
        # line as a permanent notice; if the renderer dies, print it normally.
        for line in sys.stdin:
            line = line.rstrip("\r\n")
            if line and not send({"type": "notice", "text": line}):
                print(line, flush=True)
        return 0
    try:
        event = json.load(sys.stdin)
        return 0 if send(event) else 1
    except (ValueError, TypeError):
        return 1


if __name__ == "__main__":
    sys.exit(main())
