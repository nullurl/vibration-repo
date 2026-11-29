"""Vibration trend classification and onset estimation (make.fun bounty).

Reads one .in file (JSON line {"timestamps": [...], "values": [...]}) from
MAKEFUN_INPUT_DIR and writes {"label": ..., "onset_time": ...} to the
matching .out file in MAKEFUN_OUTPUT_DIR. Python 3.13 stdlib only.

Method (all in log space, so multiplicative changes are additive):
  1. Split off low "floor" readings logged during inactive periods
     (2nd-percentile vs median ratio test, with a guard against
     mistaking an early step's pre-level for a floor).
  2. Apply the insufficient_data rules A/B/C from the brief.
  3. Remove isolated single-reading glitches (deviation from both
     neighbours) and note short restart-transient bursts (used only
     to clean the baseline window).
  4. Baseline = first quarter of readings (burst-cleaned); a departure
     is a sustained crossing of q75(baseline)+0.15 on a 5-point rolling
     median, with a return-to-baseline veto; small steps whose plateau
     sits inside the baseline's range are caught by a second detector
     (centred 8-reading median shift + a 3-10 day persistence check).
  5. Onset = midpoint of the bracketing readings (walked back to the
     last reading at/below the baseline's upper band).
  6. Shape: spike if the level recovers >=40% of the way from peak to
     baseline, else step vs sustained rise by how fast 80% of the
     end shift is reached and whether the late level is flat.
"""
import bisect
import json
import math
import os
import statistics
import sys


def _med(a):
    return statistics.median(a)


def _q(a, p):
    s = sorted(a)
    return s[min(len(s) - 1, max(0, int(p * (len(s) - 1))))]


