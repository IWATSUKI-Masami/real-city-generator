"""Real City Generator - build 3D cities from OpenStreetMap inside Blender.

Map data (c) OpenStreetMap contributors (ODbL).
"""
try:
    import bpy  # noqa: F401
except ImportError:  # allows using the pure-Python modules outside Blender
    bpy = None

if bpy is not None:
    from .addon import register, unregister  # noqa: F401
