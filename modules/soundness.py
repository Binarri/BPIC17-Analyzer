import pm4py


def check_soundness(net, initial_marking, final_marking):
    """
    Mengecek soundness Petri net menggunakan PM4Py.
    """

    if net is None or initial_marking is None or final_marking is None:
        return {
            "status": "N/A",
            "is_sound": None,
            "diagnostics": ["Petri net atau marking belum tersedia."],
        }

    try:
        is_sound, diagnostics = pm4py.check_soundness(
            net,
            initial_marking,
            final_marking,
        )

        messages = []

        for key, value in diagnostics.items():
            if "diagnostic" in str(key).lower():
                messages = value
                break

        return {
            "status": "Sound" if is_sound else "Not Sound",
            "is_sound": bool(is_sound),
            "diagnostics": messages,
        }

    except Exception as error:
        return {
            "status": "N/A",
            "is_sound": None,
            "diagnostics": [str(error)],
        }