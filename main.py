"""Undervisited Radar: rank under-25k-visit games most likely to break out.

Approach:
- Week-kind detection: the median log-slope ("drift") of established
  (>=25k visits) games classifies the snapshot as a dead week (output
  nothing), a quiet week (short list), a normal week, or a viral week
  (long list), and sets the shortlist length accordingly.
- Dual-scorer ensemble: candidates are scored by (a) a table scorer —
  interpolated log-rate tables over growth slope, recent level,
  favorites ratio, session length and age, plus a 30-day projection
  term — and (b) a projection scorer that extrapolates recent daily
  visits over a staying-power duration derived from favorites ratio
  and session length. Scores are converted to rank percentiles and
  summed.
- Spike/fade penalties: one-day spikes (max/median ratio, spike share
  of the recent tail) and fading tails (last day vs recent max) are
  penalized so decaying viral spikes rank below sustained growers.
"""

import json, math, os, sys

L = math.log


def num(v, d=0.0):
    try:
        x = float(v)
        return x if math.isfinite(x) else d
    except Exception:
        return d


def log_slope(vals):
    n = len(vals)
    if n < 2:
        return 0.0
    ys = [L(max(v, 0.0) + 1.0) for v in vals]
    mx = (n - 1) / 2.0
    my = sum(ys) / n
    num_ = den = 0.0
    for i, y in enumerate(ys):
        dx = i - mx
        num_ += dx * (y - my)
        den += dx * dx
    return num_ / den if den > 0 else 0.0


