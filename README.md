# Poe to Monica migration helper

This project exports your Poe chat history into:

- raw JSON backups
- one Markdown file per Poe chat
- larger Markdown chunks that you can upload to Monica
- a Monica prompt for turning the exported history into a memory summary

## Important limitation

Poe's official API is for building bots; it does not provide an official account-history export API. This script uses the unofficial `poe-api-wrapper`, which authenticates with your Poe browser cookies (`p-b` and `p-lat`). If Poe changes its website/API, the wrapper may break.

Monica appears to support importing files into Chat with Files, Memo, and Bot Knowledge, but there is no reliable public "import my Poe account" endpoint. The automated part here is exporting and packaging the Poe data. The Monica upload step is manual unless Monica adds or documents a suitable import API.

## Setup

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Open `.env` and put your Poe cookies here:

```env
POE_PB=your_pb_or_p-b_cookie_value
```

`POE_P_LAT` is optional. Add it if you can see a `p-lat` cookie. If Poe shows `m-lat` instead, either put that value in `POE_P_LAT` or use `POE_M_LAT`:

```env
POE_P_LAT=your_p-lat_cookie_value
# or
POE_M_LAT=your_m-lat_cookie_value
```

To find them:

1. Sign in at [https://poe.com/](https://poe.com/).
2. Open browser developer tools.
3. Go to Application/Storage, then Cookies, then `https://poe.com`.
4. Copy the value for `pb` or `p-b`.
5. If available, also copy `p-lat` or `m-lat`.

Cookies like `cf_bm` and `cf_clearance` are Cloudflare cookies. They are not the main Poe account token this script needs.

If Poe returns HTTP 403 or rate-limit errors even with valid Poe cookies, add the Cloudflare cookies too:

```env
POE_CF_BM=your___cf_bm_cookie_value
POE_CF_CLEARANCE=your_cf_clearance_cookie_value
```

Treat these like passwords. Anyone with these cookies may be able to access your Poe account session.

## Run

Try a small export first:

```powershell
python export_poe_history.py --max-chats 5
```

Then export everything:

```powershell
python export_poe_history.py
```

The exporter is resumable by default. If cookies expire or the run stops halfway, refresh the values in `.env` and run the same command again. Chats already saved in `exports/raw_json/` are skipped automatically.

To force a full re-export, use:

```powershell
python export_poe_history.py --no-resume
```

For Monica Chat with Files, keep chunks near the default `90000` characters:

```powershell
python export_poe_history.py --chunk-chars 90000
```

For Monica Bot Knowledge, you can usually use larger chunks:

```powershell
python export_poe_history.py --chunk-chars 900000
```

## Output

Files are written to `exports/`:

- `exports/chat_index.json`: list of Poe conversations
- `exports/raw_json/`: complete JSON backup per chat
- `exports/markdown_chats/`: readable Markdown per chat
- `exports/monica_chunks/`: files to upload to Monica
- `exports/monica_memory_prompt.md`: prompt to paste into Monica after uploading chunks

## Suggested Monica workflow

1. Upload files from `exports/monica_chunks/` to Monica Memo, Chat with Files, or a Bot Knowledge base.
2. Open `exports/monica_memory_prompt.md`.
3. Paste the prompt into Monica and ask it to create a stable memory summary.
4. Save the resulting summary into Monica Memo.

