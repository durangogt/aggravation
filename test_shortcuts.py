"""
Tests for the star-hole and center-hole shortcuts (issue #39), plus the
final-home bookkeeping fixes that make a win reachable for every player.

Board refresher (see .github/copilot-instructions.md):
  star holes, clockwise: (11,1) -> (29,6) -> (19,15) -> (1,10)
  center hole: (15,8)
  home stars: P1 (11,1), P2 (29,6), P3 (19,15), P4 (1,10)
"""

import json
import random

import pytest

from game_engine import (
    AggravationGame, BOARD_TEMPLATE, SPOT, STAR_HOLES, CENTER_HOLE,
    PLAYER_HOME_STARS, PLAYER_HOME_STRETCHES, PLAYER_FINAL_HOMES,
    PLAYER_STARTING_HOMES, ROUTE_TRACK, ROUTE_SHORTCUT, ROUTE_CENTER,
    ROUTE_CENTER_EXIT, get_next_star_hole, is_star_hole, is_center_hole,
)

EMPTY = (None, None)


def place(game, player, positions):
    """Put a player's marbles on the given spots (rest stay in base)."""
    marbles = list(positions) + [EMPTY] * (4 - len(positions))
    setattr(game, f'p{player}_marbles', marbles)
    setattr(game, f'p{player}_home', PLAYER_STARTING_HOMES[player][:4 - len(positions)])
    final_home = PLAYER_FINAL_HOMES[player]
    resting = [m for m in positions if m in final_home]
    setattr(game, f'p{player}_end_home', resting + [EMPTY] * (4 - len(resting)))


def destinations(game, player, idx, roll):
    return {o['destination'] for o in game.get_move_options(player, idx, roll)}


def option_for(game, player, idx, roll, dest):
    return next(o for o in game.get_move_options(player, idx, roll) if o['destination'] == dest)


# ---------------------------------------------------------------------------
# Board constants
# ---------------------------------------------------------------------------

class TestShortcutConstants:
    def test_star_and_center_holes_are_board_spots(self):
        for x, y in STAR_HOLES + [CENTER_HOLE]:
            assert BOARD_TEMPLATE[y][x] == SPOT

    def test_star_holes_are_clockwise_on_the_track(self):
        """Walking the track from each star reaches the next star before any other."""
        game = AggravationGame()
        for star in STAR_HOLES:
            pos = game.get_next_position(*star)
            while pos not in STAR_HOLES:
                pos = game.get_next_position(*pos)
            assert pos == get_next_star_hole(star)

    def test_home_star_is_in_home_stretch(self):
        for player, star in PLAYER_HOME_STARS.items():
            assert star in PLAYER_HOME_STRETCHES[player]

    def test_helpers(self):
        assert is_star_hole((29, 6)) and not is_star_hole((27, 6))
        assert is_center_hole((15, 8)) and not is_center_hole((15, 7))
        assert get_next_star_hole((1, 10)) == (11, 1)


# ---------------------------------------------------------------------------
# Star-hole shortcut
# ---------------------------------------------------------------------------

