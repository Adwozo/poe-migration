# Recovery Notes

Use this file if the assistant/chat context is lost.

## Current State

- Poe chat history has been exported successfully.
- Total exported chats: 1834.
- Raw backups are in `exports/raw_json/`.
- Readable per-chat Markdown files are in `exports/markdown_chats/`.
- Monica upload chunks are in `exports/monica_chunks/`.
- Poe credentials and browser cookies are in `.env`; treat it as secret and do not commit it.

## Goal

Compress the exported Poe chats into portable long-term memory/personality files for use with another LLM provider.

Do not load all Markdown chats into the assistant context. There are too many files and some are very large.

## Safe Workflow

1. Run a small pilot over 100 files:

   ```powershell
   .\.venv\Scripts\python.exe build_memory_pilot.py --limit 100
   ```

2. Review only the generated digest:

   ```text
   exports/derived/pilot_100_digest.md
   ```

3. If the pilot looks useful, scale up in batches:

   ```powershell
   .\.venv\Scripts\python.exe build_memory_pilot.py --limit 500
   .\.venv\Scripts\python.exe build_memory_pilot.py --limit 1834
   ```

4. Use the digest to create these final portable files:

   ```text
   exports/derived/memory_profile.md
   exports/derived/assistant_personality.md
   exports/derived/active_projects.md
   exports/derived/topic_index.md
   ```

## Important

- The first pass is extractive and conservative. It does not try to make final memory by itself.
- The final memory should be short, probably 2,000-8,000 words.
- Full chat history should remain a searchable archive, not permanent memory.
- If cookies expire, only the Poe export step needs fresh cookies; the memory compression step works from local files.
