import asyncio
import unittest
from collections import Counter
from unittest.mock import Mock, AsyncMock
import discord
from discord import app_commands
from nexus_arcade import DECK, Match, rank_hand, hand_png, hand_text, install, words
from dashboard_fields import validate_patch
from nexus_translation import lookup
from PIL import Image

class ArcadeTests(unittest.TestCase):
    def test_deck(self):
        self.assertEqual(len(set(DECK)),52)
    def test_rank_categories(self):
        cases=[[(14,'S'),(13,'D'),(9,'C'),(7,'S'),(2,'H')],[(14,'S'),(14,'D'),(9,'C'),(7,'S'),(2,'H')],[(14,'S'),(14,'D'),(9,'C'),(9,'S'),(2,'H')],[(14,'S'),(14,'D'),(14,'C'),(7,'S'),(2,'H')],[(14,'S'),(2,'D'),(3,'C'),(4,'S'),(5,'H')],[(14,'S'),(13,'S'),(9,'S'),(7,'S'),(2,'S')],[(14,'S'),(14,'D'),(14,'C'),(7,'S'),(7,'H')],[(14,'S'),(14,'D'),(14,'C'),(14,'H'),(2,'H')],[(14,'S'),(13,'S'),(12,'S'),(11,'S'),(10,'S')]]
        self.assertEqual([rank_hand(c)[0] for c in cases],list(range(9)))
    def test_ace_low(self):
        self.assertEqual(rank_hand([(14,'S'),(2,'D'),(3,'C'),(4,'S'),(5,'H')]),(4,5))
    def test_kicker(self):
        self.assertGreater(rank_hand([(14,'S'),(14,'D'),(13,'C'),(7,'S'),(2,'H')]),rank_hand([(14,'H'),(14,'C'),(12,'C'),(7,'D'),(2,'D')]))
    def test_no_duplicates(self):
        for _ in range(100):
            m=Match(1,2,'poker',20);m.play(1,[0,1,2]);m.play(2,[0,1,2]);allcards=m.hands[1]+m.hands[2]+m.deck
            self.assertEqual(len(set(allcards)),len(allcards));self.assertIn(m.winner(),(1,2,None))
    def test_bad_input_and_repeat(self):
        for points in (0,101,True,-5):
            with self.assertRaises(ValueError):Match(1,2,'poker',points)
        m=Match(1,2,'poker',10)
        for d in ([0,0],[5],[0,1,2,3]):
            with self.assertRaises(ValueError):m.play(1,d)
        with self.assertRaises(ValueError):m.play(3)
        m.play(1)
        with self.assertRaises(ValueError):m.play(1)
        with self.assertRaises(ValueError):m.winner()
    def test_arcade_scores(self):
        for game in ('wheel','dice'):
            m=Match(1,2,game,100);m.play(1);m.play(2);self.assertIn(m.winner(),(1,2,None))
    def test_image(self):
        hand=[(14,'S'),(13,'H'),(12,'C'),(11,'D'),(10,'S')]
        with Image.open(hand_png(hand)) as im:self.assertEqual(im.size,(750,220))
        self.assertIn('10♠',hand_text(hand))
    def test_command_and_settings(self):
        group=app_commands.Group(name='comunidad',description='Test');install(object(),lambda gid:{},group)
        command=group.get_command('duelo');self.assertIsNotNone(command);self.assertEqual([p.name for p in command.parameters],['rival','juego','puntos'])
        self.assertEqual(validate_patch({'games_competitive':True,'games_poker':True}),{'games_competitive':True,'games_poker':True})
    def test_translations(self):
        for lang in ('en','pt','de','fr'):
            self.assertNotEqual(words(lang)[1],words('es')[1]);self.assertNotEqual(lookup(lang,'No se pudo completar'), 'No se pudo completar')
        self.assertEqual(lookup('en','Este comando necesita un servidor.'),'This command requires a server.')

if __name__=='__main__':unittest.main()
