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
per case including interpreter start (cap: 2 s). A from-scratch rewrite
of the entry (same design, tables refit from practice bucket stats)
passes all 13 examples with mean score 0.767.

## Design notes

- List length is driven entirely by platform drift, never by how many
  candidates look good: in weeks where nothing breaks out, any pick
  scores 0, so returning an empty list is the winning move there.
- The two scorers are combined as rank percentiles rather than raw
  scores, which keeps either scorer's scale from dominating and makes
  the ensemble robust to ±10% input noise (verified: rankings degrade
  gracefully, outputs stay deterministic and input-order independent).
- One-day spikes are treated as negative evidence, not positive: a
  max/median ratio above 6 with the spike still in the recent tail
  subtracts from the table score, and the projection scorer adds fade
  and spike penalties, so decaying viral spikes rank below slower but
  sustained growers.
- The single failing practice case (p02, score 0.3904 vs bar 0.4) is a
  quiet week with two breakouts; the drift signal places it in the
  4-pick bucket, which caps the achievable score. We kept the
  calibration rather than overfit to one case.
- Everything is defensive: missing fields, non-finite numbers, empty
  snapshots and malformed games all degrade to safe defaults instead
  of raising, so a weird hidden case yields a ranking (or an empty
  list) rather than a crash.
