"""UTF-8 JSON Lines interface. One stateless snapshot per line."""
from __future__ import annotations

import json
import math
import sys
from dataclasses import asdict, fields

from . import Comment, Move, Profile, ScreenEvent, State, Timing, play, tick


def _read(cls, data):
    if not isinstance(data, dict):
        raise TypeError
    if cls in (State, Profile):
        data = {k: tuple(v) if isinstance(v, list) else v for k, v in data.items()}
    obj = cls(**data)
    for field in fields(obj):
        value = getattr(obj, field.name)
        if field.type == "float | None" and value is None:
            continue
        if field.type == "int" and type(value) is not int:
            raise TypeError
        if field.type in ("float", "float | None", "int"):
            if type(value) not in (float, int) or not math.isfinite(value):
                raise ValueError
        elif field.type == "bool" and type(value) is not bool:
            raise TypeError("boolean required")
        elif field.type == "str" and (type(value) is not str or len(value) > 4096):
            raise TypeError
        elif field.type == "tuple[str, ...]" and (
            not isinstance(value, (list, tuple)) or len(value) > 32
            or not all(isinstance(x, str) and len(x) <= (512 if field.name in ("utterances", "answered") else 100) for x in value)
        ):
            raise TypeError("short string array required")
        if field.type in ("int", "float") and value < 0:
            raise ValueError
        if field.name == "similarity" and not -1 <= value <= 1:
            raise ValueError
    return obj


def dispatch(packet, *, explain=False):
    if not isinstance(packet, dict):
        raise TypeError
    if "moves" in packet:
        if explain:
            raise ValueError("direction requires a stream snapshot")
        if (packet.keys() - {"moves", "flair", "danger"} or not isinstance(packet["moves"], list)
                or len(packet["moves"]) > 512):
            raise ValueError
        return play([Move(**m) for m in packet["moves"]], flair=packet.get("flair", 0.35),
                    danger=packet.get("danger", False))
    if packet.keys() - {"state", "timing", "comments", "screen", "profile"}:
        raise ValueError
    for key in ("comments", "screen"):
        if key in packet and (not isinstance(packet[key], list) or len(packet[key]) > 512):
            raise ValueError
    state = _read(Profile, packet.get("profile", {})).apply(_read(State, packet.get("state", {})))
    from .director import describe
    return (describe if explain else tick)(state, _read(Timing, packet.get("timing", {})),
                [_read(Comment, x) for x in packet.get("comments", [])],
                [_read(ScreenEvent, x) for x in packet.get("screen", [])])


def main():
    stream = sys.stdin.buffer
    limit = 524288
    while line := stream.readline(limit + 2):
        try:
            if len(line.removesuffix(b"\n").removesuffix(b"\r")) > limit:
                while line and not line.endswith(b"\n"):
                    line = stream.readline(limit)
                raise ValueError("line too large")
            result = asdict(dispatch(json.loads(line.decode("utf-8-sig"))))
        except (TypeError, ValueError, OverflowError, RecursionError):
            result = {"action": "wait", "reason": "invalid_input"}
        print(json.dumps(result, allow_nan=False), flush=True)


if __name__ == "__main__":
    main()
