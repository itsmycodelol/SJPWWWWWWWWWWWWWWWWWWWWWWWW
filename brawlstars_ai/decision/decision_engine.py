"""Decision engine - combines behavior trees with utility AI for action selection."""

from __future__ import annotations
from typing import Optional

from brawlstars_ai.core.vector2 import Vector2
from brawlstars_ai.core.config import BotConfig, BrawlerRole
from brawlstars_ai.game_state.game_state import GameState
from brawlstars_ai.game_state.entities import BrawlerEntity, BrawlerState
from brawlstars_ai.game_state.threat_analyzer import ThreatAnalyzer
from brawlstars_ai.decision.behavior_nodes import (
    BotAction, BotActionType, BehaviorNode, SelectorNode,
    SequenceNode, ConditionNode, ActionNode, NodeStatus
)
from brawlstars_ai.decision.utility_scorer import UtilityScorer


class DecisionEngine:
    """Main decision-making system that combines behavior trees and utility AI.

    Architecture:
    - Behavior tree handles reactive/priority decisions (survive, dodge)
    - Utility AI handles strategic choices (attack vs collect vs reposition)
    - Strategy layer provides high-level goals per game mode

    The engine evaluates in priority order:
    1. Emergency responses (critical health, immediate threats)
    2. Strategy-layer overrides (game-mode specific priorities)
    3. Utility-scored action selection
    """

    def __init__(self, config: BotConfig):
        self.config = config
        self.utility_scorer = UtilityScorer(config)
        self._behavior_tree: Optional[BehaviorNode] = None
        self._current_action: BotAction = BotAction.idle()
        self._action_timer: float = 0.0
        self._min_action_duration: float = 0.3  # don't switch actions too fast
        self._role: BrawlerRole = BrawlerRole.SHARPSHOOTER

        # Build the behavior tree
        self._build_behavior_tree()

    def set_role(self, role: BrawlerRole):
        """Set brawler role for decision context."""
        self._role = role

    def decide(self, game_state: GameState,
               threat_analyzer: ThreatAnalyzer,
               strategy_action: Optional[BotAction] = None) -> BotAction:
        """Make a decision for this tick.

        Args:
            game_state: Current game state
            threat_analyzer: Current threat analysis
            strategy_action: Suggested action from strategy layer

        Returns:
            The chosen BotAction
        """
        if not game_state.self_entity:
            return BotAction.idle()

        # 1. Emergency behavior tree (high priority reactive decisions)
        emergency = self._check_emergencies(game_state, threat_analyzer)
        if emergency:
            self._current_action = emergency
            return emergency

        # 2. Strategy layer override (if high priority)
        if strategy_action and strategy_action.priority > 0.8:
            self._current_action = strategy_action
            return strategy_action

        # 3. Generate candidate actions
        candidates = self._generate_candidates(game_state, threat_analyzer)

        # Include strategy suggestion as candidate
        if strategy_action:
            candidates.append(strategy_action)

        # 4. Score with utility AI
        scored = self.utility_scorer.score_actions(
            game_state, candidates, threat_analyzer, self._role
        )

        if not scored:
            return BotAction.idle()

        best = scored[0]

        # Action persistence - don't switch for marginal gains
        if (self._current_action.action_type != BotActionType.IDLE and
                self._action_timer < self._min_action_duration):
            self._action_timer += 1.0 / 20.0
            # Unless new action is significantly better (emergency threshold)
            if best.score < 0.8 or best.action.priority < 0.7:
                return self._current_action

        # Update action
        self._current_action = best.action
        self._action_timer = 0.0
        return best.action

    def _check_emergencies(self, game_state: GameState,
                           threat_analyzer: ThreatAnalyzer) -> Optional[BotAction]:
        """Check for emergency situations that override normal decisions."""
        self_entity = game_state.self_entity
        if not self_entity:
            return None

        # Emergency: Critical health + in danger -> RETREAT
        if (self_entity.is_critical_health and threat_analyzer.is_dangerous):
            safe_dir = threat_analyzer.get_safe_direction(self_entity)
            if safe_dir:
                retreat_pos = self_entity.position + safe_dir * 6.0
                return BotAction(
                    action_type=BotActionType.RETREAT,
                    target_position=retreat_pos,
                    priority=1.0,
                    reason="emergency_critical_health"
                )

        # Emergency: About to be hit by projectile -> prioritized at movement level
        # (handled by dodge system, not here)

        # Emergency: Poison closing in (showdown)
        if not game_state.is_in_safe_zone(self_entity.position):
            if game_state.poison_zone:
                center = game_state.poison_zone.center
                direction = (center - self_entity.position).normalized
                safe_pos = self_entity.position + direction * 5.0
                return BotAction(
                    action_type=BotActionType.MOVE_TO,
                    target_position=safe_pos,
                    priority=0.95,
                    reason="escape_poison"
                )

        return None

    def _generate_candidates(self, game_state: GameState,
                             threat_analyzer: ThreatAnalyzer) -> list[BotAction]:
        """Generate all possible actions for utility scoring."""
        candidates = []
        self_entity = game_state.self_entity
        if not self_entity:
            return [BotAction.idle()]

        self_pos = self_entity.position

        # Always: IDLE/HOLD POSITION
        candidates.append(BotAction(
            BotActionType.HOLD_POSITION,
            target_position=self_pos,
            priority=0.3,
            reason="hold"
        ))

        # ATTACK - if enemies visible and have ammo
        enemies = game_state.all_enemies_visible
        if enemies and self_entity.has_ammo:
            nearest = game_state.get_nearest_enemy()
            if nearest:
                candidates.append(BotAction(
                    BotActionType.ATTACK,
                    target_position=nearest.position,
                    target_entity_id=nearest.entity_id,
                    priority=0.6,
                    reason=f"attack_{nearest.name}"
                ))

        # CHASE - pursue enemy that's fleeing or low health
        for enemy in enemies:
            if enemy.is_low_health:
                candidates.append(BotAction(
                    BotActionType.CHASE,
                    target_position=enemy.position,
                    target_entity_id=enemy.entity_id,
                    priority=0.65,
                    reason=f"chase_low_hp_{enemy.name}"
                ))
                break

        # RETREAT - if health low or high danger
        if self_entity.is_low_health or threat_analyzer.is_dangerous:
            safe_dir = threat_analyzer.get_safe_direction(self_entity)
            retreat_pos = self_pos
            if safe_dir:
                retreat_pos = self_pos + safe_dir * 5.0
            candidates.append(BotAction(
                BotActionType.RETREAT,
                target_position=retreat_pos,
                priority=0.7 if self_entity.is_low_health else 0.5,
                reason="retreat_danger"
            ))

        # COLLECT - if power cubes/gems nearby
        collectible = game_state.get_nearest_collectible()
        if collectible:
            dist = self_pos.distance_to(collectible.position)
            priority = 0.5 if dist < 5.0 else 0.3
            candidates.append(BotAction(
                BotActionType.COLLECT,
                target_position=collectible.position,
                priority=priority,
                reason="collect_item"
            ))

        # BREAK BOX - if boxes nearby
        box = game_state.get_nearest_box()
        if box:
            dist = self_pos.distance_to(box.position)
            if dist < self_entity.attack_range + 2.0:
                candidates.append(BotAction(
                    BotActionType.BREAK_BOX,
                    target_position=box.position,
                    priority=0.45,
                    reason="break_box"
                ))

        # BUSH CHECK - suspicious bushes
        candidates.append(BotAction(
            BotActionType.BUSH_CHECK,
            priority=0.2,
            reason="bush_check"
        ))

        # FLANK - if we're assassin and enemy is focused elsewhere
        if self._role == BrawlerRole.ASSASSIN and enemies:
            for enemy in enemies:
                # Check if enemy is facing away
                to_us = (self_pos - enemy.position).normalized
                facing_away = enemy.facing_direction.dot(to_us) < -0.3
                if facing_away and not self_entity.is_low_health:
                    candidates.append(BotAction(
                        BotActionType.FLANK,
                        target_position=enemy.position,
                        target_entity_id=enemy.entity_id,
                        priority=0.7,
                        reason=f"flank_{enemy.name}"
                    ))
                    break

        # USE SUPER - if charged
        if self_entity.has_super:
            if enemies:
                nearest = game_state.get_nearest_enemy()
                candidates.append(BotAction(
                    BotActionType.USE_SUPER,
                    target_position=nearest.position if nearest else self_pos,
                    target_entity_id=nearest.entity_id if nearest else None,
                    priority=0.55,
                    reason="use_super"
                ))

        return candidates

    def _build_behavior_tree(self):
        """Build reactive behavior tree for emergency decisions."""
        # Emergency survival
        self._behavior_tree = SelectorNode([
            # Critical health escape
            SequenceNode([
                ConditionNode(
                    lambda gs, ctx: (gs.self_entity is not None and
                                     gs.self_entity.is_critical_health),
                    "is_critical"
                ),
                ActionNode(
                    lambda gs, ctx: BotAction(BotActionType.RETREAT, priority=1.0,
                                              reason="bt_critical_retreat"),
                    "retreat"
                )
            ], "critical_escape"),
            # Poison escape
            SequenceNode([
                ConditionNode(
                    lambda gs, ctx: not gs.is_in_safe_zone(
                        gs.self_entity.position) if gs.self_entity else False,
                    "in_poison"
                ),
                ActionNode(
                    lambda gs, ctx: BotAction(BotActionType.MOVE_TO, priority=0.95,
                                              reason="bt_escape_poison"),
                    "move_safe"
                )
            ], "poison_escape"),
        ], "emergency_selector")
