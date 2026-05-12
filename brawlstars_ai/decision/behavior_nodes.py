"""Behavior tree nodes - composable decision structures."""

from __future__ import annotations
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import Enum
from typing import Optional, Callable

from brawlstars_ai.core.vector2 import Vector2
from brawlstars_ai.game_state.game_state import GameState


class NodeStatus(Enum):
    """Status returned by behavior tree nodes."""
    SUCCESS = "success"
    FAILURE = "failure"
    RUNNING = "running"


class BotActionType(Enum):
    """High-level bot actions."""
    IDLE = "idle"
    MOVE_TO = "move_to"
    ATTACK = "attack"
    USE_SUPER = "use_super"
    RETREAT = "retreat"
    COLLECT = "collect"
    BREAK_BOX = "break_box"
    BUSH_CHECK = "bush_check"
    HOLD_POSITION = "hold_position"
    CHASE = "chase"
    FLANK = "flank"
    PASS_BALL = "pass_ball"
    DRIBBLE = "dribble"
    SCORE_GOAL = "score_goal"
    DEFEND_GOAL = "defend_goal"
    PICK_UP_BALL = "pick_up_ball"


@dataclass
class BotAction:
    """Concrete action for the bot to execute."""
    action_type: BotActionType = BotActionType.IDLE
    target_position: Optional[Vector2] = None
    target_entity_id: Optional[int] = None
    aim_direction: Optional[Vector2] = None
    priority: float = 0.5
    reason: str = ""

    @staticmethod
    def idle() -> BotAction:
        return BotAction(BotActionType.IDLE, reason="idle")


class BehaviorNode(ABC):
    """Base class for all behavior tree nodes."""

    @abstractmethod
    def tick(self, game_state: GameState, context: dict) -> tuple[NodeStatus, Optional[BotAction]]:
        """Execute this node.

        Args:
            game_state: Current game state
            context: Shared blackboard/context dict

        Returns:
            (status, optional action to execute)
        """
        ...

    def reset(self):
        """Reset node state for re-evaluation."""
        pass


class ActionNode(BehaviorNode):
    """Leaf node that produces an action."""

    def __init__(self, action_fn: Callable[[GameState, dict], Optional[BotAction]],
                 name: str = "action"):
        self.action_fn = action_fn
        self.name = name

    def tick(self, game_state: GameState, context: dict) -> tuple[NodeStatus, Optional[BotAction]]:
        action = self.action_fn(game_state, context)
        if action:
            return (NodeStatus.SUCCESS, action)
        return (NodeStatus.FAILURE, None)


class ConditionNode(BehaviorNode):
    """Leaf node that checks a condition."""

    def __init__(self, condition_fn: Callable[[GameState, dict], bool],
                 name: str = "condition"):
        self.condition_fn = condition_fn
        self.name = name

    def tick(self, game_state: GameState, context: dict) -> tuple[NodeStatus, Optional[BotAction]]:
        if self.condition_fn(game_state, context):
            return (NodeStatus.SUCCESS, None)
        return (NodeStatus.FAILURE, None)


class SequenceNode(BehaviorNode):
    """Composite node - runs children in sequence, fails on first failure."""

    def __init__(self, children: list[BehaviorNode], name: str = "sequence"):
        self.children = children
        self.name = name
        self._current_idx = 0

    def tick(self, game_state: GameState, context: dict) -> tuple[NodeStatus, Optional[BotAction]]:
        while self._current_idx < len(self.children):
            status, action = self.children[self._current_idx].tick(game_state, context)

            if status == NodeStatus.FAILURE:
                self._current_idx = 0
                return (NodeStatus.FAILURE, None)
            elif status == NodeStatus.RUNNING:
                return (NodeStatus.RUNNING, action)
            else:  # SUCCESS
                self._current_idx += 1
                if action:
                    return (NodeStatus.SUCCESS, action)

        self._current_idx = 0
        return (NodeStatus.SUCCESS, None)

    def reset(self):
        self._current_idx = 0
        for child in self.children:
            child.reset()


class SelectorNode(BehaviorNode):
    """Composite node - tries children until one succeeds."""

    def __init__(self, children: list[BehaviorNode], name: str = "selector"):
        self.children = children
        self.name = name
        self._current_idx = 0

    def tick(self, game_state: GameState, context: dict) -> tuple[NodeStatus, Optional[BotAction]]:
        while self._current_idx < len(self.children):
            status, action = self.children[self._current_idx].tick(game_state, context)

            if status == NodeStatus.SUCCESS:
                self._current_idx = 0
                return (NodeStatus.SUCCESS, action)
            elif status == NodeStatus.RUNNING:
                return (NodeStatus.RUNNING, action)
            else:  # FAILURE
                self._current_idx += 1

        self._current_idx = 0
        return (NodeStatus.FAILURE, None)

    def reset(self):
        self._current_idx = 0
        for child in self.children:
            child.reset()


class ParallelNode(BehaviorNode):
    """Run all children in parallel, succeed if N succeed."""

    def __init__(self, children: list[BehaviorNode],
                 success_threshold: int = 1,
                 name: str = "parallel"):
        self.children = children
        self.success_threshold = success_threshold
        self.name = name

    def tick(self, game_state: GameState, context: dict) -> tuple[NodeStatus, Optional[BotAction]]:
        successes = 0
        last_action = None

        for child in self.children:
            status, action = child.tick(game_state, context)
            if status == NodeStatus.SUCCESS:
                successes += 1
                if action:
                    last_action = action

        if successes >= self.success_threshold:
            return (NodeStatus.SUCCESS, last_action)
        return (NodeStatus.FAILURE, None)

    def reset(self):
        for child in self.children:
            child.reset()


class DecoratorNode(BehaviorNode):
    """Wraps a single child with modified behavior."""

    def __init__(self, child: BehaviorNode, name: str = "decorator"):
        self.child = child
        self.name = name

    def tick(self, game_state: GameState, context: dict) -> tuple[NodeStatus, Optional[BotAction]]:
        return self.child.tick(game_state, context)

    def reset(self):
        self.child.reset()


class InverterNode(DecoratorNode):
    """Inverts child result (success->failure, failure->success)."""

    def tick(self, game_state: GameState, context: dict) -> tuple[NodeStatus, Optional[BotAction]]:
        status, action = self.child.tick(game_state, context)
        if status == NodeStatus.SUCCESS:
            return (NodeStatus.FAILURE, action)
        elif status == NodeStatus.FAILURE:
            return (NodeStatus.SUCCESS, action)
        return (NodeStatus.RUNNING, action)


class CooldownNode(DecoratorNode):
    """Only allows child to execute once per cooldown period."""

    def __init__(self, child: BehaviorNode, cooldown: float,
                 name: str = "cooldown"):
        super().__init__(child, name)
        self.cooldown = cooldown
        self._last_success_time: float = -999.0

    def tick(self, game_state: GameState, context: dict) -> tuple[NodeStatus, Optional[BotAction]]:
        if game_state.elapsed_time - self._last_success_time < self.cooldown:
            return (NodeStatus.FAILURE, None)

        status, action = self.child.tick(game_state, context)
        if status == NodeStatus.SUCCESS:
            self._last_success_time = game_state.elapsed_time
        return (status, action)
