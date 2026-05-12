"""Solo Showdown strategy - survive, collect cubes, dominate.

Phases:
1. EARLY GAME (0-30s): Collect power cubes aggressively from boxes
2. MID GAME (30-90s): Selective engagements, position for zone
3. LATE GAME (90s+): Survival priority, pick off weakened enemies
4. FINAL (3 players left): Maximum aggression or camping based on power level
"""

from __future__ import annotations
from enum import Enum
from typing import Optional

from brawlstars_ai.core.vector2 import Vector2
from brawlstars_ai.core.config import BotConfig
from brawlstars_ai.core.constants import (
    SAFE_DISTANCE_TILES, BUSH_CHECK_RADIUS, POISON_INITIAL_DELAY
)
from brawlstars_ai.game_state.game_state import GameState
from brawlstars_ai.game_state.entities import BrawlerEntity, CollectibleType
from brawlstars_ai.game_state.threat_analyzer import ThreatAnalyzer
from brawlstars_ai.decision.behavior_nodes import BotAction, BotActionType
from brawlstars_ai.strategies.base_strategy import BaseStrategy


class ShowdownPhase(Enum):
    EARLY = "early"       # Box collection
    MID = "mid"           # Selective fights
    LATE = "late"         # Survival focus
    FINAL = "final"       # Endgame


