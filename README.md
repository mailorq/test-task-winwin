# Hotel search demo

Python 3.11+, no dependencies

- `prototype/prompts.py`: system prompt, answer schema, filters
- `prototype/model.py`: call to the model (OpenAI Responses API)
- `prototype/api.py`: backend, `POST /search`
- `prototype/test_api.py`: tests

```
python api.py # JSON for the three sample messages
python api.py serve # http://127.0.0.1:8000/search
python -m unittest
```

Without `--live` the model answers are fixed templates for the three sample messages, so no key
is needed. For a real call put `LLM_API_KEY` into `.env` next to `prototype/model.py` (`LLM_BASE_URL` and
`LLM_MODEL` are optional) and add `--live`. Variables set in the shell take priority. `.env` is
ignored by git, keep it out of archives too. The live call is untested

## Answer format

City, dates and guests stay `null` until the traveler gives them, and the reply asks for them.
A filter is `must`, `prefer`, `exclude`, a `min`/`max` range, or `any` if it was not mentioned.
The offer count is a fixed number

## Filters

A test set of 12, the real catalog is meant to hold 1000+. Other wishes are returned in `unmapped`

`price_per_night`, `room_size_m2`, `free_parking`, `breakfast_included`, `strong_wifi`, `double_bed`,
`soundproofing`, `quiet`, `boutique`, `rain_shower`, `pet_friendly`, `no_pets`
