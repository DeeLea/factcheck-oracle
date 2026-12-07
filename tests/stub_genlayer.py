"""Minimal stand-in for the GenVM ``genlayer`` module.

The local venv only has ``genlayer-py`` (the client SDK) — the contract
runtime module ``genlayer`` lives inside the GenVM binary, which is not
installed on this VM (no Docker, no ``genvm`` binary). This stub lets the
contract import and run its deterministic paths under plain CPython.

What it simulates:
- storage types (``TreeMap``), ``@gl.public.write`` / ``@gl.public.view``
- ``gl.vm.UserError`` / ``gl.vm.Return``
- ``gl.nondet.web.render`` and ``gl.nondet.exec_prompt`` via canned
  responses registered with :func:`mock_web` / :func:`mock_llm`
- ``gl.eq_principle.prompt_comparative`` as "leader agrees with itself":
  it just runs ``fn`` and returns the result. Real multi-validator
  agreement only happens on-chain / in GenLayer Studio.

What it does NOT prove: actual GenVM execution, real LLM/web behaviour,
or validator consensus. Those must be confirmed in Studio.
"""

import sys
import types
from types import SimpleNamespace

# ---------------------------------------------------------------------------
# Canned nondeterministic responses (registered by tests)
# ---------------------------------------------------------------------------

_web_mocks = []  # list of (url_substring, body)
_llm_mocks = []  # list of (prompt_substring, response_dict)
last_principle = None


def mock_web(url_substring, body):
    _web_mocks.append((url_substring, body))


def mock_llm(prompt_substring, response_dict):
    _llm_mocks.append((prompt_substring, response_dict))


def reset_mocks():
    _web_mocks.clear()
    _llm_mocks.clear()
    global last_principle
    last_principle = None


# ---------------------------------------------------------------------------
# Runtime stand-ins
# ---------------------------------------------------------------------------


class UserError(Exception):
    """Mirrors gl.vm.UserError: a clean, caller-visible revert."""


class Return:
    def __init__(self, calldata):
        self.calldata = calldata


class TreeMap(dict):
    """VM-tracked map stand-in: plain dict with generic subscription."""

    def __class_getitem__(cls, item):
        return cls


class u256(int):
    """Unsigned 256-bit int stand-in (plain int for local tests)."""


class Contract:
    pass


def _identity_decorator(fn):
    return fn


def _render(url, mode="html"):
    for needle, body in _web_mocks:
        if needle in url:
            return body
    raise UserError("stub: no mock_web registered for %s" % url)


def _exec_prompt(prompt, response_format=None):
    for needle, response in _llm_mocks:
        if needle in prompt:
            return response
    raise UserError("stub: no mock_llm registered for this prompt")


def _prompt_comparative(fn, principle):
    global last_principle
    last_principle = principle
    return fn()


def build_module():
    mod = types.ModuleType("genlayer")
    gl = SimpleNamespace(
        Contract=Contract,
        TreeMap=TreeMap,
        public=SimpleNamespace(write=_identity_decorator, view=_identity_decorator),
        vm=SimpleNamespace(UserError=UserError, Return=Return),
        nondet=SimpleNamespace(
            web=SimpleNamespace(render=_render),
            exec_prompt=_exec_prompt,
        ),
        eq_principle=SimpleNamespace(prompt_comparative=_prompt_comparative),
        message=SimpleNamespace(sender_address="0x0000000000000000000000000000000000000000"),
    )
    mod.gl = gl
    mod.u256 = u256
    mod.Contract = Contract
    mod.TreeMap = TreeMap
    mod.__all__ = ["gl", "u256", "Contract", "TreeMap"]
    return mod


def install():
    """Register the stub as the ``genlayer`` module and return it."""
    mod = build_module()
    sys.modules["genlayer"] = mod
    return mod
