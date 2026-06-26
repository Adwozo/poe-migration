from __future__ import annotations

import argparse
import json
import re
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any


DEFAULT_MANIFEST = Path("exports/derived/pilot_1834_manifest.json")
DEFAULT_OUTPUT_DIR = Path("exports/derived")

THEME_RULES = {
    "identity_and_location": re.compile(r"\b(born|1997|hk|hong kong|cantonese|taiwan|japan)\b", re.I),
    "work_and_career": re.compile(
        r"\b(work|working|career|engineer|full stack|morgan stanley|contract|salary|green field|greenfield|wfh|team|banking)\b",
        re.I,
    ),
    "finance_and_investing": re.compile(
        r"\b(asset|assets|salary|income|invest|portfolio|qqq|moat|gld|tlt|stock|tax|rent|budget|property|car)\b",
        re.I,
    ),
    "health_and_longevity": re.compile(
        r"\b(aging|longevity|sleep|health|pain|fasting|workout|exercise|acne|doctor|mental|alcohol|ear|eardrum)\b",
        re.I,
    ),
    "relationships": re.compile(r"\b(gf|girlfriend|enfj|infj|mother|parent|relationship|love|dating|team)\b", re.I),
    "tools_and_workflow": re.compile(
        r"\b(ai|cursor|python|code|app|pdf|png|iphone|import|convert|kotlin|software|file|script)\b",
        re.I,
    ),
}

STYLE_RULES = {
    "wants_direct_answers": re.compile(r"\b(best guess|estimate|be honest|direct|realistic|probability|chance)\b", re.I),
    "pushes_assumptions": re.compile(
        r"\b(throw .*preconception|old school|not accurate|challenge|push back|why do you think|double check)\b",
        re.I,
    ),
    "likes_actionable_help": re.compile(r"\b(help me|can you help|please update|make it|run|fix|convert|import)\b", re.I),
    "values_verification": re.compile(r"\b(search web|double check|verify|check|investigation|source)\b", re.I),
    "polite_casual_tone": re.compile(r"\b(thanks|thank you|rightttt|ahh|yea|nope)\b", re.I),
}

NOISY_MEMORY_PATTERNS = [
    re.compile(r"^give your best guess\b", re.I),
    re.compile(r"^help me\b", re.I),
    re.compile(r"^can you\b", re.I),
    re.compile(r"^please\b", re.I),
    re.compile(r"^why do you think\b", re.I),
]


def normalize_text(text: str) -> str:
    text = re.sub(r"\s+", " ", text).strip()
    return text


def clean_bullet(text: str, max_chars: int = 360) -> str:
    text = normalize_text(text)
    if len(text) <= max_chars:
        return text
    return text[: max_chars - 3].rstrip() + "..."


def is_noisy_memory(text: str) -> bool:
    return any(pattern.search(text.strip()) for pattern in NOISY_MEMORY_PATTERNS)


def themes_for(text: str) -> list[str]:
    matches = [theme for theme, pattern in THEME_RULES.items() if pattern.search(text)]
    return matches or ["miscellaneous"]


def style_tags_for(text: str) -> list[str]:
    return [style for style, pattern in STYLE_RULES.items() if pattern.search(text)]


def source_label(item: dict[str, Any]) -> str:
    title = item.get("title") or "Untitled"
    path = item.get("path") or ""
    return f"{title} ({path})"


def load_manifest(path: Path) -> list[dict[str, Any]]:
    return json.loads(path.read_text(encoding="utf-8"))


def collect_memory(manifest: list[dict[str, Any]]) -> tuple[dict[str, list[dict[str, str]]], Counter[str]]:
    grouped: dict[str, list[dict[str, str]]] = defaultdict(list)
    theme_counts: Counter[str] = Counter()

    for item in manifest:
        for raw in item.get("memory_candidates", []):
            text = clean_bullet(raw)
            if is_noisy_memory(text):
                continue
            themes = themes_for(text)
            theme_counts.update(themes)
            for theme in themes:
                grouped[theme].append({"text": text, "source": source_label(item)})

    return grouped, theme_counts


def collect_style(manifest: list[dict[str, Any]]) -> tuple[dict[str, list[dict[str, str]]], Counter[str]]:
    grouped: dict[str, list[dict[str, str]]] = defaultdict(list)
    style_counts: Counter[str] = Counter()

    for item in manifest:
        texts = [*item.get("preference_signals", []), *item.get("memory_candidates", [])]
        for raw in texts:
            text = clean_bullet(raw, max_chars=260)
            tags = style_tags_for(text)
            style_counts.update(tags)
            for tag in tags:
                grouped[tag].append({"text": text, "source": source_label(item)})

    return grouped, style_counts


