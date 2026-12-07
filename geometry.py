"""Shared circle geometry for swept collision tests.

All collisions use circles; rotating a sprite never changes its hit area.
"""
import math
from pygame import Vector2
from settings import WIDTH, HEIGHT


def circle_hit(start: Vector2, end: Vector2, center: Vector2, radius: float):
    """Find where a moving point first touches a circle (swept collision).

    Solves |start + t * (end - start) - center| = radius for the smallest t in
    [0, 1]. Testing the whole path of the frame, rather than only the end
    position, stops fast bullets from tunnelling through small targets.

    Args:
        start: Position at the beginning of the step.
        end: Position at the end of the step.
        center: Circle center.
        radius: Combined radius (target radius plus projectile radius).

    Returns:
        The fraction of the step at first contact, 0.0 if the point already
        overlaps the circle, or None if the path misses it.
    """
    offset, delta = start - center, end - start
    c = offset.length_squared() - radius * radius
    if c <= 0:
        return 0.0
    a = delta.length_squared()
    if a <= 1e-18:
        return None
    b = 2 * offset.dot(delta)
    discriminant = b * b - 4 * a * c
    if discriminant < 0:
        return None
    t = (-b - math.sqrt(discriminant)) / (2 * a)
    return t if 0 <= t <= 1 else None


def moving_hit(start, end, old_target, target, radius):
    """Swept test when both the point and the circle move during the step.

    Works in the target's frame of reference: subtracting the target's motion
    turns the problem into a single circle_hit call.

    Returns:
        Fraction of the step at first contact, or None.
    """
    return circle_hit(start - old_target, end - target, Vector2(), radius)


def screen_fraction(start, end):
    """Return how much of a step stays inside the logical screen.

    Projectiles are removed once their center leaves the screen, so the step is
    clipped at the edge to stop off-screen hits.

    Returns:
        1.0 if the whole step is on screen, 0.0 if it starts off screen,
        otherwise the fraction reached before crossing the edge.
    """
    if not (0 <= start.x <= WIDTH and 0 <= start.y <= HEIGHT):
        return 0.0
    fraction = 1.0
    for initial, final, maximum in ((start.x, end.x, WIDTH), (start.y, end.y, HEIGHT)):
        delta = final - initial
        if final < 0:
            fraction = min(fraction, -initial / delta)
        elif final > maximum:
            fraction = min(fraction, (maximum - initial) / delta)
    return fraction
