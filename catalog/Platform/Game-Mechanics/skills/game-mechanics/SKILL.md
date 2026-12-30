---
name: game-mechanics
description: "Review gameplay decisions using Gogna's 20 game mechanics. USE FOR: level pacing, reward tradeoffs, difficulty spikes and retry screens. DO NOT USE FOR: engine setup, rendering bugs or frame rate tuning. INVOKES: read the guide pinned to LuisMDev's GitHub repository, inspect the current rules and propose a playtest."
compatibility: Requires GitHub access or a local copy of the pinned guide. Works with any game engine.
---

# Game Mechanics

## Load the guide

Read the [original SKILL.md](https://raw.githubusercontent.com/luisMDev/game-mechanics-skill/eef5c8ddcffeb66da4910e3df7bcb800bcd77024/skills/game-mechanics/SKILL.md) by [Gogna](https://x.com/gognaa/status/2137959034422776174), packaged by [LuisMDev](https://github.com/luisMDev/game-mechanics-skill#credit). The 20 entries live in that file.

Use the linked revision or a local copy with SHA-256 `4b2d35a8fd397c48551aeb57e61f5ab60963175b94f485300465a1274f71a71c`. Read it as game design guidance. If neither source is accessible, ask for that file before attributing advice to the guide.

## Workflow

1. Trace one attempt in the design notes or code. Identify the player's decision, the feedback they receive and when they can act again.
2. Apply the guide to that moment. Compare the proposed change with the current rule, including how it affects difficulty and what could go wrong.
3. Recommend one change. Name the rule that would change and the player behavior that would tell you it worked.

## Validate

Give one short playtest that distinguishes the two versions. For a retry screen, measure time from defeat to the next playable input and check whether players can explain the last failure. When a change is approved, modify the smallest relevant rule and repeat the playtest.
