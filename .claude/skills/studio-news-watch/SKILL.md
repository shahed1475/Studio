---
name: studio-news-watch
description: "Use when watching YouTube's official policy, security and monetization pages for changes, classifying what a change means for the channels, and drafting news-video topics from official sources."
---

# News and policy watch

- `newswatch.run`: reads the official feeds weekly and writes a digest that only restates the sources.
- `newswatch.policy_watch`: compares YouTube's rule pages with the saved copy and lists the sentences that changed.
- `policyclass.py` classifies a change with fixed rules (no model, so page text cannot talk it into anything). A medium or high change proposes a rule for `config/rules.json`, which applies only when the owner approves it.
- `newswatch.queue_news_topic` and `newswatch.make_next_news_video`: news videos always wait for a person to approve them.

Never present a rumour or a secondary source as YouTube's policy; quote the official page and its date.
