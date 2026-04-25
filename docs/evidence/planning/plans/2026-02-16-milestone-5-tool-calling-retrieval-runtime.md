# Milestone 5: Tool Calling + Retrieval Runtime — Implementation Plan

**Goal:** Build the RAG retrieval runtime with Anthropic tool calling, Chroma vector store, OpenAI embeddings, and a Streamlit UI — all citation-first and evidence-grounded.

**Architecture:** User question enters Streamlit UI → `answer_pipeline.py` sends it to Claude Sonnet 4 with a `retrieve_policy_chunks` tool definition → Claude calls the tool → `retrieval.py` embeds the query via OpenAI and searches Chroma → chunks return to Claude → Claude generates a cited answer or "Not Found in official sources." → UI renders answer + citations panel.

**Tech Stack:** Python 3.12, anthropic SDK, openai SDK (embeddings only), chromadb (PersistentClient), streamlit, python-dotenv

---

### Task 1: Create project structure and requirements.txt

**Files:**
- Create: `data/source_registry.csv`
- Create: `data/chunks_metadata.json`
- Create: `index/.gitkeep`
- Create: `src/__init__.py`
- Create: `src/ingest.py` (empty placeholder)
- Create: `src/retrieval.py` (empty placeholder)
- Create: `src/tool_schema.py` (empty placeholder)
- Create: `src/answer_pipeline.py` (empty placeholder)
- Create: `app.py` (empty placeholder)
- Create: `requirements.txt`
- Modify: `.gitignore`

**Step 1: Create all directories and placeholder files**

```bash
mkdir -p data index src
touch src/__init__.py
```

**Step 2: Create `requirements.txt`**

```
anthropic>=0.79.0
openai>=1.0.0
chromadb>=0.5.0
streamlit>=1.30.0
python-dotenv>=1.0.0
```

**Step 3: Create `data/source_registry.csv`**

```csv
source_id,title,url_or_path,type,notes
```

(Header only — empty corpus for now.)

**Step 4: Create `data/chunks_metadata.json`**

```json
[]
```

**Step 5: Create `index/.gitkeep`**

Empty file so git tracks the directory.

**Step 6: Update `.gitignore`**

Append:

```
# M5 — Chroma index (generated at runtime)
index/chroma/
```

**Step 7: Create empty placeholder files**

Create `src/ingest.py`, `src/retrieval.py`, `src/tool_schema.py`, `src/answer_pipeline.py`, and `app.py` each with just a module docstring.

**Step 8: Install dependencies**

```bash
pip install -r requirements.txt
```

**Step 9: Commit**

```bash
git add data/ index/ src/ app.py requirements.txt .gitignore
git commit -m "M5: scaffold project structure, requirements, and source registry"
```

---

### Task 2: Implement `src/ingest.py`

**Files:**
- Implement: `src/ingest.py`

**Step 1: Write `src/ingest.py`**

Functions to implement:

1. `load_registry(path="data/source_registry.csv")` — reads CSV, returns list of dicts
2. `load_documents(registry)` — for each registry entry, reads file content; returns list of `{"source_id", "title", "text"}`
3. `chunk_documents(documents, chunk_size=800, overlap=100)` — splits each document's text into overlapping chunks; returns list of `{"chunk_id", "source_id", "title", "section", "page_or_anchor", "text"}`
4. `generate_embeddings(texts)` — calls OpenAI `text-embedding-3-small` with retry on 429; returns list of embedding vectors
5. `build_chroma_index(chunks, persist_directory="index/")` — creates/overwrites a Chroma collection using `PersistentClient`, stores chunk text + metadata + embeddings
6. `main()` — CLI entrypoint: load → chunk → embed → index → save `data/chunks_metadata.json`

