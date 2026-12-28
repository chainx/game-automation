"""Value card rewards by their eventual spell and item yields.

Card Mod and magic refinement ratios are game data. Sources:
https://hobbitdur.github.io/FF8ModdingWiki/technical-reference/menu/gf-refinement/refine-abilities-default-values/
https://gamefaqs.gamespot.com/ps/197343-final-fantasy-viii/faqs/72431/junctions

Spell and item weights are adjustable strategy preferences.
"""
from cards import CARDS

# Card ID 0 through 76, in game order. (Cards consumed, items produced, item.)
CARD_MOD = (
    (1, 5, "Screw"), (1, 1, "M-Stone Piece"), (1, 1, "M-Stone Piece"),
    (1, 1, "Vampire Fang"), (4, 1, "Rune Armlet"), (1, 1, "Mystery Fluid"),
    (1, 1, "Black Hole"), (5, 1, "Water Crystal"), (1, 1, "Zombie Powder"),
    (1, 1, "Spider Web"), (1, 1, "Cockatrice Pinion"), (1, 1, "Magic Stone"),
    (1, 1, "Magic Stone"), (1, 1, "Mesmerize Blade"), (1, 1, "Arctic Wind"),
    (1, 1, "Saw Blade"), (1, 1, "Shear Feather"), (1, 1, "Venom Fang"),
    (1, 1, "Coral Fragment"), (1, 1, "Dragon Fin"), (1, 1, "Magic Stone"),
    (1, 1, "Sharp Spike"), (1, 1, "Betrayal Sword"), (1, 1, "Dino Bone"),
    (1, 1, "Curse Spike"), (1, 1, "Water Crystal"), (1, 1, "North Wind"),
    (1, 1, "Ochu Tentacle"), (1, 1, "Running Fire"), (1, 1, "Sharp Spike"),
    (1, 1, "Cactus Thorn"), (1, 1, "Chef's Knife"), (1, 1, "Windmill"),
    (5, 1, "Healing Mail"), (1, 1, "Wizard Stone"), (2, 1, "Dino Bone"),
    (1, 1, "Bomb Fragment"), (1, 1, "Dynamo Stone"), (1, 1, "Steel Orb"),
    (5, 1, "Life Ring"), (1, 1, "Wizard Stone"), (4, 1, "Fury Fragment"),
    (3, 1, "Turtle Shell"), (3, 1, "Red Fang"), (3, 1, "Star Fragment"),
    (10, 1, "Barrier"), (10, 1, "Regen Ring"), (1, 1, "Hungry Cookpot"),
    (1, 1, "Steel Pipe"), (1, 10, "Fast Ammo"), (4, 1, "Malboro Tentacle"),
    (10, 1, "Inferno Fang"), (10, 1, "Energy Crystal"), (1, 1, "Chef's Knife"),
    (1, 1, "X-Potion"), (1, 1, "X-Potion"), (1, 10, "Death Stone"),
    (2, 1, "Turtle Shell"), (1, 1, "G-Returner"), (10, 1, "Circlet"),
    (1, 1, "Cockatrice Pinion"), (1, 30, "Dark Ammo"), (1, 30, "Demolition Ammo"),
    (1, 30, "Fire Ammo"), (5, 1, "Gambler Spirit"), (1, 10, "Holy Stone"),
    (1, 1, "G-Mega-Potion"), (1, 1, "Cactus Thorn"), (40, 1, "Jet Engine"),
    (10, 1, "Strength Love"), (1, 10, "Shell Stone"), (1, 1, "G-Mega-Potion"),
    (1, 10, "Flare Stone"), (1, 10, "Protect Stone"), (1, 5, "Meteor Stone"),
    (1, 1, "Rename Card"), (1, 1, "Ultima Stone"),
)

