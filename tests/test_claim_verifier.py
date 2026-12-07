"""Tests for ClaimVerifier, run against the local ``genlayer`` stub.

No GenVM binary exists on this VM, so these tests validate:
- deterministic paths (submit / read / validation / double-resolve guard)
- the full evaluate flow with mocked web + LLM responses
- the GenVM structural rules: all ``gl.nondet.*`` calls live inside the
  nondet closure, and no storage writes happen inside it (AST check)

Run:  ``python tests/test_claim_verifier.py``  (stdlib only; the test
functions are also plain ``test_*`` functions, so they run under pytest
too if it is ever installed).

NOTE: the stub simulates ``prompt_comparative`` as "leader agrees with
itself". Real validator consensus is only proven on-chain / in Studio.
"""

import ast
import importlib.util
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import stub_genlayer as stub

BASE = os.path.dirname(os.path.abspath(__file__))
CONTRACT_PATH = os.path.join(BASE, "..", "contracts", "claim_verifier.py")

stub.install()


def _load_contract():
    spec = importlib.util.spec_from_file_location("claim_verifier", CONTRACT_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    contract = module.ClaimVerifier()
    contract.__init__()
    return contract


def _deploy_with_mocks(web_body, llm_response):
    stub.reset_mocks()
    contract = _load_contract()
    stub.sys.modules["genlayer"].gl.message.sender_address = (
        "0x28473B3b7e23EC72FF565bf6098A990b3fd60F2A"
    )
    stub.mock_web("example.com", web_body)
    stub.mock_llm("fact-checking analyst", llm_response)
    return contract


def _expect_user_error(fn, needle):
    try:
        fn()
    except stub.UserError as exc:
        assert needle in str(exc), "error %r lacks %r" % (str(exc), needle)
        return
    raise AssertionError("expected UserError containing %r" % needle)


# ---------------------------------------------------------------------------
# Deterministic paths
# ---------------------------------------------------------------------------


def test_submit_and_read():
    stub.reset_mocks()
    c = _load_contract()
    claim_id = c.submit_claim(
        "GenLayer Testnet Bradbury is live", "https://example.com/news"
    )
    assert claim_id == 0
    assert c.total_claims() == 1
    assert c.get_verdict(0) == "PENDING"  # open claim, not yet evaluated
    record = json.loads(c.get_claim(0))
    assert record["claim"] == "GenLayer Testnet Bradbury is live"
    assert record["source_url"] == "https://example.com/news"
    assert record["status"] == "open"
    assert record["verdict"] is None
    assert record["submitter"].startswith("0x")


def test_submit_rejects_short_claim():
    stub.reset_mocks()
    c = _load_contract()
    _expect_user_error(
        lambda: c.submit_claim("hi", "https://example.com/news"), "too short"
    )


def test_submit_rejects_bad_url():
    stub.reset_mocks()
    c = _load_contract()
    _expect_user_error(
        lambda: c.submit_claim("A perfectly valid looking claim", "ftp://example.com"),
        "must be an http",
    )


def test_get_verdict_unknown_reverts():
    stub.reset_mocks()
    c = _load_contract()
    _expect_user_error(lambda: c.get_verdict(999), "Unknown claim id")


# ---------------------------------------------------------------------------
# Evaluate flow (mocked web + LLM)
# ---------------------------------------------------------------------------


def test_evaluate_supported():
    c = _deploy_with_mocks(
        "<html><body>GenLayer announced that Testnet Bradbury is now live.</body></html>",
        {
            "verdict": "SUPPORTED",
            "confidence": 90,
            "summary": "The source states the testnet is live.",
        },
    )
    c.submit_claim("GenLayer Testnet Bradbury is live", "https://example.com/news")
    c.evaluate_claim(0)
    assert c.get_verdict(0) == "SUPPORTED"
    record = json.loads(c.get_claim(0))
    assert record["status"] == "resolved"
    assert record["confidence"] == 90
    assert record["summary"] == "The source states the testnet is live."
    # consensus principle must judge on the verdict field only
    assert "verdict" in stub.last_principle
    assert "SUPPORTED" in stub.last_principle


def test_evaluate_refuted():
    c = _deploy_with_mocks(
        "<html><body>GenLayer has raised no external funding to date.</body></html>",
        {
            "verdict": "REFUTED",
            "confidence": 80,
            "summary": "The source says no external funding was raised.",
        },
    )
    c.submit_claim("GenLayer raised 100 million dollars", "https://example.com/funding")
    c.evaluate_claim(0)
    assert c.get_verdict(0) == "REFUTED"
    assert json.loads(c.get_claim(0))["confidence"] == 80


def test_evaluate_unknown_verdict_normalizes_to_unverified():
    c = _deploy_with_mocks(
        "<html><body>Unrelated page.</body></html>",
        {"verdict": "MAYBE", "confidence": 55, "summary": "Unclear."},
    )
    c.submit_claim("Something vague happened somewhere", "https://example.com/x")
    c.evaluate_claim(0)
    assert c.get_verdict(0) == "UNVERIFIED"


def test_evaluate_confidence_is_clamped():
    c = _deploy_with_mocks(
        "<html><body>Page.</body></html>",
        {"verdict": "supported", "confidence": 250, "summary": "s"},
    )
    c.submit_claim("A claim that is long enough", "https://example.com/x")
    c.evaluate_claim(0)
    record = json.loads(c.get_claim(0))
    assert record["verdict"] == "SUPPORTED"  # lower-case input normalized
    assert record["confidence"] == 100  # clamped to 0-100


def test_evaluate_unknown_claim_reverts():
    stub.reset_mocks()
    c = _load_contract()
    _expect_user_error(lambda: c.evaluate_claim(999), "Unknown claim id")


def test_evaluate_twice_reverts():
    c = _deploy_with_mocks(
        "<html><body>GenLayer announced that Testnet Bradbury is now live.</body></html>",
        {"verdict": "SUPPORTED", "confidence": 90, "summary": "s"},
    )
    c.submit_claim("GenLayer Testnet Bradbury is live", "https://example.com/news")
    c.evaluate_claim(0)
    _expect_user_error(lambda: c.evaluate_claim(0), "already resolved")


# ---------------------------------------------------------------------------
# GenVM structural rules (static check on the contract source)
# ---------------------------------------------------------------------------


def test_nondet_calls_are_contained():
    """gl.nondet.* may only appear inside the `evaluate` closure, and no
    storage write (self.claims[...] = ...) may appear inside it either."""
    with open(CONTRACT_PATH) as fh:
        tree = ast.parse(fh.read())

    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == "evaluate_claim":
            for child in ast.walk(node):
                if isinstance(child, ast.FunctionDef) and child.name == "evaluate":
                    nondet_calls = [
                        n
                        for n in ast.walk(child)
                        if isinstance(n, ast.Attribute)
                        and isinstance(n.value, ast.Attribute)
                        and getattr(n.value, "attr", "") == "nondet"
                    ]
                    assert nondet_calls, "evaluate() must call gl.nondet.*"
                    # no storage write (self.claims[...] = ...) inside evaluate
                    for n in ast.walk(child):
                        if isinstance(n, ast.Assign):
                            for t in n.targets:
                                assert not (
                                    isinstance(t, ast.Subscript)
                                    and isinstance(t.value, ast.Attribute)
                                    and t.value.attr == "claims"
                                ), "storage write inside nondet block"
            # nondet calls must not appear anywhere else in evaluate_claim
            outside = []
            for child in ast.walk(node):
                if isinstance(child, ast.Attribute) and child.attr in (
                    "render",
                    "exec_prompt",
                ):
                    # walk up: is it inside the nested evaluate()?
                    inside = False
                    for sub in ast.walk(node):
                        if isinstance(sub, ast.FunctionDef) and sub.name == "evaluate":
                            if child in list(ast.walk(sub)):
                                inside = True
                    if not inside:
                        outside.append(child)
            assert not outside, "gl.nondet.* call outside evaluate()"


# ---------------------------------------------------------------------------
# Runner (stdlib only)
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    tests = sorted(
        (name, fn) for name, fn in list(globals().items()) if name.startswith("test_")
    )
    failed = 0
    for name, fn in tests:
        try:
            fn()
        except Exception as exc:  # noqa: BLE001 - report and continue
            failed += 1
            print("FAIL %s: %s: %s" % (name, type(exc).__name__, exc))
        else:
            print("PASS %s" % name)
    print("%d passed, %d failed, %d total" % (len(tests) - failed, failed, len(tests)))
    sys.exit(1 if failed else 0)
