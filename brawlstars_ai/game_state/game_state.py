"""Central game state representation - snapshot of the entire game world."""

from __future__ import annotations
from dataclasses import dataclass, field
from typing import Optional

from brawlstars_ai.core.vector2 import Vector2
from brawlstars_ai.core.config import GameMode
from brawlstars_ai.game_state.entities import (
    BrawlerEntity, ProjectileEntity, CollectibleEntity,
    BallEntity, Team, BrawlerState
)


@dataclass
class PoisonZone:
    """Showdown poison/storm zone."""
    center: Vector2 = field(default_factory=lambda: Vector2(20, 20))
    current_radius: float = 25.0  # tiles from center
    shrink_rate: float = 0.5  # tiles per second when shrinking
    damage_per_second: int = 500
    is_active: bool = False


@dataclass
class GoalInfo:
    """Brawl Ball goal information."""
    position: Vector2  # center of goal
    width: float = 5.0  # tiles
    team: Team = Team.NEUTRAL

    def is_in_goal(self, pos: Vector2) -> bool:
        """Check if a position is inside the goal."""
        return (abs(pos.x - self.position.x) < self.width / 2 and
                abs(pos.y - self.position.y) < 1.0)


@dataclass
class GameState:
    """Complete game state snapshot for AI decision making."""

    # Timing
    current_tick: int = 0
    elapsed_time: float = 0.0
    time_remaining: float = 120.0  # seconds

    # Game mode
    game_mode: GameMode = GameMode.SOLO_SHOWDOWN

    # Self (the bot)
    self_entity: Optional[BrawlerEntity] = None

    # Other entities
    allies: list[BrawlerEntity] = field(default_factory=list)
    enemies: list[BrawlerEntity] = field(default_factory=list)
    projectiles: list[ProjectileEntity] = field(default_factory=list)
    collectibles: list[CollectibleEntity] = field(default_factory=list)

    # Mode-specific
    ball: Optional[BallEntity] = None  # Brawl Ball
    poison_zone: Optional[PoisonZone] = None  # Showdown
    goals: list[GoalInfo] = field(default_factory=list)  # Brawl Ball

    # Map data
    map_width: int = 40
    map_height: int = 40
    walls: set = field(default_factory=set)  # set of (x, y) wall tiles
    bushes: set = field(default_factory=set)  # set of (x, y) bush tiles
    destructible_walls: set = field(default_factory=set)

    # Showdown specific
    players_alive: int = 10
    self_rank: int = 10  # current placement

    # Score
    self_score: int = 0
    enemy_score: int = 0

    @property
    def all_enemies_visible(self) -> list[BrawlerEntity]:
        """All visible enemies."""
        return [e for e in self.enemies if e.is_visible and e.state != BrawlerState.DEAD]

    @property
    def all_allies(self) -> list[BrawlerEntity]:
        """All alive allies."""
        return [a for a in self.allies if a.state != BrawlerState.DEAD]

    @property
    def enemy_projectiles(self) -> list[ProjectileEntity]:
        """All projectiles from enemies."""
        return [p for p in self.projectiles if p.team == Team.ENEMY]

    @property
    def pickable_collectibles(self) -> list[CollectibleEntity]:
        """All collectibles that can be picked up."""
        return [c for c in self.collectibles if c.is_pickable]

    @property
    def breakable_boxes(self) -> list[CollectibleEntity]:
        """All boxes that can be broken."""
        return [c for c in self.collectibles if c.is_breakable]

    def get_nearest_enemy(self) -> Optional[BrawlerEntity]:
        """Get the closest visible enemy."""
        if not self.self_entity or not self.all_enemies_visible:
            return None
        return min(
            self.all_enemies_visible,
            key=lambda e: self.self_entity.position.distance_sq_to(e.position)
        )

    def get_nearest_collectible(self) -> Optional[CollectibleEntity]:
        """Get the closest pickable collectible."""
        if not self.self_entity or not self.pickable_collectibles:
            return None
        return min(
            self.pickable_collectibles,
            key=lambda c: self.self_entity.position.distance_sq_to(c.position)
        )

    def get_nearest_box(self) -> Optional[CollectibleEntity]:
        """Get the closest breakable box."""
        if not self.self_entity or not self.breakable_boxes:
            return None
        return min(
            self.breakable_boxes,
            key=lambda b: self.self_entity.position.distance_sq_to(b.position)
        )

    def is_in_safe_zone(self, position: Vector2) -> bool:
        """Check if a position is safe from poison (Showdown)."""
        if not self.poison_zone or not self.poison_zone.is_active:
            return True
        dist = position.distance_to(self.poison_zone.center)
        return dist < self.poison_zone.current_radius

    def is_tile_walkable(self, x: int, y: int) -> bool:
        """Check if a tile is walkable (not a wall)."""
        if x < 0 or x >= self.map_width or y < 0 or y >= self.map_height:
            return False
        return (x, y) not in self.walls

    def is_tile_bush(self, x: int, y: int) -> bool:
        """Check if a tile is a bush."""
        return (x, y) in self.bushes

    def enemies_in_range(self, range_tiles: float) -> list[BrawlerEntity]:
        """Get all enemies within a given range."""
        if not self.self_entity:
            return []
        range_sq = range_tiles * range_tiles
        return [
            e for e in self.all_enemies_visible
            if self.self_entity.position.distance_sq_to(e.position) <= range_sq
        ]

    def count_enemies_near(self, position: Vector2, radius: float) -> int:
        """Count visible enemies near a position."""
        radius_sq = radius * radius
        return sum(
            1 for e in self.all_enemies_visible
            if position.distance_sq_to(e.position) <= radius_sq
        )

    def is_position_exposed(self, position: Vector2) -> bool:
        """Check if a position has no bush or wall cover."""
        tile_x = int(position.x)
        tile_y = int(position.y)
        return (tile_x, tile_y) not in self.bushes and (tile_x, tile_y) not in self.walls
