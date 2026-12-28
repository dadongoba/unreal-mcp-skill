"""Read published guidance without depending on a host's skill loader."""
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[2]
UE59_AUDIT = "references/validation/ue59-audit-cl61469031.csv"

# Historical evidence is readable by path, outside the default guidance search.
ARCHIVAL_PATHS = frozenset({
    "references/pitfalls_archive.md",
    "references/screen_control.md",
})

QUERY_ALIASES = {
    "能力边界": ("boundaries", "capability audit"),
    "蓝图": ("blueprint",),
    "变量": ("variable", "variables"),
    "编译": ("compile", "compilation"),
    "任务绑定": ("task binding", "task_id"),
    "批处理": ("batch", "commandlet"),
    "连接失败": ("connectivity", "connection"),
    "工具集": ("toolset", "toolsets"),
}


def documents(root=ROOT):
    root = Path(root).resolve()
    paths = [root / "SKILL.md", root / "schemas" / "experience.v1.json",
             root / "references/templates/README.md"]
    paths += sorted((root / "references").glob("ue*_baseline.json"))
    paths += sorted((root / "references").glob("*.md"))
    paths += sorted((root / "references" / "capabilities").glob("*.md"))
    paths += sorted((root / "references" / "validation").glob("*.md"))
    paths.append(root / UE59_AUDIT)
    paths += sorted((root / "references" / "templates").glob("*.txt"))
    # Inbox and candidates are deliberately absent: receiving a report is not verification.
    paths += sorted((root / "knowledge" / "published").glob("*.json"))
    return {p.relative_to(root).as_posix(): p for p in paths
            if p.is_file() and p.resolve().is_relative_to(root)}


def read(path="SKILL.md", offset=0, limit=12000, root=ROOT):
    paths = documents(root)
    if path not in paths:
        raise ValueError("Unknown published knowledge path; search available documents first")
    if not 0 <= offset <= 1000000 or not 1 <= limit <= 24000:
        raise ValueError("Invalid knowledge page range")
    content = paths[path].read_text(encoding="utf-8-sig")
    return {"path": path, "text": content[offset:offset + limit],
            "next_offset": offset + limit if offset + limit < len(content) else None,
            "instruction": "Respect each fact's confidence and engine/language applicability."}


def search(query, limit=8, root=ROOT, *, adapter=None):
    if not query.strip() or len(query) > 200 or not 1 <= limit <= 20:
        raise ValueError("Supply a 1-200 character query and limit 1-20")
    normalized = query.casefold().strip()
    words = re.findall(r"\d+(?:\.\d+)+|[\w-]+", normalized)
    words = [word for word in words if word not in {"ue", "the", "for", "and", "with"}] or words
    terms = set(words)
    adjacent = {" ".join(pair) for pair in zip(words, words[1:])}
    for label, aliases in QUERY_ALIASES.items():
        if label in query:
            terms.update(aliases)
    hits = []
    for name, path in documents(root).items():
        if name in ARCHIVAL_PATHS:
            continue
        if adapter == "ue58" and Path(name).name.startswith(("ue59", "ue57")):
            continue
        if adapter == "ue59" and (Path(name).name.startswith(("ue58", "ue57"))
                                  or name in {"references/tool_schemas.md", "references/dsl_syntax.md"}):
            continue
        content = path.read_text(encoding="utf-8-sig")
        if name == UE59_AUDIT:
            # Match one precise tool name, never return a block of unrelated CSV rows.
            offset = 0
            for line in content.splitlines(keepends=True):
                tool = line.partition(",")[0].casefold()
                if normalized in (tool, tool.rsplit(".", 1)[-1]) and "." in tool:
                    hits.append({"path": name, "score": 30, "offset": offset, "excerpt": line.strip()})
                offset += len(line)
            continue
        name_score = sum(2 for term in terms if term in name.casefold())
        best_score, best_offset = 0, 0
        for offset in range(0, len(content), 600):
            excerpt = content[offset:offset + 1000].casefold()
            score = sum(3 for term in terms if term in excerpt)
            score += sum(4 for phrase in adjacent if phrase in excerpt)
            if normalized in excerpt:
                score += 12
            if score > best_score:
                best_score, best_offset = score, offset
        score = name_score + best_score
        if score:
            if (adapter == "ue59" and Path(name).name.startswith("ue59")
                    or adapter == "ue58" and name in {"references/tool_schemas.md", "references/dsl_syntax.md",
                                                     "references/capabilities/blueprint.md"}):
                score += 8
            hits.append({"path": name, "score": score, "offset": best_offset,
                         "excerpt": content[best_offset:best_offset + 1000]})
    return {"matches": sorted(hits, key=lambda h: (-h["score"], h["path"]))[:limit],
            "scope": "Search covers active references and promoted knowledge. Historical evidence is readable by path."}