# Alternative uses of one item, expressed as spell copies produced.
# When an item has multiple uses, score the most valuable one.
SPELL_REFINEMENTS = {
    "M-Stone Piece": (("Esuna", 5), ("Cure", 5), ("Slow", 5)),
    "Magic Stone": (("Haste", 5), ("Cura", 5), ("Dispel", 5)),
    "Wizard Stone": (("Curaga", 5), ("Firaga", 5), ("Thundaga", 5),
                     ("Blizzaga", 5), ("Dispel", 20), ("Stop", 5), ("Bio", 5)),
    "Vampire Fang": (("Drain", 20),),
    "Rune Armlet": (("Shell", 40),),
    "Mystery Fluid": (("Meltdown", 10),),
    "Black Hole": (("Demi", 30),),
    "Water Crystal": (("Water", 50),),
    "Zombie Powder": (("Zombie", 20),),
    "Spider Web": (("Slow", 20),),
    "Cockatrice Pinion": (("Break", 20),),
    "Mesmerize Blade": (("Regen", 20),),
    "Arctic Wind": (("Blizzara", 20),),
    "Saw Blade": (("Death", 10), ("Dispel", 20)),
    "Shear Feather": (("Aero", 20),),
    "Venom Fang": (("Bio", 20),),
    "Coral Fragment": (("Thundara", 20),),
    "Dragon Fin": (("Double", 20),),
    "Betrayal Sword": (("Confuse", 20),),
    "Dino Bone": (("Quake", 20),),
    "Curse Spike": (("Pain", 10),),
    "North Wind": (("Blizzaga", 20),),
    "Ochu Tentacle": (("Blind", 30),),
    "Chef's Knife": (("Death", 30),),
    "Windmill": (("Tornado", 20),),
    "Healing Mail": (("Curaga", 20),),
    "Bomb Fragment": (("Fira", 20),),
    "Dynamo Stone": (("Thundaga", 20),),
    "Steel Orb": (("Demi", 15),),
    "Life Ring": (("Life", 20),),
    "Fury Fragment": (("Aura", 5),),
    "Turtle Shell": (("Protect", 30),),
    "Red Fang": (("Firaga", 20),),
    "Star Fragment": (("Meteor", 5),),
    "Barrier": (("Shell", 40),),
    "Regen Ring": (("Full-life", 20),),
    "Steel Pipe": (("Berserk", 20),),
    "Malboro Tentacle": (("Bio", 40),),
    "Inferno Fang": (("Flare", 20),),
    "Energy Crystal": (("Ultima", 3),),
    "Death Stone": (("Death", 1),),
    "Holy Stone": (("Holy", 1),),
    "Shell Stone": (("Shell", 1),),
    "Flare Stone": (("Flare", 1),),
    "Protect Stone": (("Protect", 1),),
    "Meteor Stone": (("Meteor", 1),),
    "Ultima Stone": (("Ultima", 1),),
}

# Value per copy, considering junction strength, useful status effects and
# availability. Higher-tier magic earns more points per copy.
SPELL_VALUES = {
    "Ultima": 10, "Full-life": 9, "Triple": 9, "Aura": 9,
    "Meltdown": 8, "Pain": 7, "Meteor": 7, "Flare": 6,
    "Tornado": 6, "Quake": 5, "Holy": 6, "Regen": 5,
    "Death": 4.5, "Haste": 5, "Curaga": 4.5, "Reflect": 4.5,
    "Double": 4, "Protect": 3, "Shell": 3, "Demi": 3.5,
    "Firaga": 3.5, "Thundaga": 3.5, "Blizzaga": 3.5, "Water": 2,
    "Bio": 3, "Drain": 3, "Confuse": 3, "Break": 3, "Stop": 3,
    "Life": 3, "Zombie": 2, "Berserk": 2, "Dispel": 2,
    "Aero": 2.5, "Cura": 2, "Fira": 1.5, "Thundara": 1.5, "Blizzara": 1.5,
    "Slow": 1.5, "Blind": 1, "Esuna": 1, "Cure": 0.5,
}

# Independent item uses, in the same point scale as magic (per item).
# Weapon components, rare ability items and X-Potions retain value.
ITEM_VALUES = {
    "Energy Crystal": 700, "Malboro Tentacle": 240, "Curse Spike": 55,
    "Star Fragment": 120, "Steel Pipe": 45, "X-Potion": 65,
    "Gambler Spirit": 200, "Jet Engine": 240, "Strength Love": 220,
    "Circlet": 150, "Dino Bone": 25, "Fury Fragment": 55,
    "Screw": 2, "Sharp Spike": 15, "Cactus Thorn": 15, "Running Fire": 15,
    "Fast Ammo": 0.75, "Dark Ammo": 0.75, "Demolition Ammo": 1,
    "Fire Ammo": 0.75, "G-Returner": 15, "G-Mega-Potion": 15,
    "Rename Card": 5, "Turtle Shell": 45,
}


def refinement_value(card):
    """Return value per card and its best spell or independent item use."""
    batch, output, item = CARD_MOD[card]
    spells = SPELL_REFINEMENTS.get(item, ())
    uses = [(ITEM_VALUES.get(item, 0 if spells else 8), "")]
    uses.extend((copies * SPELL_VALUES[spell], f" -> {copies * output} {spell}")
                for spell, copies in spells)
    value, description = max(uses)
    return value * output / batch, batch, f"{batch} card(s) -> {output} {item}{description}"


RECIPES = {card: refinement_value(card) for card in range(len(CARD_MOD))}


def reward_value(card, quantity):
    if quantity >= (1 if card >= 77 or card == 47 else 100):
        return -1
    if card >= 77 or card == 47:
        return 1000 + sum(CARDS[card][:4])
    value, batch, _ = RECIPES[card]
    # Once enough cards for several refinements are stockpiled, reduce the
    # marginal value. Only card inventory is available to the scorer.
    completion = 0.1 * value if batch > 1 and (quantity + 1) % batch == 0 else 0
    return (value + completion) / (1 + quantity / (15 * batch)) + (8 if not quantity else 0)
