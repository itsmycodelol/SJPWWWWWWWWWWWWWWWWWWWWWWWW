"""Advanced aiming system with prediction, lead shots, and spread management."""

from __future__ import annotations
import math
import random
from dataclasses import dataclass
from typing import Optional

from brawlstars_ai.core.vector2 import Vector2
from brawlstars_ai.core.config import BotConfig, BrawlerStats
from brawlstars_ai.core.constants import VELOCITY_SMOOTHING, MAX_PREDICTION_TIME
from brawlstars_ai.game_state.entities import BrawlerEntity, BrawlerState
from brawlstars_ai.game_state.game_state import GameState
from brawlstars_ai.game_state.map_analyzer import MapAnalyzer


@dataclass
class AimResult:
    """Result of aim calculation."""
    aim_direction: Vector2  # normalized aim direction
    aim_point: Vector2  # world position to aim at
    confidence: float  # 0-1 how confident the aim is
    should_shoot: bool  # whether to pull trigger
    is_leading: bool  # whether this is a lead shot
    predicted_time: float  # time in seconds for bullet to reach target


class AimSystem:
    """Calculates optimal aim direction with prediction and lead shots.

    Features:
    - Velocity-based movement prediction
    - Projectile travel time compensation
    - Spread compensation for multi-projectile attacks
    - Wall collision prediction (won't waste ammo on walls)
    - Accuracy jitter for more human-like behavior
    - Auto-aim for close range
    """

    def __init__(self, config: BotConfig, map_analyzer: MapAnalyzer):
        self.config = config
        self.map_analyzer = map_analyzer

        # Velocity tracking for enemies (smoothed)
        self._velocity_estimates: dict[int, Vector2] = {}
        self._last_positions: dict[int, Vector2] = {}
        self._acceleration_estimates: dict[int, Vector2] = {}

    def calculate_aim(self, game_state: GameState,
                      target: BrawlerEntity,
                      our_stats: BrawlerStats) -> AimResult:
        """Calculate optimal aim point for a target.

        Uses iterative prediction to account for projectile travel time.
        """
        if not game_state.self_entity:
            return AimResult(Vector2(1, 0), Vector2.zero(), 0.0, False, False, 0.0)

        self_pos = game_state.self_entity.position
        target_pos = target.position
        distance = self_pos.distance_to(target_pos)

        # Update velocity tracking
        self._update_velocity_estimate(target)

        # Auto-aim for very close range
        if distance < self.config.auto_aim_threshold:
            return self._auto_aim(self_pos, target)

        # Check if we should use lead shots
        if (self.config.lead_shot_enabled and
                our_stats.attack_projectile_speed > 0 and
                distance > 2.0):
            return self._calculate_lead_shot(
                game_state, self_pos, target, our_stats
            )
        else:
            # Direct aim (instant projectiles or short range)
            return self._direct_aim(game_state, self_pos, target, our_stats)

    def calculate_bush_check_aim(self, self_pos: Vector2,
                                 bush_position: Vector2,
                                 our_stats: BrawlerStats) -> AimResult:
        """Calculate aim for checking a bush (shoot into it)."""
        direction = (bush_position - self_pos).normalized
        return AimResult(
            aim_direction=direction,
            aim_point=bush_position,
            confidence=0.5,
            should_shoot=True,
            is_leading=False,
            predicted_time=0.0
        )

    def calculate_box_aim(self, self_pos: Vector2,
                          box_position: Vector2) -> AimResult:
        """Calculate aim for breaking a box."""
        direction = (box_position - self_pos).normalized
        return AimResult(
            aim_direction=direction,
            aim_point=box_position,
            confidence=1.0,
            should_shoot=True,
            is_leading=False,
            predicted_time=0.0
        )

    def _calculate_lead_shot(self, game_state: GameState,
                             self_pos: Vector2,
                             target: BrawlerEntity,
                             our_stats: BrawlerStats) -> AimResult:
        """Calculate a lead shot - aiming where the target WILL be."""
        target_pos = target.position
        target_vel = self._get_velocity_estimate(target.entity_id)
        proj_speed = our_stats.attack_projectile_speed

        # Iterative prediction (converges in 3-4 iterations)
        predicted_pos = target_pos
        predicted_time = 0.0

        for _ in range(5):
            distance = self_pos.distance_to(predicted_pos)
            travel_time = distance / proj_speed if proj_speed > 0 else 0

            # Predict target position at travel_time
            predicted_pos = self._predict_position(
                target, travel_time, game_state
            )
            predicted_time = travel_time

            # Check convergence
            new_distance = self_pos.distance_to(predicted_pos)
            if abs(new_distance - distance) < 0.1:
                break

        # Validate: check line of sight to predicted position
        if not self.map_analyzer.has_line_of_sight(self_pos, predicted_pos):
            # Fall back to direct aim
            return self._direct_aim(game_state, self_pos, target, our_stats)

        # Calculate confidence
        confidence = self._calculate_confidence(
            target, target_vel, predicted_time, our_stats
        )

        # Apply accuracy jitter
        aim_point = self._apply_accuracy_jitter(predicted_pos, confidence)
        aim_direction = (aim_point - self_pos).normalized

        # Should we shoot?
        should_shoot = (
            confidence > 0.3 and
            game_state.self_entity.has_ammo and
            self_pos.distance_to(predicted_pos) <= our_stats.attack_range
        )

        return AimResult(
            aim_direction=aim_direction,
            aim_point=aim_point,
            confidence=confidence,
            should_shoot=should_shoot,
            is_leading=True,
            predicted_time=predicted_time
        )

    def _direct_aim(self, game_state: GameState,
                    self_pos: Vector2,
                    target: BrawlerEntity,
                    our_stats: BrawlerStats) -> AimResult:
        """Direct aim at target's current position."""
        target_pos = target.position
        direction = (target_pos - self_pos).normalized
        distance = self_pos.distance_to(target_pos)

        # Check line of sight
        has_los = self.map_analyzer.has_line_of_sight(self_pos, target_pos)

        confidence = 0.9 if has_los else 0.1
        if distance > our_stats.attack_range:
            confidence *= 0.3

        # Apply jitter
        aim_point = self._apply_accuracy_jitter(target_pos, confidence)
        aim_direction = (aim_point - self_pos).normalized

        should_shoot = (
            has_los and
            distance <= our_stats.attack_range and
            game_state.self_entity.has_ammo and
            confidence > 0.4
        )

        return AimResult(
            aim_direction=aim_direction,
            aim_point=aim_point,
            confidence=confidence,
            should_shoot=should_shoot,
            is_leading=False,
            predicted_time=distance / our_stats.attack_projectile_speed
            if our_stats.attack_projectile_speed > 0 else 0
        )

    def _auto_aim(self, self_pos: Vector2, target: BrawlerEntity) -> AimResult:
        """Simple auto-aim for close range."""
        direction = (target.position - self_pos).normalized
        return AimResult(
            aim_direction=direction,
            aim_point=target.position,
            confidence=0.95,
            should_shoot=True,
            is_leading=False,
            predicted_time=0.05
        )

    def _predict_position(self, target: BrawlerEntity,
                          dt: float, game_state: GameState) -> Vector2:
        """Predict where target will be in dt seconds."""
        dt = min(dt, MAX_PREDICTION_TIME)
        vel = self._get_velocity_estimate(target.entity_id)
        accel = self._get_acceleration_estimate(target.entity_id)

        # Linear + quadratic prediction
        predicted = Vector2(
            target.position.x + vel.x * dt + 0.5 * accel.x * dt * dt,
            target.position.y + vel.y * dt + 0.5 * accel.y * dt * dt
        )

        # Clamp to map boundaries
        predicted = Vector2(
            max(0.5, min(game_state.map_width - 0.5, predicted.x)),
            max(0.5, min(game_state.map_height - 0.5, predicted.y))
        )

        # Check wall collision - clamp to walkable area
        if not self.map_analyzer.is_walkable(int(predicted.x), int(predicted.y)):
            # Try just linear prediction
            predicted = target.position + vel * dt
            if not self.map_analyzer.is_walkable(int(predicted.x), int(predicted.y)):
                # Fall back to current position
                predicted = target.position

        return predicted

    def _update_velocity_estimate(self, target: BrawlerEntity):
        """Update smoothed velocity estimate for a target."""
        entity_id = target.entity_id
        current_pos = target.position

        if entity_id in self._last_positions:
            last_pos = self._last_positions[entity_id]
            dt = 1.0 / 20.0  # one tick

            raw_vel = (current_pos - last_pos) / dt if dt > 0 else Vector2.zero()

            # Exponential moving average smoothing
            if entity_id in self._velocity_estimates:
                old_vel = self._velocity_estimates[entity_id]
                smoothed = Vector2(
                    old_vel.x * (1 - VELOCITY_SMOOTHING) + raw_vel.x * VELOCITY_SMOOTHING,
                    old_vel.y * (1 - VELOCITY_SMOOTHING) + raw_vel.y * VELOCITY_SMOOTHING
                )
                # Update acceleration estimate
                old_acc = self._acceleration_estimates.get(entity_id, Vector2.zero())
                raw_acc = (smoothed - old_vel) / dt if dt > 0 else Vector2.zero()
                self._acceleration_estimates[entity_id] = Vector2(
                    old_acc.x * 0.7 + raw_acc.x * 0.3,
                    old_acc.y * 0.7 + raw_acc.y * 0.3
                )
                self._velocity_estimates[entity_id] = smoothed
            else:
                self._velocity_estimates[entity_id] = raw_vel
                self._acceleration_estimates[entity_id] = Vector2.zero()

        self._last_positions[entity_id] = Vector2(current_pos.x, current_pos.y)

    def _get_velocity_estimate(self, entity_id: int) -> Vector2:
        """Get smoothed velocity estimate for entity."""
        return self._velocity_estimates.get(entity_id, Vector2.zero())

    def _get_acceleration_estimate(self, entity_id: int) -> Vector2:
        """Get acceleration estimate for entity."""
        return self._acceleration_estimates.get(entity_id, Vector2.zero())

    def _calculate_confidence(self, target: BrawlerEntity,
                              target_vel: Vector2,
                              predict_time: float,
                              our_stats: BrawlerStats) -> float:
        """Calculate confidence in aim prediction."""
        confidence = self.config.aim_accuracy

        # Lower confidence for fast-moving targets
        speed = target_vel.magnitude
        if speed > 2.0:
            confidence *= 0.8
        if speed > 4.0:
            confidence *= 0.7

        # Lower confidence for longer prediction times
        if predict_time > 0.5:
            confidence *= 0.85
        if predict_time > 1.0:
            confidence *= 0.7

        # Higher confidence for wider spread attacks
        if our_stats.attack_spread > 20:
            confidence *= 1.2

        # Lower for single projectile (need to be more precise)
        if our_stats.attack_projectiles == 1:
            confidence *= 0.9

        # Target state affects confidence
        if target.state == BrawlerState.STUNNED:
            confidence = 0.99  # easy target
        elif target.state == BrawlerState.IDLE:
            confidence *= 1.1

        return min(1.0, max(0.0, confidence))

    def _apply_accuracy_jitter(self, aim_point: Vector2,
                               confidence: float) -> Vector2:
        """Add slight random offset for more human-like aiming."""
        # Less jitter at higher confidence
        jitter_scale = (1.0 - confidence) * 0.8

        if jitter_scale < 0.01:
            return aim_point

        offset_x = random.gauss(0, jitter_scale)
        offset_y = random.gauss(0, jitter_scale)

        return Vector2(aim_point.x + offset_x, aim_point.y + offset_y)
