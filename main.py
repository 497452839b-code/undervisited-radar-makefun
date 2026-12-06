"""Undervisited Radar: rank games likely to break out (reach 100k visits
within 30 days) from a single snapshot of simulated Roblox games.

Design: platform drift (median log-slope of established games) picks the
list length; two scorers (a piecewise-linear table scorer and a 30-day
projection scorer) are combined by rank-percentile averaging.
Standard library only; fully deterministic.
"""
import json
import math
import os
import sys

ELIGIBLE_MAX = 25000
TARGET = 100000


def num(v, default=0.0):
    try:
        x = float(v)
    except (TypeError, ValueError):
        return default
    if math.isnan(x) or math.isinf(x):
        return default
    return x


def log_slope(series):
    """Least-squares slope of log(max(v,1)) against day index."""
    n = len(series)
    if n < 2:
        return None
    ys = [math.log(max(num(v), 1.0)) for v in series]
    mx = (n - 1) / 2.0
    my = sum(ys) / n
    den = 0.0
    cov = 0.0
    for i, y in enumerate(ys):
        d = i - mx
        den += d * d
        cov += d * (y - my)
    if den == 0:
        return 0.0
    return cov / den


def median(vals):
    if not vals:
        return 0.0
    s = sorted(vals)
    m = len(s) // 2
    if len(s) % 2:
        return s[m]
    return 0.5 * (s[m - 1] + s[m])


def interp(table, x):
    """Piecewise-linear interpolation over sorted (x, y) points, clamped."""
    if x <= table[0][0]:
        return table[0][1]
    if x >= table[-1][0]:
        return table[-1][1]
    for i in range(1, len(table)):
        x1, y1 = table[i]
        if x <= x1:
            x0, y0 = table[i - 1]
            if x1 == x0:
                return y1
            t = (x - x0) / (x1 - x0)
            return y0 + t * (y1 - y0)
    return table[-1][1]


# --- Table scorer tables (fit from practice-set bucket log-odds) ---
SLOPE_T = [(-0.10, -2.0), (-0.02, -1.2), (0.0, -0.9), (0.05, -0.7),
           (0.08, 0.2), (0.12, 1.2), (0.18, 1.3), (0.30, 0.8)]
LEVEL_T = [(30.0, -2.0), (80.0, -1.2), (200.0, -0.6), (350.0, 0.2),
           (600.0, 1.2), (1000.0, 1.5), (2000.0, 0.5)]
FAV_T = [(0.01, -1.0), (0.03, -0.5), (0.045, 0.3), (0.06, 0.8),
         (0.09, 1.0), (0.15, 0.6)]
SESS_T = [(4.0, -1.2), (8.0, -0.4), (12.0, 0.0), (16.0, 0.4), (24.0, 0.8)]
AGE_T = [(1.0, 1.0), (3.0, 0.8), (5.0, 0.0), (12.0, 0.3), (35.0, 0.4),
         (60.0, -1.0)]
PROJ_T = [(-3.0, -1.0), (-1.0, 0.0), (0.0, 0.8), (1.0, 1.2)]


def post_release(game):
    """Daily visits since release: last min(age, len) counts."""
    dv = game.get("daily_visits") or []
    dv = [num(v) for v in dv]
    age = game.get("days_since_release")
    if age is None:
        s = list(dv)
        while s and s[0] == 0:
            s = s[1:]
        return s
    k = min(int(num(age)), len(dv))
    if k <= 0:
        return []
    return dv[len(dv) - k:]


def features(game):
    post = post_release(game)
    if not post:
        return None
    last3 = sum(post[-3:]) / min(3, len(post))
    visits = num(game.get("visits"))
    fav_share = num(game.get("favorites")) / max(visits, 1.0)
    sess = num(game.get("avg_session_min"))
    age = num(game.get("days_since_release"), float(len(post)))
    med = median(post)
    spike = max(post) / max(med, 1.0)
    slope10 = log_slope(post[-10:]) if len(post) >= 5 else None
    slope_all = log_slope(post)
    return {
        "post": post, "last3": last3, "visits": visits,
        "fav": fav_share, "sess": sess, "age": age, "spike": spike,
        "slope10": slope10, "slope_all": slope_all, "n": len(post),
    }


def prior_rate(n, drift):
    base = 0.10 if n >= 3 else 0.07
    r = base * (1.0 + 10.0 * drift)
    return max(0.04, min(0.16, r))