class TestStarHoleShortcut:
    def test_not_on_star_means_track_only(self):
        game = AggravationGame()
        place(game, 1, [(25, 6)])
        opts = game.get_move_options(1, 0, 2)
        assert [o['destination'] for o in opts] == [(29, 6)]
        assert opts[0]['route'] == ROUTE_TRACK

    def test_passing_a_star_does_not_open_the_star_ring(self):
        """Only a marble that starts on a star may jump star to star."""
        game = AggravationGame()
        place(game, 1, [(25, 6)])
        dests = destinations(game, 1, 0, 3)
        assert (19, 15) not in dests  # would need the ring from (29,6)
        assert dests == {(29, 7), CENTER_HOLE}

    def test_star_ring_options(self):
        game = AggravationGame()
        place(game, 1, [(29, 6)])
        opts = {o['destination']: o for o in game.get_move_options(1, 0, 2)}
        assert set(opts) == {(29, 8), (1, 10), (17, 15), CENTER_HOLE}
        assert opts[(29, 8)]['route'] == ROUTE_TRACK
        assert opts[(1, 10)]['path'] == [(19, 15), (1, 10)]
        assert opts[(1, 10)]['route'] == ROUTE_SHORTCUT
        assert opts[(17, 15)]['path'] == [(19, 15), (17, 15)]
        assert opts[CENTER_HOLE]['path'] == [(19, 15), CENTER_HOLE]

    def test_ring_stops_at_own_home_star_then_goes_home(self):
        game = AggravationGame()
        place(game, 1, [(1, 10)])
        assert option_for(game, 1, 0, 1, (11, 1))['route'] == ROUTE_SHORTCUT
        dests = destinations(game, 1, 0, 3)
        assert dests == {(1, 7), (15, 1)}  # track, or ring to (11,1) then home
        for roll in range(1, 7):
            assert (29, 6) not in destinations(game, 1, 0, roll)

    def test_no_ring_from_own_home_star(self):
        game = AggravationGame()
        place(game, 1, [(11, 1)])
        assert destinations(game, 1, 0, 1) == {(13, 1), CENTER_HOLE}

    def test_other_players_may_ring_through_your_home_star(self):
        game = AggravationGame()
        place(game, 2, [(11, 1)])
        assert destinations(game, 2, 0, 1) == {(13, 1), (29, 6), CENTER_HOLE}

    def test_cannot_jump_own_marble_on_ring(self):
        game = AggravationGame()
        place(game, 1, [(29, 6), (19, 15)])
        dests = destinations(game, 1, 0, 2)
        assert (1, 10) not in dests and (17, 15) not in dests
        assert dests == {(29, 8)}

    def test_shortcut_only_move_still_valid(self):
        """Track blocked by own marble, but the shortcut keeps the marble playable."""
        game = AggravationGame()
        place(game, 1, [(29, 6), (29, 7)])
        assert game.is_valid_move(1, 0, 1)
        assert 0 in game.get_valid_moves(1, 1)

    def test_shortcut_all_the_way_home(self):
        game = AggravationGame()
        place(game, 1, [(29, 6)])
        result = game.execute_move(1, 0, 6, destination=(15, 2))
        assert result['success']
        assert result['route'] == ROUTE_SHORTCUT
        assert result['path'] == [(19, 15), (1, 10), (11, 1), (13, 1), (15, 1), (15, 2)]
        assert result['entered_home']
        assert game.p1_end_home[0] == (15, 2)

    @pytest.mark.parametrize('player', [1, 2, 3, 4])
    def test_every_player_rides_ring_into_home_stretch(self, player):
        home_star = PLAYER_HOME_STARS[player]
        prev_star = STAR_HOLES[STAR_HOLES.index(home_star) - 1]
        stretch = PLAYER_HOME_STRETCHES[player]
        route_home = stretch[stretch.index(home_star):] + PLAYER_FINAL_HOMES[player]
        for roll in range(1, 7):
            game = AggravationGame()
            place(game, player, [prev_star])
            expected = route_home[roll - 1]
            opt = option_for(game, player, 0, roll, expected)
            assert opt['path'][0] == home_star

    def test_aggravate_via_shortcut(self):
        game = AggravationGame()
        place(game, 1, [(29, 6)])
        place(game, 4, [(1, 10)])
        result = game.execute_move(1, 0, 2, destination=(1, 10))
        assert result['success'] and result['aggravated_opponent']
        assert result['aggravated_info']['player'] == 4
        assert game.p4_marbles[0] == EMPTY
        assert len(game.p4_home) == 4

    def test_jumping_opponent_on_ring_is_allowed(self):
        game = AggravationGame()
        place(game, 1, [(29, 6)])
        place(game, 3, [(19, 15)])
        result = game.execute_move(1, 0, 2, destination=(1, 10))
        assert result['success'] and not result['aggravated_opponent']
        assert game.p3_marbles[0] == (19, 15)


# ---------------------------------------------------------------------------
# Center-hole shortcut
# ---------------------------------------------------------------------------

class TestCenterHole:
    def test_enter_center_from_star_with_one(self):
        game = AggravationGame()
        place(game, 2, [(19, 15)])
        result = game.execute_move(2, 0, 1, destination=CENTER_HOLE)
        assert result['success'] and result['route'] == ROUTE_CENTER
        assert game.p2_marbles[0] == CENTER_HOLE

    def test_enter_center_one_past_a_star_on_track(self):
        game = AggravationGame()
        place(game, 2, [(23, 10)])  # (21,10) (19,10) (19,11) ... not a star path
        assert CENTER_HOLE not in destinations(game, 2, 0, 3)
        place(game, 2, [(19, 13)])  # (19,14) (19,15)=star, then 1 more
        assert option_for(game, 2, 0, 3, CENTER_HOLE)['path'] == [(19, 14), (19, 15), CENTER_HOLE]

    def test_center_needs_exact_count(self):
        game = AggravationGame()
        place(game, 2, [(19, 14)])
        assert CENTER_HOLE not in destinations(game, 2, 0, 3)

    def test_exit_center_only_with_one(self):
        game = AggravationGame()
        place(game, 1, [CENTER_HOLE])
        opts = game.get_move_options(1, 0, 1)
        assert {o['destination'] for o in opts} == set(STAR_HOLES)
        assert all(o['route'] == ROUTE_CENTER_EXIT for o in opts)
        for roll in range(2, 7):
            assert game.get_move_options(1, 0, roll) == []
            assert not game.is_valid_move(1, 0, roll)

    def test_exit_blocked_by_own_marble_on_star(self):
        game = AggravationGame()
        place(game, 1, [CENTER_HOLE, (11, 1)])
        assert destinations(game, 1, 0, 1) == {(29, 6), (19, 15), (1, 10)}

    def test_center_blocked_by_own_marble(self):
        game = AggravationGame()
        place(game, 1, [(29, 6), CENTER_HOLE])
        assert CENTER_HOLE not in destinations(game, 1, 0, 1)

    def test_aggravate_in_center(self):
        game = AggravationGame()
        place(game, 1, [(29, 6)])
        place(game, 3, [CENTER_HOLE])
        result = game.execute_move(1, 0, 1, destination=CENTER_HOLE)
        assert result['aggravated_opponent']
        assert game.p3_marbles[0] == EMPTY

    def test_center_exit_needs_a_choice(self):
        game = AggravationGame()
        place(game, 1, [CENTER_HOLE])
        result = game.execute_move(1, 0, 1)
        assert not result['success']
        assert len(result['options']) == 4
        result = game.execute_move(1, 0, 1, destination=(11, 1))
        assert result['success'] and game.p1_marbles[0] == (11, 1)

    def test_center_survives_save_and_load(self):
        game = AggravationGame()
        place(game, 3, [CENTER_HOLE])
        loaded = AggravationGame.from_dict(json.loads(json.dumps(game.to_dict('center'))))
        assert loaded.p3_marbles[0] == CENTER_HOLE
        assert destinations(loaded, 3, 0, 1) == set(STAR_HOLES)


