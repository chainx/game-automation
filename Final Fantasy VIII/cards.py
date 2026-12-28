# Captured card parameters in card ID order: north, east, south, west, element.
CARDS = (
    (1, 4, 1, 5, 0),  # Geezard
    (5, 1, 1, 3, 0),  # Funguar
    (1, 3, 3, 5, 0),  # Bite Bug
    (6, 1, 1, 2, 0),  # Red Bat
    (2, 3, 1, 5, 0),  # Blobra
    (2, 1, 4, 4, 4),  # Gayla
    (1, 5, 4, 1, 0),  # Gesper
    (3, 5, 2, 1, 8),  # Fastitocalon-F
    (2, 1, 6, 1, 0),  # Blood Soul
    (4, 2, 4, 3, 0),  # Caterchipillar
    (2, 1, 2, 6, 4),  # Cockatrice
    (7, 1, 3, 1, 0),  # Grat
    (6, 2, 2, 3, 0),  # Buel
    (5, 3, 3, 4, 0),  # Mesmerize
    (6, 1, 4, 3, 2),  # Glacial Eye
    (3, 4, 5, 3, 0),  # Belhelmel
    (5, 3, 2, 5, 32),  # Thrustaevis
    (5, 1, 3, 5, 16),  # Anacondaur
    (5, 2, 5, 2, 4),  # Creeps
    (4, 4, 5, 2, 4),  # Grendel
    (3, 2, 1, 7, 0),  # Jelleye
    (5, 2, 5, 3, 0),  # Grand Mantis
    (6, 6, 3, 2, 0),  # Forbidden
    (6, 3, 1, 6, 8),  # Armadodo
    (3, 5, 5, 5, 16),  # Tri-Face
    (7, 5, 1, 3, 8),  # Fastitocalon
    (7, 1, 5, 3, 2),  # Snow Lion
    (5, 6, 3, 3, 0),  # Ochu
    (5, 6, 2, 4, 1),  # SAM08G
    (4, 4, 7, 2, 1),  # Death Claw
    (6, 2, 6, 3, 0),  # Cactuar
    (3, 6, 4, 4, 0),  # Tonberry
    (7, 2, 3, 5, 8),  # Abyss Worm
    (2, 3, 6, 7, 0),  # Turtapod
    (6, 5, 4, 5, 0),  # Vysage
    (4, 6, 2, 7, 0),  # T-Rexaur
    (2, 7, 6, 3, 1),  # Bomb
    (1, 6, 4, 7, 4),  # Blitz
    (7, 3, 1, 6, 0),  # Wendigo
    (7, 4, 4, 4, 0),  # Torama
    (3, 7, 3, 6, 0),  # Imp
    (6, 2, 7, 3, 16),  # Blue Dragon
    (4, 5, 5, 6, 8),  # Adamantoise
    (7, 5, 4, 3, 1),  # Hexadragon
    (6, 5, 6, 5, 0),  # Iron Giant
    (3, 6, 5, 7, 0),  # Behemoth
    (7, 6, 5, 3, 64),  # Chimera
    (3, 10, 2, 1, 0),  # PuPu
    (6, 2, 6, 7, 0),  # Elastoid
    (5, 5, 7, 4, 0),  # GIM47N
    (7, 7, 4, 2, 16),  # Malboro
    (7, 2, 7, 4, 1),  # Ruby Dragon
    (5, 3, 7, 6, 0),  # Elnoyle
    (4, 6, 7, 4, 0),  # Tonberry King
    (6, 6, 2, 7, 0),  # Biggs and Wedge
    (2, 8, 8, 4, 0),  # Fujin and Raijin
    (7, 8, 3, 4, 32),  # Elvoret
    (4, 8, 7, 3, 0),  # X-ATM092
    (7, 2, 8, 5, 0),  # Granaldo
    (1, 8, 8, 3, 16),  # Gerogero
    (8, 2, 8, 2, 0),  # Iguion
    (6, 8, 4, 5, 0),  # Abadon
    (4, 8, 5, 6, 0),  # Trauma
    (1, 8, 4, 8, 0),  # Oilboyle
    (6, 5, 8, 4, 0),  # Shumi Tribe
    (7, 5, 8, 1, 0),  # Krysta
    (8, 4, 4, 8, 0),  # Propagator
    (8, 8, 4, 4, 0),  # Jumbo Cactuar
    (8, 5, 2, 8, 4),  # Tri-Point
    (5, 6, 6, 8, 0),  # Gargantua
    (8, 6, 7, 3, 0),  # Mobile Type 8
    (8, 3, 5, 8, 0),  # Sphinxara
    (8, 8, 5, 4, 0),  # Tiamat
    (5, 7, 8, 5, 0),  # BGH251F2
    (6, 8, 4, 7, 0),  # Red Giant
    (1, 8, 7, 7, 0),  # Catoblepas
    (7, 7, 2, 8, 0),  # Ultima Weapon
    (4, 4, 8, 9, 0),  # Chubby Chocobo
    (9, 6, 7, 3, 0),  # Angelo
    (3, 7, 9, 6, 0),  # Gilgamesh
    (9, 3, 9, 2, 0),  # MiniMog
    (9, 4, 8, 4, 0),  # Chicobo
    (2, 9, 9, 4, 4),  # Quezacotl
    (6, 7, 4, 9, 2),  # Shiva
    (9, 6, 2, 8, 1),  # Ifrit
    (8, 9, 6, 2, 0),  # Siren
    (5, 1, 9, 9, 8),  # Sacred
    (9, 5, 2, 9, 8),  # Minotaur
    (8, 4, 10, 4, 0),  # Carbuncle
    (5, 10, 8, 3, 0),  # Diablos
    (7, 10, 1, 7, 64),  # Leviathan
    (8, 10, 3, 5, 0),  # Odin
    (10, 1, 7, 7, 32),  # Pandemona
    (7, 4, 6, 10, 0),  # Cerberus
    (9, 10, 4, 2, 128),  # Alexander
    (7, 2, 7, 10, 1),  # Phoenix
    (10, 8, 2, 6, 0),  # Bahamut
    (3, 1, 10, 10, 16),  # Doomtrain
    (4, 4, 9, 10, 0),  # Eden
    (10, 7, 2, 8, 0),  # Ward
    (6, 7, 6, 10, 0),  # Kiros
    (5, 10, 3, 9, 0),  # Laguna
    (10, 8, 6, 4, 0),  # Selphie
    (9, 6, 10, 2, 0),  # Quistis
    (2, 6, 9, 10, 0),  # Irvine
    (8, 5, 10, 6, 0),  # Zell
    (4, 10, 2, 10, 0),  # Rinoa
    (10, 10, 3, 3, 0),  # Edea
    (6, 9, 10, 4, 0),  # Seifer
    (10, 4, 6, 9, 0),  # Squall
)
