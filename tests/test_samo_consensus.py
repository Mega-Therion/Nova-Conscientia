"""Tests for S.A.M.O. upgrades in AdversarialConsensus (lineage quotas, PoWI, ABSTAIN_UNCERTAIN)."""

import hashlib
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from verification.adversarial_auditor import (
    ABSTAIN_UNCERTAIN,
    APPROVE,
    REJECT,
    AdversarialConsensus,
    CriticAuditor,
)


def _proposal():
    return {
        "source": "unit-test",
        "source_sha256": hashlib.sha256(b"payload").hexdigest(),
        "writes": {"k": 1},
    }


def test_lineage_quota_blocks_single_family_monoculture():
    clones = [
        CriticAuditor(
            lambda p, c: {"verdict": APPROVE, "reason": "ok"},
            auditor_id=f"clone-{i}",
            model_lineage="single-base-llm",
        )
        for i in range(3)
    ]
    engine = AdversarialConsensus(auditors=clones, quorum=3, max_lineage_share=0.5)
    receipt = engine.deliberate(_proposal())
    assert receipt.approvals == 3
    assert receipt.admitted is False  # blocked by lineage monoculture quota


def test_lineage_quota_admits_diverse_critics():
    diverse = [
        CriticAuditor(
            lambda p, c: {"verdict": APPROVE, "reason": "ok"},
            auditor_id=f"peer-{i}",
            model_lineage=f"family-{i}",
        )
        for i in range(3)
    ]
    engine = AdversarialConsensus(auditors=diverse, quorum=3, max_lineage_share=0.5)
    receipt = engine.deliberate(_proposal())
    assert receipt.admitted is True


def test_conscientious_abstention_is_non_fatal_and_fail_closed():
    auditors = [
        CriticAuditor(
            lambda p, c: {"verdict": APPROVE, "reason": "ok"},
            auditor_id="peer-1",
            model_lineage="fam-a",
        ),
        CriticAuditor(
            lambda p, c: {"verdict": ABSTAIN_UNCERTAIN, "reason": "cannot verify locally"},
            auditor_id="peer-2",
            model_lineage="fam-b",
        ),
    ]
    # Quorum=2: abstention does not trigger fatal veto, yet fails closed on unverified promotion
    engine = AdversarialConsensus(auditors=auditors, quorum=2)
    receipt = engine.deliberate(_proposal())
    assert receipt.vetoes == 0
    assert receipt.rejections == 0
    assert receipt.admitted is False


def test_powi_veto_requires_evidence_digest_when_enabled():
    bare_veto = [
        CriticAuditor(
            lambda p, c: {"verdict": REJECT, "fatal": True, "reason": "vibes only"},
            auditor_id="bare-critic",
            model_lineage="fam-a",
        ),
    ]
    engine_bare = AdversarialConsensus(auditors=bare_veto, quorum=1, require_powi_on_veto=True)
    r_bare = engine_bare.deliberate(_proposal())
    assert r_bare.vetoes == 0  # bare veto without PoWI digest/findings does not count as binding veto
    assert r_bare.admitted is False

    evidenced_veto = [
        CriticAuditor(
            lambda p, c: {
                "verdict": REJECT,
                "fatal": True,
                "reason": "counterexample found",
                "powi_digest": hashlib.sha256(b"counterexample-witness").hexdigest(),
            },
            auditor_id="powi-critic",
            model_lineage="fam-a",
        ),
    ]
    engine_powi = AdversarialConsensus(auditors=evidenced_veto, quorum=1, require_powi_on_veto=True)
    r_powi = engine_powi.deliberate(_proposal())
    assert r_powi.vetoes == 1
    assert r_powi.admitted is False
