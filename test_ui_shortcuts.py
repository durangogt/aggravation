"""
Headless click-through tests for the shortcut choice in both front ends
(desktop aggravation.py and web/aggravation_web.py).

Each scenario starts the real UI loop with a scripted game state, feeds it
mouse clicks and fixed dice rolls, then checks the engine state.
"""

import asyncio
import os
import sys

import pytest

os.environ.setdefault('SDL_VIDEODRIVER', 'dummy')
os.environ.setdefault('SDL_AUDIODRIVER', 'dummy')

import pygame  # noqa: E402

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, 'web'))

from game_engine import AggravationGame, PLAYER_STARTING_HOMES, CENTER_HOLE  # noqa: E402


@pytest.fixture(params=['desktop', 'web'])
def play(request, monkeypatch):
    """Return play(clicks, rolls, setup) -> AggravationGame for one front end."""
    monkeypatch.chdir(ROOT)
    if request.param == 'desktop':
        import aggravation as ui
    else:
        import aggravation_web as ui
        real_sleep = asyncio.sleep

        async def fast_sleep(*args, **kwargs):
            await real_sleep(0)
        monkeypatch.setattr(ui.asyncio, 'sleep', fast_sleep)
    monkeypatch.setattr(pygame.time, 'wait', lambda ms: None)

    def run(clicks, rolls, setup):
        games = []

        class ScriptedGame(AggravationGame):
            def __init__(self, *a, **k):
                super().__init__(*a, **k)
                for p, marbles in setup.items():
                    setattr(self, f'p{p}_marbles', marbles + [(None, None)] * (4 - len(marbles)))
                    setattr(self, f'p{p}_home', PLAYER_STARTING_HOMES[p][:4 - len(marbles)])
                games.append(self)

        monkeypatch.setattr(ui, 'AggravationGame', ScriptedGame)
        roll_iter = iter(rolls)
        if request.param == 'desktop':
            monkeypatch.setattr(ui, 'displayDice', lambda game: next(roll_iter))
        else:
            async def dice(game):
                return next(roll_iter)
            monkeypatch.setattr(ui, 'displayDice', dice)

        real_make_text = ui.makeText

        def recording_make_text(text, color, bgcolor, top, left):
            made = real_make_text(text, color, bgcolor, top, left)
            if text == 'Pick a ringed spot to move to' and color == ui.TEXTCOLOR:
                ui._test_choose_prompt = made
            return made
        monkeypatch.setattr(ui, 'makeText', recording_make_text)

        steps = iter(clicks)

        def fake_get(*args, **kwargs):
            if args or kwargs:
                return []
            target = next(steps, None)
            if target is None:
                raise SystemExit
            if callable(target):
                target(ui)
                return []
            if target == 'motion':
                return [pygame.event.Event(pygame.MOUSEMOTION, pos=(1, 1), rel=(0, 0), buttons=(0, 0, 0))]
            if target == 'roll':
                pos = ui.ROLL_RECT.center
            else:
                left, top = ui.leftTopCoordsOfBox(*target)
                pos = (left + 5, top + 5)
            return [pygame.event.Event(pygame.MOUSEBUTTONUP, pos=pos, button=1)]

        monkeypatch.setattr(pygame.event, 'get', fake_get)
        with pytest.raises(SystemExit):
            if request.param == 'desktop':
                ui.main()
            else:
                asyncio.run(ui.run())
        return games[-1]

    yield run
    pygame.quit()


def test_pick_star_shortcut(play):
    game = play(['roll', (29, 6), (1, 10)], [2], {1: [(29, 6)]})
    assert (1, 10) in game.p1_marbles


def test_pick_normal_track(play):
    game = play(['roll', (29, 6), (29, 8)], [2], {1: [(29, 6)]})
    assert (29, 8) in game.p1_marbles


def test_click_elsewhere_keeps_choice_open(play):
    game = play(['roll', (29, 6), (5, 6), (19, 15)], [1], {1: [(29, 6)]})
    assert (19, 15) in game.p1_marbles


def test_choice_prompt_survives_mouse_motion(play):
    """Moving the mouse while a choice is open must not erase the prompt."""
    seen = []

    def check_prompt(ui):
        surf, rect = ui._test_choose_prompt
        shown = [ui.DISPLAYSURF.get_at((rect.left + x, rect.top + y))
                 for x in range(rect.width) for y in range(rect.height)]
        wanted = [surf.get_at((x, y))
                  for x in range(rect.width) for y in range(rect.height)]
        seen.append(shown == wanted)

    game = play(['roll', (29, 6), 'motion', check_prompt, (19, 15)], [1], {1: [(29, 6)]})
    assert seen == [True]
    assert (19, 15) in game.p1_marbles


def test_enter_center_and_aggravate(play):
    game = play(['roll', (29, 6), CENTER_HOLE], [1], {1: [(29, 6)], 2: [CENTER_HOLE]})
    assert CENTER_HOLE in game.p1_marbles
    assert CENTER_HOLE not in game.p2_marbles and len(game.p2_home) == 4


def test_leave_center_with_one(play):
    game = play(['roll', CENTER_HOLE, (11, 1)], [1], {1: [CENTER_HOLE, (19, 3)]})
    assert (11, 1) in game.p1_marbles


def test_turn_passes_when_no_move(play):
    """Only marble is in the center and the roll isn't 1: next player gets to roll."""
    game = play(['roll', 'roll', (27, 10)], [4, 2], {1: [CENTER_HOLE], 2: [(27, 10)]})
    assert game.p1_marbles[0] == CENTER_HOLE
    assert (23, 10) in game.p2_marbles
