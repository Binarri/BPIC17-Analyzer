"""
Conformance checking (seperti plugin "Replay a Log on Petri Net" di ProM).

Dua teknik disediakan:

1. Token-based replay (TBR)
   Setiap trace "dimainkan" pada Petri net. Token yang harus dibuat paksa
   (missing) dan token yang tersisa di akhir (remaining) menunjukkan
   penyimpangan. Fitness trace = 0.5 (1 - m/c) + 0.5 (1 - r/p).

2. Alignments
   Untuk setiap trace dicari jalur model yang paling mirip. Hasilnya berupa
   pasangan langkah: synchronous move (log dan model sama), log move
   (event ada di log tetapi tidak dimungkinkan model), dan model move
   (model mewajibkan aktivitas yang tidak ada di log).

Agar cepat, replay dilakukan sekali per varian (urutan aktivitas unik)
lalu hasilnya dipetakan kembali ke semua case dengan varian yang sama.
Hasilnya identik dengan replay per case karena kedua teknik hanya
memakai urutan aktivitas.
"""

from collections import Counter
from time import perf_counter

import numpy as np
import pandas as pd
import pm4py
from pm4py.objects.log.obj import Event, EventLog, Trace

CASE_KEY = "case:concept:name"
ACTIVITY_KEY = "concept:name"
SKIP = ">>"
DEFAULT_ALIGNMENT_TIMEOUT = 10.0  # detik per varian


# ----------------------------------------------------------------------
# Persiapan varian
# ----------------------------------------------------------------------
def case_variants(dataframe):
    """
    Mengembalikan (variants, case_table):
    - variants: DataFrame [variant_id, trace (tuple), cases] urut frekuensi;
    - case_table: DataFrame [case, variant_id, events].
    Urutan event dalam case mengikuti urutan baris event log.
    """
    if dataframe is None or dataframe.empty:
        raise ValueError("Event log kosong atau belum tersedia.")
    for column in (CASE_KEY, ACTIVITY_KEY):
        if column not in dataframe.columns:
            raise ValueError(f"Atribut wajib tidak ditemukan: {column}")

    # Sama dengan groupby(sort=False).agg(tuple), tetapi tanpa fungsi Python per case.
    codes, uniques = pd.factorize(dataframe[CASE_KEY], sort=False)
    order = np.argsort(codes, kind="stable")
    sorted_codes = codes[order]
    bounds = np.flatnonzero(np.diff(sorted_codes)) + 1
    starts = np.concatenate(([0], bounds)).tolist()
    ends = np.concatenate((bounds, [len(order)])).tolist()
    acts = dataframe[ACTIVITY_KEY].astype(str).to_numpy()[order].tolist()
    traces = pd.Series(
        [tuple(acts[a:b]) for a, b in zip(starts, ends)],
        index=pd.Index(uniques[sorted_codes[starts]] if len(order) else uniques[:0]),
    )
    counts = Counter(traces.values)
    ordered = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))
    variant_id = {trace: i + 1 for i, (trace, _) in enumerate(ordered)}
    variants = pd.DataFrame(
        {
            "variant_id": [variant_id[t] for t, _ in ordered],
            "trace": [t for t, _ in ordered],
            "cases": [c for _, c in ordered],
        }
    )
    case_table = pd.DataFrame(
        {
            "case": traces.index.astype(str),
            "variant_id": [variant_id[t] for t in traces.values],
            "events": [len(t) for t in traces.values],
        }
    )
    return variants, case_table


def _variant_log(traces):
    log = EventLog()
    for index, activities in enumerate(traces):
        trace = Trace()
        trace.attributes[ACTIVITY_KEY] = str(index)
        trace.attributes[CASE_KEY] = str(index)
        for activity in activities:
            trace.append(Event({ACTIVITY_KEY: activity}))
        log.append(trace)
    return log


def _check_model(net, initial_marking, final_marking):
    if net is None:
        raise ValueError("Petri net belum tersedia.")
    if not initial_marking or not final_marking:
        raise ValueError("Initial marking atau final marking belum tersedia.")


def model_activities(net):
    return {t.label for t in net.transitions if t.label is not None}


