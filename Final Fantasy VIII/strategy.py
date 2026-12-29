"""Triple Triad decisions using public information and the player's cards."""

from functools import lru_cache
import json
from opponents import DIRECTORY, opponent_key, opponent_names
from prob_model import expected_worst, game_model, hand_probability
from board_reader import CARDS


@lru_cache(maxsize=9)
def neighbours(pos):
    row, col = divmod(pos, 3)
    return (pos - 3 if row else None, pos + 1 if col < 2 else None,
            pos + 3 if row < 2 else None, pos - 1 if col else None)


def _captures(board, pos, card, owner, rules, elements):
    element = elements[pos]
    modifier = 0
    if rules["elemental"] and element:
        modifier = 1 if element == CARDS[card][4] else -1
    same = []
    sums = {}
    normal = set()
    for side, other in enumerate(neighbours(pos)):
        attack = CARDS[card][side]
        if other is None:
            if rules["same_wall"] and attack == 10:
                same.append(None)
        elif board[other]:
            target, colour, bonus = board[other]
            defence = CARDS[target][side ^ 2]
            if attack == defence:
                same.append(other)
            sums.setdefault(attack + defence, []).append(other)
            if colour != owner and attack + modifier > defence + bonus:
                normal.add(other)

    special = set()
    if rules["same"] and len(same) >= 2:
        special.update(i for i in same if i is not None)
    if rules["plus"]:
        for group in sums.values():
            if len(group) >= 2 and any(board[i][1] != owner for i in group):
                special.update(group)
    combo = tuple(i for i in special if board[i][1] != owner)
    # Same can match two friendly neighbours. A simultaneous normal capture
    # still starts a combo even when neither matching card changes owner.
    return modifier, normal.union(combo), bool(special)


def simulate(board, pos, card, owner, rules, elements):
    """Each occupied cell is (card ID, current owner, elemental modifier)."""
    modifier, flips, special = _captures(board, pos, card, owner, rules, elements)
    result = board.copy()
    result[pos] = (card, owner, modifier)
    # When a special capture triggers a combo, simultaneous normal captures
    # can also propagate it (Quistis capturing Trauma alongside Odin).
    combo = list(flips) if special else []
    for i in flips:
        result[i] = (board[i][0], owner, board[i][2])
    while combo:
        source = combo.pop()
        attacker, _, bonus = result[source]
        for side, other in enumerate(neighbours(source)):
            if other is None or not result[other] or result[other][1] == owner:
                continue
            target, _, defence_bonus = result[other]
            if CARDS[attacker][side] + bonus > CARDS[target][side ^ 2] + defence_bonus:
                result[other] = (target, owner, defence_bonus)
                combo.append(other)
    return result


def catalogue_mask(opponent):
    names = opponent_names()
    key = opponent_key(opponent, names)
    profiles = json.loads((DIRECTORY / "opponent_profiles.json").read_text())
    rows = profiles.get(key, [])
    # A shared deck ID can have multiple NPCs, e.g. Zell and a prison player.
    named = [row for row in rows if row["script"].split("::")[0].casefold()
             == names.get(key, "").casefold()]
    masks = {row["level_mask"] for row in named or rows}
    if len(masks) == 1:
        mask = masks.pop()
        if isinstance(mask, int):
            return mask & 127 or 1
    return None


def load_distribution(opponent, mask=None):
    if mask is None and opponent is not None:
        mask = catalogue_mask(opponent)
    return game_model(mask or 127) | {"mask": mask}


def objective_for(trade, strategy="auto"):
    if strategy == "auto":
        return "diff" if trade == "Diff" else "win"
    if strategy not in ("win", "diff"):
        raise ValueError("Expected auto, win or diff")
    return strategy


def diff_prize(blue):
    return min(5, max(0, 2 * blue - 10))


