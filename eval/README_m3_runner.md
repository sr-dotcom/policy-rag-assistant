# Milestone 3 — LLM Evaluation Runner

## Quick Start

### 1. Install Dependencies
```bash
pip install openai anthropic requests python-dotenv
```

### 2. Set Up Local Model (Ollama)

Model C runs locally via Ollama — no API key needed.

1. Install Ollama from https://ollama.ai
2. Pull the Llama model: `ollama pull llama3.1:8b`
3. Start Ollama server (if not auto-started): `ollama serve`
4. Verify it's running: `curl http://localhost:11434/api/tags`

Ollama runs locally with no API billing. Token usage may not be available in the output.

### 3. Set Up Cloud API Keys (optional for Models A & B)

Create a `.env` file in the repository root (not in `eval/`):

```
OPENAI_API_KEY=sk-...
ANTHROPIC_API_KEY=sk-ant-...
```

The `.env` file must be in the repo root, not in `eval/`. Add `.env` to your `.gitignore` — never commit API keys. Model C (Ollama) runs locally and needs no API key.

### 4. Run the Notebook
```bash
cd eval
jupyter notebook m3_llm_eval_runner.ipynb
```

Or open in VS Code, JupyterLab, etc.

## Provider Modes

The notebook automatically detects which providers are available:

| Scenario | Behavior |
|----------|----------|
| All keys + Ollama running | Full live mode (all 3 models) |
| Cloud keys only | Partial live mode (Models A & B only) |
| Ollama only | Partial live mode (Model C only) |
| No keys, no Ollama | Loads existing results from CSV |

## Submission-Safe Mode

The notebook is designed to be submission-safe:

- If no providers are available, the notebook automatically sets `RUN_LIVE_CALLS = False`
- It will not crash — instead, it loads existing results from `m3_raw_outputs.csv`
- It will never overwrite existing output files when no providers are available
- This allows graders to run the notebook without your API keys or Ollama

### What Happens Without Providers

| Cell | Behavior |
|------|----------|
| Cell 2 (Setup) | Prints provider availability status |
| Cell 5 (API Functions) | Functions defined but won't be called |
| Cell 6 (Run Tests) | Loads existing results from CSV instead |
| Cell 7 (Auto-Check) | Uses loaded check values |
| Cell 8 (Save) | Skips saving (preserves existing files) |
| Cell 9 (Summary) | Displays loaded results |

## Output Files

- `m3_raw_outputs.json` — Full results with all fields (JSON format)
- `m3_raw_outputs.csv` — Tabular results for easy viewing
- `m3_test_cases.json` — Test case definitions

Output files contain only model responses — never API keys.

## Models

| Model | Provider | API Key Required |
|-------|----------|------------------|
| gpt-4o-mini | OpenAI | Yes (OPENAI_API_KEY) |
| claude-3-5-sonnet-20240620 | Anthropic | Yes (ANTHROPIC_API_KEY) |
| llama3.1:8b | Ollama (Local) | No |

## Verification Test

Before submitting, verify the notebook works without any providers:

1. Stop Ollama: `ollama stop` or close the app
2. Rename `.env` to `.env.bak` (in repo root)
3. Restart Jupyter kernel
4. Run all cells
5. Confirm:
   - No crash
   - Warning message about no providers
   - Loads existing results from CSV
   - Displays summary table
6. Restore `.env.bak` to `.env` and restart Ollama

## Files to Submit

- `eval/m3_llm_eval_runner.ipynb`
- `eval/m3_test_cases.json`
- `eval/m3_raw_outputs.json`
- `eval/m3_raw_outputs.csv`
- `docs/milestones/m3_llm_experiments.md`

Do NOT submit `.env` or any file containing API keys.