# ----------------------------------------------------------------------
# Token-based replay
# ----------------------------------------------------------------------
def token_based_replay(dataframe, net, initial_marking, final_marking):
    """Token-based replay per varian, dipetakan ke case."""
    _check_model(net, initial_marking, final_marking)
    started = perf_counter()
    variants, case_table = case_variants(dataframe)

    # fast_replay: cache enabled_transitions per marking (hasil identik,
    # ±1,8x lebih cepat pada BPIC17; lihat modules.model_quality).
    from modules.model_quality import fast_replay

    with fast_replay():
        replayed = pm4py.conformance_diagnostics_token_based_replay(
            _variant_log(variants["trace"]), net, initial_marking, final_marking
        )

    known = model_activities(net)
    rows = []
    problems = Counter()
    for (_, variant), result in zip(variants.iterrows(), replayed):
        # Catatan: TBR PM4Py melewati event yang aktivitasnya tidak ada di model
        # (trace tetap bisa dianggap fit). Aktivitas tersebut dicatat terpisah.
        outside = sorted(set(variant["trace"]) - known)
        labels = sorted(
            {t.label for t in result.get("transitions_with_problems", []) if t.label}
        )
        for label in labels:
            problems[label] += int(variant["cases"])
        rows.append(
            {
                "variant_id": int(variant["variant_id"]),
                "cases": int(variant["cases"]),
                "events": len(variant["trace"]),
                "fit": bool(result["trace_is_fit"]),
                "trace_fitness": float(result["trace_fitness"]),
                "missing": int(result["missing_tokens"]),
                "remaining": int(result["remaining_tokens"]),
                "consumed": int(result["consumed_tokens"]),
                "produced": int(result["produced_tokens"]),
                "problem_activities": ", ".join(labels),
                "outside_model": ", ".join(outside),
                "trace": " → ".join(variant["trace"]),
            }
        )
    variant_results = pd.DataFrame(rows)

    weights = variant_results["cases"]
    m = int((variant_results["missing"] * weights).sum())
    c = int((variant_results["consumed"] * weights).sum())
    r = int((variant_results["remaining"] * weights).sum())
    p = int((variant_results["produced"] * weights).sum())
    log_fitness = 0.5 * (1 - m / c if c else 1.0) + 0.5 * (1 - r / p if p else 1.0)

    cases = case_table.merge(
        variant_results[["variant_id", "fit", "trace_fitness", "missing", "remaining",
                         "problem_activities", "outside_model"]],
        on="variant_id", how="left",
    )
    fitting_cases = int(cases["fit"].sum())
    total_cases = len(cases)

    unknown = sorted(set(dataframe[ACTIVITY_KEY].astype(str).unique()) - known)
    cases_outside = int((cases["outside_model"] != "").sum())
    activity_problems = pd.DataFrame(
        [{"activity": a, "cases": n, "percentage": n / total_cases * 100}
         for a, n in problems.most_common()],
        columns=["activity", "cases", "percentage"],
    )

    return {
        "technique": "Token-based replay",
        "log_fitness": float(log_fitness),
        "fitting_cases": fitting_cases,
        "total_cases": total_cases,
        "fitting_percentage": fitting_cases / total_cases * 100 if total_cases else 0.0,
        "average_trace_fitness": float((cases["trace_fitness"]).mean()),
        "tokens": {"missing": m, "consumed": c, "remaining": r, "produced": p},
        "variants": variant_results,
        "cases": cases,
        "activity_problems": activity_problems,
        "activities_not_in_model": unknown,
        "cases_with_outside_activities": cases_outside,
        "elapsed": perf_counter() - started,
    }


# ----------------------------------------------------------------------
# Alignments
# ----------------------------------------------------------------------
def _alignment_parameters(timeout):
    from pm4py.algo.conformance.alignments.petri_net.variants import state_equation_a_star

    params = state_equation_a_star.Parameters
    return {params.PARAM_MAX_ALIGN_TIME_TRACE: float(timeout)}


def _align_variant(trace, net, initial_marking, final_marking, parameters):
    from pm4py.algo.conformance.alignments.petri_net import algorithm as alignments

    log = _variant_log([trace])
    return alignments.apply(log, net, initial_marking, final_marking, parameters=parameters)[0]


