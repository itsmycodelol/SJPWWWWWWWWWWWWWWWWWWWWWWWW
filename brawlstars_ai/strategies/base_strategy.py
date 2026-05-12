"""Base strategy interface for all game modes."""

from __future__ import annotations
from abc import ABC, abstractmethod
from typing import Optional

from brawlstars_ai.core.vector2 import Vector2
from brawlstars_ai.core.config import BotConfig
from brawlstars_ai.game_state.game_state import GameState
from brawlstars_ai.game_state.threat_analyzer import ThreatAnalyzer
from brawlstars_ai.decision.behavior_nodes import BotAction


class BaseStrategy(ABC):
    """Base class for game mode strategies.

    A strategy provides high-level goals and action suggestions
    to the decision engine, tailored for the specific game mode.
    """

    def __init__(self, config: BotConfig):
        self.config = config

    @abstractmethod
    def update(self, game_state: GameState,
               threat_analyzer: ThreatAnalyzer) -> Optional[BotAction]:
        """Update strategy and return suggested action.

        Returns:
            BotAction if strategy wants to suggest something, None for no opinion.
        """
        ...

    @abstractmethod
    def get_objective_position(self, game_state: GameState) -> Optional[Vector2]:
        """Get current objective position for positioning system."""
        ...

    @abstractmethod
    def get_phase(self) -> str:
        """Get current strategy phase name for debugging."""
        ...

    def reset(self):
        """Reset strategy state for new match."""
        pass
