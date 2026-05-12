"""Positioning engine - strategic position selection based on game context."""

from __future__ import annotations
import math
from dataclasses import dataclass
from typing import Optional

from brawlstars_ai.core.vector2 import Vector2
from brawlstars_ai.core.config import BotConfig, BrawlerRole
from brawlstars_ai.game_state.game_state import GameState
from brawlstars_ai.game_state.entities import BrawlerEntity
from brawlstars_ai.game_state.map_analyzer import MapAnalyzer


@dataclass
class PositionScore:
    """Scored position candidate."""
    position: Vector2
    score: float
    reason: str = ""


class PositioningEngine:
    """Determines optimal positioning based on role, threats, and objectives."""

    def __init__(self, config: BotConfig, map_analyzer: MapAnalyzer):
        self.config = config
        self.map_analyzer = map_analyzer
        self._current_target_position: Optional[Vector2] = None
        self._position_hold_timer: float = 0.0
        self._reposition_interval: float = 1.5  # re-evaluate every N seconds

    def get_optimal_position(self, game_state: GameState,
                             role: BrawlerRole,
                             objective_position: Optional[Vector2] = None) -> Vector2:
        """Calculate the best position to move to.

        Considers:
        - Brawler role (tank=close, sharpshooter=far, etc.)
        - Current threats and enemy positions
        - Map features (cover, bushes, chokepoints)
        - Objective position if relevant
        - Safe zone (showdown poison)
        """
        if not game_state.self_entity:
            return Vector2(20, 20)  # map center fallback

        self_pos = game_state.self_entity.position
        candidates = self._generate_position_candidates(game_state, role, objective_position)

        if not candidates:
            return self_pos  # stay put

        # Score each candidate
        scored = []
        for pos in candidates:
            score = self._score_position(game_state, pos, role, objective_position)
            scored.append(PositionScore(pos, score))

        # Pick the best
        scored.sort(key=lambda ps: ps.score, reverse=True)
        best = scored[0]

        # Hysteresis - don't reposition for marginal gains
        if self._current_target_position:
            current_score = self._score_position(
                game_state, self._current_target_position, role, objective_position
            )
            if best.score - current_score < 0.15:
                return self._current_target_position

        self._current_target_position = best.position
        return best.position

    def get_retreat_position(self, game_state: GameState) -> Vector2:
        """Find best position to retreat to when low health."""
        if not game_state.self_entity:
            return Vector2(20, 20)

        self_pos = game_state.self_entity.position
        enemies = game_state.all_enemies_visible

        if not enemies:
            # Retreat to nearest bush
            bushes = self.map_analyzer.find_bush_positions(self_pos, 8.0)
            if bushes:
                return min(bushes, key=lambda b: self_pos.distance_sq_to(b))
            return self_pos

        # Direction away from enemy center of mass
        enemy_center = Vector2(
            sum(e.position.x for e in enemies) / len(enemies),
            sum(e.position.y for e in enemies) / len(enemies)
        )
        retreat_dir = (self_pos - enemy_center).normalized

        # Find cover in retreat direction
        covers = self.map_analyzer.find_cover_from(self_pos, enemy_center, 8.0)
        if covers:
            # Prefer cover that's in retreat direction
            best_cover = max(
                covers,
                key=lambda c: (c.position - self_pos).normalized.dot(retreat_dir) * c.cover_quality
            )
            return best_cover.position

        # Fallback: move in retreat direction
        retreat_pos = self_pos + retreat_dir * 5.0
        # Clamp to map bounds
        retreat_pos = Vector2(
            max(1, min(game_state.map_width - 2, retreat_pos.x)),
            max(1, min(game_state.map_height - 2, retreat_pos.y))
        )
        return retreat_pos

    def get_aggressive_position(self, game_state: GameState,
                                target: BrawlerEntity) -> Vector2:
        """Get position for engaging a target aggressively."""
        if not game_state.self_entity:
            return Vector2(20, 20)

        self_pos = game_state.self_entity.position
        target_pos = target.position
        attack_range = game_state.self_entity.attack_range

        # Ideal distance: 70-90% of our attack range
        ideal_dist = attack_range * 0.8
        to_target = (target_pos - self_pos).normalized

        # Position at ideal range
        ideal_pos = target_pos - to_target * ideal_dist

        # Adjust for walls/cover - try to have an angle with cover
        if self.map_analyzer.has_line_of_sight(ideal_pos, target_pos):
            return ideal_pos

        # Try flanking positions
        for angle_offset in [0.5, -0.5, 1.0, -1.0]:
            flank_dir = to_target.rotate(angle_offset)
            flank_pos = target_pos - flank_dir * ideal_dist
            if (self.map_analyzer.is_walkable(int(flank_pos.x), int(flank_pos.y)) and
                    self.map_analyzer.has_line_of_sight(flank_pos, target_pos)):
                return flank_pos

        return ideal_pos

    def _generate_position_candidates(self, game_state: GameState,
                                      role: BrawlerRole,
                                      objective: Optional[Vector2]) -> list[Vector2]:
        """Generate candidate positions to evaluate."""
        self_pos = game_state.self_entity.position
        candidates = []

        # Current position is always a candidate
        candidates.append(self_pos)

        # Positions at various distances and angles
        distances = [3.0, 5.0, 7.0, 10.0]
        num_angles = 8

        for dist in distances:
            for i in range(num_angles):
                angle = (2 * math.pi * i) / num_angles
                pos = self_pos + Vector2.from_angle(angle, dist)
                if self.map_analyzer.is_walkable(int(pos.x), int(pos.y)):
                    candidates.append(pos)

        # Nearby cover spots
        for cover in self.map_analyzer.cover_spots:
            if self_pos.distance_to(cover.position) < 12.0:
                candidates.append(cover.position)

        # Nearby bush positions (for ambush/hide roles)
        if role in (BrawlerRole.ASSASSIN, BrawlerRole.TANK):
            bushes = self.map_analyzer.find_bush_positions(self_pos, 8.0)
            candidates.extend(bushes[:5])

        # Objective-related positions
        if objective:
            # Positions near objective
            for i in range(8):
                angle = (2 * math.pi * i) / 8
                pos = objective + Vector2.from_angle(angle, 3.0)
                if self.map_analyzer.is_walkable(int(pos.x), int(pos.y)):
                    candidates.append(pos)

        return candidates

    def _score_position(self, game_state: GameState, position: Vector2,
                        role: BrawlerRole, objective: Optional[Vector2]) -> float:
        """Score a position based on multiple factors."""
        self_entity = game_state.self_entity
        if not self_entity:
            return 0.0

        score = 0.0

        # 1. Safety score - distance from enemies weighted by their danger
        safety_score = self._score_safety(game_state, position)
        score += safety_score * self._get_safety_weight(role)

        # 2. Cover score - near walls/bushes for protection
        cover_score = self._score_cover(game_state, position)
        score += cover_score * 0.25

        # 3. Line of sight score - can we see/shoot enemies?
        los_score = self._score_line_of_sight(game_state, position)
        score += los_score * self._get_los_weight(role)

        # 4. Objective proximity
        if objective:
            obj_dist = position.distance_to(objective)
            obj_score = max(0, 1.0 - obj_dist / 15.0)
            score += obj_score * 0.3

        # 5. Safe zone (showdown)
        if not game_state.is_in_safe_zone(position):
            score -= 2.0  # Heavy penalty for being in poison

        # 6. Distance from current position (prefer closer moves)
        move_dist = self_entity.position.distance_to(position)
        move_penalty = move_dist * 0.03
        score -= move_penalty

        # 7. Role-specific scoring
        score += self._score_role_specific(game_state, position, role)

        return score

    def _score_safety(self, game_state: GameState, position: Vector2) -> float:
        """Score based on distance from enemies."""
        enemies = game_state.all_enemies_visible
        if not enemies:
            return 1.0

        # Weighted by inverse distance to enemies
        min_enemy_dist = min(
            position.distance_to(e.position) for e in enemies
        )
        # Ideal: outside their range
        avg_enemy_range = sum(e.attack_range for e in enemies) / len(enemies)

        if min_enemy_dist > avg_enemy_range * 1.2:
            return 1.0
        elif min_enemy_dist > avg_enemy_range * 0.8:
            return 0.7
        elif min_enemy_dist > avg_enemy_range * 0.5:
            return 0.4
        else:
            return 0.1

    def _score_cover(self, game_state: GameState, position: Vector2) -> float:
        """Score based on nearby cover availability."""
        tile_x, tile_y = int(position.x), int(position.y)

        # Check for adjacent walls (cover)
        wall_adjacent = 0
        for dx, dy in [(-1, 0), (1, 0), (0, -1), (0, 1)]:
            if (tile_x + dx, tile_y + dy) in game_state.walls:
                wall_adjacent += 1

        # Bush cover
        in_bush = (tile_x, tile_y) in game_state.bushes

        score = wall_adjacent * 0.25
        if in_bush:
            score += 0.4

        return min(1.0, score)

    def _score_line_of_sight(self, game_state: GameState, position: Vector2) -> float:
        """Score based on ability to see/shoot enemies from position."""
        enemies = game_state.all_enemies_visible
        if not enemies:
            return 0.5

        visible_count = 0
        for enemy in enemies:
            if self.map_analyzer.has_line_of_sight(position, enemy.position):
                # Check range
                dist = position.distance_to(enemy.position)
                if dist <= game_state.self_entity.attack_range:
                    visible_count += 1

        return min(1.0, visible_count / max(1, len(enemies)))

    def _score_role_specific(self, game_state: GameState, position: Vector2,
                             role: BrawlerRole) -> float:
        """Add role-specific position scoring."""
        enemies = game_state.all_enemies_visible
        if not enemies:
            return 0.0

        nearest_enemy_dist = min(
            position.distance_to(e.position) for e in enemies
        )

        if role == BrawlerRole.TANK:
            # Tanks want to be close
            if nearest_enemy_dist < 4.0:
                return 0.3
            return -0.1

        elif role == BrawlerRole.SHARPSHOOTER:
            # Sharpshooters want medium-long range
            if 6.0 < nearest_enemy_dist < 9.0:
                return 0.3
            return -0.1

        elif role == BrawlerRole.ASSASSIN:
            # Assassins want flanking positions in bushes
            tile_x, tile_y = int(position.x), int(position.y)
            if (tile_x, tile_y) in game_state.bushes and nearest_enemy_dist < 5.0:
                return 0.4
            return 0.0

        elif role == BrawlerRole.THROWER:
            # Throwers want behind walls with LoS
            cover_score = self._score_cover(game_state, position)
            if cover_score > 0.5 and nearest_enemy_dist > 4.0:
                return 0.3
            return -0.1

        elif role == BrawlerRole.SUPPORT:
            # Support wants to stay near allies
            allies = game_state.all_allies
            if allies:
                nearest_ally_dist = min(
                    position.distance_to(a.position) for a in allies
                )
                if 2.0 < nearest_ally_dist < 5.0:
                    return 0.3
            return 0.0

        return 0.0

    def _get_safety_weight(self, role: BrawlerRole) -> float:
        """Get safety scoring weight for role."""
        weights = {
            BrawlerRole.TANK: 0.15,
            BrawlerRole.ASSASSIN: 0.2,
            BrawlerRole.SHARPSHOOTER: 0.35,
            BrawlerRole.SUPPORT: 0.3,
            BrawlerRole.THROWER: 0.35,
            BrawlerRole.CONTROLLER: 0.25,
        }
        return weights.get(role, 0.25)

    def _get_los_weight(self, role: BrawlerRole) -> float:
        """Get line-of-sight scoring weight for role."""
        weights = {
            BrawlerRole.TANK: 0.2,
            BrawlerRole.ASSASSIN: 0.15,
            BrawlerRole.SHARPSHOOTER: 0.35,
            BrawlerRole.SUPPORT: 0.2,
            BrawlerRole.THROWER: 0.3,
            BrawlerRole.CONTROLLER: 0.3,
        }
        return weights.get(role, 0.25)
