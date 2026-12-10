"""Procedural retro sound effects using pure Python PCM synthesis + pygame.mixer."""

from __future__ import annotations

import array
import math
import random

import pygame


def _build_tone(
    freq_start: float,
    freq_end: float,
    duration: float,
    volume: float = 0.25,
    waveform: str = "square",
    sample_rate: int = 22050,
) -> bytes:
    n_samples = max(1, int(sample_rate * duration))
    buf = array.array("h")
    phase = 0.0
    rng = random.Random(42)

    for i in range(n_samples):
        t = i / n_samples
        freq = freq_start + (freq_end - freq_start) * t
        env = max(0.0, 1.0 - t)
        if waveform == "noise":
            sample = rng.uniform(-1.0, 1.0)
        elif waveform == "square":
            phase += 2.0 * math.pi * freq / sample_rate
            sample = 1.0 if math.sin(phase) >= 0 else -1.0
        else:
            phase += 2.0 * math.pi * freq / sample_rate
            sample = math.sin(phase)

        val = int(max(-32767, min(32767, sample * env * volume * 32767)))
        buf.append(val)
    return buf.tobytes()


class SoundManager:
    """Optional retro SFX player that degrades safely in headless/no-audio environments."""

    def __init__(self) -> None:
        self.enabled = False
        self.muted = False
        self._sounds: dict[str, pygame.mixer.Sound] = {}
        try:
            if not pygame.mixer.get_init():
                pygame.mixer.init(frequency=22050, size=-16, channels=1, buffer=512)
            self._sounds = {
                "shoot": pygame.mixer.Sound(buffer=_build_tone(680, 260, 0.08, 0.18, "square")),
                "brick": pygame.mixer.Sound(buffer=_build_tone(220, 90, 0.10, 0.20, "noise")),
                "steel": pygame.mixer.Sound(buffer=_build_tone(920, 620, 0.07, 0.16, "sine")),
                "explosion": pygame.mixer.Sound(buffer=_build_tone(180, 45, 0.28, 0.28, "noise")),
                "powerup": pygame.mixer.Sound(buffer=_build_tone(440, 980, 0.22, 0.22, "square")),
                "stage_clear": pygame.mixer.Sound(buffer=_build_tone(523, 1046, 0.35, 0.24, "square")),
                "game_over": pygame.mixer.Sound(buffer=_build_tone(360, 110, 0.45, 0.26, "square")),
            }
            self.enabled = True
        except Exception:
            self.enabled = False

    def toggle_mute(self) -> bool:
        self.muted = not self.muted
        return self.muted

    def play(self, name: str) -> None:
        if not self.enabled or self.muted:
            return
        snd = self._sounds.get(name)
        if snd is not None:
            try:
                snd.play()
            except Exception:
                pass