Key details:
- Use `openai.OpenAI()` client; API key from env `OPENAI_API_KEY`
- Retry embedding calls up to 3 times on `RateLimitError` with exponential backoff
- Chroma collection name: `"policy_chunks"`
- Metadata fields stored in Chroma: `source_id`, `title`, `section`, `page_or_anchor`
- Write `data/chunks_metadata.json` with all chunk metadata (no embeddings)
- Use `logging` module, level INFO

**Step 2: Verify it runs with empty registry**

```bash
python -m src.ingest
```

Expected: logs "0 documents loaded", creates empty index, writes `[]` to chunks_metadata.json.

**Step 3: Commit**

```bash
git add src/ingest.py
git commit -m "M5: implement ingest pipeline (registry → chunk → embed → Chroma)"
```

---

### Task 3: Implement `src/retrieval.py`

**Files:**
- Implement: `src/retrieval.py`

**Step 1: Write `src/retrieval.py`**

Function to implement:

`retrieve_policy_chunks(query, top_k=4, persist_directory="index/")`

Steps:
1. Initialize `openai.OpenAI()` client
2. Embed `query` using `text-embedding-3-small` (with retry on 429)
3. Open Chroma `PersistentClient(path=persist_directory)`
4. Get collection `"policy_chunks"`; if collection is empty or doesn't exist, return `{"chunks": []}`
5. Query collection with embedding, `n_results=top_k`
6. Return:

```python
{
    "chunks": [
        {
            "text": "...",
            "source_title": "...",
            "section": "...",
            "page_or_anchor": "..."
        }
    ]
}
```

Key details:
- Share the same embedding retry logic as ingest (extract to a helper or duplicate — keep it simple)
- Handle `chromadb.errors.InvalidCollectionException` if collection doesn't exist
- Log query and number of results returned

**Step 2: Commit**

```bash
git add src/retrieval.py
git commit -m "M5: implement retrieval module (embed query → Chroma search → chunks)"
```

---

### Task 4: Implement `src/tool_schema.py`

**Files:**
- Implement: `src/tool_schema.py`

**Step 1: Write `src/tool_schema.py`**

Define a single constant `TOOLS` — a list with one Anthropic tool definition:

```python
TOOLS = [
    {
        "name": "retrieve_policy_chunks",
        "description": (
            "Search the approved UNC Charlotte academic policy document index. "
            "Returns the most relevant text chunks with source metadata for citation. "
            "You MUST call this tool before answering any policy question."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "The search query to find relevant policy passages."
                },
                "top_k": {
                    "type": "integer",
                    "description": "Number of chunks to retrieve (default 4).",
                    "default": 4
                }
            },
            "required": ["query"]
        }
    }
]
```

**Step 2: Commit**

```bash
git add src/tool_schema.py
git commit -m "M5: define Anthropic tool schema for retrieve_policy_chunks"
```

---

### Task 5: Implement `src/answer_pipeline.py`

**Files:**
- Implement: `src/answer_pipeline.py`
- Read: `prompts/system_policy.txt` (existing system prompt)

**Step 1: Write `src/answer_pipeline.py`**

Function to implement:

`run_pipeline(question: str) -> dict`

Returns: `{"answer": str, "citations": list[dict], "tool_calls": list}`

Pipeline logic:

1. Load `prompts/system_policy.txt` as system prompt
2. Create `anthropic.Anthropic()` client (uses `ANTHROPIC_API_KEY` env var)
3. Send initial message to `claude-sonnet-4-20250514` with:
   - system = system prompt text
   - messages = `[{"role": "user", "content": question}]`
   - tools = `TOOLS` from `tool_schema.py`
   - `tool_choice = {"type": "any"}` — force tool use
   - `max_tokens = 1024`
4. Parse response for `tool_use` block; extract `name` and `input`
5. Validate tool name is `"retrieve_policy_chunks"`
6. Call `retrieve_policy_chunks(query=input["query"], top_k=input.get("top_k", 4))`
7. If no chunks returned:
   - Return `{"answer": "Not Found in official sources.", "citations": [], "tool_calls": [...]}`
