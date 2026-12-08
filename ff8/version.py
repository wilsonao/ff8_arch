"""The apworld's own version (archipelago.json), for the seed stamp in
slot_data and the client's mismatch warning."""
import json
import pkgutil


def _read() -> str:
    try:
        raw = pkgutil.get_data(__name__.rsplit(".", 1)[0], "archipelago.json")
        return str(json.loads(raw.decode("utf-8"))["world_version"]) if raw else ""
    except (OSError, ImportError, KeyError, ValueError):
        return ""


WORLD_VERSION = _read()


def minor(version: str) -> tuple[int, ...]:
    """(major, minor) of a "0.11.0" style version, () when unreadable."""
    try:
        return tuple(int(p) for p in version.split(".")[:2])
    except ValueError:
        return ()
