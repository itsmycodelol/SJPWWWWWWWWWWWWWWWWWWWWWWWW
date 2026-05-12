"""Target selection - prioritizing which enemy to attack."""

from __future__ import annotations
from dataclasses import dataclass
from typing import Optional

from brawlstars_ai.core.vector2 import Vector2
from brawlstars_ai.core.config import BotConfig, BrawlerRole
from brawlstars_ai.game_state.entities import BrawlerEntity, BrawlerState
from brawlstars_ai.game_state.game_state import GameState
from brawlstars_ai.game_state.map_analyzer import MapAnalyzer


@dataclass
class TargetScore:
    """A scored potential target."""
    target: BrawlerEntity
    score: float
    reason: str = ""


class TargetSelector:
    """Selects the best target to attack based on multiple factors.

    Scoring factors:
    - Distance (closer = easier to hit)
    - Health (low health = can finish off)
    - Threat level (high threat = neutralize first)
    - Line of sight (can we actually hit them?)
    - Vulnerability (stunned, no ammo, etc.)
    - Strategic value (has ball, lots of cubes, etc.)
    """

    def __init__(self, config: BotConfig, map_analyzer: MapAnalyzer):
        self.config = config
        self.map_analyzer = map_analyzer
        self._last_target_id: int = -1
        self._target_switch_cooldown: float = 0.0
        self._target_lock_duration: float = 1.5  # seconds before re-evaluating

    def select_target(self, game_state: GameState,
                      our_role: BrawlerRole) -> Optional[BrawlerEntity]:
        """Select the best target to attack.

        Returns None if no valid target exists.
        """
        if not game_state.self_entity:
            return None

        enemies = game_state.all_enemies_visible
        if not enemies:
            return None

        self_entity = game_state.self_entity
        scored_targets = []

        for enemy in enemies:
            score = self._score_target(game_state, self_entity, enemy, our_role)
            scored_targets.append(TargetScore(enemy, score))

        if not scored_targets:
            return None

        scored_targets.sort(key=lambda t: t.score, reverse=True)
        best = scored_targets[0]

        # Target persistence - don't switch for small gains
        if (self._last_target_id >= 0 and
                best.target.entity_id != self._last_target_id):
            # Find current target score
            current_score = next(
                (t.score for t in scored_targets if t.target.entity_id == self._last_target_id),
                0.0
            )
            # Only switch if significantly better (20% improvement)
            if best.score < current_score * 1.2:
                current_target = next(
                    (t.target for t in scored_targets
                     if t.target.entity_id == self._last_target_id),
                    None
                )
                if current_target:
                    return current_target

        self._last_target_id = best.target.entity_id
        return best.target

    def get_target_priority_list(self, game_state: GameState,
                                 our_role: BrawlerRole) -> list[TargetScore]:
        """Get all targets sorted by priority."""
        if not game_state.self_entity:
            return []

        enemies = game_state.all_enemies_visible
        scored = []

        for enemy in enemies:
            score = self._score_target(
                game_state, game_state.self_entity, enemy, our_role
            )
            scored.append(TargetScore(enemy, score))

        scored.sort(key=lambda t: t.score, reverse=True)
        return scored

    def _score_target(self, game_state: GameState,
                      self_entity: BrawlerEntity,
                      target: BrawlerEntity,
                      our_role: BrawlerRole) -> float:
        """Score a target based on multiple factors."""
        self_pos = self_entity.position
        target_pos = target.position
        distance = self_pos.distance_to(target_pos)

        score = 0.0

        # 1. Distance score (closer is better, weighted by attack range)
        range_fraction = distance / max(self_entity.attack_range, 1.0)
        if range_fraction <= 1.0:
            distance_score = 1.0 - range_fraction * 0.5
        else:
            distance_score = max(0.0, 0.5 - (range_fraction - 1.0) * 0.3)
        score += distance_score * 2.5

        # 2. Health score (low health = prioritize for kill)
        health_fraction = target.health_fraction
        kill_potential = 1.0 - health_fraction
        score += kill_potential * 2.0

        # Can we one-shot them?
        if target.health < self_entity.effective_damage_multiplier * 400:
            score += 3.0  # High priority kill

        # 3. Threat score (dangerous enemies first)
        threat_score = self._evaluate_target_threat(self_entity, target)
        score += threat_score * 1.5

        # 4. Line of sight
        has_los = self.map_analyzer.has_line_of_sight(self_pos, target_pos)
        if not has_los:
            score *= 0.2  # Massive penalty if can't hit them

        # 5. Vulnerability bonus
        if target.state == BrawlerState.STUNNED:
            score += 2.0
        if not target.has_ammo:
            score += 1.0  # Can't fight back
        if target.state == BrawlerState.ATTACKING:
            score += 0.5  # Committed to attack, harder to dodge

        # 6. Strategic value
        strategic_value = self._get_strategic_value(game_state, target)
        score += strategic_value * 1.5

        # 7. Role-specific adjustments
        score += self._role_target_bonus(our_role, target, distance)

        return max(0.0, score)

    def _evaluate_target_threat(self, self_entity: BrawlerEntity,
                                target: BrawlerEntity) -> float:
        """How threatening is this target to us?"""
        distance = self_entity.position.distance_to(target.position)
        threat = 0.0

        # Close to us + has ammo = threatening
        if distance < target.attack_range and target.has_ammo:
            threat += 0.8

        # Has super = extra dangerous
        if target.has_super:
            threat += 0.4

        # More power cubes = more dangerous
        if target.power_cubes > self_entity.power_cubes:
            threat += 0.3

        # Pointing at us (facing our direction)
        to_us = (self_entity.position - target.position).normalized
        facing_us = target.facing_direction.dot(to_us)
        if facing_us > 0.7:
            threat += 0.3

        return min(1.0, threat)

    def _get_strategic_value(self, game_state: GameState,
                             target: BrawlerEntity) -> float:
        """Get strategic value of killing this target."""
        value = 0.0

        # Has ball in Brawl Ball
        if target.has_ball:
            value += 3.0

        # Many power cubes in Showdown
        if target.power_cubes >= 4:
            value += 1.5
        elif target.power_cubes >= 2:
            value += 0.5

        # Last few players in Showdown
        if game_state.players_alive <= 4:
            value += 0.5

        return value

    def _role_target_bonus(self, our_role: BrawlerRole,
                           target: BrawlerEntity,
                           distance: float) -> float:
        """Role-specific target preference adjustments."""
        bonus = 0.0

        if our_role == BrawlerRole.ASSASSIN:
            # Assassins prefer squishies
            if target.max_health < 4500:
                bonus += 1.0
            # And targets within burst range
            if distance < 4.0:
                bonus += 0.5

        elif our_role == BrawlerRole.TANK:
            # Tanks prefer close targets they can brawl with
            if distance < 4.0:
                bonus += 0.8
            # Avoid sharpshooters at range
            if distance > 6.0 and target.attack_range > 8.0:
                bonus -= 0.5

        elif our_role == BrawlerRole.SHARPSHOOTER:
            # Sharpshooters prefer targets at medium-long range
            if 5.0 < distance < 9.0:
                bonus += 0.5
            # Prioritize other sharpshooters (mirror matchup)
            if target.attack_range > 7.0:
                bonus += 0.3

        elif our_role == BrawlerRole.SUPPORT:
            # Support targets whoever is threatening allies
            bonus += 0.0  # handled by threat analysis

        elif our_role == BrawlerRole.THROWER:
            # Throwers prefer grouped or stationary targets
            if target.state in (BrawlerState.IDLE, BrawlerState.STUNNED):
                bonus += 0.8

        return bonus