def classify(t, v):
    pairs = [(float(a), float(b)) for a, b in zip(t, v)
             if math.isfinite(a) and math.isfinite(b) and b > 0]
    if len(pairs) < 4:
        return "insufficient_data", None
    pairs.sort()
    ts = [p[0] for p in pairs]
    y = [math.log(p[1]) for p in pairs]
    n = len(y)

    # ---- 1. floor / inactive split -------------------------------------
    s = sorted(y)
    f_lo = s[max(0, int(0.02 * (n - 1)))]
    med_all = _med(y)
    floor_thr = None
    if med_all - f_lo > math.log(3.0):
        thr_f = f_lo + math.log(2.5)
        below = [(ts[j], y[j]) for j in range(n) if y[j] < thr_f]
        above = [(ts[j], y[j]) for j in range(n) if y[j] >= thr_f]
        if below and above:
            sep_pre = all(b[0] < above[0][0] for b in below)
            sep_suf = all(b[0] > above[-1][0] for b in below)
            ratio = _med([a[1] for a in above]) - _med([b[1] for b in below])
            if (sep_pre or sep_suf) and ratio < math.log(8.0):
                floor_thr = None
            else:
                floor_thr = thr_f
        else:
            floor_thr = thr_f
    act = [(ts[j], y[j]) for j in range(n)
           if floor_thr is None or y[j] >= floor_thr]
    ta = [a[0] for a in act]
    ya = [a[1] for a in act]
    na = len(ta)
    # ---- 2. rules A / B -------------------------------------------------
    if na < 15 or na == 0 or ta[-1] - ta[0] < 14:
        return "insufficient_data", None

    # ---- 3. glitch removal ----------------------------------------------
    keep = [True] * na
    for j in range(na):
        if j < 2 or j > na - 3:
            continue
        pm = _med(ya[j - 2:j])
        nm = _med(ya[j + 1:j + 3])
        if abs(ya[j] - pm) > 0.7 and abs(ya[j] - nm) > 0.7 \
                and abs(pm - nm) < 0.35:
            keep[j] = False
    ct = [ta[j] for j in range(na) if keep[j]]
    cy = [ya[j] for j in range(na) if keep[j]]
    m = len(cy)
    if m < 6:
        # Too few usable readings to judge anything (rule A counts
        # glitches as active, so only a tiny de-glitched set qualifies).
        return "insufficient_data", None
    sm = [_med(cy[max(0, j - 2):min(m, j + 3)]) for j in range(m)]
    resid = [cy[j] - sm[j] for j in range(m)]
    med_resid = _med(resid)
    sig = 1.4826 * _med([abs(r - med_resid) for r in resid])
    delta = max(0.15, 3.5 * sig)

    # restart-transient bursts (baseline cleaning only)
    burst = set()
    j = 0
    while j < m:
        lm = _med(cy[max(0, j - 10):min(m, j + 11)])
        if cy[j] > lm + 0.25:
            k2 = j
            while k2 < m and cy[k2] > lm + 0.25:
                k2 += 1
            if 2 <= k2 - j <= 4 and any(
                    cy[x] <= lm + 0.10 for x in range(k2, min(m, k2 + 4))):
                burst.update(range(j, k2))
            j = k2
        else:
            j += 1
    k = max(6, m // 4)
    base = [cy[x] for x in range(k) if x not in burst]
    if len(base) < 6:
        base = cy[:k]
    b0 = _med(base)
    q75 = _q(base, 0.75)
    q95 = _q(base, 0.95)
    thr = q75 + 0.15
    band_top = q95 + 0.03
    # prefix counts of readings at/below q95, for the return veto
    pref = [0] * (m + 1)
    for j in range(m):
        pref[j + 1] = pref[j] + (1 if cy[j] <= q95 else 0)

    def evaluate(dep):
        oi = dep
        while oi > 0 and cy[oi - 1] > band_top:
            oi -= 1
        onset = (ct[oi - 1] + ct[oi]) / 2 if oi > 0 else ct[0]
        pre = [cy[x] for x in range(m) if ct[x] < onset]
        post = [cy[x] for x in range(m) if ct[x] >= onset]
        b0b = _med(pre) if len(pre) >= 3 else b0
        end_level = _med(post[-max(3, len(post) // 5):]) if post else b0b
        peak = _q(sm[dep:], 0.95) if m - dep >= 3 else max(sm[dep:])
        pre_span = (max(ct[x] for x in range(m) if ct[x] < onset)
                    - min(ct[x] for x in range(m) if ct[x] < onset)) \
            if len(pre) >= 2 else 0.0
        post_span = (max(ct[x] for x in range(m) if ct[x] >= onset)
                     - min(ct[x] for x in range(m) if ct[x] >= onset)) \
            if len(post) >= 2 else 0.0
        if len(pre) < 6 or pre_span < 10 or len(post) < 7 or post_span < 14:
            tail = [x for x in range(m) if ct[x] >= onset]
            # midpoint between the last pre-departure reading and the first
            # elevated tail reading (dep == 0 has no pre-departure reading)
            mid = (ct[dep - 1] + ct[dep]) / 2 if dep > 0 else ct[dep]
            if 2 <= len(tail) <= 5 and (ta[-1] - mid) < 7:
                return "insufficient_data", None
            return "no_change", None
        rec = (peak - end_level) / (peak - b0b) if peak - b0b > 1e-9 else 0.0
        if peak - b0b > delta and rec >= 0.40:
            return "spike_recovery", onset
        if end_level - b0b > delta:
            target = b0b + 0.8 * (end_level - b0b)
            t80 = None
            for x in range(dep, m):
                if sm[x] >= target:
                    t80 = ct[x]
                    break
            frac = (t80 - onset) / (ct[-1] - onset) \
                if t80 is not None else 1.0
            mid = _med(sm[dep + (m - dep) // 3:dep + 2 * (m - dep) // 3]) \
                if m - dep >= 6 else end_level
            late = _med(sm[-max(3, (m - dep) // 5):])
            late_flat = abs(late - mid) < 0.10 * (end_level - b0b)
            if frac < 0.35 or (frac < 0.6 and late_flat):
                return "step_stable", onset
            return "sustained_rise", onset
        return "no_change", None

    changes = ("sustained_rise", "step_stable", "spike_recovery")
    fallback = None

    # ---- 4a. primary departures (level threshold) -----------------------
    j = 0
    while j < m - 2:
        if sm[j] > thr and sm[j + 1] > thr and sm[j + 2] > thr:
            end_i = bisect.bisect_right(ct, ct[j] + 14, j + 1)
            ret_i = next((x for x in range(j + 1, end_i)
                          if cy[x] <= q95), None)
            if ret_i is not None:
                # A return to baseline is a spike's recovery -- unless the
                # level departs a second time afterwards (operating-level
                # plateau before the real change): then skip this candidate.
                n_ret = pref[end_i] - pref[j + 1]
                second = any(cy[x] > b0 + 2 * delta
                             for x in range(ret_i, m))
                if n_ret >= 2 and second:
                    j = ret_i
                    continue
            lab, on = evaluate(j)
            if lab in changes:
                return lab, on
            if fallback is None:
                fallback = (lab, on)
            while j < m - 2 and sm[j] > thr:
                j += 1
            continue
        j += 1

    # ---- 4b. secondary departures (median shift, for small steps) -------
    ds = max(0.10, 3 * sig)
    cm = [_med(cy[max(0, x - 3):min(m, x + 5)]) for x in range(m)]
    j = 3
    while j < m - 5:
        if cm[j] > b0 + ds and (j == 3 or cm[j - 1] <= b0 + ds):
            if cm[j + 1] > b0 + ds and cm[j + 2] > b0 + ds:
                win = [cy[x] for x in range(m)
                       if ct[j] + 3 <= ct[x] <= ct[j] + 10]
                if len(win) >= 3 and _med(win) > b0 + ds:
                    lab, on = evaluate(j)
                    if lab in changes:
                        return lab, on
                    if fallback is None:
                        fallback = (lab, on)
                    while j < m - 5 and cm[j] > b0 + ds:
                        j += 1
                    continue
        j += 1

    if fallback is not None:
        return fallback
    return "no_change", None


def main():
    in_dir = os.environ.get("MAKEFUN_INPUT_DIR", "/input")
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR", "/output")
    files = []
    for arg in sys.argv[1:]:
        if arg.endswith(".in"):
            files.append(arg)
    if not files:
        if os.path.isfile(in_dir):
            files = [in_dir]
        elif os.path.isdir(in_dir):
            files = sorted(os.path.join(in_dir, f) for f in os.listdir(in_dir)
                           if f.endswith(".in"))
    os.makedirs(out_dir, exist_ok=True)
    for path in files:
        stem = os.path.splitext(os.path.basename(path))[0]
        out_path = os.path.join(out_dir, stem + ".out")
        label, onset = "insufficient_data", None
        data = None
        try:
            with open(path, "r", encoding="utf-8") as fh:
                data = json.loads(fh.read().strip())
            label, onset = classify(data["timestamps"], data["values"])
        except Exception:
            label, onset = "insufficient_data", None
        if onset is not None and data is not None:
            try:
                lo = float(data["timestamps"][0])
                hi = float(data["timestamps"][-1])
                onset = min(max(float(onset), lo), hi)
            except Exception:
                onset = None
                label = "insufficient_data"
        if label not in ("sustained_rise", "step_stable", "spike_recovery",
                         "no_change", "insufficient_data"):
            label, onset = "insufficient_data", None
        if label in ("no_change", "insufficient_data"):
            onset = None
        with open(out_path, "w", encoding="utf-8") as fh:
            fh.write(json.dumps(
                {"label": label,
                 "onset_time": round(onset, 4) if onset is not None else None}
            ) + "\n")


if __name__ == "__main__":
    main()