8. Otherwise, format chunks as context string:
   ```
   [Source: {title} — {section} — {page_or_anchor}]
   {text}
   ```
9. Send follow-up message to Claude with:
   - Same system prompt
   - Full message history including the tool_use and tool_result
   - The tool_result content = formatted context string
   - No tools (don't allow further tool calls)
   - `max_tokens = 1024`
10. Extract final text answer
11. Parse citations from answer using regex: `\[([^]]+—[^]]+—[^]]+)\]`
12. Return `{"answer": answer_text, "citations": citations_list, "tool_calls": tool_calls}`

Key details:
- If Claude doesn't call the tool (shouldn't happen with `tool_choice=any`), return Not Found
- If the Anthropic API call fails, log error and return Not Found
- Use `logging` module

**Step 2: Commit**

```bash
git add src/answer_pipeline.py
git commit -m "M5: implement answer pipeline (tool calling + citation enforcement)"
```

---

### Task 6: Implement `app.py` (Streamlit UI)

**Files:**
- Implement: `app.py`

**Step 1: Write `app.py`**

Streamlit app with:

1. Page config: title "UNC Charlotte Academic Policy Assistant", wide layout
2. Header with title and brief description
3. Text input for user question
4. "Ask" button
5. On submit:
   - Show spinner "Searching approved policy sources..."
   - Call `run_pipeline(question)`
   - Display answer in main area
   - Display citations in expandable sidebar/panel
6. If answer is "Not Found in official sources." — display it clearly
7. Footer note: "This assistant answers ONLY from approved university policy documents."

Key details:
- Use `st.set_page_config()` at top
- Use `st.columns()` or `st.expander()` for citations panel
- Load dotenv at top: `from dotenv import load_dotenv; load_dotenv()`
- No session state complexity — simple request/response

**Step 2: Verify it loads**

```bash
streamlit run app.py --server.headless true
```

Expected: App starts, shows UI. Submitting a question with empty index returns "Not Found in official sources."

**Step 3: Commit**

```bash
git add app.py
git commit -m "M5: implement Streamlit UI with answer display and citations panel"
```

---

### Task 7: Update `.gitignore` and final polish

**Files:**
- Modify: `.gitignore`
- Modify: `README.md` (add M5 quick-start section)

**Step 1: Ensure `.gitignore` covers runtime artifacts**

Append if not already present:
```
# M5
index/chroma/
data/chunks_metadata.json
```

`chunks_metadata.json` is generated by ingest, so gitignore it (we ship the empty template).

**Step 2: Add M5 quick-start to README.md**

Add a section under existing content:

```markdown
## Milestone 5 — Tool Calling + Retrieval Runtime

### Setup

```bash
pip install -r requirements.txt
```

### Ingest documents

1. Add source entries to `data/source_registry.csv`
2. Place document files in the paths referenced by the registry
3. Run: `python -m src.ingest`

### Run the assistant

```bash
streamlit run app.py
```

### Environment variables

Required in `.env`:
- `ANTHROPIC_API_KEY`
- `OPENAI_API_KEY`
```

**Step 3: Commit**

```bash
git add .gitignore README.md
git commit -m "M5: update gitignore and README with M5 quick-start"
```

---

## Summary of deliverables

| File | Purpose |
|------|---------|
| `requirements.txt` | Python dependencies |
| `data/source_registry.csv` | Approved source catalog (header-only template) |
| `data/chunks_metadata.json` | Generated chunk metadata (gitignored) |
| `index/.gitkeep` | Chroma persistent index directory |
| `src/__init__.py` | Package init |
| `src/ingest.py` | Registry → documents → chunks → embeddings → Chroma |
| `src/retrieval.py` | Query embedding → Chroma search → chunks |
| `src/tool_schema.py` | Anthropic tool definition for `retrieve_policy_chunks` |
| `src/answer_pipeline.py` | Full RAG pipeline with tool calling + citation enforcement |
| `app.py` | Streamlit UI |
