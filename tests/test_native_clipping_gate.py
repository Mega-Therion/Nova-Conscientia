from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CORE = ROOT / "core"
if str(CORE) not in sys.path:
    sys.path.insert(0, str(CORE))

import sovereign_clipping_gate as gate_module


class TestNativeClippingGateParity(unittest.TestCase):
    def test_native_backend_is_required_in_emc_ci(self):
        if os.environ.get("NOVA_REQUIRE_NATIVE", "false").lower() == "true":
            self.assertIsNotNone(gate_module._native_evaluate_gate)

    def test_native_and_python_reference_match(self):
        native = gate_module._native_evaluate_gate
        if native is None:
            self.skipTest("native extension is built only in the EMC CI lane")
        vectors = [
            ([1.0, 0.0], [1.0, 0.0]),
            ([0.9, 0.435889894], [1.0, 0.0]),
            ([-1.0, 0.0], [1.0, 0.0]),
            ([0.0, 0.0], [1.0, 0.0]),
            ([0.2, 0.3, 0.4], [0.3, 0.2, 0.1]),
        ]
        for state, anchor in vectors:
            gate = gate_module.SovereignClippingGate(anchor)
            native_result = gate.evaluate(state)
            gate_module._native_evaluate_gate = None
            required = os.environ.pop("NOVA_REQUIRE_NATIVE", None)
            try:
                python_result = gate.evaluate(state)
            finally:
                gate_module._native_evaluate_gate = native
                if required is not None:
                    os.environ["NOVA_REQUIRE_NATIVE"] = required
            native_state, native_decision = native_result
            python_state, python_decision = python_result
            self.assertEqual(native_decision.verdict, python_decision.verdict)
            self.assertAlmostEqual(native_decision.similarity_in, python_decision.similarity_in, places=12)
            self.assertAlmostEqual(native_decision.similarity_out, python_decision.similarity_out, places=12)
            self.assertAlmostEqual(native_decision.angle_in_deg, python_decision.angle_in_deg, places=10)
            self.assertAlmostEqual(native_decision.dissipated_norm, python_decision.dissipated_norm, places=10)
            self.assertEqual(len(native_state), len(python_state))
            for actual, expected in zip(native_state, python_state):
                self.assertAlmostEqual(actual, expected, places=10)


if __name__ == "__main__":
    unittest.main()
