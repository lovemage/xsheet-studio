# -*- coding: utf-8 -*-
"""mulberry32 — tiny PRNG identical to the one in editor/js, so random things (rain, blinks, sfx jitter)
come out the same in the editor preview and in the exported video."""


def mulberry32(seed):
    s = seed & 0xFFFFFFFF

    def r():
        nonlocal s
        s = (s + 0x6D2B79F5) & 0xFFFFFFFF
        t = s
        t = ((t ^ (t >> 15)) * (t | 1)) & 0xFFFFFFFF
        t ^= (t + (((t ^ (t >> 7)) * (t | 61)) & 0xFFFFFFFF)) & 0xFFFFFFFF
        return ((t ^ (t >> 14)) & 0xFFFFFFFF) / 4294967296
    return r
