from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable
from urllib.parse import unquote


DEFAULT_OUTPUT_DIR = Path("exports")
DEFAULT_PAGE_SIZE = 50
DEFAULT_CHUNK_CHARS = 90_000


def configure_output_encoding() -> None:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")


def load_dotenv(path: Path) -> None:
    if not path.exists():
        return

    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue

        key, value = line.split("=", 1)
        key = key.strip().lstrip("\ufeff")
        value = value.strip().strip('"').strip("'")
        os.environ.setdefault(key, value)


def get_poe_tokens() -> dict[str, str]:
    load_dotenv(Path(".env"))

    p_b = unquote(os.getenv("POE_P_B", "").strip() or os.getenv("POE_PB", "").strip())
    p_lat = unquote(os.getenv("POE_P_LAT", "").strip() or os.getenv("POE_M_LAT", "").strip())
    tokens = {"p-b": p_b}
    if p_lat:
        tokens["p-lat"] = p_lat
        tokens["m-lat"] = p_lat

    formkey = unquote(os.getenv("POE_FORMKEY", "").strip())
    if formkey:
        tokens["formkey"] = formkey

    cf_bm = unquote(os.getenv("POE_CF_BM", "").strip() or os.getenv("POE___CF_BM", "").strip())
    cf_clearance = unquote(os.getenv("POE_CF_CLEARANCE", "").strip())
    if cf_bm and cf_clearance:
        tokens["__cf_bm"] = cf_bm
        tokens["cf_clearance"] = cf_clearance

    poe_formkey = unquote(os.getenv("POE_FORMKEY", "").strip())
    poe_tchannel = unquote(os.getenv("POE_TCHANNEL", "").strip())
    poe_revision = unquote(os.getenv("POE_REVISION", "").strip())
    poe_referer = unquote(os.getenv("POE_REFERER", "").strip())
    if poe_formkey:
        tokens["formkey"] = poe_formkey
    if poe_tchannel:
        tokens["poe-tchannel"] = poe_tchannel
    if poe_revision:
        tokens["poe-revision"] = poe_revision
    if poe_referer:
        tokens["referer"] = poe_referer

    if not p_b:
        raise SystemExit(
            "Missing Poe credential: POE_P_B or POE_PB\n"
            "Copy .env.example to .env and paste your Poe pb/p-b cookie there."
        )

    return tokens


def create_poe_client(poe_api_cls: type[Any], tokens: dict[str, str]) -> Any:
    """Create the wrapper client without websocket setup; history export only uses GraphQL."""

    def deferred_connect_ws(self: Any, *args: Any, **kwargs: Any) -> None:
        self.ws_connecting = False
        self.ws_connected = False

    poe_api_cls.connect_ws = deferred_connect_ws
    client = poe_api_cls(tokens=tokens)

    if tokens.get("m-lat"):
        client.client.cookies.update({"m-lat": tokens["m-lat"]})

    apply_browser_headers(client, tokens)
    return client


def apply_browser_headers(client: Any, tokens: dict[str, str]) -> None:
    client.client.headers.update(
        {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:150.0) "
                "Gecko/20100101 Firefox/150.0"
            ),
            "Accept": "*/*",
            "Accept-Language": "en-US,en;q=0.9",
            "Origin": "https://poe.com",
            "Referer": tokens.get("referer", "https://poe.com/"),
            "Sec-Fetch-Dest": "empty",
            "Sec-Fetch-Mode": "cors",
            "Sec-Fetch-Site": "same-origin",
            "DNT": "1",
            "Sec-GPC": "1",
        }
    )
    if tokens.get("poe-tchannel"):
        client.client.headers["Poe-Tchannel"] = tokens["poe-tchannel"]
    if tokens.get("poe-revision"):
        client.client.headers["Poe-Revision"] = tokens["poe-revision"]

    original_post = client.client.post

    def browser_like_post(url: str, *args: Any, **kwargs: Any) -> Any:
        headers = dict(kwargs.pop("headers", {}) or {})
        data = kwargs.get("data")
        query_name = None
        if isinstance(data, (bytes, bytearray)):
            data = data.decode("utf-8", errors="ignore")
        if isinstance(data, str) and data.lstrip().startswith("{"):
            try:
                payload = json.loads(data)
                query_name = payload.get("queryName")
            except json.JSONDecodeError:
                query_name = None

        if "/api/gql_POST" in url and query_name:
            headers.update(
                {
                    "PoeGraphQL": "1",
                    "Poe-QueryName": query_name,
                }
            )
            if tokens.get("poe-tchannel"):
                headers["Poe-Tchannel"] = tokens["poe-tchannel"]
            if tokens.get("poe-revision"):
                headers["Poe-Revision"] = tokens["poe-revision"]

        return original_post(url, *args, headers=headers, **kwargs)

    client.client.post = browser_like_post


