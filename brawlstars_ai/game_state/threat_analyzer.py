"""Threat analysis - evaluating danger from enemies and projectiles."""

from __future__ import annotations
from dataclasses import dataclass
from typing import Optional

from brawlstars_ai.core.vector2 import Vector2
from brawlstars_ai.core.constants import (
    DODGE_TRIGGER_DISTANCE, SAFE_DISTANCE_TILES,
    LOW_HEALTH_THRESHOLD, CRITICAL_HEALTH_THRESHOLD
)
from brawlstars_ai.game_state.entities import (
    BrawlerEntity, ProjectileEntity, Team
)


@dataclass
class ThreatInfo:
    """Information about a specific threat."""
    source_id: int
    threat_level: float  # 0-1 (1 = extreme danger)
    threat_position: Vector2
    threat_direction: Vector2  # direction threat is coming from
    time_to_impact: float  # seconds until threat reaches us
    damage_potential: int
    is_dodgeable: bool = True


@dataclass
class IncomingProjectile:
    """A projectile that will hit us if we don't move."""
    projectile: ProjectileEntity
    impact_time: float
    impact_position: Vector2
    dodge_direction: Vector2  # best direction to dodge


class ThreatAnalyzer:
    """Analyzes threats from enemies and projectiles in real-time."""

    def __init__(self):
        self._threats: list[ThreatInfo] = []
        self._incoming: list[IncomingProjectile] = []
        self._overall_danger: float = 0.0

    def analyze(self, self_entity: BrawlerEntity,
                enemies: list[BrawlerEntity],
                projectiles: list[ProjectileEntity]) -> float:
        """Analyze all threats and return overall danger level (0-1)."""
        self._threats.clear()
        self._incoming.clear()

        if not self_entity:
            self._overall_danger = 0.0
            return 0.0

        # Analyze enemy threats
        for enemy in enemies:
            if enemy.is_visible:
                threat = self._evaluate_enemy_threat(self_entity, enemy)
                if threat:
                    self._threats.append(threat)

        # Analyze incoming projectiles
        enemy_projectiles = [p for p in projectiles if p.team == Team.ENEMY]
        for proj in enemy_projectiles:
            incoming = self._evaluate_projectile_threat(self_entity, proj)
            if incoming:
                self._incoming.append(incoming)

        # Calculate overall danger
        self._overall_danger = self._calculate_overall_danger(self_entity)
        return self._overall_danger

    def get_most_dangerous_threat(self) -> Optional[ThreatInfo]:
        """Get the highest priority threat."""
        if not self._threats:
            return None
        return max(self._threats, key=lambda t: t.threat_level)

    def get_dodge_needed(self) -> Optional[IncomingProjectile]:
        """Get the most urgent projectile to dodge."""
        if not self._incoming:
            return None
        # Most urgent = shortest time to impact
        return min(self._incoming, key=lambda i: i.impact_time)

    def get_safe_direction(self, self_entity: BrawlerEntity) -> Optional[Vector2]:
        """Calculate best direction to move for safety."""
        if not self._threats and not self._incoming:
            return None

        # Weighted average of opposite threat directions
        safe_dir = Vector2.zero()
        total_weight = 0.0

        for threat in self._threats:
            away_dir = (self_entity.position - threat.threat_position).normalized
            weight = threat.threat_level
            safe_dir = safe_dir + away_dir * weight
            total_weight += weight

        for incoming in self._incoming:
            weight = 2.0 / max(0.1, incoming.impact_time)  # More urgent = higher weight
            safe_dir = safe_dir + incoming.dodge_direction * weight
            total_weight += weight

        if total_weight < 0.01:
            return None

        return (safe_dir / total_weight).normalized

    @property
    def danger_level(self) -> float:
        """Overall danger level 0-1."""
        return self._overall_danger

    @property
    def threats(self) -> list[ThreatInfo]:
        return self._threats

    @property
    def incoming_projectiles(self) -> list[IncomingProjectile]:
        return self._incoming

    @property
    def is_safe(self) -> bool:
        return self._overall_danger < 0.2

    @property
    def is_dangerous(self) -> bool:
        return self._overall_danger > 0.5

    @property
    def is_critical(self) -> bool:
        return self._overall_danger > 0.8

    # --- Private analysis methods ---

    def _evaluate_enemy_threat(self, self_entity: BrawlerEntity,
                               enemy: BrawlerEntity) -> Optional[ThreatInfo]:
        """Evaluate threat level from a single enemy."""
        distance = self_entity.position.distance_to(enemy.position)
        direction = (enemy.position - self_entity.position).normalized

        # Base threat from proximity (within attack range = high threat)
        range_threat = max(0.0, 1.0 - distance / (enemy.attack_range * 1.5))

        # Enemy has ammo and can attack
        ammo_threat = 0.5 if enemy.has_ammo else 0.1
        if enemy.is_full_ammo:
            ammo_threat = 1.0

        # Super threat
        super_threat = 0.3 if enemy.has_super else 0.0

        # Our health vulnerability
        health_factor = 1.0
        if self_entity.is_low_health:
            health_factor = 1.5
        if self_entity.is_critical_health:
            health_factor = 2.0

        # Enemy power advantage (showdown cubes)
        power_diff = enemy.power_cubes - self_entity.power_cubes
        power_factor = 1.0 + max(0, power_diff) * 0.15

        # Combined threat level
        threat_level = (
            range_threat * 0.4 +
            ammo_threat * 0.25 +
            super_threat * 0.15 +
            0.2  # base awareness
        ) * health_factor * power_factor

        threat_level = min(1.0, max(0.0, threat_level))

        if threat_level < 0.05:
            return None

        # Damage potential
        damage_potential = int(enemy.effective_damage_multiplier *
                              (enemy.ammo * 400))  # approximate

        # Time to reach us
        time_to_reach = distance / max(enemy.move_speed, 0.1)

        return ThreatInfo(
            source_id=enemy.entity_id,
            threat_level=threat_level,
            threat_position=enemy.position,
            threat_direction=direction,
            time_to_impact=time_to_reach,
            damage_potential=damage_potential,
            is_dodgeable=distance > 3.0
        )

    def _evaluate_projectile_threat(self, self_entity: BrawlerEntity,
                                    projectile: ProjectileEntity) -> Optional[IncomingProjectile]:
        """Check if a projectile will hit us and calculate dodge info."""
        # Vector from projectile to us
        to_self = self_entity.position - projectile.position
        proj_dir = projectile.direction.normalized

        # Project our position onto projectile path
        projection_length = to_self.dot(proj_dir)

        # If projectile already passed us or going away
        if projection_length < 0:
            return None

        # If projectile will expire before reaching us
        time_to_closest = projection_length / max(projectile.speed, 0.1)
        if time_to_closest > projectile.time_to_expire:
            return None

        # Closest point on projectile path to us
        closest_point = projectile.position + proj_dir * projection_length
        miss_distance = self_entity.position.distance_to(closest_point)

        # Check if it will hit (within hit radius + our radius)
        hit_radius = projectile.radius + 0.5  # our radius ~0.5 tiles
        if miss_distance > hit_radius:
            return None

        # Calculate best dodge direction (perpendicular to projectile path)
        perp = proj_dir.perpendicular()
        # Choose the perpendicular that moves us further from the projectile path
        if to_self.dot(perp) < 0:
            perp = -perp

        # Impact position
        impact_pos = closest_point

        return IncomingProjectile(
            projectile=projectile,
            impact_time=time_to_closest,
            impact_position=impact_pos,
            dodge_direction=perp
        )

    def _calculate_overall_danger(self, self_entity: BrawlerEntity) -> float:
        """Calculate overall danger level from all threats."""
        if not self._threats and not self._incoming:
            return 0.0

        # Maximum threat from enemies
        max_enemy_threat = max((t.threat_level for t in self._threats), default=0.0)

        # Incoming projectile urgency
        projectile_danger = 0.0
        if self._incoming:
            min_impact_time = min(i.impact_time for i in self._incoming)
            projectile_danger = min(1.0, 1.0 / max(0.1, min_impact_time))

        # Number of threats amplifier
        num_threats = len(self._threats)
        multi_threat_bonus = min(0.3, num_threats * 0.1)

        # Health vulnerability
        health_vuln = 0.0
        if self_entity.is_critical_health:
            health_vuln = 0.4
        elif self_entity.is_low_health:
            health_vuln = 0.2

        danger = max(max_enemy_threat, projectile_danger) + multi_threat_bonus + health_vuln
        return min(1.0, max(0.0, danger))
