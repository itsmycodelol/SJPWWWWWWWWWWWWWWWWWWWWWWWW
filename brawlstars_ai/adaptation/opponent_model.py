"""Opponent modeling - tracks and predicts enemy behavior patterns."""

from __future__ import annotations
import math
from collections import deque
from dataclasses import dataclass, field
from enum import Enum
from typing import Optional

from brawlstars_ai.core.vector2 import Vector2
from brawlstars_ai.core.config import BotConfig
from brawlstars_ai.game_state.entities import BrawlerEntity, BrawlerState


class PlayStyle(Enum):
    """Detected opponent play style."""
    AGGRESSIVE = "aggressive"  # Pushes forward, always attacks
    DEFENSIVE = "defensive"  # Stays back, waits for opportunities
    BUSH_CAMPER = "bush_camper"  # Hides in bushes, ambushes
    SNIPER = "sniper"  # Stays at max range, pokes
    RUSHER = "rusher"  # Charges in at full speed
    JUKER = "juker"  # Highly unpredictable movement
    PASSIVE = "passive"  # Avoids fights, runs away
    BALANCED = "balanced"  # Mix of aggression and caution


class MovementPattern(Enum):
    """Detected movement patterns."""
    LINEAR = "linear"  # Moves in straight lines
    CIRCULAR = "circular"  # Circles around target
    ZIGZAG = "zigzag"  # Strafes left-right
    STATIONARY = "stationary"  # Barely moves
    ERRATIC = "erratic"  # Unpredictable rapid changes
    RETREATING = "retreating"  # Moving away
    ADVANCING = "advancing"  # Moving toward


@dataclass
class BehaviorEvent:
    """A recorded behavior event for pattern analysis."""
    timestamp: float
    event_type: str  # "attack", "dodge", "retreat", "advance", "bush_enter", "super_use"
    position: Vector2
    direction: Vector2 = field(default_factory=Vector2.zero)
    target_position: Optional[Vector2] = None


@dataclass
class OpponentProfile:
    """Behavioral profile of a specific opponent."""
    entity_id: int
    brawler_name: str = ""

    # Play style classification
    play_style: PlayStyle = PlayStyle.BALANCED
    style_confidence: float = 0.0  # 0-1 how sure we are

    # Movement analysis
    movement_pattern: MovementPattern = MovementPattern.LINEAR
    avg_speed: float = 2.73
    direction_change_frequency: float = 0.5  # changes per second
    dodge_reaction_time: float = 0.3  # estimated reaction time
    prefers_left_dodge: float = 0.5  # 0=always right, 1=always left

    # Combat behavior
    attack_frequency: float = 1.0  # attacks per second when in range
    accuracy_estimate: float = 0.5  # how accurate they are (0-1)
    preferred_range: float = 5.0  # tiles - where they like to fight
    super_usage_health_threshold: float = 0.5  # health% when they use super
    ammo_discipline: float = 0.5  # 0=spam, 1=conservative

    # Tactical behavior
    bush_affinity: float = 0.0  # how much they use bushes (0-1)
    aggression_level: float = 0.5  # 0=passive, 1=hyper-aggressive
    retreat_health_threshold: float = 0.3  # health% when they retreat
    third_party_tendency: float = 0.0  # how often they third-party

    # Patterns detected
    attack_patterns: list[Vector2] = field(default_factory=list)  # common aim directions
    dodge_patterns: list[Vector2] = field(default_factory=list)  # common dodge directions
    position_preferences: list[Vector2] = field(default_factory=list)  # preferred positions

    # Raw behavior history
    events: deque = field(default_factory=lambda: deque(maxlen=200))
    position_history: deque = field(default_factory=lambda: deque(maxlen=100))
    velocity_history: deque = field(default_factory=lambda: deque(maxlen=60))