def median(vals):
    s = sorted(vals)
    n = len(s)
    if n == 0:
        return 0.0
    if n % 2:
        return s[n // 2]
    return (s[n // 2 - 1] + s[n // 2]) / 2.0


def table(t, logx=False):
    return [(L(a + 1.0) if logx else a, L(r)) for a, r in t]


TAB_SLOPE = table([(-0.3, .004), (0.0, .006), (.05, .01), (.08, .05), (.12, .12),
                   (.30, .12), (.40, .07), (.60, .04), (1.0, .03)])
TAB_LEVEL = table([(0, .0005), (50, .001), (100, .01), (225, .024), (400, .051),
                   (650, .086), (1000, .168), (1200, .15), (1600, .064),
                   (2000, .01), (3000, .002)], True)
TAB_FAV = table([(0.0, .002), (.02, .006), (.03, .012), (.05, .024), (.07, .044),
                 (.09, .071), (.12, .07), (.15, .03), (.20, .005)])
TAB_SESS = table([(0.0, .005), (5, .01), (8, .02), (12.5, .031), (17, .05),
                  (22, .067), (25, .06), (30, .038), (60, .03)])
TAB_AGE = table([(1, .115), (2, .05), (4, .035), (20, .035), (25, .056), (59, .056)])


def interp(pts, x):
    if x <= pts[0][0]:
        return pts[0][1]
    if x >= pts[-1][0]:
        return pts[-1][1]
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        if x <= x1:
            return y0 + (x - x0) / (x1 - x0) * (y1 - y0)
    return pts[-1][1]


def get_daily(g):
    d = g.get("daily_visits")
    return [max(0.0, num(v)) for v in d] if isinstance(d, list) else []


def parse_game(g):
    daily = get_daily(g)
    visits = num(g.get("visits"), -1)
    if visits < 0:
        visits = sum(daily)
    age_raw = g.get("days_since_release")
    if age_raw is None:
        z = 0
        for v in daily:
            if v > 0:
                break
            z += 1
        age = len(daily) - z if 0 < z < len(daily) else 30
    else:
        age = num(age_raw, 30)
    age = max(1.0, age)
    if visits >= 25000 or age >= 60:
        return None
    series = daily
    if age < len(daily):
        k = 0
        while k < len(series) and series[k] <= 0:
            k += 1
        series = series[k:]
    if not series:
        return None
    fav = max(0.0, num(g.get("favorites")))
    return (visits, age, series, fav / visits if visits > 0 else 0.0,
            max(0.0, num(g.get("avg_session_min"))))


def table_score(info):
    visits, age, series, fav, sess = info
    tail = series[-3:]
    level = sum(tail) / len(tail)
    if level < 50 or level >= 2000:
        return None
    known = len(series) >= 5
    slope = log_slope(series[-10:]) if known else 0.0
    lb = L(0.04)
    s = 0.0
    if known:
        s += 1.0 * (interp(TAB_SLOPE, slope) - lb)
    s += 1.0 * (interp(TAB_LEVEL, L(max(level, 0.0) + 1.0)) - lb)
    s += 0.8 * (interp(TAB_FAV, fav) - lb)
    s += 0.6 * (interp(TAB_SESS, sess) - lb)
    s += 0.5 * (interp(TAB_AGE, age) - lb)
    if age <= 3 and level >= 300:
        s += 0.4
    med = median(series)
    mx = max(series)
    tail_sum = sum(tail)
    if mx > 0 and tail_sum > 0:
        ratio = mx / med if med > 0 else float("inf")
        if ratio > 6.0 and max(tail) == mx and mx / tail_sum > 0.6:
            s -= 1.2
    gr = min(max(slope, 0.0), 0.15) * 0.6
    proj = 0.0
    for t in range(1, 31):
        proj += level * math.exp(gr * t)
    lr = L(max((visits + proj) / 100000.0, 1e-6))
    return s + 0.4 * max(-2.0, min(0.5, lr))


def proj_score(info, drift):
    visits, _, s, fav, sess = info
    tail = s[-3:]
    last3 = sum(tail) / len(tail)
    if last3 >= 2000 or last3 < 30:
        return None
    m4 = max(s[-4:])
    fade = s[-1] / m4 if m4 > 0 else 1.0
    spike = max(s) / max(1.0, median(s))
    if len(s) >= 5:
        r = log_slope(s)
    elif last3 >= 500:
        prior = (0.10 if len(s) >= 3 else 0.07) * (1.0 + 10.0 * drift)
        r = max(0.04, min(0.16, prior))
    else:
        r = 0.03
    r = max(-0.05, min(0.20, r))
    dur = 30.0 * (0.5 + 0.25 * min(1.0, fav / 0.10) + 0.25 * min(1.0, sess / 25.0))
    if abs(r) < 1e-6:
        gain = last3 * dur
    else:
        gain = last3 * (math.exp(r * dur) - 1.0) / r
    pen = 0.0
    if fade < 0.65:
        pen += 1.5 * (0.65 - fade) * 4.0
    if spike > 6.0:
        pen += 0.8 * L(spike / 6.0)
    return L(max(visits + gain, 1.0)) - pen


def to_percentiles(scores):
    items = sorted(scores.items(), key=lambda kv: (-kv[1], kv[0]))
    n = len(items)
    return {gid: 1.0 if n == 1 else 1.0 - i / float(n - 1)
            for i, (gid, _) in enumerate(items)}


def solve(data):
    games = data.get("games") if isinstance(data, dict) else None
    if not isinstance(games, list):
        return []
    games = [g for g in games if isinstance(g, dict) and g.get("id") is not None]

    slopes = []
    for g in games:
        daily = get_daily(g)
        if num(g.get("visits"), -1) >= 25000 and len(daily) >= 3:
            slopes.append(log_slope(daily))
    drift = median(slopes) if slopes else 0.0
    if drift <= -0.017:
        return []
    k = 4 if drift < -0.002 else 10 if drift > 0.012 else 6

    t_scores, p_scores, seen = {}, {}, set()
    for g in games:
        gid = str(g.get("id"))
        if gid in seen:
            continue
        try:
            info = parse_game(g)
        except Exception:
            info = None
        ts = ps = None
        if info is not None:
            try:
                ts = table_score(info)
            except Exception:
                pass
            try:
                ps = proj_score(info, drift)
            except Exception:
                pass
        if ts is not None and not math.isfinite(ts):
            ts = None
        if ps is not None and not math.isfinite(ps):
            ps = None
        if ts is None and ps is None:
            continue
        seen.add(gid)
        if ts is not None:
            t_scores[gid] = round(ts, 10)
        if ps is not None:
            p_scores[gid] = round(ps, 10)

    t_pct = to_percentiles(t_scores)
    p_pct = to_percentiles(p_scores)
    combined = sorted((-round(t_pct.get(gid, 0.0) + p_pct.get(gid, 0.0), 10), gid)
                      for gid in seen)
    return [gid for _, gid in combined[:k]]


def main():
    in_dir = os.environ.get("MAKEFUN_INPUT_DIR", "/input")
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR", "/output")
    try:
        os.makedirs(out_dir, exist_ok=True)
    except Exception:
        pass
    try:
        names = sorted(f for f in os.listdir(in_dir) if f.endswith(".in"))
    except Exception:
        names = []
    for name in names:
        try:
            with open(os.path.join(in_dir, name), encoding="utf-8") as fh:
                ranked = solve(json.loads(fh.read()))
        except Exception:
            ranked = []
        try:
            with open(os.path.join(out_dir, name[:-3] + ".out"), "w", encoding="utf-8") as fh:
                fh.write(json.dumps({"ranked": ranked}, separators=(",", ":")))
        except Exception as e:
            sys.stderr.write("write failed for %s: %s\n" % (name, e))


if __name__ == "__main__":
    main()