def collect_topics(manifest: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    topics: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for item in manifest:
        for category in item.get("categories", ["other"]):
            topics[category].append(
                {
                    "title": item.get("title") or "Untitled",
                    "path": item.get("path") or "",
                    "keywords": item.get("keywords", []),
                    "message_count": item.get("message_count", 0),
                }
            )
    return topics


def unique_examples(examples: list[dict[str, str]], limit: int) -> list[dict[str, str]]:
    seen: set[str] = set()
    result: list[dict[str, str]] = []
    for example in examples:
        key = example["text"].lower()
        if key in seen:
            continue
        seen.add(key)
        result.append(example)
        if len(result) >= limit:
            break
    return result


def write_memory_profile(
    output_dir: Path,
    grouped_memory: dict[str, list[dict[str, str]]],
    theme_counts: Counter[str],
) -> None:
    theme_order = [
        "identity_and_location",
        "work_and_career",
        "finance_and_investing",
        "health_and_longevity",
        "relationships",
        "tools_and_workflow",
        "miscellaneous",
    ]
    names = {
        "identity_and_location": "Identity And Location",
        "work_and_career": "Work And Career",
        "finance_and_investing": "Finance And Investing",
        "health_and_longevity": "Health And Longevity",
        "relationships": "Relationships",
        "tools_and_workflow": "Tools And Workflow",
        "miscellaneous": "Miscellaneous",
    }

    lines = [
        "# Portable Memory Profile",
        "",
        "This is a machine-generated draft from exported Poe chats. Review before importing into another LLM memory system.",
        "",
        "## How To Use",
        "",
        "- Import only facts you still want an assistant to remember.",
        "- Remove anything too sensitive, outdated, or wrong.",
        "- Prefer the short bullets over the evidence notes when pasting into limited memory fields.",
        "",
    ]

    for theme in theme_order:
        examples = unique_examples(grouped_memory.get(theme, []), limit=35)
        if not examples:
            continue
        lines.extend([f"## {names[theme]}", "", f"Detected evidence count: {theme_counts[theme]}", ""])
        for example in examples:
            lines.append(f"- {example['text']}")
            lines.append(f"  Source: {example['source']}")
        lines.append("")

    output_dir.joinpath("memory_profile.md").write_text("\n".join(lines).strip() + "\n", encoding="utf-8")


def write_personality(
    output_dir: Path,
    grouped_style: dict[str, list[dict[str, str]]],
    style_counts: Counter[str],
) -> None:
    descriptions = {
        "wants_direct_answers": "Give direct estimates, probabilities, and tradeoffs when the user asks for judgment.",
        "pushes_assumptions": "Expect the user to challenge stale assumptions; be willing to update the model when evidence changes.",
        "likes_actionable_help": "Prefer concrete actions, scripts, commands, and next steps over abstract advice.",
        "values_verification": "Verify important claims, double-check outputs, and cite the basis for conclusions when possible.",
        "polite_casual_tone": "Use a friendly, casual tone; the user often writes quickly and appreciates practical help.",
    }

    lines = [
        "# Assistant Personality / Instruction Draft",
        "",
        "Use this as a portable custom instruction draft for a future assistant.",
        "",
        "## Core Style",
        "",
    ]
    for key, description in descriptions.items():
        count = style_counts.get(key, 0)
        if count:
            lines.append(f"- {description} Evidence count: {count}.")
    lines.extend(["", "## Evidence Examples", ""])

    for key, description in descriptions.items():
        examples = unique_examples(grouped_style.get(key, []), limit=8)
        if not examples:
            continue
        title = key.replace("_", " ").title()
        lines.extend([f"### {title}", "", description, ""])
        for example in examples:
            lines.append(f"- {example['text']}")
            lines.append(f"  Source: {example['source']}")
        lines.append("")

    output_dir.joinpath("assistant_personality.md").write_text("\n".join(lines).strip() + "\n", encoding="utf-8")


def write_topic_index(output_dir: Path, topics: dict[str, list[dict[str, Any]]]) -> None:
    lines = [
        "# Topic Index",
        "",
        "Use this as a navigation map for the full exported archive.",
        "",
    ]
    for category, items in sorted(topics.items(), key=lambda pair: (-len(pair[1]), pair[0])):
        lines.extend([f"## {category}", "", f"Chats: {len(items)}", ""])
        for item in items[:120]:
            keywords = ", ".join(item["keywords"][:8])
            lines.append(f"- `{item['path']}` - {item['title']} ({item['message_count']} messages; {keywords})")
        if len(items) > 120:
            lines.append(f"- ... {len(items) - 120} more")
        lines.append("")

    output_dir.joinpath("topic_index.md").write_text("\n".join(lines).strip() + "\n", encoding="utf-8")


def write_summary_json(
    output_dir: Path,
    grouped_memory: dict[str, list[dict[str, str]]],
    grouped_style: dict[str, list[dict[str, str]]],
    theme_counts: Counter[str],
    style_counts: Counter[str],
) -> None:
    payload = {
        "theme_counts": dict(theme_counts),
        "style_counts": dict(style_counts),
        "memory_examples": {key: unique_examples(value, limit=50) for key, value in grouped_memory.items()},
        "style_examples": {key: unique_examples(value, limit=20) for key, value in grouped_style.items()},
    }
    output_dir.joinpath("portable_memory_summary.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Build portable memory/personality files from the Poe digest manifest.")
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    args.output_dir.mkdir(parents=True, exist_ok=True)

    manifest = load_manifest(args.manifest)
    grouped_memory, theme_counts = collect_memory(manifest)
    grouped_style, style_counts = collect_style(manifest)
    topics = collect_topics(manifest)

    write_memory_profile(args.output_dir, grouped_memory, theme_counts)
    write_personality(args.output_dir, grouped_style, style_counts)
    write_topic_index(args.output_dir, topics)
    write_summary_json(args.output_dir, grouped_memory, grouped_style, theme_counts, style_counts)

    print(f"Read {len(manifest)} manifest entries")
    print(f"Wrote portable memory files to {args.output_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
