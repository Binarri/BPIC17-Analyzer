import contextlib
import importlib.metadata
import math
import random
import threading
import warnings
from collections import Counter
from time import perf_counter

import numpy as np
import pandas as pd
import pm4py

ACTIVITY_KEY = "concept:name"
CASE_KEY = "case:concept:name"

# Jumlah prefix acak yang diverifikasi ulang langsung dengan replay PM4Py asli
# setiap kali precision dihitung dengan jalur cepat.
PRECISION_SELF_CHECK_SAMPLES = 150


# ----------------------------------------------------------------------
# Persiapan log (dilakukan SEKALI, dipakai ulang oleh keempat metrik)
# ----------------------------------------------------------------------
class PreparedLog:
    """
    Representasi ringan event log untuk evaluasi kualitas.

    PM4Py mengubah DataFrame menjadi EventLog (lewat event stream yang membawa
    SEMUA kolom) setiap kali sebuah fungsi TBR dipanggil. Untuk log besar
    (mis. BPIC17, 1,2 juta event) langkah itu sangat lambat dan diulang untuk
    fitness, precision, dan generalization. Di sini konversi dilakukan sekali
    dan hanya memuat atribut activity (satu-satunya atribut yang dipakai TBR).
    Urutan case (kemunculan pertama) dan urutan event (urutan baris) sama
    dengan konversi bawaan PM4Py, sehingga hasil metrik tidak berubah.
    """

    def __init__(self, traces, n_events):
        self.traces = traces  # list[tuple[str, ...]]
        self.n_cases = len(traces)
        self.n_events = int(n_events)
        self._variants = None
        self._event_log = None

    @property
    def empty(self):
        return self.n_events == 0

    def __len__(self):
        return self.n_events

    @property
    def variants(self):
        if self._variants is None:
            self._variants = Counter(self.traces)
        return self._variants

    @property
    def event_log(self):
        if self._event_log is None:
            from pm4py.objects.log.obj import Event, EventLog, Trace

            log = EventLog()
            for index, activities in enumerate(self.traces):
                trace = Trace()
                trace.attributes[CASE_KEY] = str(index)
                trace.attributes[ACTIVITY_KEY] = str(index)
                for activity in activities:
                    trace.append(Event({ACTIVITY_KEY: activity}))
                log.append(trace)
            self._event_log = log
        return self._event_log


def _traces_from_dataframe(df):
    case_codes, _ = pd.factorize(df[CASE_KEY], sort=False)
    activity_codes, activity_names = pd.factorize(df[ACTIVITY_KEY], sort=False)
    names = np.asarray(activity_names, dtype=object)

    # Pengurutan stabil: urutan baris di dalam satu case tidak berubah.
    order = np.argsort(case_codes, kind="stable")
    sorted_cases = case_codes[order]
    sorted_activities = activity_codes[order]
    boundaries = np.flatnonzero(np.diff(sorted_cases)) + 1
    groups = np.split(sorted_activities, boundaries)
    return [tuple(names[group]) for group in groups]


def prepare_log(log):
    """Mengubah DataFrame / EventLog menjadi PreparedLog (idempotent)."""
    if isinstance(log, PreparedLog):
        return log
    if isinstance(log, pd.DataFrame):
        for column in (CASE_KEY, ACTIVITY_KEY):
            if column not in log.columns:
                raise ValueError(f"Atribut wajib tidak ditemukan: {column}")
        prepared = PreparedLog(_traces_from_dataframe(log), len(log))
        return prepared
    # EventLog bawaan PM4Py
    traces = [tuple(event[ACTIVITY_KEY] for event in trace) for trace in log]
    prepared = PreparedLog(traces, sum(len(t) for t in traces))
    prepared._event_log = log
    return prepared


def _is_empty_log(log):
    if log is None:
        return True
    if isinstance(log, PreparedLog):
        return log.empty
    return bool(getattr(log, "empty", False))


# ----------------------------------------------------------------------
# Percepatan replay PM4Py (hasil identik, hanya menghindari kerja berulang)
# ----------------------------------------------------------------------
_replay_state = threading.local()
_patch_lock = threading.Lock()
_patched = False


