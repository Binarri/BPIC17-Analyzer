"""Test fitur gaya ProM: Heuristics Miner, IM noise, PNML, conformance, workspace."""

import pandas as pd
import pm4py
import pytest

from modules import conformance
from modules.heuristics_miner import discover_heuristics
from modules.inductive_miner import discover_inductive
from modules.pnml_io import export_pnml, guess_final_marking, import_pnml
from modules.workspace import ACTIONS, Workspace, actions_for, compare_models, run_action

CASE, ACT, TS = "case:concept:name", "concept:name", "time:timestamp"


def make_log(traces):
    """traces: dict case_id -> list aktivitas (timestamp berurutan)."""
    rows = []
    for case_id, activities in traces.items():
        for i, activity in enumerate(activities):
            rows.append({CASE: case_id, ACT: activity,
                         TS: pd.Timestamp("2026-01-01", tz="UTC") + pd.Timedelta(hours=i)})
    return pd.DataFrame(rows)


@pytest.fixture
def clean_log():
    # 10 case "a b c d", 5 case "a c b d" (b dan c paralel)
    traces = {f"c{i}": ["a", "b", "c", "d"] for i in range(10)}
    traces.update({f"p{i}": ["a", "c", "b", "d"] for i in range(5)})
    return make_log(traces)


@pytest.fixture
def noisy_log(clean_log):
    noise = make_log({"n1": ["a", "d"], "n2": ["a", "b", "x", "c", "d"]})
    return pd.concat([clean_log, noise], ignore_index=True)


# ----------------------------------------------------------------------
# Discovery
# ----------------------------------------------------------------------
def test_heuristics_returns_model_and_metadata(clean_log):
    result = discover_heuristics(clean_log)
    assert result["algorithm"] == "Heuristics Miner"
    assert result["total_cases"] == 15 and result["total_events"] == 60
    assert result["parameters"] == {"dependency_threshold": 0.5, "and_threshold": 0.65,
                                    "loop_two_threshold": 0.5}
    labels = {t.label for t in result["net"].transitions if t.label}
    assert labels == {"a", "b", "c", "d"}
    assert result["initial_marking"] and result["final_marking"]


def test_heuristics_does_not_mutate_input(clean_log):
    before = list(clean_log.columns)
    discover_heuristics(clean_log)
    assert list(clean_log.columns) == before


@pytest.mark.parametrize("bad", [-0.1, 1.5])
def test_heuristics_rejects_threshold_out_of_range(clean_log, bad):
    with pytest.raises(ValueError):
        discover_heuristics(clean_log, dependency_threshold=bad)


def test_heuristics_rejects_empty_and_missing_columns():
    with pytest.raises(ValueError):
        discover_heuristics(pd.DataFrame())
    with pytest.raises(ValueError):
        discover_heuristics(pd.DataFrame({CASE: ["1"], ACT: ["a"]}))


def test_heuristics_high_threshold_drops_rare_activity(noisy_log):
    low = discover_heuristics(noisy_log, dependency_threshold=0.0)
    high = discover_heuristics(noisy_log, dependency_threshold=0.9)
    low_labels = {t.label for t in low["net"].transitions if t.label}
    high_labels = {t.label for t in high["net"].transitions if t.label}
    assert "x" in low_labels
    assert len(high["net"].arcs) <= len(low["net"].arcs)
    assert high_labels <= low_labels


def test_inductive_baseline_unchanged_and_noise_variant(noisy_log):
    baseline = discover_inductive(noisy_log)
    assert baseline["parameters"]["noise_threshold"] == 0.0
    assert baseline["algorithm"] == "Inductive Miner"
    infrequent = discover_inductive(noisy_log, noise_threshold=0.3)
    assert infrequent["parameters"]["noise_threshold"] == 0.3
    assert infrequent["algorithm"] == "Inductive Miner - infrequent"
    base_labels = {t.label for t in baseline["net"].transitions if t.label}
    imf_labels = {t.label for t in infrequent["net"].transitions if t.label}
    assert "x" in base_labels and "x" not in imf_labels


def test_inductive_rejects_invalid_noise(clean_log):
    with pytest.raises(ValueError):
        discover_inductive(clean_log, noise_threshold=2)


def test_inductive_does_not_mutate_input(clean_log):
    before = list(clean_log.columns)
    discover_inductive(clean_log, noise_threshold=0.2)
    assert list(clean_log.columns) == before


