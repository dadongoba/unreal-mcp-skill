"""Resolve UE external Actor packages against saved descriptors, without opening a map."""
import re

from .transport import ResponseTooLarge, ToolError

MAX_LEVELS = 8
LEVEL = "EditorToolset.LevelToolset"


def candidate_level(package):
    # ULevel's original and reduced layouts split a 25-character identifier
    # across two directories and a filename. The inferred level is only a hint.
    parts = package.split("/")
    if (len(parts) < 7 or parts[0] or parts[2].casefold() != "__externalactors__"
            or not all(re.fullmatch(r"[\w-]+", p) for p in [parts[1], *parts[3:-3]])):
        return None
    first, second, leaf = parts[-3:]
    if (len(first) not in (1, 2) or len(second) != 2 or len(first + second + leaf) != 25
            or not re.fullmatch(r"[a-zA-Z0-9]+", first + second + leaf)):
        return None
    return "/".join(["", parts[1], *parts[3:-3]])


def _index(read, level):
    rows = read(LEVEL, "FindActors", {"filter": {"levelPackage": level}})
    if not isinstance(rows, list):
        raise ValueError("Invalid saved Actor list")
    index = {}
    for row in rows:
        package = row.get("actorPackage") if isinstance(row, dict) else None
        if not isinstance(package, str):
            continue
        key = package.casefold()
        # Ambiguous descriptors must never be resolved by label or list order.
        if key in index:
            index[key] = None
            continue
        cls = row.get("class")
        index[key] = dict(level=level, actor=row.get("actorPath"), label=row.get("label"),
                          guid=row.get("guid"), class_path=cls.get("refPath") if isinstance(cls, dict) else None)
    return index


class SavedActors:
    """Cache successes and failures for just one registry walk."""

    def __init__(self, read):
        self.read = read
        self.levels = {}

    def resolve(self, package, level):
        key = level.casefold()
        if key not in self.levels:
            if len(self.levels) >= MAX_LEVELS:
                raise ValueError("Saved Actor level limit reached")
            try:
                self.levels[key] = _index(self.read, level)
            except (ToolError, ResponseTooLarge, ValueError) as exc:
                self.levels[key] = str(exc)[:240]
        index = self.levels[key]
        if isinstance(index, str):
            raise ValueError(index)
        actor = index.get(package.casefold())
        if not actor:
            raise ValueError("No unique saved Actor matches this package")
        path, cls = actor["actor"], actor["class_path"]
        if (not isinstance(path, str) or path.partition(".")[0].casefold() != key
                or ":" not in path or not isinstance(cls, str) or not cls.startswith("/")
                or not cls.partition(".")[2]):
            raise ValueError("Saved Actor has an inconsistent level path or class")
        return actor
