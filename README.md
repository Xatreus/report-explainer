# Report Explainer

[![Tests](https://github.com/Xatreus/report-explainer/actions/workflows/tests.yml/badge.svg?branch=main)](https://github.com/Xatreus/report-explainer/actions/workflows/tests.yml) · [Quick start](#quick-start) · [Try the examples](#try-the-examples) · [Optional AI](#optional-ai) · [Privacy](#privacy-and-limits) · [MIT license](LICENSE)

**Read a report, check a claim and see what changed.** Open a PDF, upload a text file or paste a section. Report Explainer selects key passages, identifies figures and links each result back to the text. Compare two periods, search across reports and export your findings.

The core reader works locally without an account, an API key or a model download. Optional AI explanations use only the providers you enable.

![Report Explainer showing the fictional Northstar Q2 report with clickable revenue, expense, conversion and delivery figures, and source tags on the brief](docs/overview.png)

[See the comparison view](docs/compare.png) · [See the mobile layout](docs/mobile.png)

## Quick start

Use Git and Python 3.11 or newer. The test workflow runs Python 3.12. Run these commands from a terminal.

```sh
git clone https://github.com/Xatreus/report-explainer.git
cd report-explainer
python -m venv .venv
```

If your system uses `python3`, use `python3 -m venv .venv` for the last command. Choose the commands for your operating system below. No environment activation or JavaScript build is required.

**Windows PowerShell**

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe app.py
```

**macOS or Linux**

```sh
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python app.py
```

Open **[http://127.0.0.1:8501](http://127.0.0.1:8501)** on the same computer. Keep the terminal open. Press **Ctrl+C** to stop the server. To start it again, repeat the `app.py` command.

**Upgrading from Streamlit?** Back up your local database, install the current requirements and use the new launch command. The app still reads the SQLite library. Earlier indexes without a model identifier remain searchable by keyword. The reader generates fresh local briefs from the indexed text.

## Try the examples

Two [fictional Northstar Retail reports](sample_reports/) are ready in the sidebar. On narrow screens, open the menu at the top left.

1. Open **Northstar Retail · Q2**. Select **Revenue** to read the original sentence and a plain-language definition. Source tags such as **S3** identify a passage within a report. PDF sources also show the page number when available.
2. Select **Ask this report** and enter *What share of purchases came from the top two suppliers?* Check the passage reporting **39%**. Expand **Search scope and options** to include the Q1 report, which says **42%**.
3. In **Compare**, put Q1 on the left and Q2 on the right. Revenue moved from **$12.4M to $13.1M**, a **5.65%** increase. The conversion rate rose from **3.8% to 4.0%**, a change of **0.2 percentage points**. Use the arrows to reverse the baseline.
4. In **Insights**, choose reports, switch metrics or filter risk excerpts for *supplier*. Open **Sources** to search one report's full set of indexed passages.
5. Use **Export** to download a plain-text copy of the current view's results. Review the file before sharing it.

## Read your own report

Select **Add report**. Drop PDF or TXT files into the upload area, or choose **Paste text** and give the report a title. Select **Read report**.

| Choice | What happens |
| --- | --- |
| Leave saving off | The report stays in server memory until you remove it or stop the app. Closing the browser tab does not stop the server. |
| Select **Save to my local library** | The extracted text and index are saved in SQLite and available after a restart. |
| Remove a report | Select the trash icon in the sidebar and confirm removal. This removes the indexed copy. Your original file and exported copies remain. |

The local brief selects sentences and groups likely findings, risks, actions and limitations. Figure detection works best with labeled values such as `Revenue: USD 13.1 million`. Local answers are matching excerpts in the source language. For a rewritten explanation, enable a provider and select **Explain with AI**.

## Optional AI

1. Open **Model settings**, check a service and enter your own API key. Cloudflare also needs the 32-character account ID. Keys entered in the form are held for this page session and sent to the local server for requests. Reloading clears the app's in-page settings.
2. Check only the backups you want to use. Select **Move up** until the providers are in your preferred order. Choose an audience, depth and output language, then select **Apply settings**.
3. On **Overview**, choose **Explain with AI**, or use **Ask with AI** in **Ask reports**. **Analyst review** can perform additional read-only searches in the selected reports and checks a draft against the resulting passages. It can use multiple model requests.
4. Select **Use local only** to disable future provider requests.

The presets below offer free usage subject to provider availability, account eligibility and quotas. Check the linked terms before using a paid account or changing a model. The app cannot enforce a billing limit.

| Provider and terms | Default model | Optional environment variables |
| --- | --- | --- |
| [Groq](https://console.groq.com/docs/rate-limits) | `openai/gpt-oss-120b` | `GROQ_API_KEY` |
| [Google Gemini](https://ai.google.dev/gemini-api/docs/models/gemini-4-hydrogen) | `gemini-4-hydrogen` | `GEMINI_API_KEY` |
| [Z.ai](https://docs.z.ai/guides/overview/pricing) | `glm-4.7-flash` | `ZAI_API_KEY` |
| [Cloudflare Workers AI](https://developers.cloudflare.com/workers-ai/platform/pricing/) | `@cf/google/gemma-4-26b-a4b-it` | `CLOUDFLARE_API_KEY`, `CLOUDFLARE_ACCOUNT_ID` |
| [OpenRouter](https://openrouter.ai/openrouter/free) | `openrouter/free` | `OPENROUTER_API_KEY` |

**How fallback works.** The reader tries the first configured selection. A timeout, access error, rate limit, service failure, malformed answer, unknown source ID or unsupported literal number can trigger the next selected provider. Each attempt starts fresh. The total routing budget is 65 seconds. If no usable response arrives, the reader returns local excerpts. A search with no hits makes no external request.

**Keep keys between launches.** Copy [`.env.example`](.env.example) to `.env`, fill in only the desired values and restart. Environment keys still require selection in **Model settings**. Set the matching model variable, such as `GROQ_MODEL`, to change a preset. For **Custom / OpenAI**, set `OPENAI_API_KEY`, `OPENAI_MODEL` and optionally `OPENAI_BASE_URL` in the environment. Use a trusted HTTPS base URL or a loopback HTTP endpoint that supports chat completions. Never commit keys or database files.

## Privacy and limits

- **Personal use on one computer.** FastAPI listens on `127.0.0.1`. Anyone with access to the running app can read its workspace and use configured credentials. Keep it off public networks. SQLite stores text without encryption at `data/report_explainer.db` by default. Override `REPORT_DB_PATH` before launch.
- **External processing.** Each selected provider, including a backup, may receive your question, recent chat history, reading preferences and report excerpts. OpenRouter can route to third parties. For sensitive reports, keep local mode enabled. Optional semantic models need a first download.
- **Evidence coverage.** AI context uses up to 16 passages and 14,000 characters per evidence selection. Long reports are sampled. Source and number checks cannot establish that an interpretation is correct. Verify important claims against the original report.
- **Comparisons.** The local rules favor English headings and labeled metrics. They skip ambiguous matches and normalize some compatible units. They do not reconcile currencies or reporting periods. An absent risk label does not prove a risk was resolved.
- **Inputs.** Up to 100 files per batch, 12 MiB per file, 300 pages per PDF and two million normalized characters per report. Use UTF-8 text. Unlock encrypted PDFs before uploading. Tables, scans and unusual layouts can lose information.

## Troubleshooting

| Symptom | What to try |
| --- | --- |
| The page will not load | Keep the server running and use the exact local address above. If port 8501 is busy, stop the previous instance first. |
| A scan has missing pages | Paste the relevant section or install OCR below. Check the import notice for pages with no readable text. |
| A question returns nothing | Use a distinctive term from **Sources**, then check the selected reports. |
| A comparison has no shared figures | Check whether the reports use the same metric names and unambiguous values. Inspect their passages side by side. |
| AI falls back to excerpts | Review the attempt statuses. Check key access, model ID, remaining quota and Cloudflare account ID where applicable. |

## Optional components

Use the virtual environment's Python executable from Quick start for these commands.

- **Semantic retrieval.** Install `requirements-ml.txt` with `python -m pip install -r requirements-ml.txt`, set `SEMANTIC_SEARCH=true` and restart before saving reports. New indexes can combine lexical and vector rankings. Optional reranking downloads a cross-encoder. Keyword search remains available if embeddings cannot load.
- **Scanned PDFs.** Install `requirements-ocr.txt`, Tesseract OCR with English language data and Poppler on your operating system. The extractor attempts OCR on up to 20 sparse pages per PDF. A missing or failed OCR runtime leaves selectable text available.
- **Separate backend experiments.** [PostgreSQL and pgvector](postgres_store.py) and the [Redis/RQ worker](ingestion_worker.py) are independent from the personal SQLite reader. They require their own services, the relevant `requirements-prod.txt`, `requirements-worker.txt` and ML dependencies. Configuring `DATABASE_URL` alone does not migrate the reader.

## Development and tests

[app.py](app.py) serves the [browser interface](web/) and API. [document_pipeline.py](document_pipeline.py) preserves page provenance, [document_store.py](document_store.py) indexes passages and [brief.py](brief.py) builds local results. [providers.py](providers.py) handles model routing and [analysis_agent.py](analysis_agent.py) checks cited output.

Run `python -m pytest -q` using the virtual environment. For the full browser suite, install Chrome and `python -m pip install playwright`, set `BROWSER_TESTS=1` in the terminal and repeat the command. [GitHub Actions](.github/workflows/tests.yml) runs Python checks, JavaScript syntax checks, unit tests, API tests and desktop/mobile Chrome flows. Provider tests simulate upstream responses and require no real keys.

## License

[MIT](LICENSE)

## Follow-up questions

**Ask reports** keeps up to four successful exchanges for the same report selection and local or AI mode. The application supplies the same recent context to each configured AI attempt, including backups. Earlier answers help interpret a question. Current sources remain authoritative. Analyst planning, drafting and review receive the same prior turns. Removing a report invalidates chats that used it. Report summaries run independently.

The web interface enables follow-ups automatically. Choose **New chat** to forget the current conversation. For `POST /api/read`, add `"remember": true` to start and send the returned `conversation_id` with later questions. Omit both fields for an independent request. To forget, POST `{"conversation_id":"<id>"}` to `/api/forget`. A missing, expired, out-of-scope or concurrently modified chat returns 409. Start fresh without the ID.

History is kept in server memory, capped at 4,000 characters total with up to 600 per question and 900 per answer. It expires after 30 minutes of inactivity and can be evicted earlier under load. Restarting the process clears it. Use one worker or sticky sessions when using follow-ups. Any selected AI provider may receive prior questions and answers. Only enable providers approved for this data.