def safe_filename(value: str, fallback: str = "untitled") -> str:
    value = re.sub(r"[^\w\-. ]+", "_", value or fallback, flags=re.UNICODE)
    value = re.sub(r"\s+", " ", value).strip()
    return value[:120] or fallback


def chat_export_stem(index: int, chat: dict[str, Any]) -> str:
    title = chat.get("title") or "Untitled"
    bot = chat.get("bot") or "unknown"
    chat_id = chat.get("chatId") or chat.get("chatCode") or str(index)
    return safe_filename(f"{index:04d}_{bot}_{chat_id}_{title}")


def existing_export_paths(chat: dict[str, Any], raw_dir: Path) -> list[Path]:
    chat_id = chat.get("chatId")
    chat_code = chat.get("chatCode")
    paths: list[Path] = []
    if chat_id:
        paths.extend(raw_dir.glob(f"*_{chat_id}_*.json"))
    if chat_code:
        paths.extend(raw_dir.glob(f"*_{chat_code}_*.json"))
    return paths


def collect_markdown_files(markdown_dir: Path) -> list[Path]:
    return sorted(markdown_dir.glob("*.md"))


def poe_timestamp_to_iso(value: Any) -> str | None:
    if value is None:
        return None

    try:
        number = float(value)
    except (TypeError, ValueError):
        return None

    # Poe currently returns creationTime as microseconds in wrapper examples.
    if number > 10_000_000_000_000:
        number = number / 1_000_000
    elif number > 10_000_000_000:
        number = number / 1_000

    return datetime.fromtimestamp(number, tz=timezone.utc).isoformat()


def flatten_history(history_data: dict[str, list[dict[str, Any]]]) -> list[dict[str, Any]]:
    chats: list[dict[str, Any]] = []
    for bot, bot_chats in history_data.items():
        for chat in bot_chats or []:
            item = dict(chat)
            item["bot"] = bot
            chats.append(item)
    return chats


def fetch_chat_index(client: Any, page_size: int, max_chats: int | None) -> list[dict[str, Any]]:
    chats: list[dict[str, Any]] = []
    cursor: str | None = None
    seen_cursors: set[str] = set()

    while True:
        kwargs: dict[str, Any] = {"count": page_size}
        if cursor:
            kwargs["cursor"] = cursor

        response = client.get_chat_history(**kwargs)
        chats.extend(flatten_history(response.get("data", {})))

        if max_chats and len(chats) >= max_chats:
            return chats[:max_chats]

        next_cursor = response.get("cursor")
        if not next_cursor or next_cursor in seen_cursors:
            return chats

        seen_cursors.add(next_cursor)
        cursor = next_cursor


def normalize_message(message: dict[str, Any]) -> dict[str, Any]:
    normalized = dict(message)
    normalized["created_at"] = poe_timestamp_to_iso(message.get("creationTime"))
    return normalized


def current_message_author(message: dict[str, Any], fallback_bot: str) -> str:
    if message.get("author"):
        return str(message["author"])
    if message.get("authorUser"):
        return "human"

    bot = message.get("bot")
    if isinstance(bot, dict):
        return (
            bot.get("displayName")
            or bot.get("deletionDisplayName")
            or bot.get("handle")
            or fallback_bot
        )

    return fallback_bot


