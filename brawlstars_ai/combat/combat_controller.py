"""Combat controller - orchestrates aiming, target selection, and fire control."""

from __future__ import annotations
from dataclasses import dataclass
from typing import Optional

from brawlstars_ai.core.vector2 import Vector2
from brawlstars_ai.core.config import BotConfig, BrawlerStats, BrawlerRole, BRAWLER_DATABASE
from brawlstars_ai.game_state.entities import BrawlerEntity, CollectibleEntity
from brawlstars_ai.game_state.game_state import GameState
from brawlstars_ai.game_state.map_analyzer import MapAnalyzer
from brawlstars_ai.combat.aim_system import AimSystem, AimResult
from brawlstars_ai.combat.target_selector import TargetSelector


@dataclass
class CombatAction:
    """Output action from combat system."""
    should_attack: bool = False
    should_super: bool = False
    aim_direction: Vector2 = None
    aim_point: Vector2 = None
    target_entity: Optional[BrawlerEntity] = None
    confidence: float = 0.0
    reason: str = ""

    def __post_init__(self):
        if self.aim_direction is None:
            self.aim_direction = Vector2(1, 0)
        if self.aim_point is None:
            self.aim_point = Vector2.zero()

    @staticmethod
    def no_action() -> CombatAction:
        return CombatAction(reason="no_action")


