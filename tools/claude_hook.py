"""Hook do Claude Code: repassa a notificação ao painel. Só biblioteca padrão.

Nunca falha nem escreve nada: com o painel fechado, o Claude Code segue normalmente.
"""
import json
import sys
import urllib.request
from pathlib import Path

FIELDS = ("session_id", "notification_type", "message", "cwd")


def main() -> None:
    event = json.loads(sys.stdin.buffer.read().decode("utf-8", "replace"))
    config_path = Path(__file__).resolve().parent.parent / "config.json"
    server = json.loads(config_path.read_text(encoding="utf-8")).get("server") or {}
    request = urllib.request.Request(
        f"http://{server.get('host') or '127.0.0.1'}:{server.get('port') or 8765}/api/claude/event",
        data=json.dumps({k: event.get(k) for k in FIELDS}).encode("utf-8"),
        headers={"Content-Type": "application/json"})
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    opener.open(request, timeout=2).close()


if __name__ == "__main__":
    try:
        main()
    except Exception:  # noqa: BLE001
        pass