def _effective_tbr_parameters(parameters, variant):
    """
    Parameter TBR yang benar-benar memengaruhi hasil replay, dengan nilai
    default PM4Py. Dua pemanggilan dengan parameter efektif sama (mis.
    fitness dan generalization) menghasilkan replay yang sama persis.
    """
    from pm4py.algo.conformance.tokenreplay import algorithm as replay_algorithm
    from pm4py.algo.conformance.tokenreplay.variants import token_replay as tbr

    if variant not in (None, replay_algorithm.Variants.TOKEN_REPLAY, tbr):
        raise ValueError("varian replay lain")

    def value(enum_member, default):
        for key in (enum_member, enum_member.value):
            if key in parameters:
                return parameters[key]
        return default

    p = tbr.Parameters
    activity = value(p.ACTIVITY_KEY, None)
    if activity is None:
        activity = parameters.get("pm4py:param:activity_key", ACTIVITY_KEY)
    unknown = [
        str(k) for k in parameters
        if str(k) not in _KNOWN_TBR_KEYS and not str(k).startswith("pm4py:param:")
    ]
    if unknown:
        raise ValueError("parameter tidak dikenal")
    return (
        activity,
        value(p.CONSIDER_REMAINING_IN_FITNESS, True),
        value(p.TRY_TO_REACH_FINAL_MARKING_THROUGH_HIDDEN, True),
        value(p.STOP_IMMEDIATELY_UNFIT, False),
        value(p.WALK_THROUGH_HIDDEN_TRANS, True),
        value(p.CLEANING_TOKEN_FLOOD, False),
    )


_KNOWN_TBR_KEYS = {
    "Parameters.ACTIVITY_KEY", "Parameters.CASE_ID_KEY",
    "Parameters.SHOW_PROGRESS_BAR", "Parameters.CONSIDER_REMAINING_IN_FITNESS",
    "Parameters.TRY_TO_REACH_FINAL_MARKING_THROUGH_HIDDEN",
    "Parameters.STOP_IMMEDIATELY_UNFIT", "Parameters.WALK_THROUGH_HIDDEN_TRANS",
    "Parameters.CLEANING_TOKEN_FLOOD",
}


def _install_replay_patches():
    """
    Memasang dua pembungkus yang aktif HANYA di dalam fast_replay():

    1. semantics.enabled_transitions: PM4Py memindai seluruh transisi untuk
       setiap event; hasilnya hanya bergantung pada marking, sehingga
       di-cache per (net, marking).
    2. token_replay.apply: fitness dan generalization menjalankan TBR yang
       sama persis (log, net, marking, parameter sama); hasilnya dipakai ulang.
    """
    global _patched
    with _patch_lock:
        if _patched:
            return
        from pm4py.algo.conformance.tokenreplay import algorithm as replay_algorithm
        from pm4py.objects.petri_net import semantics

        original_enabled = semantics.enabled_transitions
        original_apply = replay_algorithm.apply

        def cached_enabled(net, marking):
            if not getattr(_replay_state, "active", False):
                return original_enabled(net, marking)
            memo = _replay_state.enabled_memo
            key = (id(net), frozenset(marking.items()))
            result = memo.get(key)
            if result is None:
                result = original_enabled(net, marking)
                memo[key] = result
            return result

        def shared_apply(log, net, initial_marking, final_marking, *args, **kwargs):
            share = getattr(_replay_state, "tbr_share", None)
            if share is None or args:
                return original_apply(
                    log, net, initial_marking, final_marking, *args, **kwargs
                )
            parameters = kwargs.get("parameters") or {}
            try:
                key = (
                    id(log), id(net), id(initial_marking), id(final_marking),
                    _effective_tbr_parameters(
                        parameters, kwargs.get("variant")
                    ),
                )
            except Exception:
                return original_apply(
                    log, net, initial_marking, final_marking, **kwargs
                )
            if key not in share:
                result = original_apply(
                    log, net, initial_marking, final_marking, **kwargs
                )
                # Simpan referensi kuat ke objek input agar id() tidak dipakai
                # ulang oleh objek lain selama entri cache masih hidup.
                share[key] = (result, log, net, initial_marking, final_marking)
            return share[key][0]

        semantics.enabled_transitions = cached_enabled
        replay_algorithm.apply = shared_apply
        _patched = True


@contextlib.contextmanager
def fast_replay():
    """Aktifkan cache replay untuk thread ini selama blok `with`."""
    _install_replay_patches()
    previous = (
        getattr(_replay_state, "active", False),
        getattr(_replay_state, "enabled_memo", None),
        getattr(_replay_state, "tbr_share", None),
    )
    _replay_state.active = True
    _replay_state.enabled_memo = previous[1] if previous[0] else {}
    _replay_state.tbr_share = previous[2] if previous[0] else {}
    try:
        yield
    finally:
        _replay_state.active, _replay_state.enabled_memo, _replay_state.tbr_share = previous


@contextlib.contextmanager
def _quiet_pm4py():
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        yield


def _pm4py_version():
    return importlib.metadata.version("pm4py")


