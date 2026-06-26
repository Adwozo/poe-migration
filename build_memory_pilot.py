from __future__ import annotations

import argparse
import json
import re
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any


DEFAULT_SOURCE_DIR = Path("exports/markdown_chats")
DEFAULT_OUTPUT_DIR = Path("exports/derived")
DEFAULT_LIMIT = 100
MAX_EXCERPT_CHARS = 700
MAX_MESSAGES_PER_CHAT = 8
MAX_MEMORY_CANDIDATES = 10
MAX_PREFERENCE_SIGNALS = 6
MAX_ASSISTANT_TAKEAWAYS = 5

STOPWORDS = {
    "and",
    "about",
    "after",
    "again",
    "also",
    "are",
    "but",
    "because",
    "before",
    "can",
    "could",
    "does",
    "for",
    "from",
    "have",
    "how",
    "like",
    "more",
    "need",
    "not",
    "please",
    "should",
    "was",
    "will",
    "just",
    "any",
    "who",
    "our",
    "its",
    "alot",
    "that",
    "the",
    "there",
    "this",
    "want",
    "what",
    "when",
    "where",
    "which",
    "with",
    "would",
    "you",
    "your",
}

CATEGORY_RULES = {
    "health/longevity": re.compile(
        r"\b(health|pain|acne|sleep|doctor|mental|ear|eardrum|alcohol|aging|longevity|fasting|workout|medicine)\b",
        re.I,
    ),
    "finance/investing": re.compile(
        r"\b(money|income|salary|budget|bank|financial|property|rent|mortgage|asset|invest|qqq|moat|gld|tlt|tax)\b",
        re.I,
    ),
    "relationships": re.compile(
        r"\b(girlfriend|gf|mother|maternal|team|friend|relationship|convincing|infj|enfj)\b",
        re.I,
    ),
    "work/career": re.compile(
        r"\b(work|career|job|email|grammar|agent|banking|engineer|morgan stanley|greenfield|wfh|team)\b",
        re.I,
    ),
    "tech/tools": re.compile(
        r"\b(app|pdf|png|iphone|photo|code|import|convert|cursor|python|ai|software|full stack)\b",
        re.I,
    ),
    "shopping/lifestyle": re.compile(
        r"\b(watch|seiko|orient|apartment|viewing|flower|lamp|sticker|travel|hotel|taipei|japan)\b",
        re.I,
    ),
}

MEMORY_PATTERNS = [
    re.compile(pattern, re.I)
    for pattern in [
        r"\bi am\b",
        r"\bi'm\b",
        r"\bi was born\b",
        r"\bborn in\b",
        r"\bi live\b",
        r"\bi am in\b",
        r"\bmy (?:salary|asset|assets|income|job|role|work|career|girlfriend|gf|parent|portfolio|investment|health)\b",
        r"\bmy .*?\bgf\b",
        r"\bmy .*?\bgirlfriend\b",
        r"\bworking at\b",
        r"\bworking as\b",
        r"\binvested in\b",
        r"\bi have been\b",
        r"\bi started\b",
        r"\bi prefer\b",
        r"\bi like\b",
        r"\bi want\b",
        r"\bi need\b",
    ]
]

PREFERENCE_PATTERNS = [
    re.compile(pattern, re.I)
    for pattern in [
        r"\bplease\b",
        r"\bhelp me\b",
        r"\bi want\b",
        r"\bgive your best guess\b",
        r"\bdouble check\b",
        r"\bsearch web\b",
        r"\bthrow .*preconception",
        r"\bbe honest\b",
        r"\bnope\b",
        r"\bthanks\b",
    ]
]


def truncate(text: str, max_chars: int = MAX_EXCERPT_CHARS) -> str:
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) <= max_chars:
        return text
    return text[: max_chars - 3].rstrip() + "..."


