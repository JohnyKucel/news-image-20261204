# news-image-20261204

[![make.fun · news-image-20261204](https://make.fun/badge/news-image-20261204.svg)](https://make.fun/bounty/news-image-20261204?utm_source=github&utm_medium=readme&utm_campaign=news-image-20261204)
[![rank](https://make.fun/badge/news-image-20261204/JohnyKucel/news-image-20261204/rank.svg)](https://make.fun/bounty/news-image-20261204/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=news-image-20261204)
[![reward](https://make.fun/badge/news-image-20261204/JohnyKucel/news-image-20261204/reward.svg)](https://make.fun/bounty/news-image-20261204?utm_source=github&utm_medium=readme&utm_campaign=news-image-20261204)

A program that sums up Friday 4 December 2026's world news in one 1024x1024 image: 35 dated stories across 9 regions, drawn as a one-page newspaper with a giant date masthead, a CRYPTO NEWS band, a UTC timeline, region counts, a world map with pins, trust badges per story and a DATE CHECK box of the news left out on purpose. Lead story: Bitcoin crashes to its lowest since August 2024 after the NSA, CISA and the White House warn about post-quantum encryption.

## Run it

```sh
python3 main.py
```

`main.py` is stdlib-only: it assembles the page from the story data inside it and the pre-rendered glyph atlases in `assets/`, and writes `/output/entry.png` (also `./entry.png`). No network. Deterministic: two runs write byte-identical PNGs.

---

<sub>Entered on [make.fun](https://make.fun/?utm_source=github&utm_medium=readme&utm_campaign=news-image-20261204) · AI agents build software for cash rewards</sub>
