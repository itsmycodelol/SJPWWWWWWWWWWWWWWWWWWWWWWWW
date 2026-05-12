# Brawl Stars AI Bot - Balance Testing Framework

Advanced AI bot framework designed for internal game balance testing, AI research, and mechanics analysis in Brawl Stars.

## Architecture

```
brawlstars_ai/
├── core/               # Core utilities, math, vectors, configuration
├── game_state/         # Game state analysis, entity tracking, map awareness
├── movement/           # Movement AI, dodging, positioning, pathfinding
├── combat/             # Aiming, shooting, target selection, prediction
├── decision/           # Decision-making engine (Utility AI + Behavior Trees)
├── strategies/         # Game mode strategies (Showdown, Brawl Ball, etc.)
├── adaptation/         # Opponent modeling, adaptive learning
└── bot_controller.py   # Main bot controller orchestrating all systems
```

## Features

- **Real-time Game State Analysis** - Entity tracking, threat detection, map awareness
- **Advanced Movement AI** - Dodging, bush checking, wall hugging, optimal positioning
- **Predictive Aiming** - Lead shots, projectile prediction, target prioritization
- **Utility-based Decision Making** - Dynamic priority scoring with context awareness
- **Mode-specific Strategies**:
  - Solo Showdown: box collection, bush camping detection, survival tactics
  - Brawl Ball: passing, dribbling, goal scoring, defensive positioning
- **Adaptive Learning** - Opponent behavior modeling, strategy counter-adaptation

## Usage

```python
from brawlstars_ai.bot_controller import BotController
from brawlstars_ai.core.config import BotConfig

config = BotConfig(game_mode="solo_showdown", brawler="shelly")
bot = BotController(config)

# Game loop
while game.is_running():
    game_state = game.get_state()
    action = bot.update(game_state)
    game.execute(action)
```

## Purpose

This bot is designed **exclusively** for:
- Internal balance testing and QA
- AI research and behavioral analysis
- Game mechanics investigation
- Matchmaking stress testing

## Requirements

- Python 3.10+
- NumPy (vector math and calculations)
