"""
Workspace dan Actions (konsep ProM).

Di ProM semua data adalah *resource* di Workspace (event log, Petri net,
hasil analisis). Pengguna memilih *action* (plugin); setiap action punya
input dengan jenis tertentu, parameter, dan menghasilkan resource baru yang
masuk kembali ke Workspace. Modul ini adalah inti non-GUI dari konsep
tersebut sehingga dapat diuji tanpa antarmuka.

Jenis resource (kind):
- "log"         : {"dataframe": DataFrame, "source": str}
- "model"       : hasil discovery / impor PNML (net, initial_marking, ...)
- "soundness"   : {"model_name", "net", "soundness"}
- "conformance" : hasil modules.conformance
- "quality"     : hasil modules.model_quality.calculate_model_quality
"""

from dataclasses import dataclass, field
from datetime import datetime
from itertools import count

KIND_LABELS = {
    "log": "Event log",
    "model": "Petri net",
    "soundness": "Soundness",
    "conformance": "Conformance",
    "quality": "Kualitas model",
}


@dataclass
class WorkspaceObject:
    oid: int
    kind: str
    name: str
    data: object
    parents: tuple = ()
    description: str = ""
    created: datetime = field(default_factory=datetime.now)

    @property
    def label(self):
        return f"[{KIND_LABELS.get(self.kind, self.kind)}] {self.name}"


class Workspace:
    def __init__(self):
        self._objects = {}
        self._ids = count(1)

    def add(self, kind, name, data, parents=(), description=""):
        if kind not in KIND_LABELS:
            raise ValueError(f"Jenis resource tidak dikenal: {kind}")
        obj = WorkspaceObject(next(self._ids), kind, self._unique_name(name), data,
                              tuple(parents), description)
        self._objects[obj.oid] = obj
        return obj

    def _unique_name(self, name):
        existing = {o.name for o in self._objects.values()}
        if name not in existing:
            return name
        n = 2
        while f"{name} ({n})" in existing:
            n += 1
        return f"{name} ({n})"

    def get(self, oid):
        return self._objects[oid]

    def remove(self, oid):
        self._objects.pop(oid, None)

    def rename(self, oid, name):
        name = str(name).strip()
        if not name:
            raise ValueError("Nama tidak boleh kosong.")
        self._objects[oid].name = name

    def objects(self, kind=None):
        items = list(self._objects.values())
        return [o for o in items if kind is None or o.kind == kind]

    def __len__(self):
        return len(self._objects)


# ----------------------------------------------------------------------
# Actions (plugin)
# ----------------------------------------------------------------------
@dataclass
class Param:
    key: str
    label: str
    kind: str  # "float" | "int"
    default: float
    minimum: float = 0.0
    maximum: float = 1.0
    step: float = 0.05
    help: str = ""


@dataclass
class Action:
    key: str
    name: str
    category: str
    inputs: tuple  # ((slot_name, kind), ...)
    outputs: str
    run: object  # callable(inputs: dict slot -> WorkspaceObject, params: dict, progress) -> list
    params: tuple = ()
    description: str = ""

    def default_params(self):
        return {p.key: p.default for p in self.params}


def _model_tuple(model):
    return model["net"], model["initial_marking"], model["final_marking"]


def _run_alpha(inputs, params, progress=None):
    from modules.alpha_miner import discover_alpha

    log = inputs["log"]
    result = discover_alpha(log.data["dataframe"])
    return [("model", "Alpha Miner", result, f"Log: {log.name}")]


def _run_inductive(inputs, params, progress=None):
    from modules.inductive_miner import discover_inductive

    log = inputs["log"]
    noise = float(params.get("noise_threshold", 0.0))
    result = discover_inductive(log.data["dataframe"], noise_threshold=noise)
    return [("model", f"Inductive Miner (noise {noise:g})", result, f"Log: {log.name}")]


def _run_heuristics(inputs, params, progress=None):
    from modules.heuristics_miner import describe_parameters, discover_heuristics

    log = inputs["log"]
    result = discover_heuristics(log.data["dataframe"], **params)
    return [("model", "Heuristics Miner", result,
             f"{describe_parameters(result['parameters'])}; log: {log.name}")]


