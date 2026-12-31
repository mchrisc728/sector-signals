# How the AI dates are picked

Everything here was fixed on December 30, 2026, before any daily industry return was looked at.

## Main list: jumps in attention

A date counts when AI was both **read about** and **reported on** far more than usual. `sector_signals/ai_attention.py` finds
the days. Nobody picks them.

- **Read:** daily views by people of three groups of English Wikipedia pages: the topic, the products (ChatGPT, Claude, Gemini,
  DeepSeek) and the companies (OpenAI, Anthropic). Renamed pages are added up over every name we know of.
- **Reported:** the share of US news stories in the GDELT archive that mention artificial intelligence, ChatGPT, OpenAI or Anthropic.
- **Usual:** the middle value of the same weekday over the eight weeks before. So growth and quiet weekends don't look like news.
- **A spike:** the average of the two is at least 25% above usual, is the biggest such jump in 60 days, both are above usual, and
  14 days have passed since the last spike. All of it looks backward, so new data never moves an old spike.

Each spike gets one label, from the words in that day's stories compared with their usual share (a rise of 25% or more):

| Label | When |
|---|---|
| market story | Stock-market words rose. This wins over every other label |
| launch | One of the 20 launches fell on that day or up to three days before, or launch words rose |
| scary story | Words about layoffs, job losses or extinction rose |
| launch and scary | Both of the last two |
| something else | None of them |

### Keeping a stock fall from counting as its own cause

A big fall makes news, so a spike can be the result of a move and not the reason for it. Three guards:

1. Spikes labelled **market story** are set apart and never enter the main test.
2. So are spikes where the whole market had just moved more than twice its usual three-day amount.
3. Every result is also shown **from the day after** the spike, so a fall that made the headlines isn't counted as their effect.

What is left can still be mixed: daily data can't show whether the story or the price moved first within one day.

If the news archive gives nothing, spikes come from reading alone. Guard 1 is then impossible, and the result says so.

### Names

`ai_stories.csv` holds nine well-known scary stories and five big model releases outside the list below. **They only help name a
spike. None is ever tested because it is on that list.** Scary stories are ones that several national outlets carried the same
day, or that a year-end round-up named. The five releases are there because each was a new kind of product (Sora video) or a
top model between two listed generations (Claude 3.7, o3, GPT-5.5, Kimi K3).

## Second check: 20 launches

`ai_events.csv`, fixed first and unchanged.

- **`model` (20 dates).** The first public release of each new main model generation from OpenAI, Anthropic, Google and
  DeepSeek, taken from [AI Wiki's timeline](https://aiwiki.ai/wiki/ai_model_release_timeline) ([CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)). Point releases and variants are
  left out. The timeline has no numbered rule of its own, so deciding what counts as a new generation (GPT-4o, o1, Claude 3.5
  and Gemini 2.5 are in) was a judgment made when the list was drawn up.
- **`known_for_market` (2 dates).** These came up in a search about falling stocks, so they were chosen partly **because** of
  what the market did. They are shown on their own and never counted.

The run says which launches came with a spike and which drew little attention.

## Windows

| Window | Why |
|---|---|
| The day and five trading days after | The first reaction. This is the main one |
| From the day after | Leaves out moves that may have caused the news |
| 63 and 126 trading days | About one and two quarterly reports, because staff cuts may only show in later results |

The long windows overlap heavily, so they are **not** 20 separate pieces of evidence. The test uses each trading day once and asks
whether payroll-heavy industries gained more on days that sat inside more windows. On made-up markets it is wrongly
convinced about 5% of the time, as it should be (`tools/long_window_power.py`). An earlier version, which slid the dates round the
calendar, was fooled 10% and 19% of the time and was dropped before any real data was seen.

What the long windows can't show: only about 16 separate one-quarter stretches and 8 two-quarter ones have passed since ChatGPT.
Interest rates, elections and tariffs moved in the same months. If payroll-heavy industries simply did well for all of
2023 to 2026, this can't say whether AI was the reason.

A date on a day with no trading moves to the next trading day. No rule, threshold or date changes once returns are in. New
releases and new spikes are added under the same rules.
