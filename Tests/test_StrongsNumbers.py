"""
Tests for getting Strong's numbers from the attributes of words, including the unfoldingWord ones.
"""
import unittest

from BibleOrgSys.Formats import PierceOnlineBible
from BibleOrgSys.Formats.theWordBible import convertUSFMWordFields
from BibleOrgSys.Internals.InlineMarkup import getStrongsNumbers


class StrongsNumbersTestCase(unittest.TestCase):

    def test_getStrongsNumbers(self) -> None:
        for value,expected in ( ('G976',[('G',976)]), ('H0430',[('H',430)]), ('H1254a',[('H',1254)]), ('1234',[('',1234)]), ('A12',[('A',12)]),
                                ('G3756,G3361',[('G',3756),('G',3361)]), ('H1 H2',[('H',1),('H',2)]), ('h7225',[('H',7225)]),
                                ('G09760',[('G',976)]), ('G35880',[('G',3588)]), ('G41775',[]), # unfoldingWord Greek
                                ('b:H7225',[('H',7225)]), ('c:d:H5971a',[('H',5971)]), ('l',[]), ('',[]), ('G00000',[]) ):
            with self.subTest( value ): self.assertEqual( getStrongsNumbers( f'lemma="x1" strong="{value}" x-morph="He,R:Ncfsa"' ), expected )
        for attributes in ( '', 'grace', 'lemma="G123"', 'x-strong="G1234"' ):
            with self.subTest( attributes ): self.assertEqual( getStrongsNumbers( attributes ), [] )

    def test_theWord(self) -> None:
        for value,expected in ( ('G09760','<WG976>'), ('c:b:H3605','<WH3605>'), ('G41775',''), ('l','') ):
            with self.subTest( value ): self.assertEqual( convertUSFMWordFields( f'\\w x|strong="{value}"\\w*', 'theWord' ), (f'x{expected}',bool(expected)) )

    def test_OnlineBible(self) -> None:
        self.assertEqual( PierceOnlineBible.getStrongsNumbers( 'G09760', True ), [976] )
        self.assertEqual( PierceOnlineBible.getStrongsNumbers( 'G41775', True ), [] )
        self.assertEqual( PierceOnlineBible.getStrongsNumbers( 'c:b:H3605', False ), [3605] )


if __name__ == '__main__':
    unittest.main()
