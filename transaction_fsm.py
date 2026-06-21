from enum import Enum
from typing import List


class TransactionStatus(str, Enum):
    PENDING_CONFIRM = "pending_confirm"
    CONFIRMED = "confirmed"
    COMPLETED = "completed"
    CANCELLED = "cancelled"


STATUS_FLOW = {
    "pending_confirm": ["confirmed", "cancelled"],
    "confirmed": ["completed", "cancelled"],
    "completed": [],
    "cancelled": [],
}


STATUS_LABELS = {
    "pending_confirm": "待确认",
    "confirmed": "已确认待交接",
    "completed": "已完成",
    "cancelled": "已取消",
}


class TransactionStateError(Exception):
    def __init__(self, current: str, target: str):
        super().__init__(
            f"非法状态流转: {STATUS_LABELS.get(current, current)} -> {STATUS_LABELS.get(target, target)}"
        )


def can_transition(current: str, target: str) -> bool:
    allowed = STATUS_FLOW.get(current, [])
    return target in allowed


def validate_transition(current: str, target: str):
    if not can_transition(current, target):
        raise TransactionStateError(current, target)


def get_valid_next_statuses(current: str) -> List[str]:
    return STATUS_FLOW.get(current, [])
