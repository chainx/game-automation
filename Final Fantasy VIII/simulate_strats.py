"""Seeded Monte Carlo comparison of closed and Open Triple Triad strategies.

Example: python simulate_strats.py --strategy both --opponent Zell --games 100
    --hand Seifer Zell Quistis Odin Diablos

The simulated NPC maximises immediate captures, breaking ties randomly.
By default draws end a game. Use --sudden-death to replay tied rounds.
"""
import argparse
from collections import Counter
import json
from math import isfinite
from pathlib import Path
from random import Random

from board_reader import CARD_NAMES
from prob_model import deal
from strategy import choose_move, diff_prize, load_distribution, objective_for, simulate


def card_id(value):
    if str(value).isdigit() and 0 <= int(value) < len(CARD_NAMES):
        return int(value)
    for i, name in enumerate(CARD_NAMES):
        if name.casefold() == str(value).casefold():
            return i
    raise ValueError(f"Unknown card {value!r}")


def play_round(strategy, mine, enemy, pdf, rng, trade, rules, elements, first,
               model=None, rares=(), chance=0):
    board = [None] * 9
    slots = [None] * 9
    hand = [dict(slot=i+5, card_id=c, name=CARD_NAMES[c], played=False)
            for i, c in enumerate(mine)]
    inventory = [dict(quantity=mine.count(i), raw=int(i in rares))
                 for i in range(len(CARD_NAMES))]
    state = dict(player_hand=hand, inventory=inventory, trade_rule=trade, rules=rules,
                 opponent_parameters=dict(level_mask=model["mask"] if model else 127,
                                          deck_id=1, rare_chance=chance))
    for turn in range(9):
        if turn % 2 == first:
            cells = [dict(occupied=bool(c), card_id=c[0] if c else None,
                          owner_id=c[1] if c else None, modifier=c[2] if c else 0,
                          board_element_id=elements[i], hand_slot=slots[i])
                     for i, c in enumerate(board)]
            state["board"] = [cells[i:i+3] for i in (0, 3, 6)]
            if rules.get("open"):
                state["opponent_hand"] = enemy.copy()
            if callable(strategy):
                entry, pos = strategy(state, distribution={**(model or {}), "weights": pdf.copy()})
                if not any(entry is h and not h["played"] for h in hand) or (
                        pos not in range(9) or board[pos] is not None):
                    raise ValueError("Custom strategy returned an illegal move")
            else:
                entry, pos = choose_move(state, distribution=model or {"weights": pdf}, strategy=strategy)
            board = simulate(board, pos, entry["card_id"], 1, rules, elements)
            entry["played"] = True
            slots[pos] = entry["slot"]
        else:
            options = []
            for card in enemy:
                for pos, cell in enumerate(board):
                    if cell is None:
                        result = simulate(board, pos, card, 0, rules, elements)
                        captures = sum(c is not None and c[1] == 0 for c in result)
                        options.append((captures, rng.random(), card, pos, result))
            _, _, card, pos, board = max(options)
            enemy.remove(card)
            slots[pos] = len(enemy)
    blue = [c[0] for c in board if c[1]] + [h["card_id"] for h in hand if not h["played"]]
    red = [c[0] for c in board if not c[1]] + enemy
    return blue, red


