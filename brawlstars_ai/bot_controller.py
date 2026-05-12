"""Main Bot Controller - orchestrates all AI subsystems.

This is the top-level class that ties together:
- Game State Analysis
- Movement & Positioning
- Combat & Aiming
- Decision Making
- Game Mode Strategy
- Adaptive Learning

Each tick:
1. Receive game state
2. Analyze threats & map
3. Update opponent models
4. Get strategy suggestion
5. Make decision (utility AI + behavior tree)
6. Execute movement
7. Execute combat
8. Return combined action output
"""

from __future__ import annotations
from dataclasses import dataclass
from typing import Optional

from brawlstars_ai.core.vector2 import Vector2
from brawlstars_ai.core.config import (
    BotConfig, BrawlerRole, GameMode, BRAWLER_DATABASE, BrawlerStats
)
from brawlstars_ai.game_state.game_state import GameState
from brawlstars_ai.game_state.map_analyzer import MapAnalyzer
from brawlstars_ai.game_state.threat_analyzer import ThreatAnalyzer
from brawlstars_ai.movement.movement_controller import MovementController, MovementCommand
from brawlstars_ai.combat.combat_controller import CombatController, CombatAction
from brawlstars_ai.decision.decision_engine import DecisionEngine
from brawlstars_ai.decision.behavior_nodes import BotAction, BotActionType
from brawlstars_ai.adaptation.adaptation_engine import AdaptationEngine
from brawlstars_ai.strategies.base_strategy import BaseStrategy
from brawlstars_ai.strategies.solo_showdown import SoloShowdownStrategy
from brawlstars_ai.strategies.brawl_ball import BrawlBallStrategy


@dataclass
class BotOutput:
    """Final output of the bot for one tick - sent to game engine.

    This represents the joystick + buttons the bot "presses".
    """
    # Movement joystick (direction + magnitude)
    move_direction: Vector2 = None
    move_magnitude: float = 0.0  # 0 = stop, 1 = full speed

    # Attack joystick (direction + trigger)
    attack_direction: Vector2 = None
    attack_active: bool = False

    # Super button (direction + trigger)
    super_direction: Vector2 = None
    super_active: bool = False

    # Debug info
    current_action: str = ""
    strategy_phase: str = ""
    danger_level: float = 0.0
    target_name: str = ""

    def __post_init__(self):
        if self.move_direction is None:
            self.move_direction = Vector2.zero()
        if self.attack_direction is None:
            self.attack_direction = Vector2(1, 0)
        if self.super_direction is None:
            self.super_direction = Vector2(1, 0)

    @staticmethod
    def idle() -> BotOutput:
        return BotOutput(current_action="idle")


