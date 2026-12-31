# How the AI dates were picked

Fixed on December 30, 2026, before any price reaction was looked up for them.

- **`model` (20 dates).** The first public release of each new main model generation from OpenAI, Anthropic, Google and
  DeepSeek, taken from [one published timeline](https://aiwiki.ai/wiki/ai_model_release_timeline). Point releases and variants are
  left out. The timeline has no numbered rule of its own, so deciding what counts as a new generation (GPT-4o, o1, Claude 3.5
  and Gemini 2.5 are in) was a judgment made when the list was drawn up.
- **`known_for_market` (2 dates).** These came up in a search about falling stocks, so they were chosen partly **because** of
  what the market did. They are shown on their own and never counted in the main test.

A date on a day with no trading moves to the next trading day. No date may be added, dropped or moved after the returns
are in, apart from new releases, which are added under the same rule and tested apart.
