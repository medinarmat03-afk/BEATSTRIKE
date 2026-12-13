# /// script
# dependencies = [
#     "pygame-ce",
# ]
# ///
"""BeatStrike entry point (desktop and browser).

Desktop:   python main.py
Browser:   ./build_web.sh   (packages the game with pygbag, see README)

The simple four-lane demo that used to live here is now prototype.py.
"""
import asyncio

# pygbag only bundles the packages that *this* file imports (and the PEP 723
# block above), so pygame must be imported here even though fp.py/bp.py also
# import it. Without it the browser gets an empty 'pygame' module.
import pygame  # noqa: F401


async def main() -> None:
    # Imported here so merely importing this module has no side effects.
    from fp import Game
    await Game().run_async()


if __name__ == "__main__":
    asyncio.run(main())
