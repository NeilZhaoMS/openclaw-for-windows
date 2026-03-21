"""
Generate a permissions-manager icon that reuses the MicroClaw lobster
but adds a gear badge so users can tell the two apps apart.

Layout (256x256):
  - The original microclaw.png lobster, shifted slightly left and up
  - A green circle badge in the bottom-right corner with a white gear symbol
"""
from PIL import Image, ImageDraw
import math, os

SCRIPT_DIR = os.path.dirname(__file__)
SRC_PNG = os.path.join(SCRIPT_DIR, '..', 'desktop', 'assets', 'microclaw.png')
OUTPUT_ICO = os.path.join(SCRIPT_DIR, '..', 'permissions-manager', 'assets', 'permissions.ico')
OUTPUT_PNG = os.path.join(SCRIPT_DIR, '..', 'permissions-manager', 'assets', 'permissions.png')

SIZES = [16, 24, 32, 48, 64, 128, 256]


def draw_gear(draw, cx, cy, outer_r, inner_r, teeth, color):
    """Draw a gear/cog shape centered at (cx, cy)."""
    points = []
    for i in range(teeth * 2):
        angle = math.pi * 2 * i / (teeth * 2) - math.pi / 2
        r = outer_r if i % 2 == 0 else inner_r
        points.append((cx + r * math.cos(angle), cy + r * math.sin(angle)))
    draw.polygon(points, fill=color)


def make_icon(target_size):
    """Compose the lobster + gear-badge icon at *target_size*."""
    src = Image.open(SRC_PNG).convert('RGBA')

    canvas = Image.new('RGBA', (target_size, target_size), (0, 0, 0, 0))

    # -- lobster layer (shrunk to ~82% and nudged left/up to leave room for badge) --
    lobster_size = int(target_size * 0.82)
    lobster = src.resize((lobster_size, lobster_size), Image.LANCZOS)
    lx = 0
    ly = 0
    canvas.paste(lobster, (lx, ly), lobster)

    # -- badge: green circle with white gear in bottom-right corner --
    badge_r = int(target_size * 0.22)          # badge radius
    badge_cx = target_size - badge_r - max(1, target_size // 64)
    badge_cy = target_size - badge_r - max(1, target_size // 64)

    draw = ImageDraw.Draw(canvas)

    # White outline ring (slight glow effect)
    draw.ellipse(
        (badge_cx - badge_r - 2, badge_cy - badge_r - 2,
         badge_cx + badge_r + 2, badge_cy + badge_r + 2),
        fill=(255, 255, 255, 220),
    )
    # Green circle
    draw.ellipse(
        (badge_cx - badge_r, badge_cy - badge_r,
         badge_cx + badge_r, badge_cy + badge_r),
        fill=(34, 170, 85, 255),
    )

    # Gear icon inside badge
    gear_outer = int(badge_r * 0.72)
    gear_inner = int(badge_r * 0.52)
    draw_gear(draw, badge_cx, badge_cy, gear_outer, gear_inner, 8, (255, 255, 255, 255))

    # Hollow center of gear (green again)
    hole_r = int(badge_r * 0.28)
    draw.ellipse(
        (badge_cx - hole_r, badge_cy - hole_r,
         badge_cx + hole_r, badge_cy + hole_r),
        fill=(34, 170, 85, 255),
    )

    return canvas


def main():
    os.makedirs(os.path.dirname(OUTPUT_ICO), exist_ok=True)

    images = [make_icon(s) for s in SIZES]

    # Save multi-size .ico
    images[-1].save(
        OUTPUT_ICO, format='ICO',
        sizes=[(s, s) for s in SIZES],
        append_images=images[:-1],
    )
    # 256px PNG for reference
    images[-1].save(OUTPUT_PNG, format='PNG')

    print(f"Created {OUTPUT_ICO}")
    print(f"Created {OUTPUT_PNG}")


if __name__ == '__main__':
    main()
