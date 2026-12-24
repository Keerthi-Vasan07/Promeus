"""Forward JSON-line telemetry frames (serial port, file or stdin) to the PROMEUS backend.

    python embedded/communication/serial_bridge.py --port COM5 --baud 115200          # real device (pip install pyserial)
    python embedded/communication/serial_bridge.py --file frames.jsonl --simulated      # replay
"""
import argparse
import json
import sys
import urllib.error
import urllib.request


def post(api: str, frame: dict) -> dict:
    keys = ("samples", "rpm", "rpm_trend", "current_a", "temperature_c", "load_pct", "device_label", "device_score", "source", "is_simulated")
    body = {k: frame[k] for k in keys if k in frame}
    req = urllib.request.Request(api.rstrip("/") + "/api/sensors/telemetry", data=json.dumps(body).encode(), headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=15) as r:
        return json.load(r)


def lines(args):
    if args.port:
        import serial  # optional dependency
        with serial.Serial(args.port, args.baud, timeout=2) as s:
            while True:
                raw = s.readline().decode(errors="replace").strip()
                if raw:
                    yield raw
    elif args.file:
        yield from (ln.strip() for ln in open(args.file, encoding="utf-8") if ln.strip())
    else:
        yield from (ln.strip() for ln in sys.stdin if ln.strip())


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--api", default="http://127.0.0.1:8000")
    ap.add_argument("--port"); ap.add_argument("--baud", type=int, default=115200); ap.add_argument("--file")
    ap.add_argument("--simulated", action="store_true", help="mark every forwarded frame as simulated")
    args = ap.parse_args()
    sent = bad = 0
    for raw in lines(args):
        try:
            frame = json.loads(raw)
            if args.simulated:
                frame["is_simulated"] = True
            res = post(args.api, frame)
            sent += 1
            print(f"#{sent} {res['event']['operating_condition']:<14} edge={res['event']['edge_label']:<8} src={res['event']['inference_source']:<14} agent={res['decision']['action'] if res['decision'] else '-'}")
        except (json.JSONDecodeError, urllib.error.URLError, KeyError) as exc:
            bad += 1
            print(f"skipped frame: {type(exc).__name__}: {exc}", file=sys.stderr)
    print(f"done: {sent} forwarded, {bad} skipped")
    return 0 if sent else 1


if __name__ == "__main__":
    sys.exit(main())