def fetch_messages(client: Any, chat: dict[str, Any]) -> list[dict[str, Any]]:
    chat_node_id = chat.get("id")
    if not chat_node_id:
        raise ValueError(f"Chat has no node id: {chat}")

    cursor = None
    all_edges: list[dict[str, Any]] = []
    while True:
        response_json = client.send_request(
            "gql_POST",
            "ChatListPaginationQuery",
            {"count": 100, "cursor": cursor, "id": chat_node_id},
        )
        connection = response_json["data"]["node"]["messagesConnection"]
        edges = connection.get("edges") or []
        all_edges = edges + all_edges

        page_info = connection.get("pageInfo") or {}
        if not page_info.get("hasPreviousPage") or not edges:
            break
        cursor = page_info.get("startCursor")

    messages: list[dict[str, Any]] = []
    for edge in all_edges:
        node = edge.get("node") or {}
        message = {
            "author": current_message_author(node, fallback_bot=chat.get("bot") or "bot"),
            "text": node.get("text") or "",
            "messageId": node.get("messageId"),
            "contentType": node.get("contentType"),
            "state": node.get("state"),
            "creationTime": node.get("creationTime"),
            "id": node.get("id"),
        }
        messages.append(normalize_message(message))

    return messages


def render_chat_markdown(chat: dict[str, Any], messages: Iterable[dict[str, Any]]) -> str:
    title = chat.get("title") or "Untitled"
    bot = chat.get("bot") or "unknown"
    chat_id = chat.get("chatId") or ""
    chat_code = chat.get("chatCode") or ""

    lines = [
        f"# {title}",
        "",
        f"- Poe bot: `{bot}`",
        f"- Poe chat id: `{chat_id}`",
        f"- Poe chat code: `{chat_code}`",
        "",
    ]

    for message in messages:
        author = message.get("author") or "unknown"
        created_at = message.get("created_at")
        text = (message.get("text") or "").strip()

        heading = f"## {author}"
        if created_at:
            heading += f" ({created_at})"

        lines.extend([heading, "", text, ""])

    return "\n".join(lines).strip() + "\n"


def write_monica_chunks(markdown_files: list[Path], chunks_dir: Path, chunk_chars: int) -> list[Path]:
    chunks_dir.mkdir(parents=True, exist_ok=True)
    chunk_paths: list[Path] = []
    current_parts: list[str] = []
    current_size = 0

    def flush() -> None:
        nonlocal current_parts, current_size
        if not current_parts:
            return
        path = chunks_dir / f"poe_history_chunk_{len(chunk_paths) + 1:03d}.md"
        path.write_text("\n\n---\n\n".join(current_parts).strip() + "\n", encoding="utf-8")
        chunk_paths.append(path)
        current_parts = []
        current_size = 0

    for markdown_file in markdown_files:
        content = markdown_file.read_text(encoding="utf-8")
        if current_parts and current_size + len(content) > chunk_chars:
            flush()

        current_parts.append(content)
        current_size += len(content)

    flush()
    return chunk_paths


def write_monica_prompt(output_dir: Path, chunk_paths: list[Path]) -> Path:
    prompt_path = output_dir / "monica_memory_prompt.md"
    chunk_list = "\n".join(f"- `{path.as_posix()}`" for path in chunk_paths)
    prompt_path.write_text(
        (
            "# Monica migration prompt\n\n"
            "Upload the exported Poe Markdown chunk files to Monica first, then paste this prompt:\n\n"
            "```text\n"
            "These files are my exported Poe chat history. Please analyze them and build a concise long-term memory profile for me.\n\n"
            "Focus on:\n"
            "1. My stable personal preferences, working style, language preferences, and recurring constraints.\n"
            "2. Active projects, goals, decisions, unresolved tasks, and important context I may expect you to remember.\n"
            "3. People, organizations, tools, repositories, or systems that appear repeatedly.\n"
            "4. Anything that should not be treated as a stable memory because it was temporary, uncertain, or contradicted later.\n\n"
            "Return a structured memory summary that I can save into Monica Memo. Keep private/sensitive content concise and avoid copying secrets verbatim.\n"
            "```\n\n"
            "Generated chunk files:\n"
            f"{chunk_list}\n"
        ),
        encoding="utf-8",
    )
    return prompt_path


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Export Poe chat history into JSON and Monica-friendly Markdown files."
    )
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--page-size", type=int, default=DEFAULT_PAGE_SIZE)
    parser.add_argument("--max-chats", type=int, default=None, help="Export only the newest N chats.")
    parser.add_argument(
        "--chunk-chars",
        type=int,
        default=DEFAULT_CHUNK_CHARS,
        help="Approximate max characters per Monica Markdown chunk.",
    )
    parser.add_argument(
        "--sleep",
        type=float,
        default=0.5,
        help="Seconds to pause between chat message fetches.",
    )
    parser.add_argument(
        "--no-resume",
        action="store_true",
        help="Re-export chats even if raw JSON already exists.",
    )
    return parser.parse_args()


