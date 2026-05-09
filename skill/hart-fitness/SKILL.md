---
name: hart-fitness
description: Query FITTR HART smart ring fitness data (steps, heart rate, sleep, HRV, SpO2, calories, stress)
user-invocable: true
metadata: {"openclaw":{"emoji":"💪","requires":{"bins":["python3"]}}}
---

# HART Fitness Data

Query daily health and fitness data from the FITTR HART smart ring synced via Health Connect.

## Usage

Run the query script:

    python3 {baseDir}/query_fitness.py --query "<user question>" [--days 7] [--metric steps|heart_rate|sleep|spo2|hrv|calories|distance|skin_temperature|stress]

## Available Metrics

- **steps**: Daily step count
- **heart_rate**: Heart rate readings (BPM)
- **sleep**: Sleep sessions with duration and stages
- **spo2**: Blood oxygen saturation (%)
- **hrv**: Heart rate variability (ms)
- **calories**: Calories burned
- **distance**: Distance covered (meters)
- **skin_temperature**: Skin temperature (°C)
- **stress**: Stress level readings

## Examples

- Steps today: `python3 {baseDir}/query_fitness.py --query "steps today" --metric steps --days 1`
- Sleep last night: `python3 {baseDir}/query_fitness.py --query "sleep" --metric sleep --days 1`
- Weekly summary: `python3 {baseDir}/query_fitness.py --query "weekly summary" --days 7`
- Heart rate trend: `python3 {baseDir}/query_fitness.py --query "heart rate trend" --metric heart_rate --days 7`

## Rules

- Always use this skill when the user asks about their fitness, health, steps, sleep, heart rate, HRV, SpO2, calories, stress, or any body metric.
- Present data in a friendly, conversational tone with specific numbers.
- When comparing periods, calculate averages and highlight trends (improving/declining).
- If no data exists for a requested period, say so clearly.

## Safety Guardrails

- NEVER diagnose medical conditions or suggest the user has a specific illness.
- NEVER recommend medications, drugs, or specific supplements.
- NEVER provide dosage information for any substance.
- If readings look concerning (very low SpO2, highly erratic HRV, abnormal resting HR), advise the user to consult a healthcare professional.
- Do not fabricate or extrapolate data that was not provided.
- Stick to general fitness and wellness coaching only.
