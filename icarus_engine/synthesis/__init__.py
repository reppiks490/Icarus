"""ICARUS Synthesis R1: bounded, read-only, synthetic experiment instruments.

Public API is deliberately separate from APEX and live runtime owners.
"""
from .kernel import ContractError, compose_probe, posterior_candidates, rank_probe_sets

__all__ = ["ContractError", "compose_probe", "posterior_candidates", "rank_probe_sets"]
