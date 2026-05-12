"""Brawl Ball strategy - teamwork, passing, scoring goals.

Roles:
- BALL_CARRIER: Has the ball, tries to score or pass
- ATTACKER: Clears path for carrier, pressures enemy goal
- DEFENDER: Protects own goal, tackles ball carrier

Phases:
- KICKOFF: Initial rush/setup
- OFFENSE: Team has ball possession
- DEFENSE: Enemy has ball or ball is contested
- SCORING_OPPORTUNITY: Clear path to goal
"""

from __future__ import annotations
from enum import Enum
from typing import Optional

from brawlstars_ai.core.vector2 import Vector2
from brawlstars_ai.core.config import BotConfig
from brawlstars_ai.core.constants import (
    BALL_KICK_RANGE, GOAL_WIDTH, FIELD_LENGTH, BALL_PICKUP_RADIUS
)
from brawlstars_ai.game_state.game_state import GameState, GoalInfo
from brawlstars_ai.game_state.entities import BrawlerEntity, BallEntity, Team
from brawlstars_ai.game_state.threat_analyzer import ThreatAnalyzer
from brawlstars_ai.decision.behavior_nodes import BotAction, BotActionType
from brawlstars_ai.strategies.base_strategy import BaseStrategy


class BrawlBallPhase(Enum):
    KICKOFF = "kickoff"
    OFFENSE = "offense"
    DEFENSE = "defense"
    SCORING = "scoring_opportunity"


class BrawlBallRole(Enum):
    BALL_CARRIER = "ball_carrier"
    ATTACKER = "attacker"
    DEFENDER = "defender"


