"""Map analysis - pathfinding, cover detection, chokepoints, strategic positions."""

from __future__ import annotations
import heapq
from dataclasses import dataclass, field
from typing import Optional

from brawlstars_ai.core.vector2 import Vector2
from brawlstars_ai.core.constants import PATHFIND_MAX_ITERATIONS, PATHFIND_GRID_RESOLUTION


@dataclass
class CoverSpot:
    """A position providing cover from enemies."""
    position: Vector2
    wall_direction: Vector2  # direction to the wall
    cover_quality: float = 0.0  # 0-1, how good the cover is


@dataclass
class StrategicPoint:
    """A strategically important position on the map."""
    position: Vector2
    point_type: str = "chokepoint"  # chokepoint, highground, flank, camping
    value: float = 0.5  # 0-1 importance


class MapAnalyzer:
    """Analyzes the map for pathfinding, cover, and strategic positions."""

    def __init__(self, width: int, height: int):
        self.width = width
        self.height = height
        self.walls: set[tuple[int, int]] = set()
        self.bushes: set[tuple[int, int]] = set()
        self.destructible: set[tuple[int, int]] = set()

        # Cached analysis results
        self._cover_spots: list[CoverSpot] = []
        self._strategic_points: list[StrategicPoint] = []
        self._chokepoints: list[Vector2] = []
        self._open_areas: list[Vector2] = []
        self._analyzed = False

    def load_map(self, walls: set, bushes: set, destructible: set = None):
        """Load map data."""
        self.walls = walls
        self.bushes = bushes
        self.destructible = destructible or set()
        self._analyzed = False

    def analyze(self):
        """Run full map analysis (call once at start or when map changes)."""
        self._find_cover_spots()
        self._find_strategic_points()
        self._find_chokepoints()
        self._find_open_areas()
        self._analyzed = True

    def is_walkable(self, x: int, y: int) -> bool:
        """Check if tile is walkable."""
        if x < 0 or x >= self.width or y < 0 or y >= self.height:
            return False
        return (x, y) not in self.walls

    def is_bush(self, x: int, y: int) -> bool:
        """Check if tile is a bush."""
        return (x, y) in self.bushes

    def has_line_of_sight(self, start: Vector2, end: Vector2) -> bool:
        """Check if there's a clear line of sight between two points (no walls)."""
        dx = end.x - start.x
        dy = end.y - start.y
        distance = start.distance_to(end)
        if distance < 0.1:
            return True

        steps = int(distance * 2) + 1
        for i in range(steps + 1):
            t = i / steps
            check_x = int(start.x + dx * t)
            check_y = int(start.y + dy * t)
            if (check_x, check_y) in self.walls:
                return False
        return True

    def find_path(self, start: Vector2, goal: Vector2,
                  avoid_bushes: bool = False,
                  avoid_open: bool = False) -> list[Vector2]:
        """A* pathfinding from start to goal.

        Args:
            start: Starting position
            goal: Target position
            avoid_bushes: Add cost to bush tiles (for avoiding ambush)
            avoid_open: Add cost to open tiles (for staying in cover)

        Returns:
            List of waypoints from start to goal, empty if no path found.
        """
        start_node = (int(start.x), int(start.y))
        goal_node = (int(goal.x), int(goal.y))

        if not self.is_walkable(goal_node[0], goal_node[1]):
            # Find nearest walkable tile to goal
            goal_node = self._nearest_walkable(goal_node)
            if goal_node is None:
                return []

        # A* search
        open_set: list[tuple[float, tuple[int, int]]] = []
        heapq.heappush(open_set, (0.0, start_node))
        came_from: dict[tuple[int, int], Optional[tuple[int, int]]] = {start_node: None}
        g_score: dict[tuple[int, int], float] = {start_node: 0.0}

        iterations = 0
        while open_set and iterations < PATHFIND_MAX_ITERATIONS:
            iterations += 1
            _, current = heapq.heappop(open_set)

            if current == goal_node:
                return self._reconstruct_path(came_from, current)

            for neighbor in self._get_neighbors(current):
                # Calculate movement cost
                move_cost = 1.0
                if avoid_bushes and neighbor in self.bushes:
                    move_cost += 2.0
                if avoid_open and neighbor not in self.walls and neighbor not in self.bushes:
                    move_cost += 1.5

                # Diagonal movement costs slightly more
                dx = abs(neighbor[0] - current[0])
                dy = abs(neighbor[1] - current[1])
                if dx + dy == 2:
                    move_cost *= 1.414

                tentative_g = g_score[current] + move_cost

                if neighbor not in g_score or tentative_g < g_score[neighbor]:
                    g_score[neighbor] = tentative_g
                    h = self._heuristic(neighbor, goal_node)
                    f = tentative_g + h
                    heapq.heappush(open_set, (f, neighbor))
                    came_from[neighbor] = current

        return []  # No path found

    def find_cover_from(self, position: Vector2, threat_pos: Vector2,
                        max_distance: float = 6.0) -> list[CoverSpot]:
        """Find cover positions relative to a specific threat."""
        covers = []
        threat_dir = (threat_pos - position).normalized

        # Search in arc away from threat
        search_radius = int(max_distance)
        px, py = int(position.x), int(position.y)

        for dx in range(-search_radius, search_radius + 1):
            for dy in range(-search_radius, search_radius + 1):
                tx, ty = px + dx, py + dy
                if not self.is_walkable(tx, ty):
                    continue

                candidate = Vector2(tx + 0.5, ty + 0.5)
                dist = position.distance_to(candidate)
                if dist > max_distance or dist < 1.0:
                    continue

                # Check if this position has a wall between it and the threat
                if not self.has_line_of_sight(candidate, threat_pos):
                    cover_dir = (candidate - position).normalized
                    quality = max(0.0, -cover_dir.dot(threat_dir))  # Behind wall from threat
                    quality *= (1.0 - dist / max_distance)  # Closer is better
                    covers.append(CoverSpot(candidate, cover_dir, quality))

        covers.sort(key=lambda c: c.cover_quality, reverse=True)
        return covers[:10]

    def find_bush_positions(self, near: Vector2, radius: float = 8.0) -> list[Vector2]:
        """Find bush tiles near a position."""
        results = []
        px, py = int(near.x), int(near.y)
        r = int(radius)

        for dx in range(-r, r + 1):
            for dy in range(-r, r + 1):
                tx, ty = px + dx, py + dy
                if (tx, ty) in self.bushes and self.is_walkable(tx, ty):
                    pos = Vector2(tx + 0.5, ty + 0.5)
                    if near.distance_to(pos) <= radius:
                        results.append(pos)

        return results

    def get_open_tiles_around(self, position: Vector2, radius: float = 3.0) -> int:
        """Count open (non-wall, non-bush) tiles around a position."""
        count = 0
        px, py = int(position.x), int(position.y)
        r = int(radius)

        for dx in range(-r, r + 1):
            for dy in range(-r, r + 1):
                tx, ty = px + dx, py + dy
                if (self.is_walkable(tx, ty) and
                        (tx, ty) not in self.bushes and
                        Vector2(tx, ty).distance_to(position) <= radius):
                    count += 1
        return count

    def get_nearest_wall_direction(self, position: Vector2) -> Optional[Vector2]:
        """Get direction to nearest wall for cover."""
        min_dist = float('inf')
        nearest_wall_pos = None
        px, py = int(position.x), int(position.y)

        for dx in range(-4, 5):
            for dy in range(-4, 5):
                tx, ty = px + dx, py + dy
                if (tx, ty) in self.walls:
                    wall_pos = Vector2(tx + 0.5, ty + 0.5)
                    dist = position.distance_to(wall_pos)
                    if dist < min_dist:
                        min_dist = dist
                        nearest_wall_pos = wall_pos

        if nearest_wall_pos:
            return (nearest_wall_pos - position).normalized
        return None

    # --- Private methods ---

    def _get_neighbors(self, node: tuple[int, int]) -> list[tuple[int, int]]:
        """Get walkable neighbors (8-directional)."""
        x, y = node
        neighbors = []
        for dx in [-1, 0, 1]:
            for dy in [-1, 0, 1]:
                if dx == 0 and dy == 0:
                    continue
                nx, ny = x + dx, y + dy
                if self.is_walkable(nx, ny):
                    # For diagonal, ensure both adjacent tiles are walkable
                    if dx != 0 and dy != 0:
                        if not self.is_walkable(x + dx, y) or not self.is_walkable(x, y + dy):
                            continue
                    neighbors.append((nx, ny))
        return neighbors

    def _heuristic(self, a: tuple[int, int], b: tuple[int, int]) -> float:
        """Octile distance heuristic for A*."""
        dx = abs(a[0] - b[0])
        dy = abs(a[1] - b[1])
        return max(dx, dy) + 0.414 * min(dx, dy)

    def _reconstruct_path(self, came_from: dict, current: tuple[int, int]) -> list[Vector2]:
        """Reconstruct path from A* came_from map."""
        path = []
        while current is not None:
            path.append(Vector2(current[0] + 0.5, current[1] + 0.5))
            current = came_from[current]
        path.reverse()

        # Smooth path - remove unnecessary waypoints
        return self._smooth_path(path)

    def _smooth_path(self, path: list[Vector2]) -> list[Vector2]:
        """Remove redundant waypoints from path using line-of-sight checks."""
        if len(path) <= 2:
            return path

        smoothed = [path[0]]
        current_idx = 0

        while current_idx < len(path) - 1:
            # Find the furthest point we can see directly
            furthest = current_idx + 1
            for check_idx in range(len(path) - 1, current_idx, -1):
                if self.has_line_of_sight(path[current_idx], path[check_idx]):
                    furthest = check_idx
                    break
            smoothed.append(path[furthest])
            current_idx = furthest

        return smoothed

    def _nearest_walkable(self, tile: tuple[int, int]) -> Optional[tuple[int, int]]:
        """Find nearest walkable tile to a given tile."""
        for r in range(1, 6):
            for dx in range(-r, r + 1):
                for dy in range(-r, r + 1):
                    if abs(dx) == r or abs(dy) == r:
                        nx, ny = tile[0] + dx, tile[1] + dy
                        if self.is_walkable(nx, ny):
                            return (nx, ny)
        return None

    def _find_cover_spots(self):
        """Find all cover spots on the map."""
        self._cover_spots = []
        for y in range(1, self.height - 1):
            for x in range(1, self.width - 1):
                if not self.is_walkable(x, y):
                    continue
                # Check if adjacent to a wall
                for dx, dy in [(-1, 0), (1, 0), (0, -1), (0, 1)]:
                    if (x + dx, y + dy) in self.walls:
                        wall_dir = Vector2(dx, dy).normalized
                        quality = 0.5
                        # Better if near bush
                        if (x, y) in self.bushes:
                            quality += 0.2
                        self._cover_spots.append(
                            CoverSpot(Vector2(x + 0.5, y + 0.5), wall_dir, quality)
                        )
                        break

    def _find_strategic_points(self):
        """Find strategic positions on the map."""
        self._strategic_points = []
        # Center is strategic
        center = Vector2(self.width / 2, self.height / 2)
        self._strategic_points.append(StrategicPoint(center, "center", 0.7))

    def _find_chokepoints(self):
        """Find narrow passages on the map."""
        self._chokepoints = []
        for y in range(2, self.height - 2):
            for x in range(2, self.width - 2):
                if not self.is_walkable(x, y):
                    continue
                # Count walkable neighbors in a small area
                walkable = 0
                for dx in range(-1, 2):
                    for dy in range(-1, 2):
                        if self.is_walkable(x + dx, y + dy):
                            walkable += 1
                # If very few walkable, it's likely a chokepoint
                if 3 <= walkable <= 4:
                    self._chokepoints.append(Vector2(x + 0.5, y + 0.5))

    def _find_open_areas(self):
        """Find large open areas on the map."""
        self._open_areas = []
        step = 4
        for y in range(step, self.height - step, step):
            for x in range(step, self.width - step, step):
                pos = Vector2(x + 0.5, y + 0.5)
                open_count = self.get_open_tiles_around(pos, 3.0)
                if open_count > 30:
                    self._open_areas.append(pos)

    @property
    def cover_spots(self) -> list[CoverSpot]:
        if not self._analyzed:
            self.analyze()
        return self._cover_spots

    @property
    def chokepoints(self) -> list[Vector2]:
        if not self._analyzed:
            self.analyze()
        return self._chokepoints

    @property
    def open_areas(self) -> list[Vector2]:
        if not self._analyzed:
            self.analyze()
        return self._open_areas
