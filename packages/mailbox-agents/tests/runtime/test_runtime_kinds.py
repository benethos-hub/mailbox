"""The table of the executor: one record for every action, and the
actions that gate the rest of a message's or need its folders read
anew, as docs/mailbox-agents/concept/runtime.md names them."""

from __future__ import annotations

from benethos_mailbox_agents.contract import Action
from benethos_mailbox_agents.runtime.kinds import KINDS


def test_every_action_has_its_record() -> None:
    assert set(KINDS) == set(Action)


def test_the_gates_and_the_actions_that_read_the_folders() -> None:
    gates = {action for action, kind in KINDS.items() if kind.gate}
    folders = {action for action, kind in KINDS.items() if kind.folders}

    assert gates == set(Action) - {Action.ADD_KEYWORD, Action.REMOVE_KEYWORD}
    assert folders == {Action.MOVE_TO_FOLDER, Action.CREATE_FOLDER}


def test_only_the_hand_over_is_taken_beside_the_mailbox_service() -> None:
    taking = {action for action, kind in KINDS.items() if kind.take is not None}

    assert taking == {Action.HAND_OVER}


def test_every_other_action_is_written_and_looked_for_after_a_lost_answer() -> None:
    for action, kind in KINDS.items():
        if kind.take is None:
            assert kind.write is not None, action
            assert kind.reached is not None, action
        else:
            assert (kind.write, kind.reached) == (None, None), action


def test_only_a_folder_recorded_stands_above_the_later_actions() -> None:
    folders = {action for action, kind in KINDS.items() if kind.records_folder}

    assert folders == {Action.CREATE_FOLDER}