class BotController:
    """Main bot controller - the brain of the AI.

    Usage:
        config = BotConfig(game_mode="solo_showdown", brawler="shelly")
        bot = BotController(config)

        # Game loop
        while game.running:
            state = game.get_state()
            output = bot.update(state)
            game.apply_input(output)

        # After match
        stats = bot.get_match_stats()
    """

    def __init__(self, config: BotConfig):
        self.config = config
        self._initialized = False
        self._tick_count: int = 0

        # Brawler info
        self._brawler_stats: Optional[BrawlerStats] = BRAWLER_DATABASE.get(
            config.brawler.lower()
        )
        self._role: BrawlerRole = (
            self._brawler_stats.role if self._brawler_stats
            else BrawlerRole.SHARPSHOOTER
        )

        # Core systems
        self._map_analyzer = MapAnalyzer(40, 40)
        self._threat_analyzer = ThreatAnalyzer()
        self._movement = MovementController(config, self._map_analyzer)
        self._combat = CombatController(config, self._map_analyzer)
        self._decision = DecisionEngine(config)
        self._adaptation = AdaptationEngine(config)

        # Strategy (set based on game mode)
        self._strategy: Optional[BaseStrategy] = None

        # Match statistics
        self._stats = MatchStats()

    def initialize(self, game_state: GameState):
        """Initialize bot with first game state (call once at match start)."""
        # Set up map
        self._map_analyzer.load_map(
            game_state.walls, game_state.bushes, game_state.destructible_walls
        )
        self._map_analyzer.analyze()

        # Resize map if needed
        self._map_analyzer.width = game_state.map_width
        self._map_analyzer.height = game_state.map_height

        # Initialize combat with brawler
        self._combat.initialize(self.config.brawler)

        # Set decision engine role
        self._decision.set_role(self._role)

        # Create strategy for game mode
        self._strategy = self._create_strategy(game_state.game_mode)

        self._initialized = True

    def update(self, game_state: GameState) -> BotOutput:
        """Main update - called every game tick.

        Returns BotOutput with movement and attack commands.
        """
        # Lazy initialization on first state
        if not self._initialized:
            self.initialize(game_state)

        if not game_state.self_entity:
            return BotOutput.idle()

        self._tick_count += 1

        # === 1. ANALYSIS PHASE ===

        # Update threat analysis
        self._threat_analyzer.analyze(
            game_state.self_entity,
            game_state.all_enemies_visible,
            game_state.enemy_projectiles
        )

        # Update adaptation / opponent modeling
        self._adaptation.update(game_state, self._threat_analyzer)

        # === 2. STRATEGY PHASE ===

        # Get strategy suggestion
        strategy_action = None
        if self._strategy:
            strategy_action = self._strategy.update(game_state, self._threat_analyzer)

        # === 3. DECISION PHASE ===

        # Make high-level decision
        decision = self._decision.decide(
            game_state, self._threat_analyzer, strategy_action
        )

        # === 4. EXECUTION PHASE ===

        # Get movement command
        desired_position = self._get_desired_position(game_state, decision)
        movement = self._movement.update(
            game_state, desired_position, self._role
        )

        # Get combat command
        combat = self._execute_combat(game_state, decision)

        # === 5. OUTPUT PHASE ===

        output = self._compose_output(movement, combat, decision)

        # Update stats
        self._update_stats(game_state, decision, combat)

        return output

    def get_match_stats(self) -> MatchStats:
        """Get statistics from the current/last match."""
        return self._stats

    def reset(self):
        """Reset bot state for a new match."""
        self._initialized = False
        self._tick_count = 0
        self._stats = MatchStats()
        if self._strategy:
            self._strategy.reset()

    # === Internal methods ===

    def _create_strategy(self, game_mode: GameMode) -> Optional[BaseStrategy]:
        """Create appropriate strategy for game mode."""
        mode_str = game_mode.value if isinstance(game_mode, GameMode) else str(game_mode)

        if mode_str == "solo_showdown" or game_mode == GameMode.SOLO_SHOWDOWN:
            return SoloShowdownStrategy(self.config)
        elif mode_str == "brawl_ball" or game_mode == GameMode.BRAWL_BALL:
            return BrawlBallStrategy(self.config)
        # Other modes can be added
        return None

    def _get_desired_position(self, game_state: GameState,
                              decision: BotAction) -> Optional[Vector2]:
        """Convert decision into a target position for movement."""
        if decision.target_position:
            return decision.target_position

        # Action-type based positioning
        if decision.action_type == BotActionType.RETREAT:
            return self._movement.positioning.get_retreat_position(game_state)

        elif decision.action_type == BotActionType.ATTACK and decision.target_entity_id:
            target = self._find_entity(game_state, decision.target_entity_id)
            if target:
                return self._movement.positioning.get_aggressive_position(
                    game_state, target
                )

        elif decision.action_type == BotActionType.HOLD_POSITION:
            return game_state.self_entity.position

        elif decision.action_type in (BotActionType.SCORE_GOAL, BotActionType.DRIBBLE):
            return decision.target_position

        # Let strategy provide objective position
        if self._strategy:
            obj = self._strategy.get_objective_position(game_state)
            if obj:
                return obj

        # Fallback: optimal positioning
        return self._movement.positioning.get_optimal_position(
            game_state, self._role
        )

    def _execute_combat(self, game_state: GameState,
                        decision: BotAction) -> CombatAction:
        """Execute combat based on decision."""
        # Force target from decision
        force_target = None
        force_aim = None

        if decision.action_type == BotActionType.ATTACK and decision.target_entity_id:
            force_target = self._find_entity(game_state, decision.target_entity_id)

        elif decision.action_type == BotActionType.BREAK_BOX:
            force_aim = decision.target_position

        elif decision.action_type == BotActionType.BUSH_CHECK:
            force_aim = decision.target_position

        elif decision.action_type in (BotActionType.SCORE_GOAL, BotActionType.PASS_BALL):
            force_aim = decision.target_position

        # Apply adaptation adjustments
        if force_target:
            aim_mult, aim_offset = self._adaptation.get_aim_adjustment(force_target)
            # The aim system will use this internally for lead adjustment
            # (In a full integration, we'd pass these to the aim system)

        return self._combat.update(game_state, force_target, force_aim)

    def _compose_output(self, movement: MovementCommand,
                        combat: CombatAction,
                        decision: BotAction) -> BotOutput:
        """Compose final bot output from subsystem results."""
        output = BotOutput()

        # Movement
        output.move_direction = movement.direction
        output.move_magnitude = movement.speed_multiplier

        # Attack
        if combat.should_attack:
            output.attack_direction = combat.aim_direction
            output.attack_active = True

        # Super
        if combat.should_super:
            output.super_direction = combat.aim_direction
            output.super_active = True

        # Special: ball actions override attack
        if decision.action_type == BotActionType.SCORE_GOAL:
            output.attack_direction = decision.aim_direction or combat.aim_direction
            output.attack_active = True  # Kick ball

        elif decision.action_type == BotActionType.PASS_BALL:
            output.attack_direction = decision.aim_direction or combat.aim_direction
            output.attack_active = True  # Pass

        # Debug info
        output.current_action = decision.reason or decision.action_type.value
        output.strategy_phase = self._strategy.get_phase() if self._strategy else "none"
        output.danger_level = self._threat_analyzer.danger_level
        if combat.target_entity:
            output.target_name = combat.target_entity.name

        return output

    def _find_entity(self, game_state: GameState,
                     entity_id: int) -> Optional[object]:
        """Find entity by ID in game state."""
        for enemy in game_state.all_enemies_visible:
            if enemy.entity_id == entity_id:
                return enemy
        for ally in game_state.all_allies:
            if ally.entity_id == entity_id:
                return ally
        return None

    def _update_stats(self, game_state: GameState,
                      decision: BotAction, combat: CombatAction):
        """Update match statistics."""
        self._stats.total_ticks += 1

        if combat.should_attack:
            self._stats.shots_fired += 1
        if combat.should_super:
            self._stats.supers_used += 1
        if decision.action_type == BotActionType.RETREAT:
            self._stats.retreats += 1
        if decision.action_type == BotActionType.ATTACK:
            self._stats.engagements += 1

        self._stats.avg_danger = (
            self._stats.avg_danger * 0.99 +
            self._threat_analyzer.danger_level * 0.01
        )


