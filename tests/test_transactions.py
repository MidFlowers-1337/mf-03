"""
交易状态流转单元测试 - 直接测试 transaction_fsm 模块，不启动 HTTP 服务。

运行：python -m tests.test_transactions   或   python tests/test_transactions.py
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from transaction_fsm import (
    TransactionStatus,
    can_transition,
    validate_transition,
    get_valid_next_statuses,
    TransactionStateError,
)


class TestTransactionFSM(unittest.TestCase):
    """交易状态机校验测试"""

    def test_pending_can_go_to_confirmed_or_cancelled(self):
        """待确认状态可流转到 确认/取消"""
        self.assertTrue(can_transition(
            TransactionStatus.PENDING_CONFIRM, TransactionStatus.CONFIRMED
        ))
        self.assertTrue(can_transition(
            TransactionStatus.PENDING_CONFIRM, TransactionStatus.CANCELLED
        ))

    def test_pending_cannot_jump_to_completed(self):
        """待确认不能直接完成"""
        self.assertFalse(can_transition(
            TransactionStatus.PENDING_CONFIRM, TransactionStatus.COMPLETED
        ))
        with self.assertRaises(TransactionStateError):
            validate_transition(
                TransactionStatus.PENDING_CONFIRM, TransactionStatus.COMPLETED
            )

    def test_confirmed_can_go_to_completed_or_cancelled(self):
        """已确认状态可流转到 完成/取消"""
        self.assertTrue(can_transition(
            TransactionStatus.CONFIRMED, TransactionStatus.COMPLETED
        ))
        self.assertTrue(can_transition(
            TransactionStatus.CONFIRMED, TransactionStatus.CANCELLED
        ))

    def test_confirmed_cannot_go_back_to_pending(self):
        """已确认不能回退到待确认"""
        self.assertFalse(can_transition(
            TransactionStatus.CONFIRMED, TransactionStatus.PENDING_CONFIRM
        ))
        with self.assertRaises(TransactionStateError):
            validate_transition(
                TransactionStatus.CONFIRMED, TransactionStatus.PENDING_CONFIRM
            )

    def test_completed_is_terminal(self):
        """已完成是终态，不能再流转"""
        for s in [
            TransactionStatus.PENDING_CONFIRM,
            TransactionStatus.CONFIRMED,
            TransactionStatus.CANCELLED,
            TransactionStatus.COMPLETED,
        ]:
            self.assertFalse(can_transition(TransactionStatus.COMPLETED, s))
        self.assertEqual(get_valid_next_statuses(TransactionStatus.COMPLETED), [])

    def test_cancelled_is_terminal(self):
        """已取消是终态，不能再流转"""
        for s in [
            TransactionStatus.PENDING_CONFIRM,
            TransactionStatus.CONFIRMED,
            TransactionStatus.COMPLETED,
            TransactionStatus.CANCELLED,
        ]:
            self.assertFalse(can_transition(TransactionStatus.CANCELLED, s))
        self.assertEqual(get_valid_next_statuses(TransactionStatus.CANCELLED), [])

    def test_invalid_source_status_handled(self):
        """不存在的状态 -> 不允许任何流转"""
        self.assertFalse(can_transition("not_a_status", TransactionStatus.CONFIRMED))

    def test_valid_next_statuses_lists_correctly(self):
        self.assertEqual(
            set(get_valid_next_statuses(TransactionStatus.PENDING_CONFIRM)),
            {TransactionStatus.CONFIRMED, TransactionStatus.CANCELLED},
        )
        self.assertEqual(
            set(get_valid_next_statuses(TransactionStatus.CONFIRMED)),
            {TransactionStatus.COMPLETED, TransactionStatus.CANCELLED},
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