def simulate_strats(strategy, hand, opponent, pdf=None, games=100, seed=42, trade="Diff",
                    plus=True, same=False, sudden_death=False, elements=None, open_rule=False,
                    mask=None, rare_cards=(), rare_chance=0):
    """Return probabilities keyed by player score. PDF maps card IDs/names to weights.

    A custom strategy(state, distribution=...) returns an unplayed player_hand
    entry and a zero-based board position, like strategy.choose_move.
    """
    if not callable(strategy):
        strategy = objective_for(trade, strategy)
    mine = list(map(card_id, hand))
    if len(mine) != 5 or any(c >= 77 and mine.count(c) > 1 for c in mine):
        raise ValueError("Choose five cards, with no repeated rare cards")
    if games < 1:
        raise ValueError("Games must be positive")
    model = None
    if mask is not None and not 1 <= mask <= 127:
        raise ValueError("Use a level mask from 1 to 127")
    if pdf is None:
        model = load_distribution(opponent, mask)
        if not mask and not model["mask"]:
            raise ValueError("Unknown or variable deck. Supply --mask or a PDF")
        pdf = model["weights"]
    game = model and model["selected"] == "game"
    rares = sorted(set(map(card_id, rare_cards)))
    if rares or rare_chance:
        if not game or not rares or not 1 <= rare_chance <= 100 or any(
                i < 77 or i in mine for i in rares):
            raise ValueError("Use auto with eligible rare cards and chance 1-100")
    weights = {card_id(k): float(v) for k, v in pdf.items()}
    if any(not isfinite(w) or w < 0 for w in weights.values()):
        raise ValueError("Weights must be finite and nonnegative")
    weights = {i: w for i, w in weights.items() if w and (i < 77 or i not in mine)}
    if len(weights) < 5:
        raise ValueError("The opponent needs at least five distinct eligible cards")
    rules = dict(open=open_rule, plus=plus, same=same, same_wall=False, sudden_death=sudden_death,
                 elemental=elements is not None)
    elements = [0]*9 if elements is None else elements
    if len(elements) != 9:
        raise ValueError("Specify nine board elements")
    scores = Counter()
    for trial in range(games):
        rng = Random(seed + trial)
        if game:
            enemy, first = deal(rng.getrandbits(32), model["mask"], rares, rare_chance)
        else:
            pool = weights.copy()
            enemy = []
            for _ in range(5):
                card = rng.choices(list(pool), weights=list(pool.values()))[0]
                enemy.append(card)
                del pool[card]
            first = rng.randrange(2)
        player, prior = mine, weights
        for replay in range(100):
            blue, red = play_round(strategy, player, enemy, prior, rng, trade, rules,
                                   elements, rng.randrange(2) if replay else first,
                                   model if game and not replay else None,
                                   rares if not replay else (), rare_chance if not replay else 0)
            if len(blue) != 5 or not sudden_death:
                scores[len(blue)] += 1
                break
            # Both hands are redistributed from publicly played cards and one spare.
            # Use a broad prior to avoid leaking the NPC's unseen spare.
            player, enemy = blue, red
            prior = {i: 1 for i in range(len(CARD_NAMES))}
        else:
            raise RuntimeError("Sudden Death exceeded 100 rounds")
    return {i: scores[i] / games for i in range(11)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--strategy", choices=["auto", "win", "diff", "both"], default="both")
    parser.add_argument("--hand", nargs=5, default="Seifer Zell Quistis Odin Diablos".split())
    parser.add_argument("--opponent", default="Zell")
    parser.add_argument("--pdf", type=Path, help="JSON object mapping card names or IDs to weights")
    parser.add_argument("--mask", type=int, help="Level mask for variable decks")
    parser.add_argument("--rare-cards", nargs="+", default=(), help="Eligible opponent uniques")
    parser.add_argument("--rare-chance", type=int, default=0, help="First rare threshold in percent")
    parser.add_argument("--games", type=int, default=100)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--trade", choices=["One", "Diff", "Direct", "All"], default="Diff")
    parser.add_argument("--plus", action=argparse.BooleanOptionalAction, default=True)
    parser.add_argument("--same", action="store_true")
    parser.add_argument("--open", dest="open_rule", action="store_true",
                        help="Use the opponent's remaining visible cards")
    parser.add_argument("--sudden-death", action="store_true")
    args = vars(parser.parse_args())
    mode = args.pop("strategy")
    path = args.pop("pdf")
    try:
        pdf = json.loads(path.read_text(encoding="utf8")) if path else None
        if path and not isinstance(pdf, dict):
            parser.error("The PDF must be a JSON object")
        for mode in (["win", "diff"] if mode == "both" else [mode]):
            result = simulate_strats(mode, pdf=pdf, **args)
            visibility = "Open" if args["open_rule"] else "Closed"
            print(f"{objective_for(args['trade'], mode)} vs {args['opponent']} | {visibility} | {args['games']} games")
            for score, probability in result.items():
                print(f"{score:2}-{10-score:<2}  margin {2*score-10:+3}  {probability:8.3%}")
            win = sum(result[i] for i in range(6, 11))
            loss = sum(result[i] for i in range(5))
            won = sum(p * diff_prize(i) for i, p in result.items())
            lost = sum(p * diff_prize(10-i) for i, p in result.items())
            print(f"Win {win:.2%} | Draw {result[5]:.2%} | Loss {loss:.2%}")
            print(f"Diff cards/game: won {won:.3f}, lost {lost:.3f}, net {won-lost:+.3f}", flush=True)
    except (OSError, ValueError, TypeError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
