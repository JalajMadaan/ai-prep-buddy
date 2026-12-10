"""Voice-side helpers shared by the LiveKit agent (M5).

Pure, transport-agnostic pieces so they unit-test without LiveKit/STT/TTS:
- ``glossary`` — build the STT keyterm list from the question bank + a seed.
- ``sentences`` — aggregate streaming engine text into whole sentences for TTS.
"""