def dedupe_preserve_order(values: list[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        key = re.sub(r"\s+", " ", value.strip().lower())
        if not key or key in seen:
            continue
        seen.add(key)
        result.append(value.strip())
    return result


def split_candidate_units(text: str) -> list[str]:
    text = re.sub(r"\s+", " ", text).strip()
    parts = re.split(r"(?<=[.!?。！？])\s+|\n+|(?<=,)\s+(?=i\s)", text, flags=re.I)
    return [part.strip(" -") for part in parts if len(part.strip()) >= 8]


def remove_thinking_block(text: str) -> str:
    lines = text.splitlines()
    if not lines or not lines[0].strip().lower().startswith("*thinking"):
        return text

    index = 1
    while index < len(lines):
        stripped = lines[index].strip()
        if not stripped or stripped.startswith(">"):
            index += 1
            continue
        break
    return "\n".join(lines[index:]).strip()


def parse_chat(path: Path) -> dict[str, Any]:
    text = path.read_text(encoding="utf-8", errors="replace")
    title_match = re.search(r"^#\s+(.+)$", text, re.MULTILINE)
    bot_match = re.search(r"^- Poe bot:\s+`([^`]+)`", text, re.MULTILINE)
    chat_id_match = re.search(r"^- Poe chat id:\s+`([^`]+)`", text, re.MULTILINE)

    messages: list[dict[str, str]] = []
    pattern = re.compile(r"^##\s+(.+?)(?:\s+\(([^)]*)\))?\s*$", re.MULTILINE)
    matches = list(pattern.finditer(text))
    for index, match in enumerate(matches):
        start = match.end()
        end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
        body = text[start:end].strip()
        if body:
            messages.append(
                {
                    "author": match.group(1).strip(),
                    "created_at": (match.group(2) or "").strip(),
                    "text": body,
                }
            )

    title = title_match.group(1).strip() if title_match else path.stem
    bot = bot_match.group(1).strip() if bot_match else "unknown"
    chat_id = chat_id_match.group(1).strip() if chat_id_match else ""

    return {
        "path": path.as_posix(),
        "title": title,
        "bot": bot,
        "chat_id": chat_id,
        "messages": messages,
        "line_count": len(text.splitlines()),
        "char_count": len(text),
    }


def human_messages(chat: dict[str, Any]) -> list[dict[str, str]]:
    return [
        message
        for message in chat["messages"]
        if message["author"].lower() in {"human", "user"} or "andrew" in message["author"].lower()
    ]


def selected_excerpts(messages: list[dict[str, str]]) -> list[str]:
    if len(messages) <= MAX_MESSAGES_PER_CHAT:
        selected = messages
    else:
        first_count = MAX_MESSAGES_PER_CHAT // 2
        selected = messages[:first_count] + messages[-(MAX_MESSAGES_PER_CHAT - first_count) :]
    return [truncate(message["text"]) for message in selected if message["text"].strip()]


def memory_candidates(messages: list[dict[str, str]]) -> list[str]:
    candidates: list[str] = []
    for message in messages:
        for unit in split_candidate_units(message["text"]):
            if any(pattern.search(unit) for pattern in MEMORY_PATTERNS):
                candidates.append(truncate(unit, 350))
    return dedupe_preserve_order(candidates)[:MAX_MEMORY_CANDIDATES]


def preference_signals(messages: list[dict[str, str]]) -> list[str]:
    signals: list[str] = []
    for message in messages:
        for unit in split_candidate_units(message["text"]):
            if any(pattern.search(unit) for pattern in PREFERENCE_PATTERNS):
                signals.append(truncate(unit, 260))
    return dedupe_preserve_order(signals)[:MAX_PREFERENCE_SIGNALS]


def assistant_messages(chat: dict[str, Any]) -> list[dict[str, str]]:
    return [
        message
        for message in chat["messages"]
        if message["author"].lower() not in {"human", "user"} and "andrew" not in message["author"].lower()
    ]


def assistant_takeaways(chat: dict[str, Any]) -> list[str]:
    takeaways: list[str] = []
    for message in assistant_messages(chat):
        cleaned = remove_thinking_block(message["text"])
        heading_match = re.search(
            r"(?ims)^#{2,4}\s+(?:summary|verdict|conclusion|takeaway|the takeaway|next steps).*?(?=^#{2,4}\s+|\Z)",
            cleaned,
        )
        if heading_match:
            takeaways.append(truncate(heading_match.group(0), 500))
            continue

        paragraphs = [paragraph.strip() for paragraph in re.split(r"\n\s*\n", cleaned) if paragraph.strip()]
        if paragraphs:
            takeaways.append(truncate(paragraphs[-1], 500))

    return dedupe_preserve_order(takeaways)[-MAX_ASSISTANT_TAKEAWAYS:]


def keywords_for(text: str, limit: int = 10) -> list[str]:
    words = re.findall(r"[A-Za-z][A-Za-z0-9+.-]{2,}", text.lower())
    counts = Counter(word for word in words if word not in STOPWORDS)
    return [word for word, _count in counts.most_common(limit)]


def categories_for(text: str) -> list[str]:
    matches = [name for name, pattern in CATEGORY_RULES.items() if pattern.search(text)]
    return matches or ["other"]


def build_digest(chats: list[dict[str, Any]], output_dir: Path, limit: int) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)

    category_counts: Counter[str] = Counter()
    bot_counts: Counter[str] = Counter()
    keyword_counts: Counter[str] = Counter()
    manifest: list[dict[str, Any]] = []
    category_examples: dict[str, list[str]] = defaultdict(list)

    lines = [
        f"# Pilot Memory Digest ({len(chats)} chats)",
        "",
        "This is an extractive pilot digest. It is safe to review in chat because it contains compressed excerpts, not full chat logs.",
        "",
        "## Chat Summaries",
        "",
    ]

    for index, chat in enumerate(chats, start=1):
        humans = human_messages(chat)
        text_for_tags = " ".join([chat["title"], *(message["text"] for message in humans)])
        categories = categories_for(text_for_tags)
        keywords = keywords_for(text_for_tags)
        excerpts = selected_excerpts(humans)
        memories = memory_candidates(humans)
        preferences = preference_signals(humans)
        takeaways = assistant_takeaways(chat)

        bot_counts[chat["bot"]] += 1
        category_counts.update(categories)
        keyword_counts.update(keywords)
        for category in categories:
            if len(category_examples[category]) < 5:
                category_examples[category].append(chat["title"])

        manifest.append(
            {
                "path": chat["path"],
                "title": chat["title"],
                "bot": chat["bot"],
                "chat_id": chat["chat_id"],
                "categories": categories,
                "keywords": keywords,
                "memory_candidates": memories,
                "preference_signals": preferences,
                "message_count": len(chat["messages"]),
                "human_message_count": len(humans),
                "line_count": chat["line_count"],
                "char_count": chat["char_count"],
            }
        )

        lines.extend(
            [
                f"### {index}. {chat['title']}",
                "",
                f"- File: `{chat['path']}`",
                f"- Bot: `{chat['bot']}`",
                f"- Messages: {len(chat['messages'])}; human messages: {len(humans)}",
                f"- Categories: {', '.join(categories)}",
                f"- Keywords: {', '.join(keywords)}",
                "- Memory candidates:",
            ]
        )
        if memories:
            for memory in memories:
                lines.append(f"  - {memory}")
        else:
            lines.append("  - None detected.")

        lines.extend(
            [
                "- Preference / style signals:",
            ]
        )
        if preferences:
            for preference in preferences:
                lines.append(f"  - {preference}")
        else:
            lines.append("  - None detected.")

        lines.extend(
            [
                "- Assistant takeaways:",
            ]
        )
        if takeaways:
            for takeaway in takeaways:
                lines.append(f"  - {takeaway}")
        else:
            lines.append("  - None captured.")

        lines.extend(
            [
                "- User excerpts:",
            ]
        )
        if excerpts:
            for excerpt in excerpts:
                lines.append(f"  - {excerpt}")
        else:
            lines.append("  - No user-authored excerpt detected.")
        lines.append("")

    overview = [
        f"# Pilot Overview ({len(chats)} chats)",
        "",
        "## Category Counts",
        "",
        *[f"- {category}: {count}" for category, count in category_counts.most_common()],
        "",
        "## Bot Counts",
        "",
        *[f"- {bot}: {count}" for bot, count in bot_counts.most_common()],
        "",
        "## Top Keywords",
        "",
        *[f"- {word}: {count}" for word, count in keyword_counts.most_common(50)],
        "",
        "## Category Examples",
        "",
    ]
    for category, examples in sorted(category_examples.items()):
        overview.extend([f"### {category}", ""])
        overview.extend(f"- {example}" for example in examples)
        overview.append("")

    (output_dir / f"pilot_{limit}_digest.md").write_text("\n".join(lines).strip() + "\n", encoding="utf-8")
    (output_dir / f"pilot_{limit}_overview.md").write_text("\n".join(overview).strip() + "\n", encoding="utf-8")
    (output_dir / f"pilot_{limit}_manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Build a compact pilot digest from exported Poe Markdown chats.")
    parser.add_argument("--source-dir", type=Path, default=DEFAULT_SOURCE_DIR)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--limit", type=int, default=DEFAULT_LIMIT)
    parser.add_argument("--offset", type=int, default=0)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    files = sorted(args.source_dir.glob("*.md"))
    selected = files[args.offset : args.offset + args.limit]
    if not selected:
        raise SystemExit(f"No Markdown files found in {args.source_dir}")

    chats = [parse_chat(path) for path in selected]
    build_digest(chats, args.output_dir, args.limit)

    print(f"Processed {len(chats)} files from {args.source_dir}")
    print(f"Wrote digest files to {args.output_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