# ---------------------------------------------------------------------------
# execute_move destination handling (backward compatible default)
# ---------------------------------------------------------------------------

class TestDestinationChoice:
    def test_default_is_track_move(self):
        game = AggravationGame()
        place(game, 1, [(29, 6)])
        result = game.execute_move(1, 0, 2)
        assert result['success'] and result['new_position'] == (29, 8)
        assert result['route'] == ROUTE_TRACK

    def test_single_shortcut_option_is_taken_without_choice(self):
        game = AggravationGame()
        place(game, 1, [(1, 10), (1, 9), CENTER_HOLE])  # track and center blocked
        result = game.execute_move(1, 0, 1)
        assert result['success'] and result['new_position'] == (11, 1)

    def test_multiple_shortcut_options_need_a_choice(self):
        game = AggravationGame()
        place(game, 1, [(29, 6), (29, 7)])
        result = game.execute_move(1, 0, 2)
        assert not result['success'] and result['message'] == 'Choose a destination'
        assert game.p1_marbles[0] == (29, 6)

    def test_unreachable_destination_rejected(self):
        game = AggravationGame()
        place(game, 1, [(29, 6)])
        result = game.execute_move(1, 0, 2, destination=(11, 1))
        assert not result['success']
        assert game.p1_marbles[0] == (29, 6)


# ---------------------------------------------------------------------------
# Final home bookkeeping and win detection for every player
# ---------------------------------------------------------------------------

class TestWinDetection:
    def test_moving_deeper_in_final_home_frees_old_spot(self):
        """Regression: a stale end_home entry used to block later marbles forever."""
        game = AggravationGame()
        place(game, 1, [(15, 2), (13, 1)])
        assert game.execute_move(1, 0, 3)['new_position'] == (15, 5)
        assert (15, 2) not in game.p1_end_home
        assert game.execute_move(1, 1, 2)['new_position'] == (15, 2)

    @pytest.mark.parametrize('player', [1, 2, 3, 4])
    def test_every_player_can_win(self, player):
        final = PLAYER_FINAL_HOMES[player]
        stretch = PLAYER_HOME_STRETCHES[player]
        game = AggravationGame()
        # Fill final home from the back by real moves, starting on the stretch
        for slot in range(3, -1, -1):
            place(game, player, [m for m in getattr(game, f'p{player}_marbles')
                                 if m != EMPTY] + [stretch[-1]])
            idx = [i for i, m in enumerate(getattr(game, f'p{player}_marbles'))
                   if m == stretch[-1]][0]
            result = game.execute_move(player, idx, slot + 1)
            assert result['success'] and result['new_position'] == final[slot]
        assert game.check_win_condition(player)
        assert game.is_game_over() and game.winner == player

    def test_load_rebuilds_stale_end_home(self):
        game = AggravationGame()
        place(game, 1, [(15, 5), (13, 1)])
        game.p1_end_home = [(15, 2), (15, 5), EMPTY, EMPTY]  # stale (15,2)
        loaded = AggravationGame.from_dict(json.loads(json.dumps(game.to_dict('stale'))))
        assert loaded.p1_end_home == [(15, 5), EMPTY, EMPTY, EMPTY]

    def test_remove_from_home_never_overwrites_board_marble(self):
        game = AggravationGame()
        assert game.remove_from_home(1)          # slot 3 -> start
        game.execute_move(1, 3, 3)
        assert game.remove_from_home(1)          # slot 2 -> start
        game.execute_move(1, 2, 1)
        on_board = {i: m for i, m in enumerate(game.p1_marbles) if m != EMPTY}
        game.send_marble_home(1, 3)              # slot 3 aggravated home
        assert game.remove_from_home(1)
        assert game.p1_marbles[2] == on_board[2]  # slot 2 untouched
        assert game.p1_marbles.count((19, 1)) == 1

    def test_headless_games_finish(self):
        """Random single-player games should reach a win (was 0% before the fix)."""
        import headless_simulation
        random.seed(12345)
        winners = [headless_simulation.simulate_single_game()[1] for _ in range(30)]
        assert winners.count(1) >= 27
