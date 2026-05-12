"""Main movement controller - combines dodge, positioning, and path following."""

from __future__ import annotations
import math
from dataclasses import dataclass
from typing import Optional

from brawlstars_ai.core.vector2 import Vector2
from brawlstars_ai.core.config import BotConfig, BrawlerRole
from brawlstars_ai.game_state.game_state import GameState
from brawlstars_ai.game_state.map_analyzer import MapAnalyzer
from brawlstars_ai.game_state.threat_analyzer import ThreatAnalyzer
from brawlstars_ai.movement.dodge_system import DodgeSystem, DodgeAction
from brawlstars_ai.movement.positioning import PositioningEngine


@dataclass
class MovementCommand:
    """Output command for movement."""
    direction: Vector2  # normalized direction to move
    speed_multiplier: float = 1.0  # 0-1 (0=stop, 1=full speed)
    is_dodging: bool = False
    target_position: Optional[Vector2] = None
    reason: str = ""

    @staticmethod
    def stop() -> MovementCommand:
        return MovementCommand(Vector2.zero(), 0.0, reason="stop")


class MovementController:
    """Orchestrates all movement subsystems.

    Priority order:
    1. Dodge (reactive) - highest priority if projectile incoming
    2. Strategic positioning - medium-long term goal
    3. Path following - executing movement to target
    4. Idle jitter - micro-movements when holding position
    """

    def __init__(self, config: BotConfig, map_analyzer: MapAnalyzer):
        self.config = config
        self.map_analyzer = map_analyzer
        self.dodge_system = DodgeSystem(config)
        self.positioning = PositioningEngine(config, map_analyzer)
        self.threat_analyzer = ThreatAnalyzer()

        # Path following state
        self._current_path: list[Vector2] = []
        self._path_index: int = 0
        self._target_position: Optional[Vector2] = None
        self._last_position: Vector2 = Vector2.zero()
        self._stuck_timer: float = 0.0
        self._stuck_threshold: float = 0.5  # seconds
        self._waypoint_reach_dist: float = 0.8  # tiles

        # Bush checking
        self._bush_check_timer: float = 0.0
        self._bush_check_direction: Optional[Vector2] = None
        self._checking_bush: bool = False

    def update(self, game_state: GameState,
               desired_position: Optional[Vector2] = None,
               role: BrawlerRole = BrawlerRole.SHARPSHOOTER) -> MovementCommand:
        """Calculate movement for this tick.

        Args:
            game_state: Current game state
            desired_position: Where we want to go (from strategy layer)
            role: Our brawler's role for positioning logic

        Returns:
            MovementCommand with direction and speed
        """
        if not game_state.self_entity:
            return MovementCommand.stop()

        self_pos = game_state.self_entity.position
        dt = game_state.elapsed_time

        # Update threat analysis
        self.threat_analyzer.analyze(
            game_state.self_entity,
            game_state.all_enemies_visible,
            game_state.enemy_projectiles
        )

        # 1. HIGH PRIORITY: Dodge incoming projectiles
        dodge = self.dodge_system.calculate_dodge(game_state, self.threat_analyzer)
        if dodge and dodge.urgency > 0.6:
            return MovementCommand(
                direction=dodge.direction,
                speed_multiplier=1.0,
                is_dodging=True,
                reason=dodge.reason
            )

        # 2. Bush checking - periodically shoot into nearby bushes
        bush_check = self._update_bush_checking(game_state, dt)
        if bush_check:
            return bush_check

        # 3. Strategic positioning (if no immediate threat)
        if desired_position:
            target = desired_position
        elif game_state.self_entity.is_low_health:
            target = self.positioning.get_retreat_position(game_state)
        else:
            target = self.positioning.get_optimal_position(game_state, role)

        # 4. Blend dodge with path following
        path_command = self._follow_path_to(game_state, target)

        # If moderate dodge needed, blend it with path direction
        if dodge and dodge.urgency > 0.3:
            blended_dir = (
                path_command.direction * (1.0 - dodge.urgency) +
                dodge.direction * dodge.urgency
            ).normalized
            return MovementCommand(
                direction=blended_dir,
                speed_multiplier=1.0,
                is_dodging=True,
                target_position=target,
                reason=f"blended_{dodge.reason}"
            )

        return path_command

    def set_target(self, position: Vector2, game_state: GameState):
        """Set a new target position and calculate path."""
        if (self._target_position and
                self._target_position.distance_sq_to(position) < 1.0):
            return  # Same target, keep current path

        self._target_position = position
        if game_state.self_entity:
            self._current_path = self.map_analyzer.find_path(
                game_state.self_entity.position, position
            )
            self._path_index = 0

    def _follow_path_to(self, game_state: GameState,
                        target: Vector2) -> MovementCommand:
        """Follow path to target position."""
        self_pos = game_state.self_entity.position

        # Check if we need a new path
        if (not self._current_path or
                not self._target_position or
                self._target_position.distance_sq_to(target) > 4.0):
            self.set_target(target, game_state)

        # Check if we're stuck
        if self._detect_stuck(self_pos, game_state.elapsed_time):
            self._handle_stuck(game_state)

        # If no path or path completed
        if not self._current_path or self._path_index >= len(self._current_path):
            # Direct movement to target
            dist = self_pos.distance_to(target)
            if dist < 0.5:
                return MovementCommand.stop()
            direction = (target - self_pos).normalized
            return MovementCommand(direction, 1.0, target_position=target, reason="direct_move")

        # Follow path waypoints
        current_waypoint = self._current_path[self._path_index]
        dist_to_waypoint = self_pos.distance_to(current_waypoint)

        if dist_to_waypoint < self._waypoint_reach_dist:
            self._path_index += 1
            if self._path_index >= len(self._current_path):
                return MovementCommand.stop()
            current_waypoint = self._current_path[self._path_index]

        direction = (current_waypoint - self_pos).normalized
        return MovementCommand(
            direction=direction,
            speed_multiplier=1.0,
            target_position=target,
            reason="path_follow"
        )

    def _update_bush_checking(self, game_state: GameState,
                              elapsed: float) -> Optional[MovementCommand]:
        """Periodically approach and check bushes for hidden enemies."""
        if not game_state.self_entity:
            return None

        self_pos = game_state.self_entity.position

        # Check if there are unchecked bushes nearby
        if elapsed - self._bush_check_timer < self.config.bush_check_interval:
            return None

        # Find nearest bush cluster that might hide an enemy
        nearby_bushes = self.map_analyzer.find_bush_positions(self_pos, 5.0)
        if not nearby_bushes:
            return None

        # Look for bushes where enemies might be hiding
        suspicious_bush = None
        for bush_pos in nearby_bushes:
            # If no enemy was seen near this bush recently
            enemy_near = any(
                e.position.distance_to(bush_pos) < 2.0
                for e in game_state.all_enemies_visible
            )
            if not enemy_near:
                suspicious_bush = bush_pos
                break

        if suspicious_bush:
            self._bush_check_timer = elapsed
            self._bush_check_direction = (suspicious_bush - self_pos).normalized
            # Signal to combat system: should shoot at this bush
            # For movement, approach the bush carefully
            return MovementCommand(
                direction=self._bush_check_direction,
                speed_multiplier=0.7,  # approach cautiously
                target_position=suspicious_bush,
                reason="bush_check"
            )

        return None

    def _detect_stuck(self, current_pos: Vector2, elapsed: float) -> bool:
        """Detect if bot is stuck (not making progress)."""
        if current_pos.distance_sq_to(self._last_position) < 0.01:
            self._stuck_timer += 1.0 / 20.0  # one tick
        else:
            self._stuck_timer = 0.0
            self._last_position = current_pos

        return self._stuck_timer > self._stuck_threshold

    def _handle_stuck(self, game_state: GameState):
        """Handle being stuck by recalculating path or random movement."""
        self._stuck_timer = 0.0
        self._current_path = []
        self._path_index = 0

        # Try to recalculate path with different parameters
        if self._target_position and game_state.self_entity:
            self._current_path = self.map_analyzer.find_path(
                game_state.self_entity.position,
                self._target_position,
                avoid_bushes=True  # try different path
            )
