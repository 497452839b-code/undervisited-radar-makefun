# Undervisited Radar (make.fun u-janzen-madsen-2)

[![make.fun · u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4](https://make.fun/badge/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4.svg)](https://make.fun/bounty/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4?utm_source=github&utm_medium=readme&utm_campaign=u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4)
[![rank](https://make.fun/badge/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4/497452839b-code/undervisited-radar-makefun/rank.svg)](https://make.fun/bounty/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4)
[![reward](https://make.fun/badge/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4/497452839b-code/undervisited-radar-makefun/reward.svg)](https://make.fun/bounty/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4?utm_source=github&utm_medium=readme&utm_campaign=u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4)

A breakout forecaster for simulated Roblox game snapshots, in a single
Python file (standard library only, fully deterministic). It reads one
snapshot from `/input/<id>.in` and writes a ranked shortlist of game ids
under 25,000 visits to `/output/<id>.out` — the games most likely to pass
100,000 visits within the following 30 days.

## Design

- **Week-kind detection**: the platform drift (median log-slope of the
  last 14 days over established games with ≥25,000 visits) cleanly
  separates the four week kinds. Drift ≤ −0.017 → empty list (nothing
  broke out); quiet weeks get 4 picks, normal weeks 6, viral weeks 10.
- **Ensemble of two scorers**, combined by rank-percentile average:
  - a *table scorer*: piecewise-linear log-rate tables over growth slope
    (last 10 days, post-release points only), recent level (mean of the
    last 3 days), favorites share, session length, and age, with a
    young-launch bonus, a spike penalty, and a projection-sanity term;
  - a *projection scorer*: projected visits after 30 days from the
    current level and a capped growth rate, with the growth duration
    scaled by staying power (favorites share + session length), a
    drift-scaled prior growth rate for launches with <5 days of history,
    and fade/spike penalties that demote one-day spikes that are already
    decaying.
- Hard filters from the practice data: age ≥ 60 days never breaks out;
  recent level ≥ 2,000/day is a fading launch, not a breakout.

## Practice results

92/100 dev points on the kit's 13 public examples (12/13 passed; mean
score 0.76), verified with the kit's official checker. Runtime ≈ 0.05 s
per case including interpreter start (cap: 2 s).