@dataclass
class MatchStats:
    """Statistics collected during a match for analysis."""
    total_ticks: int = 0
    shots_fired: int = 0
    supers_used: int = 0
    retreats: int = 0
    engagements: int = 0
    kills: int = 0
    deaths: int = 0
    damage_dealt: int = 0
    damage_taken: int = 0
    avg_danger: float = 0.0
    final_placement: int = 0
    goals_scored: int = 0
    assists: int = 0
    cubes_collected: int = 0

    @property
    def survival_time(self) -> float:
        """Total survival time in seconds."""
        return self.total_ticks / 20.0

    @property
    def shots_per_second(self) -> float:
        if self.survival_time <= 0:
            return 0.0
        return self.shots_fired / self.survival_time

    @property
    def kd_ratio(self) -> float:
        if self.deaths == 0:
            return float(self.kills)
        return self.kills / self.deaths

    def to_dict(self) -> dict:
        """Export stats as dictionary for analysis."""
        return {
            "total_ticks": self.total_ticks,
            "survival_time_s": self.survival_time,
            "shots_fired": self.shots_fired,
            "shots_per_second": self.shots_per_second,
            "supers_used": self.supers_used,
            "retreats": self.retreats,
            "engagements": self.engagements,
            "kills": self.kills,
            "deaths": self.deaths,
            "kd_ratio": self.kd_ratio,
            "damage_dealt": self.damage_dealt,
            "damage_taken": self.damage_taken,
            "avg_danger_level": self.avg_danger,
            "final_placement": self.final_placement,
            "goals_scored": self.goals_scored,
            "assists": self.assists,
            "cubes_collected": self.cubes_collected,
        }
