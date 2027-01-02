# Free LLM providers (30 Dec 2026)

The studio's free path (`llm._free_chat`) asks, in order: Google AI Studio for reviews (`GEMINI_API_KEY`), the owner's FreeLLMAPI (Settings), the direct providers below, then OpenRouter's free models. A direct provider is used only when its key is in `.env` and it is enabled in `config/freeproviders.json`; with no key nothing changes. Writers never judge their own script: `direct:groq/openai/gpt-oss-120b` is the same model as `openai/gpt-oss-120b:free` to that rule. `python freeproviders.py` lists each provider, its env vars and whether it is on.

| Provider | Env vars | Free limit (read) | State |
|---|---|---|---|
| Groq | `GROQ_API_KEY` | 10 a minute, 100 a day, 200,000 tokens a day per model (console.groq.com/docs/rate-limits, 29 Dec 2026) | on when the key is set |
| Cloudflare Workers AI | `CLOUDFLARE_API_TOKEN`, `CLOUDFLARE_ACCOUNT_ID` | 10,000 neurons a day, shared with the free pictures | off in the file |
| Vaaya | `VAAYA_API_KEY` | 200,000 tokens a day, 30 a minute (the vendor's own page) | off; model ids still to confirm |
| Google AI Studio | `GEMINI_API_KEY` | per project, shown in AI Studio | already supported (gemini:) |
| OpenRouter | `OPENROUTER_API_KEY` | 20 a minute, 50 a day, 1,000 after $10 of credit | already supported |

Not used: Cohere (trial keys not for commercial use), NVIDIA NIM (prototyping only), and Mistral, Together, Hugging Face, Cerebras, DeepSeek and GitHub Models, which a 20 Dec 2026 survey (vaaya.ai/blog/free-llm-api, a vendor's page) found paid-only, needing a card, or retired. Re-read each provider's own page before relying on a limit.

Only `llm.py` sends requests to a model host (tests/test_model_routing.py); `freeproviders.py` only builds them.

## Running the studio at $0

A daily cap of **$0** is a lock (`llm.ZERO_DOLLAR`, `llm.zero_dollar()`): paid models, paid pictures, Claude and paid clips read as off, every free path reads as on, and `llm._post` refuses a request to any model that is not free. Work on free models is never held back by the cap (`llm.budget_open`). Set it with **Settings > Run the studio at $0**, or `python run.py free on`; `python run.py free` shows which free service does each job and which free keys are missing. The jobs, links and limits are in `config/free_setup.json` (`freesetup.py`). Free keys are read from `.env` first, then from Settings (`settings.json`, `free_keys`); they are never shown.

Raising the cap later switches nothing on by itself: paid models stay off until the owner ticks them.

Not used for AI video clips, and why (read 2 Jan 2027): Google Flow gives 50 credits a day (about five short clips) by hand in its website only; the free plans of Kling, Hailuo, PixVerse and Dreamina put a watermark on the clip or give no commercial rights; the free APIs of Shotstack, D-ID and Synthesia are watermarked trials.