def _run_soundness(inputs, params, progress=None):
    from modules.soundness import check_soundness

    model = inputs["model"]
    soundness = check_soundness(*_model_tuple(model.data),
                                timeout_seconds=int(params.get("timeout", 60)))
    model.data["soundness"] = soundness  # ikut tampil di tabel perbandingan model
    data = {"model_name": model.name, "net": model.data["net"], "soundness": soundness}
    return [("soundness", f"Soundness — {model.name}", data, soundness["status"])]


def _run_token_replay(inputs, params, progress=None):
    from modules.conformance import token_based_replay

    log, model = inputs["log"], inputs["model"]
    result = token_based_replay(log.data["dataframe"], *_model_tuple(model.data))
    result["log_name"], result["model_name"] = log.name, model.name
    return [("conformance", f"Token replay — {model.name}", result,
             f"fitness {result['log_fitness']:.4f}")]


def _run_alignments(inputs, params, progress=None):
    from modules.conformance import alignments

    log, model = inputs["log"], inputs["model"]
    max_variants = int(params.get("max_variants", 0)) or None
    result = alignments(
        log.data["dataframe"], *_model_tuple(model.data),
        timeout_per_variant=float(params.get("timeout_per_variant", 10)),
        max_variants=max_variants,
        progress_callback=progress,
        should_stop=getattr(progress, "should_stop", None),
    )
    result["log_name"], result["model_name"] = log.name, model.name
    fitness = result["average_trace_fitness"]
    return [("conformance", f"Alignments — {model.name}", result,
             f"fitness {fitness:.4f}" if fitness is not None else "tidak ada varian ter-align")]


def _run_quality(inputs, params, progress=None):
    from modules.model_quality import calculate_model_quality

    log, model = inputs["log"], inputs["model"]
    quality = calculate_model_quality(log.data["dataframe"], *_model_tuple(model.data))
    model.data["quality"] = quality  # ikut tampil di tabel perbandingan model
    quality = dict(quality)
    quality["log_name"], quality["model_name"] = log.name, model.name
    return [("quality", f"Kualitas — {model.name}", quality, f"4 dimensi pada log {log.name}")]


ACTIONS = (
    Action(
        "alpha", "Alpha Miner", "Discovery", (("log", "log"),), "model", _run_alpha,
        description="Discovery Petri net dengan algoritma Alpha (van der Aalst). "
                    "Tidak menangani loop pendek dan noise.",
    ),
    Action(
        "inductive", "Inductive Miner", "Discovery", (("log", "log"),), "model", _run_inductive,
        params=(
            Param("noise_threshold", "Noise threshold", "float", 0.0, 0.0, 1.0, 0.05,
                  "0 = Inductive Miner standar (baseline); > 0 = IM infrequent."),
        ),
        description="Discovery process tree lalu dikonversi ke Petri net; "
                    "model dijamin sound. Noise threshold membuang perilaku jarang.",
    ),
    Action(
        "heuristics", "Heuristics Miner", "Discovery", (("log", "log"),), "model",
        _run_heuristics,
        params=(
            Param("dependency_threshold", "Dependency threshold", "float", 0.5, 0.0, 1.0, 0.05),
            Param("and_threshold", "AND threshold", "float", 0.65, 0.0, 1.0, 0.05),
            Param("loop_two_threshold", "Loop-2 threshold", "float", 0.5, 0.0, 1.0, 0.05),
        ),
        description="Discovery berbasis frekuensi (dependency measure); "
                    "relasi di bawah ambang dianggap noise.",
    ),
    Action(
        "soundness", "Analyze with Woflan (soundness)", "Analysis", (("model", "model"),),
        "soundness", _run_soundness,
        params=(Param("timeout", "Batas waktu (detik)", "int", 60, 5, 600, 5),),
        description="Memeriksa apakah Petri net adalah sound workflow net "
                    "(pm4py.check_soundness / Woflan).",
    ),
    Action(
        "token_replay", "Replay log: token-based", "Conformance",
        (("log", "log"), ("model", "model")), "conformance", _run_token_replay,
        description="Token-based replay: menghitung missing/remaining token, "
                    "fitness, dan case yang tidak fit.",
    ),
    Action(
        "alignments", "Replay log: alignments", "Conformance",
        (("log", "log"), ("model", "model")), "conformance", _run_alignments,
        params=(
            Param("timeout_per_variant", "Batas waktu per varian (detik)", "float",
                  10.0, 1.0, 300.0, 1.0),
            # Default 100 varian terbanyak: "semua" pada model dengan banyak
            # silent transition (mis. Inductive Miner di Sepsis, 846 varian)
            # bisa berjalan lebih dari 15 menit.
            Param("max_variants", "Maks. varian terbanyak (0 = semua, bisa sangat lama)", "int",
                  100, 0, 100000, 10),
        ),
        description="Alignment optimal per varian: log move, model move, "
                    "dan aktivitas yang paling sering menyimpang.",
    ),
    Action(
        "quality", "Evaluate model quality (4 dimensi)", "Conformance",
        (("log", "log"), ("model", "model")), "quality", _run_quality,
        description="Fitness, precision, generalization, dan simplicity.",
    ),
)

