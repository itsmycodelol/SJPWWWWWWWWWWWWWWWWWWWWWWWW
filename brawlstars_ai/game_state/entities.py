"""Game entities - brawlers, projectiles, collectibles, objectives."""

from __future__ import annotations
from dataclasses import dataclass, field
from enum import Enum
from typing import Optional

from brawlstars_ai.core.vector2 import Vector2


class EntityType(Enum):
    BRAWLER = "brawler"
    PROJECTILE = "projectile"
    COLLECTIBLE = "collectible"
    BALL = "ball"
    OBSTACLE = "obstacle"
    BUSH = "bush"


class Team(Enum):
    SELF = "self"
    ALLY = "ally"
    ENEMY = "enemy"
    NEUTRAL = "neutral"


class CollectibleType(Enum):
    POWER_CUBE = "power_cube"
    POWER_CUBE_BOX = "power_cube_box"
    GEM = "gem"
    BOLT = "bolt"
    STAR = "star"


class BrawlerState(Enum):
    IDLE = "idle"
    MOVING = "moving"
    ATTACKING = "attacking"
    USING_SUPER = "using_super"
    STUNNED = "stunned"
    IN_BUSH = "in_bush"
    DEAD = "dead"
    RESPAWNING = "respawning"


@dataclass
class Entity:
    """Base entity in the game world."""
    entity_id: int
    entity_type: EntityType
    position: Vector2
    velocity: Vector2 = field(default_factory=Vector2.zero)
    team: Team = Team.NEUTRAL
    is_visible: bool = True
    last_seen_tick: int = 0

    @property
    def is_moving(self) -> bool:
        return self.velocity.sqr_magnitude > 0.01


@dataclass
class BrawlerEntity(Entity):
    """A brawler in the game (self, ally, or enemy)."""
    name: str = ""
    health: int = 0
    max_health: int = 0
    ammo: float = 3.0
    max_ammo: int = 3
    super_charge: float = 0.0  # 0-1
    power_cubes: int = 0
    state: BrawlerState = BrawlerState.IDLE
    move_speed: float = 2.73
    attack_range: float = 7.0
    is_in_bush: bool = False
    has_ball: bool = False  # Brawl Ball
    facing_direction: Vector2 = field(default_factory=lambda: Vector2(1, 0))

    # Tracking history for prediction
    position_history: list[tuple[Vector2, int]] = field(default_factory=list)

    def __post_init__(self):
        self.entity_type = EntityType.BRAWLER

    @property
    def health_fraction(self) -> float:
        """Health as 0-1 fraction."""
        if self.max_health <= 0:
            return 0.0
        return self.health / self.max_health

    @property
    def is_low_health(self) -> bool:
        return self.health_fraction < 0.3

    @property
    def is_critical_health(self) -> bool:
        return self.health_fraction < 0.15

    @property
    def has_super(self) -> bool:
        return self.super_charge >= 1.0

    @property
    def has_ammo(self) -> bool:
        return self.ammo >= 1.0

    @property
    def is_full_ammo(self) -> bool:
        return self.ammo >= self.max_ammo

    @property
    def effective_damage_multiplier(self) -> float:
        """Damage multiplier from power cubes."""
        return 1.0 + self.power_cubes * 0.10

    @property
    def effective_health(self) -> int:
        """Effective max health with power cubes."""
        return self.max_health + self.power_cubes * 400

    def record_position(self, tick: int):
        """Record position for movement history."""
        self.position_history.append((Vector2(self.position.x, self.position.y), tick))
        # Keep last 60 entries (3 seconds at 20 ticks/s)
        if len(self.position_history) > 60:
            self.position_history.pop(0)


@dataclass
class ProjectileEntity(Entity):
    """A projectile in flight."""
    owner_id: int = -1
    damage: int = 0
    speed: float = 10.0
    range: float = 8.0
    radius: float = 0.3  # hit radius
    direction: Vector2 = field(default_factory=lambda: Vector2(1, 0))
    origin: Vector2 = field(default_factory=Vector2.zero)
    is_super: bool = False
    piercing: bool = False
    time_alive: float = 0.0

    def __post_init__(self):
        self.entity_type = EntityType.PROJECTILE

    @property
    def remaining_range(self) -> float:
        """How much further the projectile can travel."""
        traveled = self.position.distance_to(self.origin)
        return max(0.0, self.range - traveled)

    @property
    def time_to_expire(self) -> float:
        """Seconds until projectile expires."""
        if self.speed <= 0:
            return 0.0
        return self.remaining_range / self.speed

    def predicted_position(self, dt: float) -> Vector2:
        """Where this projectile will be in dt seconds."""
        return self.position + self.direction * self.speed * dt


@dataclass
class CollectibleEntity(Entity):
    """Collectible item (power cube, gem, etc.)."""
    collectible_type: CollectibleType = CollectibleType.POWER_CUBE
    health: int = 0  # 0 means instantly pickable
    max_health: int = 0
    value: int = 1

    def __post_init__(self):
        self.entity_type = EntityType.COLLECTIBLE

    @property
    def is_breakable(self) -> bool:
        return self.max_health > 0 and self.health > 0

    @property
    def is_pickable(self) -> bool:
        return self.health <= 0


@dataclass
class BallEntity(Entity):
    """Ball in Brawl Ball mode."""
    holder_id: Optional[int] = None  # entity_id of holder, None if free
    is_moving: bool = False
    kick_direction: Vector2 = field(default_factory=Vector2.zero)

    def __post_init__(self):
        self.entity_type = EntityType.BALL

    @property
    def is_held(self) -> bool:
        return self.holder_id is not None

    @property
    def is_free(self) -> bool:
        return self.holder_id is None and not self.is_moving