class BrawlBallStrategy(BaseStrategy):
    """Complete Brawl Ball strategy with team coordination.

    Key behaviors:
    - Ball carrier: dribble toward goal, pass if pressured, shoot if open
    - Attacker: clear enemies blocking path, create passing lanes
    - Defender: mark enemy ball carrier, protect goal, intercept passes
    - Scoring: detect open goal opportunities, trick shots
    """

    def __init__(self, config: BotConfig):
        super().__init__(config)
        self._phase: BrawlBallPhase = BrawlBallPhase.KICKOFF
        self._role: BrawlBallRole = BrawlBallRole.ATTACKER
        self._kickoff_timer: float = 0.0
        self._last_possession_change: float = 0.0
        self._score_attempts: int = 0

        # Goal positions (set when game starts)
        self._our_goal: Optional[Vector2] = None
        self._enemy_goal: Optional[Vector2] = None

    def update(self, game_state: GameState,
               threat_analyzer: ThreatAnalyzer) -> Optional[BotAction]:
        """Update Brawl Ball strategy."""
        if not game_state.self_entity:
            return None

        # Initialize goal positions
        self._setup_goals(game_state)

        # Update phase and role
        self._update_phase(game_state)
        self._update_role(game_state)

        # Role-based strategy
        if self._role == BrawlBallRole.BALL_CARRIER:
            return self._ball_carrier_strategy(game_state, threat_analyzer)
        elif self._role == BrawlBallRole.ATTACKER:
            return self._attacker_strategy(game_state, threat_analyzer)
        else:
            return self._defender_strategy(game_state, threat_analyzer)

    def get_objective_position(self, game_state: GameState) -> Optional[Vector2]:
        """Get objective based on current role."""
        if self._role == BrawlBallRole.BALL_CARRIER:
            return self._enemy_goal
        elif self._role == BrawlBallRole.DEFENDER:
            return self._our_goal
        else:
            # Attacker: position between ball and enemy goal
            if game_state.ball and self._enemy_goal:
                ball_pos = game_state.ball.position
                mid = ball_pos.lerp(self._enemy_goal, 0.4)
                return mid
        return None

    def get_phase(self) -> str:
        return f"{self._phase.value}_{self._role.value}"

    def reset(self):
        self._phase = BrawlBallPhase.KICKOFF
        self._role = BrawlBallRole.ATTACKER
        self._kickoff_timer = 0.0
        self._score_attempts = 0
        self._our_goal = None
        self._enemy_goal = None

    # --- Phase and role management ---

    def _setup_goals(self, game_state: GameState):
        """Initialize goal positions from game state."""
        if self._our_goal and self._enemy_goal:
            return

        if game_state.goals:
            for goal in game_state.goals:
                if goal.team == Team.SELF or goal.team == Team.ALLY:
                    self._our_goal = goal.position
                elif goal.team == Team.ENEMY:
                    self._enemy_goal = goal.position

        # Fallback defaults if goals not in state
        if not self._our_goal:
            self._our_goal = Vector2(game_state.map_width / 2, 2.0)
        if not self._enemy_goal:
            self._enemy_goal = Vector2(game_state.map_width / 2,
                                       game_state.map_height - 2.0)

    def _update_phase(self, game_state: GameState):
        """Determine current game phase."""
        ball = game_state.ball
        self_entity = game_state.self_entity

        # Kickoff at start
        if game_state.elapsed_time < 2.0:
            self._phase = BrawlBallPhase.KICKOFF
            return

        if not ball:
            self._phase = BrawlBallPhase.DEFENSE
            return

        # Check possession
        if self._we_have_ball(game_state):
            # Check if we have scoring opportunity
            if self._has_scoring_opportunity(game_state):
                self._phase = BrawlBallPhase.SCORING
            else:
                self._phase = BrawlBallPhase.OFFENSE
        else:
            self._phase = BrawlBallPhase.DEFENSE

    def _update_role(self, game_state: GameState):
        """Determine our role based on ball state and team positions."""
        self_entity = game_state.self_entity
        ball = game_state.ball

        if not ball or not self_entity:
            self._role = BrawlBallRole.DEFENDER
            return

        # If we have the ball, we're the carrier
        if self_entity.has_ball:
            self._role = BrawlBallRole.BALL_CARRIER
            return

        # If ally has the ball, we support
        ally_has_ball = any(a.has_ball for a in game_state.all_allies)
        if ally_has_ball:
            # Be attacker (clear path) or defender based on position
            if self._enemy_goal:
                dist_to_enemy_goal = self_entity.position.distance_to(self._enemy_goal)
                if dist_to_enemy_goal < FIELD_LENGTH * 0.6:
                    self._role = BrawlBallRole.ATTACKER
                else:
                    self._role = BrawlBallRole.DEFENDER
            else:
                self._role = BrawlBallRole.ATTACKER
            return

        # Ball is free or enemy has it
        if ball.is_held and ball.holder_id is not None:
            # Enemy has ball - defend
            self._role = BrawlBallRole.DEFENDER
        else:
            # Ball is free - closest goes for it
            our_dist = self_entity.position.distance_to(ball.position)
            ally_closer = any(
                a.position.distance_to(ball.position) < our_dist
                for a in game_state.all_allies
            )
            if ally_closer:
                self._role = BrawlBallRole.ATTACKER
            else:
                self._role = BrawlBallRole.ATTACKER  # Go get the ball

    # --- Role strategies ---

    def _ball_carrier_strategy(self, game_state: GameState,
                               threat_analyzer: ThreatAnalyzer) -> Optional[BotAction]:
        """Strategy when we have the ball."""
        self_entity = game_state.self_entity
        self_pos = self_entity.position

        # Check if we can score directly
        if self._can_score_directly(game_state):
            return BotAction(
                action_type=BotActionType.SCORE_GOAL,
                target_position=self._enemy_goal,
                aim_direction=(self._enemy_goal - self_pos).normalized if self._enemy_goal else None,
                priority=1.0,
                reason="direct_score"
            )

        # Check if we should pass (under pressure)
        if threat_analyzer.danger_level > 0.6:
            pass_target = self._find_pass_target(game_state)
            if pass_target:
                return BotAction(
                    action_type=BotActionType.PASS_BALL,
                    target_position=pass_target.position,
                    target_entity_id=pass_target.entity_id,
                    aim_direction=(pass_target.position - self_pos).normalized,
                    priority=0.85,
                    reason="pressure_pass"
                )

        # Check if ally is in better scoring position
        better_ally = self._find_better_positioned_ally(game_state)
        if better_ally:
            return BotAction(
                action_type=BotActionType.PASS_BALL,
                target_position=better_ally.position,
                target_entity_id=better_ally.entity_id,
                aim_direction=(better_ally.position - self_pos).normalized,
                priority=0.8,
                reason="strategic_pass"
            )

        # Dribble toward goal
        dribble_target = self._calculate_dribble_path(game_state)
        if dribble_target:
            return BotAction(
                action_type=BotActionType.DRIBBLE,
                target_position=dribble_target,
                priority=0.75,
                reason="dribble_to_goal"
            )

        # Default: move toward enemy goal
        if self._enemy_goal:
            return BotAction(
                action_type=BotActionType.MOVE_TO,
                target_position=self._enemy_goal,
                priority=0.7,
                reason="advance_with_ball"
            )

        return None

    def _attacker_strategy(self, game_state: GameState,
                           threat_analyzer: ThreatAnalyzer) -> Optional[BotAction]:
        """Strategy when supporting ball carrier or contesting."""
        self_entity = game_state.self_entity
        self_pos = self_entity.position
        ball = game_state.ball

        # If ball is free and we're close - pick it up
        if ball and ball.is_free:
            dist_to_ball = self_pos.distance_to(ball.position)
            if dist_to_ball < 5.0:
                return BotAction(
                    action_type=BotActionType.PICK_UP_BALL,
                    target_position=ball.position,
                    priority=0.85,
                    reason="pickup_free_ball"
                )

        # If ally has ball - clear enemies in their path
        ally_carrier = self._get_ally_carrier(game_state)
        if ally_carrier and self._enemy_goal:
            # Find enemies between carrier and goal
            blocking_enemy = self._find_blocking_enemy(game_state, ally_carrier)
            if blocking_enemy and self_entity.has_ammo:
                return BotAction(
                    action_type=BotActionType.ATTACK,
                    target_position=blocking_enemy.position,
                    target_entity_id=blocking_enemy.entity_id,
                    priority=0.8,
                    reason="clear_path_for_carrier"
                )

            # Position for receiving a pass
            pass_pos = self._find_receiving_position(game_state, ally_carrier)
            if pass_pos:
                return BotAction(
                    action_type=BotActionType.MOVE_TO,
                    target_position=pass_pos,
                    priority=0.65,
                    reason="position_for_pass"
                )

        # Attack nearest enemy
        enemies = game_state.all_enemies_visible
        if enemies and self_entity.has_ammo:
            nearest = min(enemies, key=lambda e: self_pos.distance_sq_to(e.position))
            dist = self_pos.distance_to(nearest.position)
            if dist < self_entity.attack_range:
                return BotAction(
                    action_type=BotActionType.ATTACK,
                    target_position=nearest.position,
                    target_entity_id=nearest.entity_id,
                    priority=0.6,
                    reason="attack_nearest"
                )

        # Move toward ball / offensive position
        if ball:
            offensive_pos = ball.position.lerp(self._enemy_goal, 0.3) if self._enemy_goal else ball.position
            return BotAction(
                action_type=BotActionType.MOVE_TO,
                target_position=offensive_pos,
                priority=0.5,
                reason="offensive_position"
            )

        return None

    def _defender_strategy(self, game_state: GameState,
                           threat_analyzer: ThreatAnalyzer) -> Optional[BotAction]:
        """Strategy when defending our goal."""
        self_entity = game_state.self_entity
        self_pos = self_entity.position
        ball = game_state.ball

        # Priority 1: Attack enemy ball carrier
        enemy_carrier = self._get_enemy_carrier(game_state)
        if enemy_carrier and self_entity.has_ammo:
            dist = self_pos.distance_to(enemy_carrier.position)
            if dist < self_entity.attack_range:
                return BotAction(
                    action_type=BotActionType.ATTACK,
                    target_position=enemy_carrier.position,
                    target_entity_id=enemy_carrier.entity_id,
                    priority=0.9,
                    reason="tackle_carrier"
                )
            # Chase carrier if they're heading to our goal
            if self._our_goal:
                carrier_to_goal = enemy_carrier.position.distance_to(self._our_goal)
                if carrier_to_goal < FIELD_LENGTH * 0.5:
                    return BotAction(
                        action_type=BotActionType.CHASE,
                        target_position=enemy_carrier.position,
                        target_entity_id=enemy_carrier.entity_id,
                        priority=0.85,
                        reason="chase_carrier"
                    )

        # Priority 2: Pick up free ball in our half
        if ball and ball.is_free and self._our_goal:
            ball_in_our_half = ball.position.distance_to(self._our_goal) < FIELD_LENGTH * 0.5
            if ball_in_our_half:
                dist_to_ball = self_pos.distance_to(ball.position)
                if dist_to_ball < 8.0:
                    return BotAction(
                        action_type=BotActionType.PICK_UP_BALL,
                        target_position=ball.position,
                        priority=0.8,
                        reason="defensive_pickup"
                    )

        # Priority 3: Position between enemy carrier and our goal
        if enemy_carrier and self._our_goal:
            block_pos = enemy_carrier.position.lerp(self._our_goal, 0.4)
            dist_to_block = self_pos.distance_to(block_pos)
            if dist_to_block > 2.0:
                return BotAction(
                    action_type=BotActionType.DEFEND_GOAL,
                    target_position=block_pos,
                    priority=0.75,
                    reason="block_carrier_path"
                )

        # Priority 4: Defend goal area
        if self._our_goal:
            goal_dist = self_pos.distance_to(self._our_goal)
            if goal_dist > 6.0:
                # Move back toward goal
                defend_pos = self_pos.lerp(self._our_goal, 0.3)
                return BotAction(
                    action_type=BotActionType.DEFEND_GOAL,
                    target_position=defend_pos,
                    priority=0.6,
                    reason="return_to_goal"
                )

        # Priority 5: Attack enemies threatening goal
        enemies = game_state.all_enemies_visible
        if enemies and self_entity.has_ammo and self._our_goal:
            # Target enemy closest to our goal
            closest_to_goal = min(
                enemies,
                key=lambda e: e.position.distance_to(self._our_goal)
            )
            if self_pos.distance_to(closest_to_goal.position) < self_entity.attack_range:
                return BotAction(
                    action_type=BotActionType.ATTACK,
                    target_position=closest_to_goal.position,
                    target_entity_id=closest_to_goal.entity_id,
                    priority=0.65,
                    reason="defend_attack"
                )

        return None

    # --- Scoring logic ---

    def _can_score_directly(self, game_state: GameState) -> bool:
        """Check if we can kick the ball directly into the goal."""
        if not game_state.self_entity or not self._enemy_goal:
            return False

        self_pos = game_state.self_entity.position
        goal_pos = self._enemy_goal
        dist_to_goal = self_pos.distance_to(goal_pos)

        # Must be within kick range
        if dist_to_goal > BALL_KICK_RANGE:
            return False

        # Check if path to goal is clear (no walls)
        # Simple check: any enemy very close to goal blocking?
        enemies = game_state.all_enemies_visible
        goal_blocked = False

        for enemy in enemies:
            # Is enemy between us and goal?
            to_goal = (goal_pos - self_pos).normalized
            to_enemy = enemy.position - self_pos
            projection = to_enemy.dot(to_goal)

            if 0 < projection < dist_to_goal:
                perp_dist = abs(to_enemy.cross(to_goal))
                if perp_dist < 1.5:  # Enemy blocking the shot
                    goal_blocked = True
                    break

        return not goal_blocked

    def _has_scoring_opportunity(self, game_state: GameState) -> bool:
        """Check if there's a clear scoring opportunity."""
        if not game_state.self_entity or not game_state.self_entity.has_ball:
            return False

        # Direct score possible
        if self._can_score_directly(game_state):
            return True

        # Very close to goal with no defenders
        if self._enemy_goal:
            dist = game_state.self_entity.position.distance_to(self._enemy_goal)
            if dist < BALL_KICK_RANGE * 1.2:
                enemies_near_goal = sum(
                    1 for e in game_state.all_enemies_visible
                    if e.position.distance_to(self._enemy_goal) < 4.0
                )
                if enemies_near_goal == 0:
                    return True

        return False

    # --- Ball management helpers ---

    def _we_have_ball(self, game_state: GameState) -> bool:
        """Check if our team has ball possession."""
        if game_state.self_entity and game_state.self_entity.has_ball:
            return True
        return any(a.has_ball for a in game_state.all_allies)

    def _get_ally_carrier(self, game_state: GameState) -> Optional[BrawlerEntity]:
        """Get the ally who has the ball."""
        for ally in game_state.all_allies:
            if ally.has_ball:
                return ally
        return None

    def _get_enemy_carrier(self, game_state: GameState) -> Optional[BrawlerEntity]:
        """Get the enemy who has the ball."""
        for enemy in game_state.all_enemies_visible:
            if enemy.has_ball:
                return enemy
        return None

    def _find_pass_target(self, game_state: GameState) -> Optional[BrawlerEntity]:
        """Find best ally to pass to."""
        allies = game_state.all_allies
        if not allies or not game_state.self_entity:
            return None

        self_pos = game_state.self_entity.position
        best_ally = None
        best_score = -float('inf')

        for ally in allies:
            score = 0.0
            dist = self_pos.distance_to(ally.position)

            # Must be within pass range
            if dist > BALL_KICK_RANGE * 0.9:
                continue

            # Closer to enemy goal is better
            if self._enemy_goal:
                ally_goal_dist = ally.position.distance_to(self._enemy_goal)
                our_goal_dist = self_pos.distance_to(self._enemy_goal)
                if ally_goal_dist < our_goal_dist:
                    score += 2.0

            # Not heavily marked by enemies
            enemies_near_ally = sum(
                1 for e in game_state.all_enemies_visible
                if e.position.distance_to(ally.position) < 3.0
            )
            score -= enemies_near_ally * 1.0

            # Has clear path (no enemies blocking pass lane)
            pass_blocked = self._is_pass_blocked(game_state, self_pos, ally.position)
            if pass_blocked:
                score -= 3.0

            if score > best_score:
                best_score = score
                best_ally = ally

        return best_ally if best_score > 0 else None

    def _find_better_positioned_ally(self, game_state: GameState) -> Optional[BrawlerEntity]:
        """Find ally in a significantly better scoring position."""
        if not self._enemy_goal or not game_state.self_entity:
            return None

        self_pos = game_state.self_entity.position
        our_goal_dist = self_pos.distance_to(self._enemy_goal)

        for ally in game_state.all_allies:
            ally_goal_dist = ally.position.distance_to(self._enemy_goal)
            # Ally is significantly closer to goal
            if ally_goal_dist < our_goal_dist - 4.0:
                # And not heavily defended
                enemies_near = sum(
                    1 for e in game_state.all_enemies_visible
                    if e.position.distance_to(ally.position) < 3.0
                )
                if enemies_near < 2:
                    # And pass is possible
                    if not self._is_pass_blocked(game_state, self_pos, ally.position):
                        return ally
        return None

    def _is_pass_blocked(self, game_state: GameState,
                         from_pos: Vector2, to_pos: Vector2) -> bool:
        """Check if a pass lane is blocked by enemies."""
        pass_dir = (to_pos - from_pos).normalized
        pass_dist = from_pos.distance_to(to_pos)

        for enemy in game_state.all_enemies_visible:
            to_enemy = enemy.position - from_pos
            projection = to_enemy.dot(pass_dir)
            if 0 < projection < pass_dist:
                perp_dist = abs(to_enemy.cross(pass_dir))
                if perp_dist < 2.0:
                    return True
        return False

    def _calculate_dribble_path(self, game_state: GameState) -> Optional[Vector2]:
        """Calculate next position for dribbling toward goal."""
        if not game_state.self_entity or not self._enemy_goal:
            return None

        self_pos = game_state.self_entity.position
        to_goal = (self._enemy_goal - self_pos).normalized

        # Check direct path
        check_pos = self_pos + to_goal * 3.0
        enemies_blocking = sum(
            1 for e in game_state.all_enemies_visible
            if e.position.distance_to(check_pos) < 3.0
        )

        if enemies_blocking == 0:
            return check_pos

        # Try flanking angles
        for angle in [0.5, -0.5, 1.0, -1.0]:
            flank_dir = to_goal.rotate(angle)
            flank_pos = self_pos + flank_dir * 3.0
            enemies_at_flank = sum(
                1 for e in game_state.all_enemies_visible
                if e.position.distance_to(flank_pos) < 3.0
            )
            if enemies_at_flank == 0:
                return flank_pos

        # Fallback: move sideways
        perp = to_goal.perpendicular()
        return self_pos + perp * 2.0

    def _find_blocking_enemy(self, game_state: GameState,
                             carrier: BrawlerEntity) -> Optional[BrawlerEntity]:
        """Find enemy blocking the carrier's path to goal."""
        if not self._enemy_goal:
            return None

        carrier_to_goal = (self._enemy_goal - carrier.position).normalized
        carrier_goal_dist = carrier.position.distance_to(self._enemy_goal)

        closest_blocker = None
        closest_dist = float('inf')

        for enemy in game_state.all_enemies_visible:
            to_enemy = enemy.position - carrier.position
            projection = to_enemy.dot(carrier_to_goal)

            if 0 < projection < carrier_goal_dist:
                perp_dist = abs(to_enemy.cross(carrier_to_goal))
                if perp_dist < 3.0:
                    dist = game_state.self_entity.position.distance_to(enemy.position)
                    if dist < closest_dist:
                        closest_dist = dist
                        closest_blocker = enemy

        return closest_blocker

    def _find_receiving_position(self, game_state: GameState,
                                 carrier: BrawlerEntity) -> Optional[Vector2]:
        """Find position to receive a pass from carrier."""
        if not game_state.self_entity or not self._enemy_goal:
            return None

        self_pos = game_state.self_entity.position
        carrier_pos = carrier.position

        # Position ahead of carrier, toward goal, offset to the side
        to_goal = (self._enemy_goal - carrier_pos).normalized
        perp = to_goal.perpendicular()

        # Try both sides
        side = 1.0 if self_pos.dot(perp) > carrier_pos.dot(perp) else -1.0

        receive_pos = carrier_pos + to_goal * 4.0 + perp * side * 3.0

        # Validate position
        if game_state.is_tile_walkable(int(receive_pos.x), int(receive_pos.y)):
            return receive_pos

        # Fallback: just ahead of carrier
        return carrier_pos + to_goal * 4.0
