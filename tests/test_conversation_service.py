from __future__ import annotations

import unittest

from kaizen_components.orchestration.conversation_service import ModelIOBindingError, bind_model_io, recover_stranded_model_io


class _Adapter:
    def bind_model_io(self, store: object, agent_run_id: str) -> None:
        self.binding = (store, agent_run_id)


class _Store:
    def recover_stranded(self, *, agent_run_id: str, recovery_source_id: str) -> list[dict[str, str]]:
        self.calls.append((agent_run_id, recovery_source_id))
        return [{"model_io_id": agent_run_id}] if agent_run_id == "run-1" else []

    def __init__(self) -> None:
        self.calls: list[tuple[str, str]] = []


class ConversationServiceTest(unittest.TestCase):
    def test_binding_is_required_only_for_the_production_boundary(self) -> None:
        adapter = _Adapter()
        store = object()
        self.assertTrue(bind_model_io(adapter, store, agent_run_id="run-1", required=True))  # type: ignore[arg-type]
        self.assertEqual(adapter.binding, (store, "run-1"))
        self.assertFalse(bind_model_io(object(), store, agent_run_id="run-1", required=False))  # type: ignore[arg-type]
        with self.assertRaises(ModelIOBindingError):
            bind_model_io(object(), store, agent_run_id="run-1", required=True)  # type: ignore[arg-type]

    def test_recovery_marks_each_supplied_run_without_resend(self) -> None:
        store = _Store()
        messages: list[str] = []
        result = recover_stranded_model_io(
            store,  # type: ignore[arg-type]
            run_ids=["run-1", "run-2"],
            recovery_source_id="boot-1",
            logger=messages.append,
        )
        self.assertEqual(result, {"runs": 1, "rows": 1})
        self.assertEqual(store.calls, [("run-1", "boot-1"), ("run-2", "boot-1")])
        self.assertEqual(messages, [])


if __name__ == "__main__":
    unittest.main()