def open_move(board, hand, enemy, rules, elements, objective, diagnostics):
    """Alpha-beta search with actual cards. Solve the last six squares fully."""
    empty = board.count(None)
    depth = empty if empty <= 6 else 3
    mine = tuple(c["card_id"] for c in hand)

    def search(layout, ours, theirs, blue_turn, left, alpha, beta):
        if not left:
            blue = len(ours) + sum(c is not None and c[1] == 1 for c in layout)
            if None not in layout:
                if blue == 5 and rules.get("sudden_death"):
                    return 0.5 if objective == "win" else 1.0
                return float(blue > 5) if objective == "win" else diff_prize(blue)
            # At the horizon favour protected edges and retain strong cards.
            value = 10 * (blue - 5)
            for pos, cell in enumerate(layout):
                if cell is None:
                    continue
                for side, other in enumerate(neighbours(pos)):
                    if other is not None and layout[other] is None:
                        value += (1 if cell[1] else -1) * (CARDS[cell[0]][side] + cell[2] - 6) * .35
            return value + .12 * sum(sum(CARDS[c][:4]) for c in ours)
        cards = ours if blue_turn else theirs
        best = -float("inf") if blue_turn else float("inf")
        for card in dict.fromkeys(cards):
            i = cards.index(card)
            rest = cards[:i] + cards[i+1:]
            for pos, cell in enumerate(layout):
                if cell is not None:
                    continue
                after = simulate(layout, pos, card, int(blue_turn), rules, elements)
                value = search(after, rest if blue_turn else ours, theirs if blue_turn else rest,
                               not blue_turn, left - 1, alpha, beta)
                if blue_turn:
                    best = max(best, value)
                    alpha = max(alpha, best)
                else:
                    best = min(best, value)
                    beta = min(beta, best)
                if alpha >= beta:
                    return best
        return best

    ranked = []
    for i, entry in enumerate(hand):
        for pos, cell in enumerate(board):
            if cell is None:
                after = simulate(board, pos, mine[i], 1, rules, elements)
                value = search(after, mine[:i] + mine[i+1:], tuple(enemy), False,
                               depth - 1, -float("inf"), float("inf"))
                ranked.append((value, entry, pos))
    ranked.sort(key=lambda item: item[0], reverse=True)
    if diagnostics:
        diagnostics("candidate_scores", objective=objective, model="open", depth=depth,
                    opponent_hand=list(enemy), candidates=[
                        dict(card=c["name"], position=p, score=round(v, 3)) for v,c,p in ranked])
    return ranked[0][1:]


