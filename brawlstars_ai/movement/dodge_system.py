"""Advanced dodge system - reacts to incoming projectiles and threats."""

from __future__ import annotations
import math
import random
from dataclasses import dataclass, field

from brawlstars_ai.core.vector2 import Vector2
from brawlstars_ai.core.config import BotConfig
from brawlstars_ai.game_state.entities import BrawlerEntity, ProjectileEntity, Team
from brawlstars_ai.game_state.game_state import GameState
from brawlstars_ai.game_state.threat_analyzer import ThreatAnalyzer, IncomingProjectile


@dataclass
class DodgeAction:
    """A dodge movement to perform."""
    direction: Vector2
    urgency: float  # 0-1, how urgently we need to dodge
    duration: float  # how long to move in this direction (seconds)
    reason: str = ""


class DodgeSystem:
    """Handles reactive dodging of projectiles and predictive evasion."""

    def __init__(self, config: BotConfig):
        self.config = config
        self._last_dodge_time: float = 0.0
        self._dodge_cooldown: float = 0.15  # min time between dodges
        self._juke_timer: float = 0.0
        self._juke_direction: Vector2 = Vector2.zero()
        self._strafing_angle: float = 0.0
        self._strafe_switch_timer: float = 0.0

    def calculate_dodge(self, game_state: GameState,
                        threat_analyzer: ThreatAnalyzer) -> DodgeAction | None:
        """Calculate the best dodge action given current threats.

        Priority order:
        1. Immediate projectile dodging (reactive)
        2. Predictive dodging (anticipating attacks)
        3. Juke movement (unpredictable strafing)
        """
        if not game_state.self_entity:
            return None

        self_pos = game_state.self_entity.position
        current_time = game_state.elapsed_time

        # 1. Check for immediate dodge needed
        dodge_needed = threat_analyzer.get_dodge_needed()
        if dodge_needed and dodge_needed.impact_time < 0.5:
            return self._create_reactive_dodge(game_state, dodge_needed)

        # 2. Check multiple incoming projectiles - find composite dodge
        if threat_analyzer.incoming_projectiles:
            composite = self._calculate_composite_dodge(
                game_state, threat_analyzer.incoming_projectiles
            )
            if composite:
                return composite

        # 3. Predictive dodge - enemies aiming at us
        if threat_analyzer.is_dangerous:
            predictive = self._calculate_predictive_dodge(game_state, threat_analyzer)
            if predictive:
                return predictive

        # 4. Juke/strafe movement when in danger zone
        if threat_analyzer.danger_level > 0.3:
            return self._calculate_juke_movement(game_state, current_time)

        return None

    def _create_reactive_dodge(self, game_state: GameState,
                               incoming: IncomingProjectile) -> DodgeAction:
        """Create immediate dodge response to an incoming projectile."""
        self_pos = game_state.self_entity.position
        dodge_dir = incoming.dodge_direction

        # Check if dodge direction leads to a wall
        check_pos = self_pos + dodge_dir * 2.0
        if not game_state.is_tile_walkable(int(check_pos.x), int(check_pos.y)):
            # Try opposite direction
            dodge_dir = -dodge_dir
            check_pos = self_pos + dodge_dir * 2.0
            if not game_state.is_tile_walkable(int(check_pos.x), int(check_pos.y)):
                # Try perpendicular directions
                proj_dir = incoming.projectile.direction
                dodge_dir = proj_dir.perpendicular()
                if random.random() > 0.5:
                    dodge_dir = -dodge_dir

        # Urgency based on time to impact
        urgency = min(1.0, 1.0 / max(0.05, incoming.impact_time))

        return DodgeAction(
            direction=dodge_dir.normalized,
            urgency=urgency,
            duration=0.2 + incoming.impact_time * 0.5,
            reason=f"reactive_dodge_t={incoming.impact_time:.2f}s"
        )

    def _calculate_composite_dodge(self, game_state: GameState,
                                   incoming: list[IncomingProjectile]) -> DodgeAction | None:
        """Find best direction to dodge multiple incoming projectiles."""
        if not incoming:
            return None

        self_pos = game_state.self_entity.position

        # Evaluate 8 directions + 8 intermediate = 16 directions
        best_direction = None
        best_score = -float('inf')

        for i in range(16):
            angle = (2 * math.pi * i) / 16
            direction = Vector2.from_angle(angle)

            # Check walkability
            check_pos = self_pos + direction * 2.0
            if not game_state.is_tile_walkable(int(check_pos.x), int(check_pos.y)):
                continue

            # Score this direction
            score = 0.0
            for proj_info in incoming:
                # How well this direction avoids the projectile
                proj_dir = proj_info.projectile.direction.normalized
                avoidance = abs(direction.dot(proj_info.dodge_direction))
                time_weight = 1.0 / max(0.1, proj_info.impact_time)
                score += avoidance * time_weight

            # Bonus for moving to cover
            cover_check = self_pos + direction * 3.0
            if game_state.is_tile_bush(int(cover_check.x), int(cover_check.y)):
                score += 0.5

            # Penalty for moving into poison
            if not game_state.is_in_safe_zone(check_pos):
                score -= 5.0

            if score > best_score:
                best_score = score
                best_direction = direction

        if best_direction and best_score > 0:
            min_time = min(i.impact_time for i in incoming)
            return DodgeAction(
                direction=best_direction,
                urgency=min(1.0, 1.0 / max(0.1, min_time)),
                duration=0.3,
                reason="composite_dodge"
            )
        return None

    def _calculate_predictive_dodge(self, game_state: GameState,
                                    threat_analyzer: ThreatAnalyzer) -> DodgeAction | None:
        """Predict enemy attacks and pre-dodge."""
        threat = threat_analyzer.get_most_dangerous_threat()
        if not threat:
            return None

        self_pos = game_state.self_entity.position

        # Move perpendicular to threat direction
        threat_dir = threat.threat_direction
        dodge_dir = threat_dir.perpendicular()

        # Randomly choose which perpendicular side
        if random.random() > 0.5:
            dodge_dir = -dodge_dir

        # Validate walkability
        check_pos = self_pos + dodge_dir * 2.0
        if not game_state.is_tile_walkable(int(check_pos.x), int(check_pos.y)):
            dodge_dir = -dodge_dir

        return DodgeAction(
            direction=dodge_dir.normalized,
            urgency=threat.threat_level * 0.6,
            duration=0.4,
            reason="predictive_dodge"
        )

    def _calculate_juke_movement(self, game_state: GameState,
                                 current_time: float) -> DodgeAction | None:
        """Generate unpredictable strafing movement to be harder to hit."""
        # Switch strafe direction periodically
        if current_time - self._strafe_switch_timer > random.uniform(0.3, 0.8):
            self._strafe_switch_timer = current_time
            self._strafing_angle += random.uniform(math.pi * 0.3, math.pi * 0.7)
            if random.random() > 0.5:
                self._strafing_angle = -self._strafing_angle

        direction = Vector2.from_angle(self._strafing_angle)

        # Validate
        self_pos = game_state.self_entity.position
        check_pos = self_pos + direction * 1.5
        if not game_state.is_tile_walkable(int(check_pos.x), int(check_pos.y)):
            self._strafing_angle += math.pi  # flip direction
            direction = Vector2.from_angle(self._strafing_angle)

        return DodgeAction(
            direction=direction.normalized,
            urgency=0.3,
            duration=0.25,
            reason="juke_strafe"
        )