def _check_inputs(log, net, initial_marking, final_marking):
    if _is_empty_log(log):
        raise ValueError("Event log belum tersedia atau kosong.")
    if net is None:
        raise ValueError("Petri net belum tersedia.")
    if initial_marking is None or final_marking is None:
        raise ValueError("Initial marking atau final marking belum tersedia.")


def calculate_fitness(log, net, initial_marking, final_marking):
    """
    Menghitung fitness model menggunakan PM4Py
    Token-Based Replay (pm4py.fitness_token_based_replay).
    """
    _check_inputs(log, net, initial_marking, final_marking)
    event_log = prepare_log(log).event_log

    with _quiet_pm4py():
        result = pm4py.fitness_token_based_replay(
            event_log,
            net,
            initial_marking,
            final_marking,
        )

    return {
        "value": float(result["log_fitness"]),
        "pm4py_version": _pm4py_version(),
    }


def _replay_parameters():
    """Parameter TBR yang sama dengan etconformance_token milik PM4Py."""
    from pm4py.algo.conformance.tokenreplay.variants import token_replay as tbr

    p = tbr.Parameters
    return {
        p.SHOW_PROGRESS_BAR: False,
        p.CONSIDER_REMAINING_IN_FITNESS: False,
        p.TRY_TO_REACH_FINAL_MARKING_THROUGH_HIDDEN: False,
        p.STOP_IMMEDIATELY_UNFIT: True,
        p.WALK_THROUGH_HIDDEN_TRANS: True,
        p.CLEANING_TOKEN_FLOOD: False,
        p.ACTIVITY_KEY: ACTIVITY_KEY,
    }


def _replay_prefixes(prefixes, net, initial_marking, final_marking):
    """Replay TBR PM4Py (parameter ETConformance) pada daftar prefix."""
    from pm4py.algo.conformance.tokenreplay import algorithm as replay_algorithm
    from pm4py.objects.log.obj import Event, EventLog, Trace

    log = EventLog()
    for prefix in prefixes:
        trace = Trace()
        for activity in prefix:
            trace.append(Event({ACTIVITY_KEY: activity}))
        log.append(trace)

    # Batch prefix bersifat sementara: jangan masuk cache replay bersama.
    shared = getattr(_replay_state, "tbr_share", None)
    _replay_state.tbr_share = None
    try:
        return replay_algorithm.apply(
            log,
            net,
            initial_marking,
            final_marking,
            variant=replay_algorithm.Variants.TOKEN_REPLAY,
            parameters=_replay_parameters(),
        )
    finally:
        _replay_state.tbr_share = shared


def _replay_outcome(result):
    """(fit?, kunci marking, label transisi visible yang enabled)."""
    if not result["trace_is_fit"]:
        return None
    labels = frozenset(
        t.label
        for t in result["enabled_transitions_in_marking"]
        if t.label is not None
    )
    return frozenset(result["reached_marking"].items()), labels


class _PrecisionVerificationError(RuntimeError):
    pass


