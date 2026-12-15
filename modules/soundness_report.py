"""
Laporan diagnosis soundness bergaya Woflan (ProM).

Status Sound / Not Sound / N/A tetap berasal dari pm4py.check_soundness
(modules.soundness). Modul ini hanya MENJELASKAN hasil tersebut dengan
memeriksa syarat struktural workflow net (WF-net) seperti laporan Woflan:

1. Source place  : tepat satu place tanpa arc masuk.
2. Sink place    : tepat satu place tanpa arc keluar.
3. Unconnected nodes: setiap node (place / transition) berada pada suatu
   lintasan dari source place ke sink place.

Soundness hanya didefinisikan pada WF-net (van der Aalst dkk., Workflow
mining). Jika salah satu syarat gagal, Woflan langsung menyatakan net bukan
WF-net sehingga tidak sound.
"""

from html import escape

SOUND_DEFINITION = (
    "Sound berarti: (1) selalu ada opsi untuk selesai (option to complete), "
    "(2) saat selesai hanya tersisa token di sink place (proper completion), "
    "dan (3) tidak ada transisi mati (no dead transitions)."
)


def _node_name(node):
    """Nama yang mudah dibaca: label aktivitas, 'τ (nama)' untuk transisi silent, atau nama place."""
    label = getattr(node, "label", None)
    if hasattr(node, "label"):
        return label if label is not None else f"τ ({node.name})"
    return str(node.name)


def _reachable(start_nodes, step):
    seen, stack = set(start_nodes), list(start_nodes)
    while stack:
        node = stack.pop()
        for nxt in step(node):
            if nxt not in seen:
                seen.add(nxt)
                stack.append(nxt)
    return seen


def workflow_net_report(net):
    """Periksa syarat struktural WF-net. Mengembalikan dict hasil per syarat."""
    if net is None:
        raise ValueError("Petri net belum tersedia.")

    places = list(net.places)
    sources = [p for p in places if not p.in_arcs]
    sinks = [p for p in places if not p.out_arcs]

    unconnected = []
    if len(sources) == 1 and len(sinks) == 1:
        forward = _reachable(sources, lambda n: [a.target for a in n.out_arcs])
        backward = _reachable(sinks, lambda n: [a.source for a in n.in_arcs])
        on_path = forward & backward
        nodes = places + list(net.transitions)
        unconnected = sorted(
            (_node_name(n) for n in nodes if n not in on_path), key=str.lower
        )

    return {
        "source_ok": len(sources) == 1,
        "sources": sorted(_node_name(p) for p in sources),
        "sink_ok": len(sinks) == 1,
        "sinks": sorted(_node_name(p) for p in sinks),
        "connected_ok": len(sources) == 1 and len(sinks) == 1 and not unconnected,
        "connected_checked": len(sources) == 1 and len(sinks) == 1,
        "unconnected": unconnected,
        "is_workflow_net": len(sources) == 1 and len(sinks) == 1 and not unconnected,
    }


def _line(ok, title, detail):
    color = "#2F855A" if ok else "#C53030"
    return (
        f"<p style='margin:2px 0'><b style='color:{color}'>{escape(title)}</b><br>"
        f"&nbsp;&nbsp;&nbsp;&nbsp;{detail}</p>"
    )


def soundness_report_html(net, soundness, model_name="model"):
    """
    Susun laporan HTML gaya Woflan dari hasil pm4py.check_soundness (dict
    status/is_sound/diagnostics dari modules.soundness) + syarat WF-net.
    """
    status = soundness.get("status", "N/A")
    color = {"Sound": "#2F855A", "Not Sound": "#C53030"}.get(status, "#B7791F")
    parts = [
        f"<h3 style='margin:0'>Diagnosis Soundness — {escape(model_name)}</h3>",
        f"<p style='margin:4px 0'>Hasil pm4py.check_soundness (Woflan): "
        f"<b style='color:{color}'>{escape(status)}</b></p>",
    ]

    try:
        wf = workflow_net_report(net)
    except ValueError as error:
        parts.append(f"<p>{escape(str(error))}</p>")
        return "".join(parts)

    if wf["is_workflow_net"]:
        parts.append("<p style='color:#2F855A;margin:4px 0'><b>Net ini adalah workflow net.</b></p>")
    else:
        parts.append(
            "<p style='color:#C53030;margin:4px 0'><b>Net ini bukan workflow net.</b> "
            "Soundness hanya didefinisikan pada workflow net, sehingga model ini tidak sound.</p>"
        )

    parts.append("<p style='margin:6px 0 2px'><b>Syarat workflow net</b></p>")
    parts.append(_line(
        wf["source_ok"], "Source place",
        "Terdapat tepat satu source place"
        + (f" ({escape(wf['sources'][0])})." if wf["source_ok"]
           else f"; ditemukan {len(wf['sources'])}: {escape(', '.join(wf['sources'])) or '-'}."),
    ))
    parts.append(_line(
        wf["sink_ok"], "Sink place",
        "Terdapat tepat satu sink place"
        + (f" ({escape(wf['sinks'][0])})." if wf["sink_ok"]
           else f"; ditemukan {len(wf['sinks'])}: {escape(', '.join(wf['sinks'])) or '-'}."),
    ))
    if wf["connected_checked"]:
        detail = "Setiap node berada pada suatu lintasan dari source place ke sink place."
        if wf["unconnected"]:
            items = "".join(f"<li>{escape(name)}</li>" for name in wf["unconnected"])
            detail += (
                f"<br>&nbsp;&nbsp;&nbsp;&nbsp;Tidak terpenuhi: {len(wf['unconnected'])} node "
                f"tidak terhubung:<ol style='margin:2px 0'>{items}</ol>"
            )
        parts.append(_line(wf["connected_ok"], "Unconnected nodes", detail))
    else:
        parts.append(_line(
            False, "Unconnected nodes",
            "Tidak diperiksa karena syarat source place / sink place belum terpenuhi.",
        ))

    extra = [str(m) for m in soundness.get("diagnostics", []) if m]
    if wf["is_workflow_net"] and status == "N/A":
        parts.append(
            "<p style='margin:6px 0'>Syarat struktural terpenuhi, tetapi pemeriksaan perilaku "
            "(state space) oleh Woflan tidak selesai, sehingga status ditampilkan N/A.</p>"
        )
    if extra:
        items = "".join(f"<li>{escape(m)}</li>" for m in extra)
        parts.append(f"<p style='margin:6px 0 2px'><b>Pesan PM4Py</b></p><ul style='margin:2px 0'>{items}</ul>")

    parts.append(f"<p style='color:#718096;margin:6px 0'><i>{escape(SOUND_DEFINITION)}</i></p>")
    return "".join(parts)