def projected_ratio(f, drift):
    """Projected next-30-day visits / visits still needed to reach 100k."""
    need = max(TARGET - f["visits"], 1.0)
    if f["n"] < 5 or f["slope_all"] is None:
        s = prior_rate(f["n"], drift)
    else:
        s = min(f["slope_all"], 0.20)
    total = 0.0
    for t in range(1, 31):
        total += f["last3"] * math.exp(s * t)
    return total / need


def table_score(f, drift):
    score = 0.0
    if f["slope10"] is not None:
        score += interp(SLOPE_T, f["slope10"])
    score += interp(LEVEL_T, f["last3"])
    score += interp(FAV_T, f["fav"])
    score += interp(SESS_T, f["sess"])
    score += interp(AGE_T, f["age"])
    if f["age"] < 5:  # young-launch bonus
        score += 0.8
    if f["spike"] > 6.0:  # one-day spike penalty
        score -= 1.2 * math.log(f["spike"] / 6.0)
    pr = projected_ratio(f, drift)
    score += interp(PROJ_T, math.log(max(pr, 1e-6)))
    return score


def projection_score(f, drift):
    """Log of projected visits after 30 days."""
    if f["n"] < 5 or f["slope_all"] is None:
        s = prior_rate(f["n"], drift)
    else:
        s = min(f["slope_all"], 0.20)
    # staying power scales how long growth persists
    staying = 0.4 + 4.0 * f["fav"] + 0.02 * f["sess"]
    staying = max(0.3, min(1.0, staying))
    days = 30.0 * staying
    score = math.log(max(f["last3"], 1.0)) + s * days
    post = f["post"]
    last4 = post[-4:]
    if last4:
        fade = post[-1] / max(max(last4), 1.0)
        if fade < 0.65:
            score -= 2.0 * (0.65 - fade)
    if f["spike"] > 6.0:
        score -= 0.8 * math.log(f["spike"] / 6.0)
    return score


def percentiles(scores):
    """Rank percentile in [0,1] for each non-None score; None stays None."""
    vals = sorted(s for s in scores if s is not None)
    n = len(vals)
    out = []
    if n == 0:
        return [None] * len(scores)
    for s in scores:
        if s is None:
            out.append(None)
            continue
        below = sum(1 for v in vals if v < s)
        equal = sum(1 for v in vals if v == s)
        out.append((below + 0.5 * equal) / n)
    return out


def platform_drift(games):
    slopes = []
    for g in games:
        if num(g.get("visits")) >= ELIGIBLE_MAX:
            dv = [num(v) for v in (g.get("daily_visits") or [])]
            sl = log_slope(dv)
            if sl is not None:
                slopes.append(sl)
    return median(slopes)


def list_length(drift):
    if drift <= -0.017:
        return 0
    if drift < -0.002:
        return 4
    if drift > 0.012:
        return 10
    return 6


def rank_snapshot(data):
    games = data.get("games") or []
    drift = platform_drift(games)
    k = list_length(drift)
    if k == 0:
        return []
    cands = []
    for g in games:
        gid = g.get("id")
        if gid is None:
            continue
        if num(g.get("visits")) >= ELIGIBLE_MAX:
            continue
        f = features(g)
        if f is None:
            continue
        if f["age"] >= 60:
            continue
        if f["last3"] >= 2000 or f["last3"] < 40:
            continue
        cands.append((str(gid), f))
    if not cands:
        return []
    t_scores = [table_score(f, drift) for _, f in cands]
    p_scores = [projection_score(f, drift) for _, f in cands]
    t_pct = percentiles(t_scores)
    p_pct = percentiles(p_scores)
    ranked = []
    for i, (gid, _) in enumerate(cands):
        a = t_pct[i] if t_pct[i] is not None else 0.0
        b = p_pct[i] if p_pct[i] is not None else 0.0
        ranked.append((-(0.5 * (a + b)), gid))
    ranked.sort()
    return [gid for _, gid in ranked[:k]]


def main():
    in_dir = os.environ.get("MAKEFUN_INPUT_DIR", "/input")
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR", "/output")
    os.makedirs(out_dir, exist_ok=True)
    try:
        names = sorted(os.listdir(in_dir))
    except OSError:
        return 0
    for name in names:
        if not name.endswith(".in"):
            continue
        stem = name[:-3]
        try:
            with open(os.path.join(in_dir, name), "r", encoding="utf-8") as fh:
                data = json.load(fh)
            ranked = rank_snapshot(data if isinstance(data, dict) else {})
        except Exception:
            ranked = []
        out_path = os.path.join(out_dir, stem + ".out")
        with open(out_path, "w", encoding="utf-8") as fh:
            fh.write(json.dumps({"ranked": ranked}, separators=(",", ":")))
    return 0


if __name__ == "__main__":
    sys.exit(main())
