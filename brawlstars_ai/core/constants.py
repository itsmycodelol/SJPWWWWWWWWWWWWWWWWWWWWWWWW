"""Game constants and magic numbers."""

# Timing
GAME_TICK_RATE = 20  # ticks per second
TICK_DURATION = 1.0 / GAME_TICK_RATE

# Map
TILE_SIZE = 1.0
MAP_WIDTH_TILES = 40
MAP_HEIGHT_TILES = 40

# Movement
BASE_MOVE_SPEED = 2.73  # tiles per second (normal speed)
FAST_MOVE_SPEED = 3.13  # tiles per second (fast brawlers)
VERY_FAST_MOVE_SPEED = 3.47  # tiles per second (very fast)

# Combat
AMMO_MAX = 3
SUPER_CHARGE_FROM_HIT = 0.125  # fraction of super per hit dealt
SUPER_CHARGE_FROM_DAMAGE = 0.10  # fraction of super per hit taken

# Zones
POISON_DAMAGE_PER_SECOND = 500
POISON_INITIAL_DELAY = 120  # seconds before poison starts in showdown
POISON_SHRINK_INTERVAL = 5  # seconds between poison advances

# Showdown
POWER_CUBE_HEALTH_BONUS = 400
POWER_CUBE_DAMAGE_BONUS_PERCENT = 0.10
BOX_HEALTH = 3000

# Brawl Ball
BALL_KICK_RANGE = 5.0
BALL_KICK_SPEED = 12.0
GOAL_WIDTH = 5.0  # tiles
FIELD_LENGTH = 28.0  # tiles
BALL_PICKUP_RADIUS = 1.5  # tiles

# AI Thresholds
LOW_HEALTH_THRESHOLD = 0.3  # fraction of max health
CRITICAL_HEALTH_THRESHOLD = 0.15
SAFE_DISTANCE_TILES = 8.0
ENGAGE_DISTANCE_TILES = 6.0
BUSH_CHECK_RADIUS = 4.0
DODGE_TRIGGER_DISTANCE = 6.0

# Scoring weights for utility AI
WEIGHT_SURVIVAL = 1.0
WEIGHT_DAMAGE = 0.8
WEIGHT_OBJECTIVE = 0.9
WEIGHT_POSITIONING = 0.7
WEIGHT_RESOURCE = 0.6

# Pathfinding
PATHFIND_MAX_ITERATIONS = 500
PATHFIND_GRID_RESOLUTION = 0.5  # tiles per node

# Prediction
MAX_PREDICTION_TIME = 2.0  # seconds
VELOCITY_SMOOTHING = 0.3  # EMA factor for velocity estimation
