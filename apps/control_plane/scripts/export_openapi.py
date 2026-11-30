"""Export the Control Plane API schema."""

import json
from pathlib import Path

from control_plane.main import app

OUTPUT = Path(__file__).resolve().parents[3] / "docs" / "api" / "control-plane-openapi.json"


if __name__ == "__main__":
    OUTPUT.write_text(json.dumps(app.openapi(), indent=2) + "\n", encoding="utf-8")
    print(f"wrote {OUTPUT}")
