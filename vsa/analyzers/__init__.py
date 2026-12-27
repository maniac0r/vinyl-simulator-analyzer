"""Register analyzerov."""
from . import tone, sweep, imd, wowflutter, frames, noise, square, needledrop

REGISTRY = {
    "tone": tone.analyze, "sweep": sweep.analyze, "imd": imd.analyze, "wowflutter": wowflutter.analyze,
    "antiskate": frames.analyze_antiskate, "tracking": frames.analyze_tracking,
    "pink": noise.analyze_pink, "silent": noise.analyze_silent, "square": square.analyze,
    "needledrop": needledrop.analyze,
}