# ----------------------------------------------------------------------
# PNML
# ----------------------------------------------------------------------
def test_pnml_round_trip(tmp_path, clean_log):
    model = discover_inductive(clean_log)
    path = export_pnml(model["net"], model["initial_marking"], model["final_marking"],
                       tmp_path / "model")
    assert path.suffix == ".pnml" and path.is_file()
    loaded = import_pnml(path)
    assert len(loaded["net"].places) == len(model["net"].places)
    assert len(loaded["net"].transitions) == len(model["net"].transitions)
    assert len(loaded["net"].arcs) == len(model["net"].arcs)
    assert sum(loaded["initial_marking"].values()) == 1
    assert sum(loaded["final_marking"].values()) == 1
    assert loaded["notes"] == []
    # Model hasil impor tetap dapat dipakai conformance checking.
    replay = conformance.token_based_replay(clean_log, loaded["net"], loaded["initial_marking"],
                                            loaded["final_marking"])
    assert replay["log_fitness"] == pytest.approx(1.0)


def test_pnml_without_final_marking_is_guessed(tmp_path, clean_log):
    model = discover_inductive(clean_log)
    path = tmp_path / "no_fm.pnml"
    pm4py.write_pnml(model["net"], model["initial_marking"], pm4py.objects.petri_net.obj.Marking(),
                     str(path))
    loaded = import_pnml(path)
    assert loaded["final_marking"]
    assert any("Final marking" in note for note in loaded["notes"])
    assert {p.name for p in loaded["final_marking"]} == {
        p.name for p in guess_final_marking(loaded["net"])
    }


def test_pnml_rejects_bad_files(tmp_path):
    with pytest.raises(FileNotFoundError):
        import_pnml(tmp_path / "missing.pnml")
    other = tmp_path / "model.txt"
    other.write_text("x")
    with pytest.raises(ValueError):
        import_pnml(other)
    with pytest.raises(ValueError):
        export_pnml(None, None, None, tmp_path / "x.pnml")


# ----------------------------------------------------------------------
# Conformance
# ----------------------------------------------------------------------
@pytest.fixture
def clean_model(clean_log):
    model = discover_inductive(clean_log)
    return model["net"], model["initial_marking"], model["final_marking"]


def test_case_variants_counts(noisy_log):
    variants, cases = conformance.case_variants(noisy_log)
    assert variants["cases"].sum() == 17 == len(cases)
    assert variants.iloc[0]["trace"] == ("a", "b", "c", "d")
    assert variants.iloc[0]["cases"] == 10
    assert set(cases.columns) == {"case", "variant_id", "events"}


def test_token_replay_perfect_fit(clean_log, clean_model):
    result = conformance.token_based_replay(clean_log, *clean_model)
    assert result["log_fitness"] == pytest.approx(1.0)
    assert result["fitting_cases"] == result["total_cases"] == 15
    assert result["activities_not_in_model"] == []


def test_token_replay_matches_pm4py_and_flags_deviating_cases(noisy_log, clean_model):
    result = conformance.token_based_replay(noisy_log, *clean_model)
    reference = pm4py.fitness_token_based_replay(noisy_log.copy(), *clean_model)
    assert result["log_fitness"] == pytest.approx(reference["log_fitness"])
    assert result["fitting_percentage"] == pytest.approx(reference["percentage_of_fitting_traces"])
    cases = result["cases"].set_index("case")
    assert set(cases.index[~cases["fit"]]) == {"n1"}
    # PM4Py melewati event 'x' (tidak ada di model); case n2 ditandai terpisah.
    assert cases.loc["n2", "outside_model"] == "x"
    assert result["activities_not_in_model"] == ["x"]
    assert result["cases_with_outside_activities"] == 1


def test_alignments_match_pm4py(noisy_log, clean_model):
    result = conformance.alignments(noisy_log, *clean_model)
    reference = pm4py.fitness_alignments(noisy_log.copy(), *clean_model)
    assert result["log_fitness"] == pytest.approx(reference["log_fitness"])
    assert result["average_trace_fitness"] == pytest.approx(reference["average_trace_fitness"])
    assert result["fitting_percentage"] == pytest.approx(reference["percentage_of_fitting_traces"])
    cases = result["cases"].set_index("case")
    assert cases.loc["n2", "log_moves"] == 1 and "+x" in cases.loc["n2", "deviations"]
    assert cases.loc["n1", "model_moves"] >= 2
    moves = result["activity_moves"].set_index("activity")
    assert moves.loc["x", "log_moves"] == 1 and moves.loc["x", "sync_moves"] == 0


