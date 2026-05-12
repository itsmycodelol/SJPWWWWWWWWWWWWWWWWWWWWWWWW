"""Adaptation engine - modifies bot behavior based on opponent models.

Adjusts:
- Aim prediction based on detected movement patterns
- Dodge behavior based on opponent attack patterns
- Engagement decisions based on opponent play style
- Positioning based on opponent preferences
"""

from __future__ import annotations
from dataclasses import dataclass
from typing import Optional

from brawlstars_ai.core.vector2 import Vector2
from brawlstars_ai.core.config import BotConfig
from brawlstars_ai.game_state.game_state import GameState
from brawlstars_ai.game_state.entities import BrawlerEntity
from brawlstars_ai.game_state.threat_analyzer import ThreatAnalyzer
from brawlstars_ai.adaptation.opponent_model import (
    OpponentModel, OpponentProfile, PlayStyle, MovementPattern
)


@dataclass
class AdaptedParameters:
    """Parameters adjusted based on opponent modeling."""
    # Aim adjustments
    aim_lead_multiplier: float = 1.0  # modify prediction amount
    aim_offset: Vector2 = None  # bias aim prediction
    predicted_dodge_direction: Optional[Vector2] = None

    # Engagement adjustments
    safe_distance_modifier: float = 1.0  # multiply safe distance
    aggression_modifier: float = 1.0  # modify our aggression
    engagement_confidence: float = 0.5  # how confident to engage

    # Dodge adjustments
    dodge_preemptive: bool = False  # dodge before shot arrives
    dodge_timing_offset: float = 0.0  # adjust dodge timing
    expected_attack_direction: Optional[Vector2] = None

    # Strategic adjustments
    bush_check_priority: float = 0.5  # how much to check bushes
    counter_strategy: str = "default"  # what counter to use

    def __post_init__(self):
        if self.aim_offset is None:
            self.aim_offset = Vector2.zero()


