"""Bot configuration and game constants."""

from __future__ import annotations
from dataclasses import dataclass, field
from enum import Enum
from typing import Optional


class GameMode(Enum):
    SOLO_SHOWDOWN = "solo_showdown"
    DUO_SHOWDOWN = "duo_showdown"
    BRAWL_BALL = "brawl_ball"
    GEM_GRAB = "gem_grab"
    HEIST = "heist"
    BOUNTY = "bounty"
    SIEGE = "siege"
    HOT_ZONE = "hot_zone"


class BrawlerRole(Enum):
    """Brawler archetype for strategy selection."""
    TANK = "tank"
    ASSASSIN = "assassin"
    SHARPSHOOTER = "sharpshooter"
    SUPPORT = "support"
    THROWER = "thrower"
    CONTROLLER = "controller"


class DifficultyLevel(Enum):
    """Bot difficulty for testing different skill levels."""
    EASY = 1
    MEDIUM = 2
    HARD = 3
    EXPERT = 4
    COMPETITIVE = 5


@dataclass
class BrawlerStats:
    """Stats for a specific brawler."""
    name: str
    health: int
    move_speed: float  # tiles per second
    attack_damage: int
    attack_range: float  # tiles
    attack_reload: float  # seconds
    attack_projectile_speed: float  # tiles per second (0 = instant)
    attack_spread: float  # degrees
    attack_projectiles: int = 1
    super_damage: int = 0
    super_range: float = 0.0
    role: BrawlerRole = BrawlerRole.SHARPSHOOTER


@dataclass
class BotConfig:
    """Main bot configuration."""
    # Game settings
    game_mode: str = "solo_showdown"
    brawler: str = "shelly"
    difficulty: DifficultyLevel = DifficultyLevel.COMPETITIVE

    # Movement parameters
    dodge_reaction_time: float = 0.1  # seconds delay before dodging
    bush_check_interval: float = 2.0  # seconds between bush checks
    safe_distance_multiplier: float = 1.2  # multiplier of enemy range to keep safe
    wall_hug_distance: float = 1.0  # tiles from walls for cover

    # Combat parameters
    aim_accuracy: float = 0.95  # 0-1 accuracy modifier
    lead_shot_enabled: bool = True
    auto_aim_threshold: float = 3.0  # tiles - use auto aim if closer
    super_save_threshold: float = 0.7  # save super until good opportunity (0-1)

    # Decision parameters
    aggression: float = 0.5  # 0=passive, 1=aggressive
    risk_tolerance: float = 0.4  # 0=conservative, 1=risky
    teamplay_factor: float = 0.7  # 0=solo focused, 1=team focused

    # Adaptation parameters
    adaptation_rate: float = 0.1  # how fast bot adapts to opponents
    memory_window: int = 30  # seconds of opponent behavior to remember
    pattern_detection_threshold: int = 3  # min occurrences to detect pattern

    # Performance tuning
    tick_rate: float = 1 / 20  # 20 ticks per second
    max_pathfind_nodes: int = 200
    prediction_horizon: float = 1.5  # seconds to predict ahead


# Pre-defined brawler database
BRAWLER_DATABASE: dict[str, BrawlerStats] = {
    "shelly": BrawlerStats(
        name="Shelly", health=5320, move_speed=2.73,
        attack_damage=420, attack_range=7.67, attack_reload=1.25,
        attack_projectile_speed=12.0, attack_spread=30.0,
        attack_projectiles=5, super_damage=448, super_range=7.67,
        role=BrawlerRole.TANK
    ),
    "colt": BrawlerStats(
        name="Colt", health=3920, move_speed=2.73,
        attack_damage=420, attack_range=8.67, attack_reload=1.25,
        attack_projectile_speed=14.0, attack_spread=5.0,
        attack_projectiles=6, super_damage=420, super_range=8.67,
        role=BrawlerRole.SHARPSHOOTER
    ),
    "bull": BrawlerStats(
        name="Bull", health=7000, move_speed=2.73,
        attack_damage=520, attack_range=5.0, attack_reload=1.5,
        attack_projectile_speed=12.0, attack_spread=30.0,
        attack_projectiles=5, super_damage=1120, super_range=9.33,
        role=BrawlerRole.TANK
    ),
    "brock": BrawlerStats(
        name="Brock", health=3640, move_speed=2.73,
        attack_damage=1540, attack_range=9.33, attack_reload=1.6,
        attack_projectile_speed=10.0, attack_spread=0.0,
        attack_projectiles=1, super_damage=1540, super_range=9.33,
        role=BrawlerRole.SHARPSHOOTER
    ),
    "el_primo": BrawlerStats(
        name="El Primo", health=8120, move_speed=2.73,
        attack_damage=540, attack_range=3.0, attack_reload=0.8,
        attack_projectile_speed=0.0, attack_spread=0.0,
        attack_projectiles=4, super_damage=1120, super_range=9.33,
        role=BrawlerRole.TANK
    ),
    "barley": BrawlerStats(
        name="Barley", health=3640, move_speed=2.73,
        attack_damage=1120, attack_range=7.0, attack_reload=1.7,
        attack_projectile_speed=8.0, attack_spread=0.0,
        attack_projectiles=1, super_damage=1120, super_range=7.0,
        role=BrawlerRole.THROWER
    ),
    "poco": BrawlerStats(
        name="Poco", health=5320, move_speed=2.73,
        attack_damage=980, attack_range=7.0, attack_reload=1.4,
        attack_projectile_speed=0.0, attack_spread=40.0,
        attack_projectiles=1, super_damage=-2940, super_range=5.0,
        role=BrawlerRole.SUPPORT
    ),
    "rosa": BrawlerStats(
        name="Rosa", health=7280, move_speed=2.73,
        attack_damage=620, attack_range=3.33, attack_reload=0.8,
        attack_projectile_speed=0.0, attack_spread=60.0,
        attack_projectiles=3, super_damage=0, super_range=0.0,
        role=BrawlerRole.TANK
    ),
    "rico": BrawlerStats(
        name="Rico", health=3920, move_speed=2.73,
        attack_damage=420, attack_range=8.67, attack_reload=1.2,
        attack_projectile_speed=13.0, attack_spread=5.0,
        attack_projectiles=5, super_damage=420, super_range=8.67,
        role=BrawlerRole.SHARPSHOOTER
    ),
    "dynamike": BrawlerStats(
        name="Dynamike", health=3640, move_speed=2.73,
        attack_damage=1120, attack_range=7.0, attack_reload=1.7,
        attack_projectile_speed=7.0, attack_spread=0.0,
        attack_projectiles=2, super_damage=2240, super_range=7.0,
        role=BrawlerRole.THROWER
    ),
}


@dataclass
class MapConfig:
    """Map-specific configuration."""
    width: int = 40  # tiles
    height: int = 40  # tiles
    tile_size: float = 1.0
    spawn_points: list = field(default_factory=list)
    box_locations: list = field(default_factory=list)
    bush_regions: list = field(default_factory=list)
    wall_map: Optional[list] = None  # 2D grid of booleans
