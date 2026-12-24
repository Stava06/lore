"""Compare who Lore thinks understands each feature with the large company's truth.

    uv run python evals/check_overview.py
"""

import sys
from pathlib import Path

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT / "company" / "large"))

from truth import Truth  # noqa: E402

from lore.overview import understood_by  # noqa: E402
from lore.pipeline import prepare  # noqa: E402


def main():
    source = ROOT / "build-large"
    db, model_ready = prepare(source)
    if not model_ready:
        sys.exit("The local model is not running.")
    truth = Truth()
    names = {who: person["name"] for who, person in truth.people.items()}
    lore = understood_by(db, source)

    same, risk_found, risk_missed, false_alarms = 0, 0, [], []
    features = truth.can_explain()
    for (service, feature), who in sorted(features.items()):
        file = f"{feature.replace(' ', '_').replace('-', '_')}.py"
        expected, found = {names[w] for w in who}, lore[service, file]
        same += expected == found
        if len(expected) < 2:
            if expected == found:
                risk_found += 1
            else:
                risk_missed.append((service, file, sorted(expected), sorted(found)))
        elif len(found) < 2:
            false_alarms.append((service, file, sorted(expected), sorted(found)))

    print(f"{same} of {len(features)} features have exactly the right people")
    print(f"At risk (one person or nobody): {risk_found} found, {len(risk_missed)} missed, "
          f"{len(false_alarms)} false alarms")
    for label, rows in (("missed", risk_missed), ("false alarm", false_alarms)):
        for service, file, expected, found in rows:
            print(f"  {label}: {service}/{file} expected {expected}, Lore says {found}")


if __name__ == "__main__":
    main()