def _precision_prefix_states(prepared, net, initial_marking, final_marking):
    """
    ETConformance precision (Munoz-Gama & Carmona) dengan hasil identik
    pm4py.precision_token_based_replay.

    PM4Py me-replay SETIAP prefix unik dari awal (puluhan sampai ratusan ribu
    replay pada log besar). Hasil replay prefix p+a hanya bergantung pada
    (marking setelah p, aktivitas a). Karena jumlah marking yang tercapai
    sangat kecil, prefix disusun menjadi pohon (trie) dan replay PM4Py hanya
    dijalankan satu kali untuk setiap pasangan (marking, aktivitas) baru.
    """
    from pm4py.algo.evaluation.precision.variants.etconformance_token import (
        get_visible_transitions_eventually_enabled_by_marking,
    )

    # --- 1. Pohon prefix + frekuensi + aktivitas berikutnya --------------
    children = [{}]
    parent = [-1]
    via = [None]
    depth = [0]
    next_acts = [set()]
    count = [0]
    levels = {}

    for trace, occurrences in prepared.variants.items():
        node = 0
        for i, activity in enumerate(trace):
            if i >= 1:
                next_acts[node].add(activity)
                count[node] += occurrences
            if i + 1 < len(trace):
                child = children[node].get(activity)
                if child is None:
                    child = len(children)
                    children.append({})
                    parent.append(node)
                    via.append(activity)
                    depth.append(i + 1)
                    next_acts.append(set())
                    count.append(0)
                    children[node][activity] = child
                    levels.setdefault(i + 1, []).append(child)
                node = child

    # --- 2. Penelusuran per level dengan memoisasi (marking, aktivitas) ---
    ROOT = 0
    state = [None] * len(children)  # None = tidak fit; selain itu id kelas
    state[ROOT] = ROOT
    class_labels = {ROOT: None}
    class_rep = {ROOT: ()}
    class_by_key = {}
    transitions = {}  # (kelas, aktivitas) -> id kelas | -1 (tidak fit)

    for level in sorted(levels):
        pending = {}
        for node in levels[level]:
            parent_class = state[parent[node]]
            if parent_class is None:
                continue
            key = (parent_class, via[node])
            if key not in transitions and key not in pending:
                pending[key] = class_rep[parent_class] + (via[node],)

        if pending:
            keys = list(pending)
            results = _replay_prefixes(
                [pending[k] for k in keys], net, initial_marking, final_marking
            )
            for key, result in zip(keys, results):
                outcome = _replay_outcome(result)
                if outcome is None:
                    transitions[key] = -1
                    continue
                class_key = outcome  # (marking, label)
                class_id = class_by_key.get(class_key)
                if class_id is None:
                    class_id = len(class_by_key) + 1
                    class_by_key[class_key] = class_id
                    class_labels[class_id] = outcome[1]
                    class_rep[class_id] = pending[key]
                transitions[key] = class_id

        for node in levels[level]:
            parent_class = state[parent[node]]
            if parent_class is None:
                continue
            class_id = transitions[(parent_class, via[node])]
            state[node] = None if class_id == -1 else class_id

    # --- 3. Verifikasi acak langsung terhadap replay PM4Py ----------------
    non_root = list(range(1, len(children)))
    sample_size = min(PRECISION_SELF_CHECK_SAMPLES, len(non_root))
    if sample_size:
        rng = random.Random(0)
        chosen = rng.sample(non_root, sample_size)
        chosen.extend(sorted(non_root, key=lambda n: depth[n])[-5:])  # prefix terdalam

        def prefix_of(node):
            activities = []
            while node > 0:
                activities.append(via[node])
                node = parent[node]
            return tuple(reversed(activities))

        results = _replay_prefixes(
            [prefix_of(n) for n in chosen], net, initial_marking, final_marking
        )
        for node, result in zip(chosen, results):
            outcome = _replay_outcome(result)
            if outcome is None:
                if state[node] is not None:
                    raise _PrecisionVerificationError("status fit tidak cocok")
            else:
                if state[node] is None or class_labels[state[node]] != outcome[1]:
                    raise _PrecisionVerificationError("transisi enabled tidak cocok")

    # --- 4. Rumus precision (identik dengan PM4Py) ------------------------
    sum_at = 0
    sum_ee = 0

    start_activities = {trace[0] for trace in prepared.variants if trace}
    initial_enabled = {
        t.label
        for t in get_visible_transitions_eventually_enabled_by_marking(
            net, initial_marking
        )
    }
    n_traces = prepared.n_cases
    sum_at += n_traces * len(initial_enabled)
    sum_ee += n_traces * len(initial_enabled.difference(start_activities))

    for node in range(1, len(children)):
        class_id = state[node]
        if class_id is None or not count[node]:
            continue
        labels = class_labels[class_id]
        sum_at += len(labels) * count[node]
        sum_ee += len(labels.difference(next_acts[node])) * count[node]

    precision = 1.0
    if sum_at > 0:
        precision = 1 - float(sum_ee) / float(sum_at)
    return precision, len(children) - 1, len(class_by_key)


def calculate_precision(log, net, initial_marking, final_marking, exact=False):
    """
    Menghitung precision model (ETConformance berbasis Token-Based Replay).

    Jalur default memakai replay PM4Py per pasangan (marking, aktivitas) dan
    diverifikasi otomatis terhadap replay PM4Py langsung; bila verifikasi
    gagal atau terjadi kesalahan, dipakai pm4py.precision_token_based_replay.
    exact=True memaksa pemakaian fungsi PM4Py tersebut secara langsung.
    """
    _check_inputs(log, net, initial_marking, final_marking)
    prepared = prepare_log(log)

    method = "pm4py.precision_token_based_replay"
    value = None

    if not exact:
        try:
            with _quiet_pm4py(), fast_replay():
                value, _, _ = _precision_prefix_states(
                    prepared, net, initial_marking, final_marking
                )
            method = "ETConformance (prefix-state cache, terverifikasi PM4Py)"
        except Exception as error:  # fallback aman ke fungsi PM4Py asli
            print(
                f"[MODEL QUALITY] jalur cepat precision dilewati "
                f"({type(error).__name__}: {error}); memakai fungsi PM4Py.",
                flush=True,
            )
            value = None

    if value is None:
        with _quiet_pm4py(), fast_replay():
            value = pm4py.precision_token_based_replay(
                prepared.event_log,
                net,
                initial_marking,
                final_marking,
            )

    return {
        "value": float(value),
        "pm4py_version": _pm4py_version(),
        "method": method,
    }


