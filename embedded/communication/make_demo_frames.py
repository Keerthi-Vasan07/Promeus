"""Generate SIMULATED device frames (is_simulated=true) to test the bridge without hardware."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from backend.config import get_settings  # noqa: E402
from backend.edge.pipeline import load_pipeline  # noqa: E402
from backend.edge.simulator import MotorSimulator  # noqa: E402

n = int(sys.argv[1]) if len(sys.argv) > 1 else 8
pipe, sim = load_pipeline(get_settings().edge_model_path), MotorSimulator(5)
for i in range(n):
    w = sim.window(["startup", "steady", "high_load", "shutdown"][i % 4], "bearing" if i == 5 else None)
    r = pipe.process(w.samples, w.rpm, w.rpm_trend, w.current_a, w.temperature_c, w.load_pct)
    print(json.dumps({**w.to_payload(), "source": "demo-frame-generator", "is_simulated": True, "device_label": r.prediction.label, "device_score": round(r.prediction.anomaly_prob, 4)}))