def main() -> int:
    configure_output_encoding()
    args = parse_args()

    try:
        from poe_api_wrapper import PoeApi
    except ImportError:
        print("Missing dependency. Run: python -m pip install -r requirements.txt", file=sys.stderr)
        return 1

    tokens = get_poe_tokens()
    client = create_poe_client(PoeApi, tokens)

    output_dir: Path = args.output_dir
    raw_dir = output_dir / "raw_json"
    markdown_dir = output_dir / "markdown_chats"
    chunks_dir = output_dir / "monica_chunks"
    raw_dir.mkdir(parents=True, exist_ok=True)
    markdown_dir.mkdir(parents=True, exist_ok=True)

    print("Fetching Poe chat index...")
    chats = fetch_chat_index(client, page_size=args.page_size, max_chats=args.max_chats)
    (output_dir / "chat_index.json").write_text(
        json.dumps(chats, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"Found {len(chats)} chats.")

    skipped = 0
    exported = 0
    failures: list[dict[str, Any]] = []

    for index, chat in enumerate(chats, start=1):
        title = chat.get("title") or "Untitled"
        bot = chat.get("bot") or "unknown"
        basename = chat_export_stem(index, chat)
        existing_paths = existing_export_paths(chat, raw_dir)

        if existing_paths and not args.no_resume:
            skipped += 1
            print(f"[{index}/{len(chats)}] Skipping existing {bot}: {title}")
            continue

        print(f"[{index}/{len(chats)}] Exporting {bot}: {title}")
        try:
            messages = fetch_messages(client, chat)
        except Exception as exc:  # noqa: BLE001 - keep exporting remaining chats.
            failures.append({"chat": chat, "error": repr(exc)})
            print(f"  failed: {exc}", file=sys.stderr)
            continue

        raw_payload = {"chat": chat, "messages": messages}
        (raw_dir / f"{basename}.json").write_text(
            json.dumps(raw_payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

        markdown_path = markdown_dir / f"{basename}.md"
        markdown_path.write_text(render_chat_markdown(chat, messages), encoding="utf-8")
        exported += 1

        if args.sleep:
            time.sleep(args.sleep)

    markdown_files = collect_markdown_files(markdown_dir)
    chunk_paths = write_monica_chunks(markdown_files, chunks_dir, args.chunk_chars)
    prompt_path = write_monica_prompt(output_dir, chunk_paths)

    if failures:
        (output_dir / "failures.json").write_text(
            json.dumps(failures, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    else:
        failures_path = output_dir / "failures.json"
        if failures_path.exists():
            failures_path.unlink()

    print("\nDone.")
    print(f"- Exported this run: {exported}")
    print(f"- Skipped existing: {skipped}")
    print(f"- Raw JSON: {raw_dir}")
    print(f"- Per-chat Markdown: {markdown_dir}")
    print(f"- Monica upload chunks: {chunks_dir}")
    print(f"- Monica memory prompt: {prompt_path}")
    if failures:
        print(f"- Failures: {len(failures)} chats; see {output_dir / 'failures.json'}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