# ----------------------------------------------------------------------
# Generalization, Simplicity, dan integrasi empat dimensi kualitas (F12)
# ----------------------------------------------------------------------
def _validate_model_inputs(log, net, initial_marking, final_marking, *, needs_log):
    """Validasi input sesuai kebutuhan masing-masing metrik."""
    if needs_log and _is_empty_log(log):
        raise ValueError("Event log belum tersedia atau kosong.")
    if net is None:
        raise ValueError("Petri net belum tersedia.")
    if initial_marking is None or final_marking is None:
        raise ValueError("Initial marking atau final marking belum tersedia.")


def calculate_generalization(log, net, initial_marking, final_marking):
    """Menghitung generalization menggunakan token-based replay PM4Py."""
    _validate_model_inputs(
        log, net, initial_marking, final_marking, needs_log=True
    )
    event_log = prepare_log(log).event_log
    with _quiet_pm4py():
        value = pm4py.generalization_tbr(
            event_log, net, initial_marking, final_marking
        )
    return {
        "value": float(value),
        "pm4py_version": _pm4py_version(),
    }


def calculate_simplicity(net, initial_marking, final_marking):
    """Menghitung simplicity Petri net menggunakan PM4Py."""
    _validate_model_inputs(
        None, net, initial_marking, final_marking, needs_log=False
    )
    value = pm4py.simplicity_petri_net(
        net, initial_marking, final_marking
    )
    return {
        "value": float(value),
        "pm4py_version": _pm4py_version(),
    }


def _evaluate_metric(function, *args):
    """Jalankan satu metrik secara terisolasi agar error tidak merusak metrik lain."""
    try:
        result = function(*args)
        value = float(result["value"])
        if not math.isfinite(value):
            raise ValueError("PM4Py menghasilkan nilai yang bukan angka finite.")
        return {"value": value, "error": None}
    except Exception as error:
        return {
            "value": None,
            "error": f"{type(error).__name__}: {error}",
        }


def calculate_model_quality(
    log,
    net,
    initial_marking,
    final_marking,
    progress_callback=None,
    cache=None,
):
    """
    Menghitung empat dimensi kualitas. Hasil sukses disimpan pada cache
    milik hasil discovery dan digunakan kembali selama input tidak berubah.
    """

    total_events = len(log)
    total_cases = (
        log.n_cases
        if isinstance(log, PreparedLog)
        else int(log[CASE_KEY].nunique())
    )

    # Konversi log dilakukan SEKALI, dipakai ulang untuk keempat metrik.
    prepare_started = perf_counter()
    prepared = prepare_log(log)
    print(
        f"[MODEL QUALITY] persiapan log: "
        f"{perf_counter() - prepare_started:.2f} detik",
        flush=True,
    )

    metrics = [
        (
            "fitness",
            calculate_fitness,
            (prepared, net, initial_marking, final_marking),
        ),
        (
            "precision",
            calculate_precision,
            (prepared, net, initial_marking, final_marking),
        ),
        (
            "generalization",
            calculate_generalization,
            (prepared, net, initial_marking, final_marking),
        ),
        (
            "simplicity",
            calculate_simplicity,
            (net, initial_marking, final_marking),
        ),
    ]

    results = {}
    cache = cache if cache is not None else {}
    cache_key = (
        id(log), id(net), total_events,
        _pm4py_version(),
    )
    cached_metrics = cache.setdefault(cache_key, {})

    print("Total events:", total_events)
    print("Total cases:", total_cases)

    # fast_replay: cache replay PM4Py yang dipakai bersama oleh fitness dan
    # generalization (hasil sama persis, hanya tidak dihitung dua kali).
    with fast_replay():
        for name, function, args in metrics:
            started = perf_counter()

            if name in cached_metrics:
                results[name] = cached_metrics[name]
                print(
                    f"[MODEL QUALITY] {name}: menggunakan cache",
                    flush=True,
                )
            else:
                results[name] = _evaluate_metric(function, *args)
                # Hanya hasil sukses yang disimpan; error bisa dicoba ulang.
                if results[name]["error"] is None:
                    cached_metrics[name] = results[name]

            elapsed = perf_counter() - started

            print(
                f"[MODEL QUALITY] {name}: {elapsed:.2f} detik",
                flush=True,
            )

            if progress_callback is not None:
                progress_callback(name, results[name])

    return results