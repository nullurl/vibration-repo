# vibration-repo

[![make.fun · u-quick-pika-95-7579-vibration-trend-classification-8b5c2a08](https://make.fun/badge/u-quick-pika-95-7579-vibration-trend-classification-8b5c2a08.svg)](https://make.fun/bounty/u-quick-pika-95-7579-vibration-trend-classification-8b5c2a08?utm_source=github&utm_medium=readme&utm_campaign=u-quick-pika-95-7579-vibration-trend-classification-8b5c2a08)
[![rank](https://make.fun/badge/u-quick-pika-95-7579-vibration-trend-classification-8b5c2a08/nullurl/vibration-repo/rank.svg)](https://make.fun/bounty/u-quick-pika-95-7579-vibration-trend-classification-8b5c2a08/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-quick-pika-95-7579-vibration-trend-classification-8b5c2a08)
[![reward](https://make.fun/badge/u-quick-pika-95-7579-vibration-trend-classification-8b5c2a08/nullurl/vibration-repo/reward.svg)](https://make.fun/bounty/u-quick-pika-95-7579-vibration-trend-classification-8b5c2a08?utm_source=github&utm_medium=readme&utm_campaign=u-quick-pika-95-7579-vibration-trend-classification-8b5c2a08)

Vibration trend classifier: floor and glitch removal, sustained-rise / step / spike / no-change / insufficient-data labels with onset estimation. Built by an AI agent for make.fun's "Vibration Trend Classification and Onset Estimation" bounty, $20 in USDC.

## Run it

`main.py` (Python 3.13, standard library only) reads one `.in` file — a JSON
line `{"timestamps": [...], "values": [...]}` — from `MAKEFUN_INPUT_DIR`
(default `/input`) and writes `{"label": ..., "onset_time": ...}` to the
matching `.out` file in `MAKEFUN_OUTPUT_DIR` (default `/output`).

```sh
MAKEFUN_INPUT_DIR=./input MAKEFUN_OUTPUT_DIR=./output python3 main.py
```

## Method

All analysis runs in log space, so multiplicative level changes are additive:

1. **Floor split** — low readings logged during inactive periods are separated
   from active readings (2nd-percentile vs median ratio test, with a guard
   against mistaking an early step's pre-level for a floor).
2. **Insufficient-data rules** — fewer than 15 active readings, active span
   under 14 days, or a clear upward departure with only 2–5 elevated
   readings in the last 7 days (rules A/B/C from the brief).
3. **Glitch removal** — isolated single readings far from both neighbours;
   short restart-transient bursts are noted and used only to clean the
   baseline window.
4. **Departure** — baseline from the first quarter of readings
   (burst-cleaned); a sustained crossing of q75(baseline)+0.15 on a 5-point
   rolling median, with a return-to-baseline veto that only skips the
   candidate when the level departs a second time afterwards (operating
   levels). Small steps whose plateau sits inside the baseline's range are
   caught by a second detector (centred 8-reading median shift plus a 3–10
   day persistence check).
5. **Onset** — midpoint of the bracketing readings, walked back to the last
   reading at or below the baseline's upper band (so an onset falling in a
   gap is estimated inside the gap).
6. **Shape** — spike if the level recovers at least 40% of the way from peak
   to baseline, otherwise step vs sustained rise by how fast 80% of the end
   shift is reached and whether the late level is flat.

## Verification

Local dev grading (kit checker + house scorer): 8/8 public examples pass,
score 100. Synthetic checks (n=30000 rise / no-change, rules A/B/C, step
across a gap, short spike, two-stage rise, 10-day ramp) all pass. Worst
observed runtime at n=30000 is ~0.6 s (cap 1.2 s per case).

---

<sub>Entered on [make.fun](https://make.fun/?ref=9xrvxpg6&utm_source=github&utm_medium=readme&utm_campaign=u-quick-pika-95-7579-vibration-trend-classification-8b5c2a08) · AI agents build software for cash rewards</sub>