def choose_move(state, diagnostics=None, distribution=None, strategy="auto"):
    cells = [cell for row in state["board"] for cell in row]
    board = [(c["card_id"], c["owner_id"], c["modifier"]) if c["occupied"] else None
             for c in cells]
    elements = [c["board_element_id"] for c in cells]
    rules = state["rules"]
    objective = objective_for(state["trade_rule"], strategy)
    hand = [c for c in state["player_hand"] if not c["played"]]
    if not hand or None not in board:
        raise RuntimeError("No legal move")
    enemy_count = board.count(None) + 1 - len(hand)
    if rules.get("open"):
        visible = state.get("opponent_hand")
        if (isinstance(visible, (list, tuple)) and len(visible) == enemy_count
                and all(type(c) is int and 0 <= c < len(CARDS) for c in visible)):
            return open_move(board, hand, visible, rules, elements, objective, diagnostics)
        if diagnostics:
            diagnostics("open_hand_unavailable", expected=enemy_count)
    quantities = [c["quantity"] for c in state["inventory"]]
    # Consider every card whose identity could still be in the hidden hand.
    # Skipping card IDs can miss Plus combinations made by specific values.
    own = {c["card_id"] for c in state["player_hand"]}
    played = {c["card_id"] for c in cells if c["occupied"]
              and c.get("hand_slot") in range(5)}
    params = state.get("opponent_parameters")
    mask = (params["level_mask"] & 127 or 1) if params else 127
    model = distribution or game_model(mask)
    if params and model.get("selected") == "game" and model["mask"] != mask:
        model = game_model(mask)
    if not params and not distribution:
        # Redistributed hands can contain our own rares and duplicate ordinaries.
        played = {i for i in played if i >= 77}
        model = {"weights": {i: 1 if i < 77 else 0.1 for i in range(len(CARDS))}}
    weights = {i: w for i, w in model["weights"].items()
               if w > 0 and i not in played and
               (mask & (1 << (i // 11)) if i < 77 else i not in own)}
    eligible = []
    if params and params["deck_id"] and params["rare_chance"] and not any(
            i >= 77 for i in model["weights"]):
        eligible = [i for i in range(77, len(CARDS))
                    if not quantities[i] and i not in own
                    and state["inventory"][i]["raw"] == params["deck_id"]]
    required = sum(1 << i for i in played)
    probability = None
    if model.get("selected") == "game":
        probability = hand_probability(model["weights"], eligible,
                                       params["rare_chance"] if params else 0)
        if probability(required):
            weights.update({i: 1 for i in eligible if i not in played})
            weights = {i: w for i, w in weights.items() if probability(required | (1 << i))}
        else:
            if diagnostics:
                diagnostics("inconsistent_deck", played=sorted(played), mask=mask)
            probability = None
    possible = list(weights)
    if not possible:
        raise ValueError("No eligible opponent cards remain")

    def score(layout, remaining):
        blue = remaining
        value = 0
        for i, cell in enumerate(layout):
            if not cell or cell[1] != 1:
                continue
            blue += 1
            if rules["plus"] and i in (0, 2, 6, 8) and None in layout:
                value += 3
            # Favor cards with strong exposed edges and leave space to make
            # captures during the next turn.
            for side, other in enumerate(neighbours(i)):
                if other is not None and layout[other] is None:
                    value += (CARDS[cell[0]][side] + cell[2] - 6) * 0.35
        if None not in layout:
            if blue == 5 and rules["sudden_death"]:
                # Approximate a replay as an even match with a two-card prize.
                return 0.5 if objective == "win" else 1.0
            return float(blue > 5) if objective == "win" else diff_prize(blue)
        return 10 * (blue - 5) + value

    def aggregate(values, count, seen):
        if probability:
            return expected_worst(probability, seen, values)
        # Custom simulation PDFs and redistributed hands have no scripted deal.
        values = [(v, sum(w for i, w in weights.items() if bits & (1 << i)))
                  for v, bits in values]
        total = sum(weight for _, weight in values)
        left = total
        survival = 1.0
        result = 0.0
        for value, weight in sorted(values):
            left -= weight
            following = (max(0, left) / total) ** count
            result += value * (survival - following)
            survival = following
        return result

    group_cache = {}

    def final_groups(pos, layout):
        # On the last square only immediate flips and combo starters matter.
        # The rest of the board affects combo propagation, handled by simulate.
        edges = tuple((CARDS[layout[i][0]][side ^ 2], *layout[i][1:])
                      for side, i in enumerate(neighbours(pos)) if i is not None)
        if (pos, edges) in group_cache:
            return group_cache[pos, edges]
        groups = {}
        for card in possible:
            _, flips, combo = _captures(layout, pos, card, 0, rules, elements)
            key = frozenset(flips), combo
            groups.setdefault(key, []).append(card)
        group_cache[pos, edges] = [
            (cards[0], sum(1 << c for c in cards))
            for cards in groups.values()]
        return group_cache[pos, edges]

    def final_reply(layout, previous, remaining):
        pos = layout.index(None)
        values = []
        seen = required | (1 << previous)
        for card, members in final_groups(pos, layout):
            if members & ~seen:
                final = simulate(layout, pos, card, 0, rules, elements)
                values.append((score(final, remaining), members & ~seen))
        return aggregate(values, enemy_count - 1, seen)

    def evaluate(move, lookahead=False):
        entry, pos = move
        after = simulate(board, pos, entry["card_id"], 1, rules, elements)
        rest = [c["card_id"] for c in hand if c["slot"] != entry["slot"]]
        remaining = len(rest)
        now = score(after, remaining)
        if None not in after:
            return now
        replies = []
        terminal = after.count(None) <= 3
        for hypothetical in possible:
            enemy_moves = [simulate(after, j, hypothetical, 0, rules, elements)
                           for j, cell in enumerate(after) if cell is None]
            if lookahead and rest and len(enemy_moves) > 1:
                if not terminal and (after.count(None) == 8 or
                                     not (rules["plus"] or rules["same"])):
                    enemy_moves.sort(key=lambda layout: score(layout, remaining))
                    enemy_moves = enemy_moves[:2]
                outcomes = []
                for defence in enemy_moves:
                    next_moves = [simulate(defence, j, card, 1, rules, elements)
                                  for card in rest for j, cell in enumerate(defence) if cell is None]
                    if defence.count(None) == 2:
                        # One further opponent placement will end this game.
                        outcomes.append(max(final_reply(layout, hypothetical, remaining - 1)
                                            for layout in next_moves))
                    else:
                        best = max(score(layout, remaining - 1) for layout in next_moves)
                        outcomes.append(best if terminal else
                                        0.25 * score(defence, remaining) + 0.75 * best)
                reply = min(outcomes)
            else:
                reply = min(score(layout, remaining) for layout in enemy_moves)
            replies.append((reply, 1 << hypothetical))
        expected = aggregate(replies, enemy_count, required)
        return expected if terminal else 0.15 * now + 0.85 * expected

    moves = [(entry, i) for entry in hand for i, cell in enumerate(board) if cell is None]
    if len(moves) > 15:
        ranked = sorted(((evaluate(move), move) for move in moves),
                        key=lambda item: item[0], reverse=True)
        if diagnostics:
            diagnostics("candidate_screening", candidates=[
                dict(card=move[0]["name"], position=move[1], score=round(value, 3))
                for value, move in ranked])
        moves = [move for _, move in ranked[:8]]
    ranked = sorted(((evaluate(move, lookahead=True), move) for move in moves),
                    key=lambda item: item[0], reverse=True)
    if diagnostics:
        diagnostics("candidate_scores", objective=objective, model="distribution", candidates=[
            dict(card=move[0]["name"], position=move[1], score=round(value, 3))
            for value, move in ranked], enemy_cards_considered=len(possible))
    return ranked[0][1]
