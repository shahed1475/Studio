# Your Anthropic Claude key in the studio (30 November 2026)

Optional. With the switch off (the default) every job runs as before.

## What Claude does and does not do
- **Does:** the writer's job (scripts) and the small jobs (titles, tags), whichever you give a model in Settings.
- **Never:** reviews or fact-checks, pictures, voices. In today's free-only mode the free judges review. If you later turn on a paid reviewer, do not pick a
  Claude model for it while Claude writes: the model that wrote a script must not judge it, and the studio does not compare the two names for you.
- **Never in a user studio.** Their containers cannot see or use your key.

## Setting it up
1. At console.anthropic.com make an ordinary API key (it starts `sk-ant-api`). Admin keys and Claude.ai sign-in tokens are refused. API use is billed
   separately from any Claude.ai plan, so add credit and set a monthly spend limit there.
2. Dashboard > Settings > **AI providers: Anthropic Claude**: paste the key, **Save key**. It is never shown again.
3. **Test connection.** It reads the account's model list, costs nothing, and fills the model menus.
4. Pick a model for each job, set the daily cap (default $1), tick the switch, **Save Claude settings**.

If the key belongs to someone else, they pay for every call. Ask them to give you a key of your own in their organisation, with a spend limit.

## Money
- Two caps apply before each call: Claude's own (`anthropic_daily_usd`) and the studio's daily cap. One call already running can pass the cap by its own cost.
- Free mode stays free for OpenRouter, but **Claude is always paid**. The Risks card's money row shows Claude's spend while it is on.
- The studio cannot read your Anthropic balance. The Console spend limit is the hard stop.
- Rough estimate from the studio's own use, 22 to 30 November (a day: scripts 40,000 tokens in and 4,800 out; small jobs 19,000 in and 5,700 out), at
  3 November list prices: about **$7 a month** with Sonnet 5.5 for both, about **$4** with Haiku 5.5 for the small jobs. Before: $0. Claude bills its
  thinking as output, so the real figure may well be higher. Check the Console after the first week.

## When something goes wrong
The usual models do the job and the card shows why: Invalid API key, Rate limited, No API credit, Service unavailable or Connection failed. It returns to
Connected after the next call that works. **Remove** deletes the saved key and switches Claude off; an `ANTHROPIC_API_KEY` in `.env` would still apply.

## Limits of the checks
Tested with stand-ins and with the real SDK answered inside the test process (`tests/test_anthropic.py`, one `agenteval` case). No request has been sent
to Anthropic with a real key from this code, so the first **Test connection** and the first script are the first real proof.
