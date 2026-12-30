"""Export versioned JSON Schemas and A2A Agent Cards for cross-language consumers."""

from __future__ import annotations

import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.agent_sdk.contracts import ENVELOPE_VERSION  # noqa: E402
from app.agent_sdk.registry import build_default_registry  # noqa: E402


def main() -> None:
    repo_root = Path(__file__).resolve().parents[3]
    out_dir = repo_root / "docs" / "contracts"
    out_dir.mkdir(parents=True, exist_ok=True)

    registry = build_default_registry()
    drift = registry.validate_against_yaml(repo_root / "config" / "agents.yaml")
    if drift:
        raise SystemExit("Contract drift detected:\n- " + "\n- ".join(drift))

    schemas_doc = {
        "envelope_version": ENVELOPE_VERSION,
        "agents_count": len(registry.list_agents()),
        "agent_refs": registry.list_refs(),
        "schemas": registry.export_schemas(),
    }
    cards_doc = {
        "envelope_version": ENVELOPE_VERSION,
        "agents": registry.export_cards(),
    }
    (out_dir / "agent-schemas.json").write_text(json.dumps(schemas_doc, indent=2), encoding="utf-8")
    (out_dir / "agent-cards.json").write_text(json.dumps(cards_doc, indent=2), encoding="utf-8")
    print(f"Exported {len(schemas_doc['schemas'])} schemas and {len(cards_doc['agents'])} agent cards to {out_dir}")


if __name__ == "__main__":
    main()
