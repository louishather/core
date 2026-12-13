"""Build custom_components/alexa from homeassistant/components/alexa.

Usage: python .alexa-fork/build.py OUT_DIR BUILD_NUMBER

Writes OUT_DIR/custom_components/alexa (with the "version" HA requires of custom
integrations), plus hacs.json and a README, ready to be the whole content of the
custom-component branch (installed with HACS as a custom repository).
"""

import json
from pathlib import Path
import shutil
import subprocess
import sys

from homeassistant.const import __version__ as HA_VERSION

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "homeassistant" / "components" / "alexa"


def main(out: Path, build: str) -> None:
    """Write the custom component, hacs.json and README into out."""
    dest = out / "custom_components" / "alexa"
    shutil.rmtree(out / "custom_components", ignore_errors=True)
    shutil.copytree(SRC, dest, ignore=shutil.ignore_patterns("__pycache__"))

    commit = subprocess.check_output(
        ["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, text=True
    ).strip()
    version = f"{HA_VERSION}.{build}"
    manifest_path = dest / "manifest.json"
    manifest = json.loads(manifest_path.read_text())
    manifest["version"] = version
    manifest["documentation"] = (
        "https://github.com/louishather/core/tree/alexa-labels/.alexa-fork"
    )
    manifest["issue_tracker"] = "https://github.com/louishather/core/issues"
    manifest["codeowners"] = ["@louishather"]
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n")

    (out / "hacs.json").write_text(
        json.dumps(
            {
                "name": "Alexa (label exposure)",
                "homeassistant": HA_VERSION,
            },
            indent=2,
        )
        + "\n"
    )
    (out / "README.md").write_text(
        f"# Alexa custom component (built {version}, from {commit})\n\n"
        "Generated from the `alexa-labels` branch by "
        "`.github/workflows/alexa-custom-component.yml`. Don't edit this branch.\n\n"
        f"Built against Home Assistant {HA_VERSION}. See `.alexa-fork/README.md` on "
        "`alexa-labels` for what changed and how to update.\n"
    )
    sys.stdout.write(f"{version}\n")


if __name__ == "__main__":
    main(Path(sys.argv[1]), sys.argv[2])