class AdaptationEngine:
    """Adapts bot behavior in real-time based on opponent modeling.

    Flow:
    1. OpponentModel tracks raw behavior
    2. AdaptationEngine generates parameter adjustments
    3. Bot systems use adjusted parameters
    """

    def __init__(self, config: BotConfig):
        self.config = config
        self.opponent_model = OpponentModel(config)
        self._adaptation_rate = config.adaptation_rate
        self._adapted_params: dict[int, AdaptedParameters] = {}
        self._global_adaptation = AdaptedParameters()
        self._analysis_interval: float = 2.0  # re-analyze every N seconds
        self._last_analysis_time: float = 0.0

    def update(self, game_state: GameState, threat_analyzer: ThreatAnalyzer):
        """Update opponent models and adaptation parameters."""
        if not game_state.self_entity:
            return

        # Update opponent observations
        self.opponent_model.update(
            game_state.all_enemies_visible,
            game_state.elapsed_time
        )

        # Periodically run full analysis
        if game_state.elapsed_time - self._last_analysis_time > self._analysis_interval:
            self.opponent_model.analyze_all()
            self._update_adaptations(game_state)
            self._last_analysis_time = game_state.elapsed_time

        # Record specific events based on state changes
        self._detect_and_record_events(game_state)

    def get_adaptation(self, entity_id: int) -> AdaptedParameters:
        """Get adapted parameters for a specific opponent."""
        return self._adapted_params.get(entity_id, AdaptedParameters())

    def get_global_adaptation(self) -> AdaptedParameters:
        """Get overall adaptation parameters (combines all opponent data)."""
        return self._global_adaptation

    def get_aim_adjustment(self, target: BrawlerEntity) -> tuple[float, Vector2]:
        """Get aim lead multiplier and offset for a target.

        Returns:
            (lead_multiplier, aim_offset) to adjust aim prediction
        """
        profile = self.opponent_model.get_profile(target.entity_id)
        if not profile or profile.style_confidence < 0.2:
            return (1.0, Vector2.zero())

        lead_mult = 1.0
        offset = Vector2.zero()

        # Adjust based on movement pattern
        if profile.movement_pattern == MovementPattern.ZIGZAG:
            # Reduce lead - they'll change direction
            lead_mult = 0.6
            # Aim at center of their zigzag
            predicted_dodge = self.opponent_model.predict_dodge_direction(target.entity_id)
            if predicted_dodge:
                # Aim where they DON'T usually dodge
                offset = -predicted_dodge * 0.5

        elif profile.movement_pattern == MovementPattern.LINEAR:
            # Full lead shot - they're predictable
            lead_mult = 1.2

        elif profile.movement_pattern == MovementPattern.STATIONARY:
            # No lead needed
            lead_mult = 0.3

        elif profile.movement_pattern == MovementPattern.ERRATIC:
            # Aim center mass, minimal lead
            lead_mult = 0.4

        elif profile.movement_pattern == MovementPattern.CIRCULAR:
            # Moderate lead with slight curve prediction
            lead_mult = 0.9
            predicted_vel = self.opponent_model.predict_next_move(target.entity_id)
            if predicted_vel:
                offset = predicted_vel * 0.2

        return (lead_mult, offset)

    def get_dodge_recommendation(self, attacker_id: int) -> Optional[Vector2]:
        """Get recommended dodge direction based on attacker's habits."""
        profile = self.opponent_model.get_profile(attacker_id)
        if not profile:
            return None

        # If we know their attack patterns, dodge perpendicular to their preferred angle
        if profile.attack_patterns:
            common_attack_dir = profile.attack_patterns[0]
            # Dodge perpendicular to their most common attack
            dodge = common_attack_dir.perpendicular()
            return dodge

        return None

    def get_engagement_recommendation(self, target: BrawlerEntity,
                                      game_state: GameState) -> dict:
        """Get engagement advice based on opponent profile.

        Returns dict with:
            - should_engage: bool
            - optimal_range: float
            - approach_angle: Optional[Vector2]
            - counter_tip: str
        """
        profile = self.opponent_model.get_profile(target.entity_id)
        if not profile:
            return {
                "should_engage": True,
                "optimal_range": 5.0,
                "approach_angle": None,
                "counter_tip": "unknown_opponent"
            }

        result = {
            "should_engage": True,
            "optimal_range": 5.0,
            "approach_angle": None,
            "counter_tip": ""
        }

        # Counter based on play style
        if profile.play_style == PlayStyle.AGGRESSIVE:
            # Counter: stay at range, kite them
            result["optimal_range"] = max(6.0, target.attack_range * 1.1)
            result["counter_tip"] = "kite_aggressive"
            result["should_engage"] = True  # They'll come to us

        elif profile.play_style == PlayStyle.DEFENSIVE:
            # Counter: push them or ignore for objectives
            result["optimal_range"] = target.attack_range * 0.8
            result["counter_tip"] = "push_defensive"

        elif profile.play_style == PlayStyle.BUSH_CAMPER:
            # Counter: check bushes aggressively, don't walk into ambush
            result["optimal_range"] = 6.0
            result["counter_tip"] = "check_bushes"
            result["should_engage"] = game_state.self_entity.health_fraction > 0.6

        elif profile.play_style == PlayStyle.SNIPER:
            # Counter: use cover, close distance quickly
            result["optimal_range"] = 3.0  # get inside their range
            result["counter_tip"] = "rush_sniper"
            # Approach from flanking angle
            if game_state.self_entity:
                to_target = (target.position - game_state.self_entity.position).normalized
                result["approach_angle"] = to_target.rotate(1.0)  # flank

        elif profile.play_style == PlayStyle.RUSHER:
            # Counter: maintain distance, punish approach
            result["optimal_range"] = 7.0
            result["counter_tip"] = "punish_rush"

        elif profile.play_style == PlayStyle.JUKER:
            # Counter: use spread attacks, predict less
            result["optimal_range"] = 4.0  # closer = easier to hit
            result["counter_tip"] = "close_range_juker"

        elif profile.play_style == PlayStyle.PASSIVE:
            # They won't fight - ignore and focus objectives
            result["should_engage"] = False
            result["counter_tip"] = "ignore_passive"

        return result

    def should_check_bushes(self) -> float:
        """How aggressively should we check bushes (0-1)?"""
        # Higher if any opponent is a bush camper
        max_bush_affinity = 0.0
        for profile in self.opponent_model._profiles.values():
            max_bush_affinity = max(max_bush_affinity, profile.bush_affinity)

        return min(1.0, 0.3 + max_bush_affinity * 0.7)

    # --- Internal ---

    def _update_adaptations(self, game_state: GameState):
        """Recalculate adaptation parameters for all opponents."""
        for entity_id, profile in self.opponent_model._profiles.items():
            params = AdaptedParameters()

            # Aim adaptations
            if profile.movement_pattern == MovementPattern.ZIGZAG:
                params.aim_lead_multiplier = 0.6
            elif profile.movement_pattern == MovementPattern.LINEAR:
                params.aim_lead_multiplier = 1.2
            elif profile.movement_pattern == MovementPattern.STATIONARY:
                params.aim_lead_multiplier = 0.2
            elif profile.movement_pattern == MovementPattern.ERRATIC:
                params.aim_lead_multiplier = 0.4

            # Dodge adaptations
            if profile.attack_frequency > 2.0:
                params.dodge_preemptive = True
                params.dodge_timing_offset = -0.1  # dodge earlier

            if profile.attack_patterns:
                params.expected_attack_direction = profile.attack_patterns[0]

            # Engagement adaptations
            if profile.play_style == PlayStyle.AGGRESSIVE:
                params.safe_distance_modifier = 1.3  # keep more distance
                params.aggression_modifier = 0.7  # be more cautious
            elif profile.play_style == PlayStyle.DEFENSIVE:
                params.safe_distance_modifier = 0.8
                params.aggression_modifier = 1.2
            elif profile.play_style == PlayStyle.BUSH_CAMPER:
                params.bush_check_priority = 0.9

            # Confidence in engagement
            if profile.style_confidence > 0.5:
                if profile.aggression_level < 0.3:
                    params.engagement_confidence = 0.8  # safe to fight passive
                elif profile.aggression_level > 0.7:
                    params.engagement_confidence = 0.5  # careful with aggro

            params.counter_strategy = self._get_counter_strategy(profile)
            self._adapted_params[entity_id] = params

        # Update global adaptation (average of all)
        self._update_global_adaptation()

    def _update_global_adaptation(self):
        """Calculate global adaptation from all opponent data."""
        if not self._adapted_params:
            self._global_adaptation = AdaptedParameters()
            return

        params = list(self._adapted_params.values())
        n = len(params)

        self._global_adaptation = AdaptedParameters(
            aim_lead_multiplier=sum(p.aim_lead_multiplier for p in params) / n,
            safe_distance_modifier=sum(p.safe_distance_modifier for p in params) / n,
            aggression_modifier=sum(p.aggression_modifier for p in params) / n,
            engagement_confidence=sum(p.engagement_confidence for p in params) / n,
            bush_check_priority=max(p.bush_check_priority for p in params),
        )

    def _get_counter_strategy(self, profile: OpponentProfile) -> str:
        """Determine counter-strategy for opponent."""
        style = profile.play_style

        counters = {
            PlayStyle.AGGRESSIVE: "kite_and_punish",
            PlayStyle.DEFENSIVE: "pressure_or_ignore",
            PlayStyle.BUSH_CAMPER: "bush_check_flank",
            PlayStyle.SNIPER: "cover_rush",
            PlayStyle.RUSHER: "wall_kite_burst",
            PlayStyle.JUKER: "close_spread",
            PlayStyle.PASSIVE: "objective_focus",
            PlayStyle.BALANCED: "mirror_adaptive",
        }
        return counters.get(style, "default")

    def _detect_and_record_events(self, game_state: GameState):
        """Detect behavior events from state changes."""
        for enemy in game_state.all_enemies_visible:
            profile = self.opponent_model.get_profile(enemy.entity_id)
            if not profile:
                continue

            # Detect retreat (moving away from us at low health)
            if game_state.self_entity and enemy.is_low_health:
                to_us = (game_state.self_entity.position - enemy.position).normalized
                if enemy.velocity.magnitude > 0.5:
                    moving_away = enemy.velocity.normalized.dot(to_us) < -0.5
                    if moving_away:
                        self.opponent_model.record_event(
                            enemy.entity_id, "retreat", enemy.position,
                            direction=enemy.velocity.normalized,
                            timestamp=game_state.elapsed_time
                        )

            # Detect advance (moving toward us aggressively)
            if game_state.self_entity:
                to_us = (game_state.self_entity.position - enemy.position).normalized
                if enemy.velocity.magnitude > 1.0:
                    moving_toward = enemy.velocity.normalized.dot(to_us) > 0.7
                    if moving_toward:
                        self.opponent_model.record_event(
                            enemy.entity_id, "advance", enemy.position,
                            direction=enemy.velocity.normalized,
                            timestamp=game_state.elapsed_time
                        )

            # Detect bush usage
            if enemy.is_in_bush:
                self.opponent_model.record_event(
                    enemy.entity_id, "bush_enter", enemy.position,
                    timestamp=game_state.elapsed_time
                )