class SoloShowdownStrategy(BaseStrategy):
    """Complete Solo Showdown strategy with phase-based decision making.

    Key behaviors:
    - Early game: Rush boxes, collect cubes, avoid fights unless favorable
    - Mid game: Position near center, take favorable 1v1s, avoid 3rd-party
    - Late game: Stay alive, pick off weak players, manage zone
    - Final: Win condition based on power advantage or positioning
    """

    def __init__(self, config: BotConfig):
        super().__init__(config)
        self._phase: ShowdownPhase = ShowdownPhase.EARLY
        self._target_box: Optional[Vector2] = None
        self._camping_position: Optional[Vector2] = None
        self._last_engagement_time: float = 0.0
        self._kills: int = 0
        self._engagement_cooldown: float = 3.0  # seconds between fights
        self._bush_camp_timer: float = 0.0
        self._power_level_threshold: int = 3  # cubes needed to fight confidently

    def update(self, game_state: GameState,
               threat_analyzer: ThreatAnalyzer) -> Optional[BotAction]:
        """Update showdown strategy."""
        if not game_state.self_entity:
            return None

        # Update phase
        self._update_phase(game_state)

        # Phase-specific strategy
        if self._phase == ShowdownPhase.EARLY:
            return self._early_game_strategy(game_state, threat_analyzer)
        elif self._phase == ShowdownPhase.MID:
            return self._mid_game_strategy(game_state, threat_analyzer)
        elif self._phase == ShowdownPhase.LATE:
            return self._late_game_strategy(game_state, threat_analyzer)
        else:  # FINAL
            return self._final_strategy(game_state, threat_analyzer)

    def get_objective_position(self, game_state: GameState) -> Optional[Vector2]:
        """Get current objective - box, cube, or safe position."""
        if not game_state.self_entity:
            return None

        if self._phase == ShowdownPhase.EARLY:
            # Objective: nearest box
            box = game_state.get_nearest_box()
            if box:
                return box.position
            collectible = game_state.get_nearest_collectible()
            if collectible:
                return collectible.position

        elif self._phase == ShowdownPhase.MID:
            # Objective: center area (for zone control)
            if game_state.poison_zone:
                return game_state.poison_zone.center
            return Vector2(game_state.map_width / 2, game_state.map_height / 2)

        elif self._phase in (ShowdownPhase.LATE, ShowdownPhase.FINAL):
            # Objective: safe zone center
            if game_state.poison_zone and game_state.poison_zone.is_active:
                return game_state.poison_zone.center
            return Vector2(game_state.map_width / 2, game_state.map_height / 2)

        return None

    def get_phase(self) -> str:
        return self._phase.value

    def reset(self):
        self._phase = ShowdownPhase.EARLY
        self._target_box = None
        self._camping_position = None
        self._kills = 0

    # --- Phase transitions ---

    def _update_phase(self, game_state: GameState):
        """Determine current game phase."""
        elapsed = game_state.elapsed_time
        alive = game_state.players_alive

        if alive <= 3:
            self._phase = ShowdownPhase.FINAL
        elif elapsed > 90 or alive <= 5:
            self._phase = ShowdownPhase.LATE
        elif elapsed > 30 or not game_state.breakable_boxes:
            self._phase = ShowdownPhase.MID
        else:
            self._phase = ShowdownPhase.EARLY

    # --- Phase strategies ---

    def _early_game_strategy(self, game_state: GameState,
                             threat_analyzer: ThreatAnalyzer) -> Optional[BotAction]:
        """Early game: Collect boxes and cubes aggressively."""
        self_entity = game_state.self_entity
        self_pos = self_entity.position

        # Priority 1: Pick up nearby loose cubes
        collectible = game_state.get_nearest_collectible()
        if collectible:
            dist = self_pos.distance_to(collectible.position)
            if dist < 4.0:
                return BotAction(
                    action_type=BotActionType.COLLECT,
                    target_position=collectible.position,
                    priority=0.85,
                    reason="early_collect_cube"
                )

        # Priority 2: Break boxes
        box = game_state.get_nearest_box()
        if box:
            dist = self_pos.distance_to(box.position)
            # Check if enemy is closer to the box
            enemy_contesting = self._is_box_contested(game_state, box.position)

            if dist < self_entity.attack_range:
                return BotAction(
                    action_type=BotActionType.BREAK_BOX,
                    target_position=box.position,
                    priority=0.8,
                    reason="early_break_box"
                )
            elif dist < 8.0 and not enemy_contesting:
                return BotAction(
                    action_type=BotActionType.MOVE_TO,
                    target_position=box.position,
                    priority=0.7,
                    reason="early_approach_box"
                )

        # Priority 3: Fight only if very favorable
        if threat_analyzer.danger_level < 0.3:
            weak_target = self._find_weak_target(game_state)
            if weak_target:
                dist = self_pos.distance_to(weak_target.position)
                if dist < self_entity.attack_range:
                    return BotAction(
                        action_type=BotActionType.ATTACK,
                        target_position=weak_target.position,
                        target_entity_id=weak_target.entity_id,
                        priority=0.75,
                        reason="early_opportunistic_kill"
                    )

        # Priority 4: Move toward boxes
        if box:
            return BotAction(
                action_type=BotActionType.MOVE_TO,
                target_position=box.position,
                priority=0.6,
                reason="early_move_to_box"
            )

        return None

    def _mid_game_strategy(self, game_state: GameState,
                           threat_analyzer: ThreatAnalyzer) -> Optional[BotAction]:
        """Mid game: Selective engagements, position for zone."""
        self_entity = game_state.self_entity
        self_pos = self_entity.position

        # Still collect any loose cubes
        collectible = game_state.get_nearest_collectible()
        if collectible:
            dist = self_pos.distance_to(collectible.position)
            if dist < 5.0 and threat_analyzer.danger_level < 0.5:
                return BotAction(
                    action_type=BotActionType.COLLECT,
                    target_position=collectible.position,
                    priority=0.7,
                    reason="mid_collect"
                )

        # Engage only if we have power advantage
        our_power = self_entity.power_cubes
        if our_power >= self._power_level_threshold:
            target = self._find_favorable_fight(game_state)
            if target:
                time_since_fight = game_state.elapsed_time - self._last_engagement_time
                if time_since_fight > self._engagement_cooldown:
                    return BotAction(
                        action_type=BotActionType.ATTACK,
                        target_position=target.position,
                        target_entity_id=target.entity_id,
                        priority=0.7,
                        reason="mid_favorable_fight"
                    )

        # Bush camping if low power
        if our_power < self._power_level_threshold:
            bush_pos = self._find_camping_bush(game_state)
            if bush_pos:
                return BotAction(
                    action_type=BotActionType.MOVE_TO,
                    target_position=bush_pos,
                    priority=0.6,
                    reason="mid_bush_camp"
                )

        # Position toward center (avoid being caught by zone)
        if game_state.poison_zone and game_state.poison_zone.is_active:
            center = game_state.poison_zone.center
            dist_to_center = self_pos.distance_to(center)
            safe_radius = game_state.poison_zone.current_radius * 0.6
            if dist_to_center > safe_radius:
                direction = (center - self_pos).normalized
                safe_pos = self_pos + direction * 3.0
                return BotAction(
                    action_type=BotActionType.MOVE_TO,
                    target_position=safe_pos,
                    priority=0.65,
                    reason="mid_zone_positioning"
                )

        return None

    def _late_game_strategy(self, game_state: GameState,
                            threat_analyzer: ThreatAnalyzer) -> Optional[BotAction]:
        """Late game: Survival priority, pick off weakened enemies."""
        self_entity = game_state.self_entity
        self_pos = self_entity.position

        # Priority 1: Stay in safe zone
        if not game_state.is_in_safe_zone(self_pos):
            if game_state.poison_zone:
                center = game_state.poison_zone.center
                direction = (center - self_pos).normalized
                safe_pos = self_pos + direction * 4.0
                return BotAction(
                    action_type=BotActionType.MOVE_TO,
                    target_position=safe_pos,
                    priority=0.95,
                    reason="late_escape_poison"
                )

        # Priority 2: Pick off weakened enemies
        enemies = game_state.all_enemies_visible
        for enemy in enemies:
            if enemy.is_low_health and self_entity.has_ammo:
                dist = self_pos.distance_to(enemy.position)
                if dist < self_entity.attack_range:
                    return BotAction(
                        action_type=BotActionType.ATTACK,
                        target_position=enemy.position,
                        target_entity_id=enemy.entity_id,
                        priority=0.8,
                        reason="late_finish_kill"
                    )

        # Priority 3: Let others fight - third party
        fighting_enemies = self._detect_enemies_fighting(game_state)
        if fighting_enemies and threat_analyzer.danger_level < 0.4:
            # Wait for them to weaken each other
            return BotAction(
                action_type=BotActionType.HOLD_POSITION,
                target_position=self_pos,
                priority=0.6,
                reason="late_third_party_wait"
            )

        # Priority 4: Find safe bush position
        bush_pos = self._find_camping_bush(game_state)
        if bush_pos and self_pos.distance_to(bush_pos) > 2.0:
            return BotAction(
                action_type=BotActionType.MOVE_TO,
                target_position=bush_pos,
                priority=0.55,
                reason="late_bush_hide"
            )

        return None

    def _final_strategy(self, game_state: GameState,
                        threat_analyzer: ThreatAnalyzer) -> Optional[BotAction]:
        """Final phase: 3 or fewer players - win the game."""
        self_entity = game_state.self_entity
        self_pos = self_entity.position

        # Priority 1: Stay in safe zone
        if not game_state.is_in_safe_zone(self_pos):
            if game_state.poison_zone:
                center = game_state.poison_zone.center
                direction = (center - self_pos).normalized
                return BotAction(
                    action_type=BotActionType.MOVE_TO,
                    target_position=self_pos + direction * 3.0,
                    priority=0.95,
                    reason="final_escape_poison"
                )

        enemies = game_state.all_enemies_visible

        # Check power advantage
        our_power = self_entity.power_cubes
        max_enemy_power = max((e.power_cubes for e in enemies), default=0) if enemies else 0
        have_advantage = our_power >= max_enemy_power + 2

        # Aggressive if we have power advantage
        if have_advantage and enemies:
            weakest = min(enemies, key=lambda e: e.health)
            if self_entity.has_ammo:
                return BotAction(
                    action_type=BotActionType.CHASE,
                    target_position=weakest.position,
                    target_entity_id=weakest.entity_id,
                    priority=0.8,
                    reason="final_hunt_weak"
                )

        # Defensive if disadvantage or no ammo
        if enemies:
            # Try to let enemies fight each other
            if len(enemies) >= 2:
                fighting = self._detect_enemies_fighting(game_state)
                if fighting:
                    return BotAction(
                        action_type=BotActionType.HOLD_POSITION,
                        target_position=self_pos,
                        priority=0.7,
                        reason="final_let_them_fight"
                    )

            # Engage only the weakest if we must
            if self_entity.health_fraction > 0.5 and self_entity.has_ammo:
                weakest = min(enemies, key=lambda e: e.health)
                if weakest.health_fraction < 0.4:
                    return BotAction(
                        action_type=BotActionType.ATTACK,
                        target_position=weakest.position,
                        target_entity_id=weakest.entity_id,
                        priority=0.75,
                        reason="final_finish"
                    )

        # Hold position in safe zone
        return BotAction(
            action_type=BotActionType.HOLD_POSITION,
            target_position=self_pos,
            priority=0.5,
            reason="final_hold"
        )

    # --- Helper methods ---

    def _is_box_contested(self, game_state: GameState, box_pos: Vector2) -> bool:
        """Check if an enemy is closer to a box than we are."""
        if not game_state.self_entity:
            return False
        our_dist = game_state.self_entity.position.distance_to(box_pos)
        for enemy in game_state.all_enemies_visible:
            if enemy.position.distance_to(box_pos) < our_dist - 1.0:
                return True
        return False

    def _find_weak_target(self, game_state: GameState) -> Optional[BrawlerEntity]:
        """Find a target we can easily kill."""
        self_entity = game_state.self_entity
        if not self_entity:
            return None

        for enemy in game_state.all_enemies_visible:
            # Low health enemy we can finish
            if enemy.health_fraction < 0.3:
                dist = self_entity.position.distance_to(enemy.position)
                if dist < self_entity.attack_range:
                    return enemy

            # Enemy with much less power
            power_diff = self_entity.power_cubes - enemy.power_cubes
            if power_diff >= 3 and enemy.health_fraction < 0.7:
                dist = self_entity.position.distance_to(enemy.position)
                if dist < self_entity.attack_range + 2.0:
                    return enemy

        return None

    def _find_favorable_fight(self, game_state: GameState) -> Optional[BrawlerEntity]:
        """Find an enemy we should engage (favorable matchup)."""
        self_entity = game_state.self_entity
        if not self_entity:
            return None

        best_target = None
        best_score = 0.0

        for enemy in game_state.all_enemies_visible:
            score = 0.0
            dist = self_entity.position.distance_to(enemy.position)

            # Power advantage
            power_diff = self_entity.power_cubes - enemy.power_cubes
            score += power_diff * 0.3

            # Health advantage
            health_diff = self_entity.health_fraction - enemy.health_fraction
            score += health_diff * 0.5

            # Distance (prefer in-range targets)
            if dist < self_entity.attack_range:
                score += 0.3
            elif dist > self_entity.attack_range * 1.5:
                score -= 0.5

            # No other enemies nearby (avoid third party)
            enemies_near_target = game_state.count_enemies_near(enemy.position, 6.0)
            if enemies_near_target > 1:
                score -= 0.8  # Other enemies could third-party us

            # Enemy has no ammo
            if not enemy.has_ammo:
                score += 0.5

            if score > best_score and score > 0.3:
                best_score = score
                best_target = enemy

        return best_target

    def _find_camping_bush(self, game_state: GameState) -> Optional[Vector2]:
        """Find a good bush to hide in."""
        if not game_state.self_entity:
            return None

        self_pos = game_state.self_entity.position
        best_bush = None
        best_score = -float('inf')

        # Check bushes within reasonable range
        for tile in game_state.bushes:
            bush_pos = Vector2(tile[0] + 0.5, tile[1] + 0.5)
            dist = self_pos.distance_to(bush_pos)

            if dist > 10.0 or dist < 0.5:
                continue

            score = 0.0

            # In safe zone
            if game_state.is_in_safe_zone(bush_pos):
                score += 2.0
            else:
                continue  # Skip bushes outside safe zone

            # Far from visible enemies
            min_enemy_dist = float('inf')
            for enemy in game_state.all_enemies_visible:
                enemy_dist = bush_pos.distance_to(enemy.position)
                min_enemy_dist = min(min_enemy_dist, enemy_dist)

            if min_enemy_dist < 3.0:
                continue  # Too close to enemy
            score += min(1.0, min_enemy_dist / 8.0)

            # Prefer larger bush clusters (harder to check)
            adjacent_bushes = sum(
                1 for dx in [-1, 0, 1] for dy in [-1, 0, 1]
                if (tile[0] + dx, tile[1] + dy) in game_state.bushes
            )
            score += adjacent_bushes * 0.1

            # Not too far from current position
            score -= dist * 0.05

            if score > best_score:
                best_score = score
                best_bush = bush_pos

        return best_bush

    def _detect_enemies_fighting(self, game_state: GameState) -> bool:
        """Detect if two or more enemies are fighting each other."""
        enemies = game_state.all_enemies_visible
        if len(enemies) < 2:
            return False

        # Check if any two enemies are very close to each other
        for i in range(len(enemies)):
            for j in range(i + 1, len(enemies)):
                dist = enemies[i].position.distance_to(enemies[j].position)
                if dist < 5.0:
                    # They might be fighting
                    # Additional check: are they low health? (implies combat)
                    if (enemies[i].health_fraction < 0.7 or
                            enemies[j].health_fraction < 0.7):
                        return True
        return False
