"""2D Vector math utilities for game calculations."""

from __future__ import annotations
import math
from dataclasses import dataclass


@dataclass(slots=True)
class Vector2:
    """Immutable 2D vector for position, velocity, and direction calculations."""
    x: float = 0.0
    y: float = 0.0

    def __add__(self, other: Vector2) -> Vector2:
        return Vector2(self.x + other.x, self.y + other.y)

    def __sub__(self, other: Vector2) -> Vector2:
        return Vector2(self.x - other.x, self.y - other.y)

    def __mul__(self, scalar: float) -> Vector2:
        return Vector2(self.x * scalar, self.y * scalar)

    def __rmul__(self, scalar: float) -> Vector2:
        return self.__mul__(scalar)

    def __truediv__(self, scalar: float) -> Vector2:
        if scalar == 0:
            return Vector2(0, 0)
        return Vector2(self.x / scalar, self.y / scalar)

    def __neg__(self) -> Vector2:
        return Vector2(-self.x, -self.y)

    @property
    def magnitude(self) -> float:
        """Length of the vector."""
        return math.sqrt(self.x * self.x + self.y * self.y)

    @property
    def sqr_magnitude(self) -> float:
        """Squared length (avoids sqrt for comparisons)."""
        return self.x * self.x + self.y * self.y

    @property
    def normalized(self) -> Vector2:
        """Unit vector in the same direction."""
        mag = self.magnitude
        if mag < 1e-8:
            return Vector2(0, 0)
        return Vector2(self.x / mag, self.y / mag)

    @property
    def angle(self) -> float:
        """Angle in radians from positive X axis."""
        return math.atan2(self.y, self.x)

    def dot(self, other: Vector2) -> float:
        """Dot product."""
        return self.x * other.x + self.y * other.y

    def cross(self, other: Vector2) -> float:
        """2D cross product (scalar)."""
        return self.x * other.y - self.y * other.x

    def distance_to(self, other: Vector2) -> float:
        """Euclidean distance to another point."""
        dx = self.x - other.x
        dy = self.y - other.y
        return math.sqrt(dx * dx + dy * dy)

    def distance_sq_to(self, other: Vector2) -> float:
        """Squared distance (faster for comparisons)."""
        dx = self.x - other.x
        dy = self.y - other.y
        return dx * dx + dy * dy

    def lerp(self, target: Vector2, t: float) -> Vector2:
        """Linear interpolation towards target."""
        t = max(0.0, min(1.0, t))
        return Vector2(
            self.x + (target.x - self.x) * t,
            self.y + (target.y - self.y) * t
        )

    def rotate(self, angle_rad: float) -> Vector2:
        """Rotate vector by angle in radians."""
        cos_a = math.cos(angle_rad)
        sin_a = math.sin(angle_rad)
        return Vector2(
            self.x * cos_a - self.y * sin_a,
            self.x * sin_a + self.y * cos_a
        )

    def perpendicular(self) -> Vector2:
        """Perpendicular vector (90 degrees CCW)."""
        return Vector2(-self.y, self.x)

    def reflect(self, normal: Vector2) -> Vector2:
        """Reflect vector off a surface with given normal."""
        d = 2.0 * self.dot(normal)
        return Vector2(self.x - d * normal.x, self.y - d * normal.y)

    def clamp_magnitude(self, max_mag: float) -> Vector2:
        """Clamp vector length to maximum."""
        if self.sqr_magnitude > max_mag * max_mag:
            return self.normalized * max_mag
        return Vector2(self.x, self.y)

    @staticmethod
    def from_angle(angle_rad: float, magnitude: float = 1.0) -> Vector2:
        """Create vector from angle and magnitude."""
        return Vector2(math.cos(angle_rad) * magnitude, math.sin(angle_rad) * magnitude)

    @staticmethod
    def zero() -> Vector2:
        return Vector2(0, 0)

    def to_tuple(self) -> tuple[float, float]:
        return (self.x, self.y)
