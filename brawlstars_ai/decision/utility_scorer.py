"""Utility AI scoring system - evaluates and ranks possible actions."""

from __future__ import annotations
from dataclasses import dataclass
from typing import Optional

from brawlstars_ai.core.vector2 import Vector2
from brawlstars_ai.core.config import BotConfig, BrawlerRole
from brawlstars_ai.core.constants import (
    LOW_HEALTH_THRESHOLD, CRITICAL_HEALTH_THRESHOLD,
    SAFE_DISTANCE_TILES, ENGAGE_DISTANCE_TILES,
    WEIGHT_SURVIVAL, WEIGHT_DAMAGE, WEIGHT_OBJECTIVE, WEIGHT_POSITIONING, WEIGHT_RESOURCE
)
from brawlstars_ai.game_state.game_state import GameState
from brawlstars_ai.game_state.entities import BrawlerEntity
from brawlstars_ai.game_state.threat_analyzer import ThreatAnalyzer
from brawlstars_ai.decision.behavior_nodes import BotAction, BotActionType


@dataclass
class ScoredAction:
    """An action with its utility score."""
    action: BotAction
    score: float
    components: dict  # individual score components for debugging


class UtilityScorer:
    """Scores possible actions using a multi-factor utility function.

    Each action is scored based on:
    - Survival utility (staying alive)
    - Damage utility (dealing damage efficiently)
    - Objective utility (game-mode specific goals)
    - Positioning utility (map control, cover)
    - Resource utility (power cubes, gems, etc.)

    Weights are dynamically adjusted based on game state.
    """

    def __init__(self, config: BotConfig):
        self.config = config
        self._dynamic_weights = {
            "survival": WEIGHT_SURVIVAL,
            "damage": WEIGHT_DAMAGE,
            "objective": WEIGHT_OBJECTIVE,
            "positioning": WEIGHT_POSITIONING,
            "resource": WEIGHT_RESOURCE,
        }

    def score_actions(self, game_state: GameState,
                      actions: list[BotAction],
                      threat_analyzer: ThreatAnalyzer,
                      role: BrawlerRole) -> list[ScoredAction]:
        """Score a list of candidate actions and return sorted by utility."""
        # Dynamically adjust weights based on situation
        self._adjust_weights(game_state, threat_analyzer)

        scored = []
        for action in actions:
            score, components = self._score_action(
                game_state, action, threat_analyzer, role
            )
            scored.append(ScoredAction(action, score, components))

        scored.sort(key=lambda s: s.score, reverse=True)
        return scored

    def get_best_action(self, game_state: GameState,
                        actions: list[BotAction],
                        threat_analyzer: ThreatAnalyzer,
                        role: BrawlerRole) -> Optional[BotAction]:
        """Get the highest scoring action."""
        scored = self.score_actions(game_state, actions, threat_analyzer, role)
        if scored:
            return scored[0].action
        return None

    def _score_action(self, game_state: GameState, action: BotAction,
                      threat_analyzer: ThreatAnalyzer,
                      role: BrawlerRole) -> tuple[float, dict]:
        """Score a single action."""
        components = {}

        # Survival component
        components["survival"] = self._survival_utility(
            game_state, action, threat_analyzer
        )

        # Damage component
        components["damage"] = self._damage_utility(game_state, action)

        # Objective component
        components["objective"] = self._objective_utility(game_state, action)

        # Positioning component
        components["positioning"] = self._positioning_utility(game_state, action)

        # Resource component
        components["resource"] = self._resource_utility(game_state, action)

        # Role bonus
        components["role"] = self._role_bonus(action, role)

        # Calculate weighted sum
        total = (
            components["survival"] * self._dynamic_weights["survival"] +
            components["damage"] * self._dynamic_weights["damage"] +
            components["objective"] * self._dynamic_weights["objective"] +
            components["positioning"] * self._dynamic_weights["positioning"] +
            components["resource"] * self._dynamic_weights["resource"] +
            components["role"] * 0.5
        )

        # Aggression modifier
        if action.action_type in (BotActionType.ATTACK, BotActionType.CHASE):
            total *= (0.8 + self.config.aggression * 0.4)
        elif action.action_type == BotActionType.RETREAT:
            total *= (1.2 - self.config.aggression * 0.3)

        return (total, components)

    def _survival_utility(self, game_state: GameState, action: BotAction,
                          threat_analyzer: ThreatAnalyzer) -> float:
        """How much does this action help us survive?"""
        if not game_state.self_entity:
            return 0.0

        health_fraction = game_state.self_entity.health_fraction
        danger = threat_analyzer.danger_level

        if action.action_type == BotActionType.RETREAT:
            # High value when low health and in danger
            if health_fraction < CRITICAL_HEALTH_THRESHOLD:
                return 1.0
            elif health_fraction < LOW_HEALTH_THRESHOLD:
                return 0.7 + danger * 0.3
            return 0.3

        elif action.action_type == BotActionType.HOLD_POSITION:
            if danger < 0.3:
                return 0.6
            return 0.2

        elif action.action_type in (BotActionType.ATTACK, BotActionType.CHASE):
            # Attacking is risky at low health
            if health_fraction < CRITICAL_HEALTH_THRESHOLD:
                return 0.1
            elif health_fraction < LOW_HEALTH_THRESHOLD:
                return 0.3
            return 0.5

        elif action.action_type == BotActionType.COLLECT:
            # Collecting is neutral for survival
            return 0.4

        return 0.5  # default neutral

    def _damage_utility(self, game_state: GameState, action: BotAction) -> float:
        """How much damage output does this action enable?"""
        if not game_state.self_entity:
            return 0.0

        has_ammo = game_state.self_entity.has_ammo

        if action.action_type == BotActionType.ATTACK:
            if has_ammo:
                return 0.9
            return 0.2

        elif action.action_type == BotActionType.CHASE:
            # Chasing puts us in position to deal damage
            return 0.6 if has_ammo else 0.2

        elif action.action_type == BotActionType.FLANK:
            return 0.7 if has_ammo else 0.3

        elif action.action_type == BotActionType.USE_SUPER:
            if game_state.self_entity.has_super:
                return 1.0
            return 0.0

        elif action.action_type == BotActionType.BREAK_BOX:
            return 0.3  # not damage to enemies but useful

        return 0.0

    def _objective_utility(self, game_state: GameState, action: BotAction) -> float:
        """How much does this action help the game mode objective?"""
        mode = game_state.game_mode

        if action.action_type == BotActionType.SCORE_GOAL:
            return 1.0  # highest priority objective

        elif action.action_type == BotActionType.DEFEND_GOAL:
            return 0.9

        elif action.action_type == BotActionType.PICK_UP_BALL:
            return 0.85

        elif action.action_type == BotActionType.PASS_BALL:
            return 0.8

        elif action.action_type == BotActionType.DRIBBLE:
            return 0.75

        elif action.action_type == BotActionType.COLLECT:
            # Gems/cubes collection
            return 0.6

        elif action.action_type == BotActionType.BREAK_BOX:
            return 0.5

        return 0.0

    def _positioning_utility(self, game_state: GameState, action: BotAction) -> float:
        """How good is this action for map positioning?"""
        if not action.target_position or not game_state.self_entity:
            return 0.3

        target = action.target_position
        self_pos = game_state.self_entity.position

        # Check if target is in safe zone
        in_safe = game_state.is_in_safe_zone(target)
        if not in_safe:
            return 0.0

        # Check if target is near cover
        tile_x, tile_y = int(target.x), int(target.y)
        near_cover = (tile_x, tile_y) in game_state.bushes

        # Check distance (prefer not moving too far)
        distance = self_pos.distance_to(target)
        proximity_score = max(0, 1.0 - distance / 15.0)

        score = proximity_score * 0.4
        if near_cover:
            score += 0.3
        if in_safe:
            score += 0.3

        return min(1.0, score)

    def _resource_utility(self, game_state: GameState, action: BotAction) -> float:
        """How much resource value does this action provide?"""
        if action.action_type == BotActionType.COLLECT:
            # Check if collectible is close
            collectible = game_state.get_nearest_collectible()
            if collectible and game_state.self_entity:
                dist = game_state.self_entity.position.distance_to(collectible.position)
                if dist < 3.0:
                    return 1.0
                elif dist < 6.0:
                    return 0.7
                return 0.4
            return 0.3

        elif action.action_type == BotActionType.BREAK_BOX:
            box = game_state.get_nearest_box()
            if box and game_state.self_entity:
                dist = game_state.self_entity.position.distance_to(box.position)
                if dist < game_state.self_entity.attack_range:
                    return 0.8
                return 0.4
            return 0.2

        return 0.0

    def _role_bonus(self, action: BotAction, role: BrawlerRole) -> float:
        """Bonus for actions that match our role."""
        if role == BrawlerRole.TANK:
            if action.action_type in (BotActionType.CHASE, BotActionType.ATTACK):
                return 0.4
            if action.action_type == BotActionType.RETREAT:
                return -0.2

        elif role == BrawlerRole.ASSASSIN:
            if action.action_type == BotActionType.FLANK:
                return 0.5
            if action.action_type == BotActionType.CHASE:
                return 0.3

        elif role == BrawlerRole.SHARPSHOOTER:
            if action.action_type == BotActionType.HOLD_POSITION:
                return 0.3
            if action.action_type == BotActionType.ATTACK:
                return 0.3

        elif role == BrawlerRole.SUPPORT:
            if action.action_type == BotActionType.HOLD_POSITION:
                return 0.3

        elif role == BrawlerRole.THROWER:
            if action.action_type == BotActionType.HOLD_POSITION:
                return 0.4
            if action.action_type == BotActionType.ATTACK:
                return 0.3

        return 0.0

    def _adjust_weights(self, game_state: GameState,
                        threat_analyzer: ThreatAnalyzer):
        """Dynamically adjust scoring weights based on game situation."""
        if not game_state.self_entity:
            return

        health = game_state.self_entity.health_fraction
        danger = threat_analyzer.danger_level

        # Critical health -> survival becomes top priority
        if health < CRITICAL_HEALTH_THRESHOLD:
            self._dynamic_weights["survival"] = 2.0
            self._dynamic_weights["damage"] = 0.3
            self._dynamic_weights["objective"] = 0.4
        elif health < LOW_HEALTH_THRESHOLD:
            self._dynamic_weights["survival"] = 1.5
            self._dynamic_weights["damage"] = 0.5
            self._dynamic_weights["objective"] = 0.6
        else:
            self._dynamic_weights["survival"] = WEIGHT_SURVIVAL
            self._dynamic_weights["damage"] = WEIGHT_DAMAGE
            self._dynamic_weights["objective"] = WEIGHT_OBJECTIVE

        # High danger -> prioritize positioning
        if danger > 0.7:
            self._dynamic_weights["positioning"] = 1.0
        else:
            self._dynamic_weights["positioning"] = WEIGHT_POSITIONING

        # Late game showdown -> survival matters more
        if game_state.players_alive <= 3:
            self._dynamic_weights["survival"] *= 1.3

        # Time running out -> objective matters more
        if game_state.time_remaining < 30:
            self._dynamic_weights["objective"] *= 1.5