ACTIONS_BY_KEY = {a.key: a for a in ACTIONS}


QUALITY_KEYS = ("fitness", "precision", "generalization", "simplicity")


def compare_models(workspace):
    """
    Tabel perbandingan semua Petri net di workspace (satu baris per model):
    algoritma, parameter, ukuran net, waktu discovery, soundness, dan empat
    dimensi kualitas bila sudah dihitung (dari tab Discovery atau action).
    """
    import pandas as pd

    rows = []
    for obj in workspace.objects("model"):
        model = obj.data
        net = model["net"]
        params = model.get("parameters")
        if isinstance(params, dict):
            params = ", ".join(f"{k}={v:g}" if isinstance(v, (int, float)) else f"{k}={v}"
                               for k, v in params.items())
        quality = model.get("quality") or {}
        row = {
            "Model": obj.name,
            "Soundness": (model.get("soundness") or {}).get("status", "belum diperiksa"),
        }
        for key in QUALITY_KEYS:
            row[key.capitalize()] = (quality.get(key) or {}).get("value")
        row.update({
            "Place": len(net.places),
            "Transition": len(net.transitions),
            "Arc": len(net.arcs),
            "Discovery (detik)": model.get("discovery_time"),
            "Algoritma": model.get("algorithm", "-"),
            "Parameter": params or "-",
        })
        rows.append(row)
    return pd.DataFrame(rows)


def actions_for(kinds):
    """Action yang semua jenis input-nya tersedia di workspace (seperti ProM)."""
    kinds = set(kinds)
    return [a for a in ACTIONS if all(kind in kinds for _, kind in a.inputs)]


def run_action(workspace, action_key, input_ids, params=None, progress=None):
    """
    Menjalankan action dan menambahkan hasilnya ke workspace.
    input_ids: dict slot -> oid. Mengembalikan daftar WorkspaceObject baru.
    """
    action = ACTIONS_BY_KEY[action_key]
    inputs = {}
    for slot, kind in action.inputs:
        if slot not in input_ids:
            raise ValueError(f"Input '{slot}' belum dipilih.")
        obj = workspace.get(input_ids[slot])
        if obj.kind != kind:
            raise ValueError(f"Input '{slot}' harus berjenis {KIND_LABELS[kind]}.")
        inputs[slot] = obj
    merged = action.default_params()
    merged.update(params or {})
    outputs = execute_action(action, inputs, merged, progress)
    return add_outputs(workspace, outputs, inputs)


def execute_action(action, inputs, params, progress=None):
    """Bagian berat dari action (aman dijalankan di thread lain)."""
    return action.run(inputs, params, progress)


def add_outputs(workspace, outputs, inputs):
    parents = tuple(obj.oid for obj in inputs.values())
    return [workspace.add(kind, name, data, parents, desc) for kind, name, data, desc in outputs]
