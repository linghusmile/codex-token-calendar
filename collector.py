"""Local Codex token index. Only numeric usage counters leave the log reader."""
from compression import zstd
from datetime import datetime
import hashlib
import json
import logging
import os
from pathlib import Path
import signal
import tempfile
import threading
from zoneinfo import ZoneInfo

ZONE = ZoneInfo("Asia/Shanghai")
HOME = Path(os.environ.get("CODEX_HOME", Path.home() / ".codex")).expanduser()
DATA = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local/share")) / "codex-token-calendar"
INDEX = DATA / "usage.json"
KEYS = ("total_tokens", "input_tokens", "cached_input_tokens", "output_tokens", "reasoning_output_tokens")
ZERO = (0,) * len(KEYS)
INTERVAL = 15
VERSION = 2


def log_key(name):
    """Store a pseudonymous identifier instead of a session filename."""
    return hashlib.sha256(os.fsencode(name)).hexdigest()


def now():
    return datetime.now(ZONE)


def counters(obj):
    return tuple(int(obj.get(k, 0)) for k in KEYS)


def add_event(entry, obj):
    payload = obj.get("payload")
    if obj.get("type") != "event_msg" or not isinstance(payload, dict) or payload.get("type") != "token_count":
        return
    info = payload.get("info")
    if not info:
        return
    stamp = datetime.fromisoformat(obj["timestamp"]).astimezone(ZONE)
    # Forked sessions may start with the parent's entire running balance.
    # The first last_token_usage belongs to this branch, the balance does not.
    total = info.get("total_token_usage")
    last = info.get("last_token_usage")
    if not total and not last:
        return
    prev = entry.get("previous")
    current = counters(total) if total else None
    if prev is not None and current and current[0] == prev[0]:
        return
    if prev is not None and current and current[0] > prev[0]:
        delta = tuple(max(0, x - y) for x, y in zip(current, prev))
    else:
        delta = counters(last) if last else (current if not entry.get("fork") or prev else ZERO)
    entry["previous"] = current
    if delta[0] <= 0:
        return
    hour = stamp.strftime("%Y-%m-%dT%H")
    bucket = entry["hours"].setdefault(hour, [0] * len(KEYS))
    for i, value in enumerate(delta):
        bucket[i] += value


def read_log(path, stat, old):
    compressed = path.suffix == ".zst"
    identity = [stat.st_dev, stat.st_ino, compressed]
    # Rebuild after compression, rotation, truncation or in-place replacement.
    append = (old and not compressed and identity == old["id"] and
              stat.st_size > old["size"] and old["offset"] <= old["size"])
    if append:
        entry = {**old, "hours": {k: v.copy() for k, v in old["hours"].items()}}
    else:
        entry = dict(id=identity, hours={}, offset=0, skipped=0)
    with (zstd.open if compressed else open)(path, "rb") as stream:
        if append:
            stream.seek(entry["offset"])
        for line in stream:
            # A live writer may have flushed only half a JSON object.
            if not line.endswith(b"\n") and not compressed:
                break
            entry["offset"] += len(line)
            prefix = line[:256]
            if b'"token_count"' not in prefix and b'"session_meta"' not in prefix:
                continue
            try:
                obj = json.loads(line)
                if obj.get("type") == "session_meta":
                    entry.setdefault("fork", bool(obj["payload"].get("forked_from_id")))
                else:
                    add_event(entry, obj)
            except (ValueError, AttributeError, TypeError, KeyError, OverflowError):
                entry["skipped"] += 1
    entry.update(size=stat.st_size, mtime=stat.st_mtime_ns)
    return entry


def load(path=INDEX):
    try:
        data = json.loads(path.read_bytes())
        if data.get("version") == 1 and isinstance(data["logs"], dict):
            data["logs"] = {log_key(k): v for k, v in data["logs"].items()}
            data["version"] = VERSION
            data["_migrated"] = True
        if data.get("version") == VERSION and isinstance(data["logs"], dict):
            return data
    except (OSError, ValueError, KeyError, AttributeError):
        pass
    return {"version": VERSION, "logs": {}}


def save(data, path):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        f.write(json.dumps(data, separators=(",", ":")).encode())
    os.replace(f.name, path)


def scan(data, home=HOME, path=INDEX):
    logs = data["logs"]
    files = {}
    errors = 0
    changed = data.pop("_migrated", False)
    for directory in (home / "sessions", home / "archived_sessions"):
        for file in directory.rglob("*.jsonl*"):
            if not file.name.endswith((".jsonl", ".jsonl.zst")) or file.is_symlink():
                continue
            # A move to archives or conversion to zstd must not create a second entry.
            sid = log_key(file.name.removesuffix(".zst").removesuffix(".jsonl"))
            if sid not in files or file.suffix == ".jsonl":
                files[sid] = file
    for sid, file in files.items():
        old = logs.get(sid)
        try:
            s = file.stat()
            if old and (s.st_size, s.st_mtime_ns, s.st_ino, s.st_dev, file.suffix == ".zst") == (
                    old["size"], old["mtime"], old["id"][1], old["id"][0], old["id"][2]):
                continue
            logs[sid] = read_log(file, s, old)
            changed = True
        except (OSError, EOFError, zstd.ZstdError):
            errors += 1
            logging.warning("Could not read a usage log")
    # Preserve previous totals when Codex cleans up an old log.
    warnings = errors + sum(entry["skipped"] for entry in logs.values())
    if changed or data.get("warnings") != warnings or not path.exists():
        data["warnings"] = warnings
        save(data, path)
    else:
        path.touch(exist_ok=True)


def aggregate(data):
    days = {}
    for log in data["logs"].values():
        seen = set()
        for key, values in log["hours"].items():
            day, hour = key.split("T")
            record = days.setdefault(day, dict(values=[0] * len(KEYS), hourly=[0] * 24, sessions=0))
            for i, v in enumerate(values):
                record["values"][i] += v
            record["hourly"][int(hour)] += values[0]
            if day not in seen:
                record["sessions"] += 1
                seen.add(day)
    return days


def run():
    os.umask(0o077)
    wake = threading.Event()
    signal.signal(signal.SIGUSR1, lambda *_: wake.set())
    data = load()
    while True:
        wake.clear()
        try:
            scan(data)
        except Exception:
            logging.error("Usage scan failed")
            data = load()
        wake.wait(INTERVAL)


if __name__ == "__main__":
    run()