def alignments(dataframe, net, initial_marking, final_marking,
               timeout_per_variant=DEFAULT_ALIGNMENT_TIMEOUT, max_variants=None,
               progress_callback=None, should_stop=None):
    """
    Alignment per varian.

    timeout_per_variant: batas waktu pencarian alignment satu varian (detik);
        varian yang melewati batas ditandai 'timeout' dan tidak dihitung.
    max_variants: hanya align N varian paling sering (None = semua).
    progress_callback(done, total): dipanggil setiap satu varian selesai.
    should_stop(): bila mengembalikan True, proses dihentikan lebih awal.
    """
    _check_model(net, initial_marking, final_marking)
    started = perf_counter()
    variants, case_table = case_variants(dataframe)
    variants_in_log = len(variants)
    if max_variants is not None:
        variants = variants.head(int(max_variants))
    parameters = _alignment_parameters(timeout_per_variant)

    rows = []
    moves = {}  # activity -> Counter(sync, log, model)
    total = len(variants)
    stopped = False
    for done, (_, variant) in enumerate(variants.iterrows(), start=1):
        if should_stop is not None and should_stop():
            stopped = True
            break
        trace = variant["trace"]
        weight = int(variant["cases"])
        result = _align_variant(trace, net, initial_marking, final_marking, parameters)
        row = {
            "variant_id": int(variant["variant_id"]),
            "cases": weight,
            "events": len(trace),
            "status": "ok",
            "fitness": None,
            "cost": None,
            "bwc": None,
            "log_moves": None,
            "model_moves": None,
            "deviations": "",
            "trace": " → ".join(trace),
        }
        if result is None or result.get("alignment") is None:
            row["status"] = "timeout"
        else:
            log_moves, model_moves, deviations = 0, 0, []
            for log_label, model_label in result["alignment"]:
                if log_label != SKIP and model_label != SKIP:
                    moves.setdefault(log_label, Counter())["sync"] += weight
                elif log_label != SKIP:
                    log_moves += 1
                    moves.setdefault(log_label, Counter())["log"] += weight
                    deviations.append(f"+{log_label}")
                elif model_label is not None:  # None = transisi tak terlihat (tau)
                    model_moves += 1
                    moves.setdefault(model_label, Counter())["model"] += weight
                    deviations.append(f"−{model_label}")
            row.update(
                fitness=float(result["fitness"]),
                cost=float(result["cost"]),
                bwc=float(result["bwc"]) if result.get("bwc") is not None else None,
                log_moves=log_moves,
                model_moves=model_moves,
                deviations=", ".join(deviations),
            )
        rows.append(row)
        if progress_callback is not None:
            progress_callback(done, total)

    variant_results = pd.DataFrame(rows, columns=[
        "variant_id", "cases", "events", "status", "fitness", "cost", "bwc",
        "log_moves", "model_moves", "deviations", "trace",
    ])
    aligned = variant_results[variant_results["status"] == "ok"]
    aligned_cases = int(aligned["cases"].sum())
    fitting_cases = int(aligned.loc[(aligned["log_moves"] == 0) & (aligned["model_moves"] == 0),
                                    "cases"].sum())
    avg_fitness = (
        float((aligned["fitness"] * aligned["cases"]).sum() / aligned_cases)
        if aligned_cases else None
    )

    # Log fitness gaya PM4Py (fitness_alignments): 1 - total biaya / total
    # biaya terburuk (best worst cost), dibobot jumlah case per varian.
    with_bwc = aligned.dropna(subset=["bwc"])
    total_bwc = float((with_bwc["bwc"] * with_bwc["cases"]).sum())
    total_cost = float((with_bwc["cost"] * with_bwc["cases"]).sum())
    log_fitness = 1.0 - total_cost / total_bwc if total_bwc > 0 else None

    move_rows = []
    for activity, counter in moves.items():
        total_moves = counter["sync"] + counter["log"] + counter["model"]
        move_rows.append(
            {
                "activity": activity,
                "sync_moves": counter["sync"],
                "log_moves": counter["log"],
                "model_moves": counter["model"],
                "deviation_ratio": (counter["log"] + counter["model"]) / total_moves
                if total_moves else 0.0,
            }
        )
    activity_moves = pd.DataFrame(
        move_rows,
        columns=["activity", "sync_moves", "log_moves", "model_moves", "deviation_ratio"],
    ).sort_values(["log_moves", "model_moves"], ascending=False, ignore_index=True)

    cases = case_table.merge(
        variant_results[["variant_id", "status", "fitness", "log_moves", "model_moves",
                         "deviations"]],
        on="variant_id", how="inner",
    )

    return {
        "technique": "Alignments",
        "log_fitness": log_fitness,
        "average_trace_fitness": avg_fitness,
        "fitting_cases": fitting_cases,
        "aligned_cases": aligned_cases,
        "total_cases": len(case_table),
        "fitting_percentage": fitting_cases / aligned_cases * 100 if aligned_cases else 0.0,
        "variants_aligned": int(len(aligned)),
        "variants_timeout": int((variant_results["status"] == "timeout").sum()),
        "variants_total": total,
        "variants_in_log": variants_in_log,
        "stopped": stopped,
        "variants": variant_results,
        "cases": cases,
        "activity_moves": activity_moves,
        "elapsed": perf_counter() - started,
    }
