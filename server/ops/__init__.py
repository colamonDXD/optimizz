"""Operator registry."""
from .base import Operator, Candidate, STRATEGIES, ATTACK_INFO, attack_plan, build_attack
from .ml import ML_OPS
from .science import SCIENCE_OPS

ALL = ML_OPS + SCIENCE_OPS
REGISTRY = {op.id: op for op in ALL}


def get(op_id):
    return REGISTRY.get(op_id)