class OpponentModel:
    """Builds and maintains behavioral models of all opponents.

    Tracks:
    - Movement patterns (direction changes, speed, dodging style)
    - Attack patterns (timing, accuracy, preferred angles)
    - Strategic patterns (aggression, positioning, retreats)
    - Habit detection (repeated behaviors)
    """

    def __init__(self, config: BotConfig):
        self.config = config
        self._profiles: dict[int, OpponentProfile] = {}
        self._pattern_detection_threshold = config.pattern_detection_threshold
        self._memory_window = config.memory_window

    def get_profile(self, entity_id: int) -> Optional[OpponentProfile]:
        """Get opponent's behavioral profile."""
        return self._profiles.get(entity_id)

    def get_or_create_profile(self, entity: BrawlerEntity) -> OpponentProfile:
        """Get existing or create new profile for an entity."""
        if entity.entity_id not in self._profiles:
            self._profiles[entity.entity_id] = OpponentProfile(
                entity_id=entity.entity_id,
                brawler_name=entity.name
            )
        return self._profiles[entity.entity_id]

    def update(self, enemies: list[BrawlerEntity], elapsed_time: float):
        """Update all opponent models with new observations."""
        for enemy in enemies:
            if not enemy.is_visible:
                continue
            profile = self.get_or_create_profile(enemy)
            self._record_observation(profile, enemy, elapsed_time)

    def record_event(self, entity_id: int, event_type: str,
                     position: Vector2, direction: Vector2 = None,
                     target_pos: Vector2 = None, timestamp: float = 0.0):
        """Record a specific behavior event."""
        profile = self._profiles.get(entity_id)
        if not profile:
            return

        event = BehaviorEvent(
            timestamp=timestamp,
            event_type=event_type,
            position=position,
            direction=direction or Vector2.zero(),
            target_position=target_pos
        )
        profile.events.append(event)

    def analyze_all(self):
        """Run full analysis on all tracked opponents."""
        for profile in self._profiles.values():
            self._analyze_play_style(profile)
            self._analyze_movement_pattern(profile)
            self._analyze_combat_behavior(profile)
            self._detect_patterns(profile)

    def predict_next_move(self, entity_id: int) -> Optional[Vector2]:
        """Predict where opponent will move next."""
        profile = self._profiles.get(entity_id)
        if not profile or not profile.velocity_history:
            return None

        # Use recent velocity trend
        recent_vels = list(profile.velocity_history)[-10:]
        if not recent_vels:
            return None

        # Weighted average (more recent = higher weight)
        weighted_vel = Vector2.zero()
        total_weight = 0.0
        for i, vel in enumerate(recent_vels):
            weight = (i + 1) / len(recent_vels)
            weighted_vel = weighted_vel + vel * weight
            total_weight += weight

        if total_weight > 0:
            predicted_vel = weighted_vel / total_weight
            # Account for movement pattern
            if profile.movement_pattern == MovementPattern.ZIGZAG:
                # They'll likely change direction
                predicted_vel = predicted_vel * 0.5
            elif profile.movement_pattern == MovementPattern.LINEAR:
                # They'll likely continue
                predicted_vel = predicted_vel * 1.2

            return predicted_vel

        return None

    def predict_dodge_direction(self, entity_id: int) -> Optional[Vector2]:
        """Predict which direction the opponent will dodge."""
        profile = self._profiles.get(entity_id)
        if not profile:
            return None

        # Use historical dodge preference
        if profile.dodge_patterns:
            # Most common dodge direction
            if profile.prefers_left_dodge > 0.6:
                return Vector2(0, 1)  # tends to dodge left
            elif profile.prefers_left_dodge < 0.4:
                return Vector2(0, -1)  # tends to dodge right
        return None

    def get_attack_timing(self, entity_id: int) -> float:
        """Estimate when opponent will next attack (seconds from now)."""
        profile = self._profiles.get(entity_id)
        if not profile or profile.attack_frequency <= 0:
            return 1.0

        return 1.0 / profile.attack_frequency

    def get_retreat_prediction(self, entity_id: int) -> float:
        """Predict at what health% the opponent will retreat."""
        profile = self._profiles.get(entity_id)
        if not profile:
            return 0.3
        return profile.retreat_health_threshold

    # --- Internal analysis ---

    def _record_observation(self, profile: OpponentProfile,
                           enemy: BrawlerEntity, elapsed_time: float):
        """Record a single frame observation."""
        pos = Vector2(enemy.position.x, enemy.position.y)
        profile.position_history.append((pos, elapsed_time))

        # Calculate velocity
        if len(profile.position_history) >= 2:
            prev_pos, prev_time = profile.position_history[-2]
            dt = elapsed_time - prev_time
            if dt > 0.01:
                vel = (pos - prev_pos) / dt
                profile.velocity_history.append(vel)

                # Update average speed
                speed = vel.magnitude
                profile.avg_speed = profile.avg_speed * 0.95 + speed * 0.05

        # Detect state changes as events
        if enemy.state == BrawlerState.ATTACKING:
            self.record_event(
                enemy.entity_id, "attack", pos,
                direction=enemy.facing_direction,
                timestamp=elapsed_time
            )
        elif enemy.state == BrawlerState.USING_SUPER:
            self.record_event(
                enemy.entity_id, "super_use", pos,
                timestamp=elapsed_time
            )

    def _analyze_play_style(self, profile: OpponentProfile):
        """Classify opponent's overall play style."""
        if len(profile.events) < 10:
            profile.play_style = PlayStyle.BALANCED
            profile.style_confidence = 0.1
            return

        # Count event types
        attack_count = sum(1 for e in profile.events if e.event_type == "attack")
        retreat_count = sum(1 for e in profile.events if e.event_type == "retreat")
        bush_count = sum(1 for e in profile.events if e.event_type == "bush_enter")
        advance_count = sum(1 for e in profile.events if e.event_type == "advance")

        total = len(profile.events)
        attack_rate = attack_count / total
        retreat_rate = retreat_count / total
        bush_rate = bush_count / total
        advance_rate = advance_count / total

        # Classify
        if attack_rate > 0.5 and advance_rate > 0.3:
            profile.play_style = PlayStyle.AGGRESSIVE
            profile.aggression_level = 0.8
        elif retreat_rate > 0.4:
            profile.play_style = PlayStyle.DEFENSIVE
            profile.aggression_level = 0.2
        elif bush_rate > 0.3:
            profile.play_style = PlayStyle.BUSH_CAMPER
            profile.bush_affinity = 0.8
        elif profile.preferred_range > 7.0 and attack_rate > 0.3:
            profile.play_style = PlayStyle.SNIPER
        elif advance_rate > 0.5 and profile.avg_speed > 3.0:
            profile.play_style = PlayStyle.RUSHER
            profile.aggression_level = 0.9
        elif profile.direction_change_frequency > 3.0:
            profile.play_style = PlayStyle.JUKER
        elif attack_rate < 0.2 and retreat_rate > 0.3:
            profile.play_style = PlayStyle.PASSIVE
            profile.aggression_level = 0.1
        else:
            profile.play_style = PlayStyle.BALANCED

        profile.style_confidence = min(1.0, len(profile.events) / 50.0)

    def _analyze_movement_pattern(self, profile: OpponentProfile):
        """Analyze movement pattern from velocity history."""
        if len(profile.velocity_history) < 20:
            return

        vels = list(profile.velocity_history)[-30:]

        # Calculate direction change frequency
        direction_changes = 0
        for i in range(1, len(vels)):
            if vels[i].dot(vels[i-1]) < 0:  # Changed direction
                direction_changes += 1

        dt_total = len(vels) * (1.0 / 20.0)
        if dt_total > 0:
            profile.direction_change_frequency = direction_changes / dt_total

        # Classify movement pattern
        avg_speed = sum(v.magnitude for v in vels) / len(vels)

        if avg_speed < 0.5:
            profile.movement_pattern = MovementPattern.STATIONARY
        elif profile.direction_change_frequency > 4.0:
            profile.movement_pattern = MovementPattern.ERRATIC
        elif profile.direction_change_frequency > 2.0:
            profile.movement_pattern = MovementPattern.ZIGZAG
        else:
            # Check if mostly one direction
            avg_vel = Vector2(
                sum(v.x for v in vels) / len(vels),
                sum(v.y for v in vels) / len(vels)
            )
            consistency = avg_vel.magnitude / max(0.1, avg_speed)
            if consistency > 0.7:
                profile.movement_pattern = MovementPattern.LINEAR
            else:
                profile.movement_pattern = MovementPattern.CIRCULAR

        # Dodge direction preference
        dodge_events = [e for e in profile.events if e.event_type == "dodge"]
        if len(dodge_events) >= 3:
            left_count = sum(1 for e in dodge_events if e.direction.x < 0)
            profile.prefers_left_dodge = left_count / len(dodge_events)

    def _analyze_combat_behavior(self, profile: OpponentProfile):
        """Analyze attack frequency and accuracy patterns."""
        attack_events = [e for e in profile.events if e.event_type == "attack"]
        if len(attack_events) < 5:
            return

        # Attack frequency
        if len(attack_events) >= 2:
            time_span = attack_events[-1].timestamp - attack_events[0].timestamp
            if time_span > 0:
                profile.attack_frequency = len(attack_events) / time_span

        # Preferred engagement range
        ranges = []
        for event in attack_events:
            if event.target_position:
                dist = event.position.distance_to(event.target_position)
                ranges.append(dist)
        if ranges:
            profile.preferred_range = sum(ranges) / len(ranges)

        # Ammo discipline (gaps between attack bursts)
        gaps = []
        for i in range(1, len(attack_events)):
            gap = attack_events[i].timestamp - attack_events[i-1].timestamp
            gaps.append(gap)
        if gaps:
            avg_gap = sum(gaps) / len(gaps)
            # High avg gap = conservative ammo usage
            profile.ammo_discipline = min(1.0, avg_gap / 2.0)

        # Super usage health threshold
        super_events = [e for e in profile.events if e.event_type == "super_use"]
        # This would need health data at time of super usage - approximation
        if super_events:
            profile.super_usage_health_threshold = 0.5  # placeholder

    def _detect_patterns(self, profile: OpponentProfile):
        """Detect repeated behavior patterns (habits)."""
        attack_events = [e for e in profile.events if e.event_type == "attack"]

        # Common attack angles
        if len(attack_events) >= self._pattern_detection_threshold:
            directions = [e.direction for e in attack_events if e.direction.magnitude > 0.1]
            if directions:
                # Cluster directions
                clusters = self._cluster_directions(directions)
                profile.attack_patterns = clusters[:5]

        # Common dodge directions
        dodge_events = [e for e in profile.events if e.event_type == "dodge"]
        if len(dodge_events) >= self._pattern_detection_threshold:
            directions = [e.direction for e in dodge_events if e.direction.magnitude > 0.1]
            if directions:
                clusters = self._cluster_directions(directions)
                profile.dodge_patterns = clusters[:3]

        # Retreat threshold detection
        retreat_events = [e for e in profile.events if e.event_type == "retreat"]
        if retreat_events:
            # Approximate based on when they start retreating
            profile.retreat_health_threshold = 0.35  # refined with actual health data

    def _cluster_directions(self, directions: list[Vector2],
                           tolerance: float = 0.5) -> list[Vector2]:
        """Simple clustering of direction vectors."""
        if not directions:
            return []

        clusters: list[tuple[Vector2, int]] = []

        for d in directions:
            merged = False
            for i, (center, count) in enumerate(clusters):
                if d.dot(center.normalized) > (1.0 - tolerance):
                    # Merge into existing cluster
                    new_center = Vector2(
                        (center.x * count + d.x) / (count + 1),
                        (center.y * count + d.y) / (count + 1)
                    )
                    clusters[i] = (new_center, count + 1)
                    merged = True
                    break
            if not merged:
                clusters.append((d, 1))

        # Sort by frequency
        clusters.sort(key=lambda c: c[1], reverse=True)
        return [c[0].normalized for c in clusters if c[1] >= 2]
