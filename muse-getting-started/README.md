# Muse: getting started

Companion material for the my2cents.ai post
[Muse: First Impressions from a Beginner's First Day](https://www.my2cents.ai/deep-dive/muse-first-impressions/).

Video walkthrough: https://youtu.be/dRKH0bG8HrY

Muse is Meta's personal AI agent ([muse.ai](https://muse.ai/)). It has no public API or
CLI, so there is no code to deploy here: this folder holds the copy-paste prompts I used,
in order, and two checklists.

| File | What it is |
|---|---|
| [`prompts.md`](prompts.md) | The starter prompts from the post, with what to look for after each |
| [`day-one-checklist.md`](day-one-checklist.md) | The settings worth checking on day one |
| [`cleanup-checklist.md`](cleanup-checklist.md) | How to undo a test session, and how to leave completely |
| [`prompts.py`](prompts.py) | Lists the prompts, or copies one to the clipboard (`python3 prompts.py 2`) |

## Prerequisites

- A Muse account (adults 18+, in a country where Muse is available) on the web, iOS,
  Android or WhatsApp. The prompts were run on the web app at muse.ai.
- The Free plan is enough: the whole day of testing used about 2% of the weekly Free allowance.
- Prompt 2 needs the Facebook connector. Skip it if you haven't connected Facebook.

## Usage

```bash
python3 prompts.py      # list the prompts
python3 prompts.py 1    # print prompt 1 and copy it to the clipboard (macOS)
```

No dependencies beyond Python 3.8+.

## Caveats

- Muse's answers vary between runs; the post shows what my runs returned on 2026-12-09.
- Muse's terms forbid planting instructions meant to manipulate AI agents. None of these
  prompts do that; security testing belongs in Meta's bug bounty.