def test_alignments_max_variants_progress_and_stop(noisy_log, clean_model):
    calls = []
    result = conformance.alignments(noisy_log, *clean_model, max_variants=2,
                                    progress_callback=lambda d, t: calls.append((d, t)))
    assert result["variants_total"] == 2 and result["variants_in_log"] == 4
    assert calls == [(1, 2), (2, 2)]
    stopped = conformance.alignments(noisy_log, *clean_model, should_stop=lambda: True)
    assert stopped["stopped"] and stopped["variants_aligned"] == 0


def test_conformance_rejects_missing_model(clean_log):
    with pytest.raises(ValueError):
        conformance.token_based_replay(clean_log, None, None, None)
    with pytest.raises(ValueError):
        conformance.case_variants(pd.DataFrame())


# ----------------------------------------------------------------------
# Workspace
# ----------------------------------------------------------------------
def test_workspace_objects_and_unique_names(clean_log):
    ws = Workspace()
    a = ws.add("log", "Log", {"dataframe": clean_log})
    b = ws.add("log", "Log", {"dataframe": clean_log})
    assert b.name == "Log (2)" and len(ws) == 2
    ws.rename(a.oid, "Utama")
    assert ws.get(a.oid).name == "Utama"
    ws.remove(b.oid)
    assert [o.oid for o in ws.objects("log")] == [a.oid]
    with pytest.raises(ValueError):
        ws.add("unknown", "x", None)
    with pytest.raises(ValueError):
        ws.rename(a.oid, "  ")


def test_actions_available_depend_on_input_kinds():
    assert {a.key for a in actions_for({"log"})} == {"alpha", "inductive", "heuristics"}
    assert {a.key for a in actions_for({"model"})} == {"soundness"}
    assert {a.key for a in actions_for({"log", "model"})} == {a.key for a in ACTIONS}


def test_run_action_chain_discovery_then_conformance(noisy_log):
    ws = Workspace()
    log = ws.add("log", "noisy", {"dataframe": noisy_log})
    (model,) = run_action(ws, "inductive", {"log": log.oid}, {"noise_threshold": 0.3})
    assert model.kind == "model" and model.parents == (log.oid,)
    assert model.data["parameters"]["noise_threshold"] == 0.3
    (replay,) = run_action(ws, "token_replay", {"log": log.oid, "model": model.oid})
    assert replay.kind == "conformance" and replay.data["model_name"] == model.name
    assert replay.data["fitting_cases"] == 16  # n1 tidak fit; n2 hanya punya event di luar model
    (aligned,) = run_action(ws, "alignments", {"log": log.oid, "model": model.oid})
    assert aligned.data["technique"] == "Alignments"
    (hm,) = run_action(ws, "heuristics", {"log": log.oid})
    assert hm.data["algorithm"] == "Heuristics Miner"
    assert len(ws) == 5


def test_run_action_validates_inputs(clean_log):
    ws = Workspace()
    log = ws.add("log", "log", {"dataframe": clean_log})
    with pytest.raises(ValueError):
        run_action(ws, "token_replay", {"log": log.oid})
    with pytest.raises(ValueError):
        run_action(ws, "soundness", {"model": log.oid})


def test_compare_models_collects_soundness_and_quality(clean_log):
    ws = Workspace()
    log = ws.add("log", "log", {"dataframe": clean_log})
    (alpha,) = run_action(ws, "alpha", {"log": log.oid})
    (hm,) = run_action(ws, "heuristics", {"log": log.oid})
    table = compare_models(ws)
    assert list(table["Model"]) == [alpha.name, hm.name]
    assert set(table["Soundness"]) == {"belum diperiksa"}
    assert table["Fitness"].isna().all()
    run_action(ws, "quality", {"log": log.oid, "model": alpha.oid})
    run_action(ws, "soundness", {"model": alpha.oid}, {"timeout": 30})
    row = compare_models(ws).set_index("Model").loc[alpha.name]
    assert row["Fitness"] == pytest.approx(1.0)
    assert row["Soundness"] == "Sound"
    assert row["Place"] == len(alpha.data["net"].places)
    assert "dependency_threshold=0.5" in compare_models(ws).set_index("Model").loc[hm.name, "Parameter"]


def test_compare_models_empty_workspace():
    assert compare_models(Workspace()).empty