class CombatController:
    """Main combat system - decides when and where to shoot.

    Responsibilities:
    - Select best target
    - Calculate aim with prediction
    - Manage ammo economy (don't waste shots)
    - Decide when to use super
    - Support special actions (bush checking, box breaking)
    """

    def __init__(self, config: BotConfig, map_analyzer: MapAnalyzer):
        self.config = config
        self.map_analyzer = map_analyzer
        self.aim_system = AimSystem(config, map_analyzer)
        self.target_selector = TargetSelector(config, map_analyzer)

        self._our_stats: Optional[BrawlerStats] = None
        self._our_role: BrawlerRole = BrawlerRole.SHARPSHOOTER
        self._last_attack_time: float = 0.0
        self._burst_count: int = 0

    def initialize(self, brawler_name: str):
        """Initialize with our brawler's stats."""
        self._our_stats = BRAWLER_DATABASE.get(brawler_name.lower())
        if self._our_stats:
            self._our_role = self._our_stats.role

    def update(self, game_state: GameState,
               force_target: Optional[BrawlerEntity] = None,
               force_aim_point: Optional[Vector2] = None) -> CombatAction:
        """Calculate combat action for this tick.

        Args:
            game_state: Current state
            force_target: Override target selection (e.g., from strategy)
            force_aim_point: Force aim at specific point (e.g., bush check)

        Returns:
            CombatAction with shoot/super decision and aim direction
        """
        if not game_state.self_entity or not self._our_stats:
            return CombatAction.no_action()

        self_entity = game_state.self_entity

        # Check if we can even attack
        if not self_entity.has_ammo:
            return CombatAction(reason="no_ammo")

        # Force aim point (bush check, box, etc.)
        if force_aim_point:
            return self._aim_at_point(game_state, force_aim_point)

        # Select target
        target = force_target or self.target_selector.select_target(
            game_state, self._our_role
        )

        if not target:
            # No target - check for boxes to break
            box_action = self._try_break_box(game_state)
            if box_action:
                return box_action
            return CombatAction.no_action()

        # Calculate aim
        aim_result = self.aim_system.calculate_aim(
            game_state, target, self._our_stats
        )

        # Decide: attack, super, or hold
        action = self._make_fire_decision(game_state, target, aim_result)
        return action

    def should_use_super(self, game_state: GameState,
                         target: Optional[BrawlerEntity] = None) -> Optional[CombatAction]:
        """Evaluate whether to use super ability."""
        if not game_state.self_entity or not game_state.self_entity.has_super:
            return None

        self_entity = game_state.self_entity
        self_pos = self_entity.position

        if not self._our_stats:
            return None

        # Different super logic by role
        if self._our_role == BrawlerRole.TANK:
            return self._tank_super_logic(game_state, target)
        elif self._our_role == BrawlerRole.SHARPSHOOTER:
            return self._sharpshooter_super_logic(game_state, target)
        elif self._our_role == BrawlerRole.SUPPORT:
            return self._support_super_logic(game_state)
        elif self._our_role == BrawlerRole.THROWER:
            return self._thrower_super_logic(game_state, target)
        elif self._our_role == BrawlerRole.ASSASSIN:
            return self._assassin_super_logic(game_state, target)
        else:
            # Generic: use on high-value targets
            if target and target.health_fraction < 0.5:
                aim_dir = (target.position - self_pos).normalized
                return CombatAction(
                    should_super=True,
                    aim_direction=aim_dir,
                    aim_point=target.position,
                    target_entity=target,
                    confidence=0.7,
                    reason="super_finish"
                )
        return None

    def _make_fire_decision(self, game_state: GameState,
                            target: BrawlerEntity,
                            aim: AimResult) -> CombatAction:
        """Decide whether to fire based on aim quality and ammo."""
        self_entity = game_state.self_entity

        # Check super first
        super_action = self.should_use_super(game_state, target)
        if super_action:
            return super_action

        # Ammo economy - don't waste last ammo on low confidence shots
        if self_entity.ammo < 1.5 and aim.confidence < 0.5:
            return CombatAction(
                aim_direction=aim.aim_direction,
                target_entity=target,
                reason="conserving_ammo"
            )

        # High confidence - always shoot
        if aim.should_shoot and aim.confidence > 0.6:
            return CombatAction(
                should_attack=True,
                aim_direction=aim.aim_direction,
                aim_point=aim.aim_point,
                target_entity=target,
                confidence=aim.confidence,
                reason="high_confidence_shot"
            )

        # Medium confidence - shoot if we have ammo to spare
        if aim.should_shoot and aim.confidence > 0.35 and self_entity.ammo >= 2.0:
            return CombatAction(
                should_attack=True,
                aim_direction=aim.aim_direction,
                aim_point=aim.aim_point,
                target_entity=target,
                confidence=aim.confidence,
                reason="medium_confidence_shot"
            )

        # Low confidence - hold fire
        return CombatAction(
            aim_direction=aim.aim_direction,
            target_entity=target,
            confidence=aim.confidence,
            reason="holding_fire_low_confidence"
        )

    def _aim_at_point(self, game_state: GameState,
                      point: Vector2) -> CombatAction:
        """Aim at a specific point (forced)."""
        self_pos = game_state.self_entity.position
        direction = (point - self_pos).normalized
        distance = self_pos.distance_to(point)

        should_shoot = distance <= self._our_stats.attack_range if self._our_stats else True

        return CombatAction(
            should_attack=should_shoot,
            aim_direction=direction,
            aim_point=point,
            confidence=0.8,
            reason="forced_aim_point"
        )

    def _try_break_box(self, game_state: GameState) -> Optional[CombatAction]:
        """Try to attack a nearby box."""
        box = game_state.get_nearest_box()
        if not box:
            return None

        self_pos = game_state.self_entity.position
        distance = self_pos.distance_to(box.position)

        if distance > (self._our_stats.attack_range if self._our_stats else 7.0):
            return None

        # Check LoS
        if not self.map_analyzer.has_line_of_sight(self_pos, box.position):
            return None

        aim = self.aim_system.calculate_box_aim(self_pos, box.position)
        return CombatAction(
            should_attack=True,
            aim_direction=aim.aim_direction,
            aim_point=box.position,
            confidence=1.0,
            reason="breaking_box"
        )

    # --- Super ability logic by role ---

    def _tank_super_logic(self, game_state: GameState,
                          target: Optional[BrawlerEntity]) -> Optional[CombatAction]:
        """Tanks use super to close distance or escape."""
        self_pos = game_state.self_entity.position

        # Use to engage if target is far
        if target:
            distance = self_pos.distance_to(target.position)
            if distance > 5.0 and target.health_fraction < 0.6:
                aim_dir = (target.position - self_pos).normalized
                return CombatAction(
                    should_super=True,
                    aim_direction=aim_dir,
                    aim_point=target.position,
                    target_entity=target,
                    confidence=0.8,
                    reason="tank_super_engage"
                )

        # Use to escape at low health
        if game_state.self_entity.is_critical_health:
            enemies = game_state.all_enemies_visible
            if enemies:
                away_dir = Vector2.zero()
                for e in enemies:
                    away_dir = away_dir + (self_pos - e.position).normalized
                away_dir = away_dir.normalized
                escape_point = self_pos + away_dir * 8.0
                return CombatAction(
                    should_super=True,
                    aim_direction=away_dir,
                    aim_point=escape_point,
                    confidence=0.9,
                    reason="tank_super_escape"
                )
        return None

    def _sharpshooter_super_logic(self, game_state: GameState,
                                  target: Optional[BrawlerEntity]) -> Optional[CombatAction]:
        """Sharpshooters save super for high-value multi-hit or finish."""
        if not target:
            return None

        self_pos = game_state.self_entity.position

        # Use to finish a kill
        if target.health_fraction < 0.3:
            aim_dir = (target.position - self_pos).normalized
            return CombatAction(
                should_super=True,
                aim_direction=aim_dir,
                aim_point=target.position,
                target_entity=target,
                confidence=0.85,
                reason="sharpshooter_super_finish"
            )

        # Use if multiple enemies are lined up
        enemies_in_line = self._count_enemies_in_line(game_state, target.position)
        if enemies_in_line >= 2:
            aim_dir = (target.position - self_pos).normalized
            return CombatAction(
                should_super=True,
                aim_direction=aim_dir,
                aim_point=target.position,
                confidence=0.8,
                reason="sharpshooter_super_multi"
            )

        return None

    def _support_super_logic(self, game_state: GameState) -> Optional[CombatAction]:
        """Support supers typically heal allies."""
        allies = game_state.all_allies
        self_entity = game_state.self_entity
        self_pos = self_entity.position

        # Heal lowest health ally (or self)
        heal_target_pos = self_pos
        lowest_health = self_entity.health_fraction

        for ally in allies:
            if ally.health_fraction < lowest_health:
                lowest_health = ally.health_fraction
                heal_target_pos = ally.position

        # Use if any ally (or self) below 40% health
        if lowest_health < 0.4:
            aim_dir = (heal_target_pos - self_pos).normalized
            return CombatAction(
                should_super=True,
                aim_direction=aim_dir,
                aim_point=heal_target_pos,
                confidence=0.9,
                reason="support_super_heal"
            )
        return None

    def _thrower_super_logic(self, game_state: GameState,
                             target: Optional[BrawlerEntity]) -> Optional[CombatAction]:
        """Throwers use super for area denial or grouped enemies."""
        if not target:
            return None

        self_pos = game_state.self_entity.position

        # Use on grouped enemies
        enemies_near_target = game_state.count_enemies_near(target.position, 3.0)
        if enemies_near_target >= 2:
            aim_dir = (target.position - self_pos).normalized
            return CombatAction(
                should_super=True,
                aim_direction=aim_dir,
                aim_point=target.position,
                confidence=0.85,
                reason="thrower_super_area"
            )
        return None

    def _assassin_super_logic(self, game_state: GameState,
                              target: Optional[BrawlerEntity]) -> Optional[CombatAction]:
        """Assassins use super to gap-close or escape."""
        if not target:
            return None

        self_pos = game_state.self_entity.position
        distance = self_pos.distance_to(target.position)

        # Gap close to finish a low-health target
        if target.health_fraction < 0.5 and distance > 3.0:
            aim_dir = (target.position - self_pos).normalized
            return CombatAction(
                should_super=True,
                aim_direction=aim_dir,
                aim_point=target.position,
                target_entity=target,
                confidence=0.8,
                reason="assassin_super_engage"
            )
        return None

    def _count_enemies_in_line(self, game_state: GameState,
                               target_pos: Vector2) -> int:
        """Count enemies roughly in a line from self to target."""
        self_pos = game_state.self_entity.position
        direction = (target_pos - self_pos).normalized
        count = 0

        for enemy in game_state.all_enemies_visible:
            # Project enemy position onto our aim line
            to_enemy = enemy.position - self_pos
            projection = to_enemy.dot(direction)
            if projection < 0:
                continue
            # Distance from line
            perp_dist = abs(to_enemy.cross(direction))
            if perp_dist < 1.5:  # within ~1.5 tiles of the line
                count += 1
        return count
