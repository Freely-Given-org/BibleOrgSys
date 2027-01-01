"""
Tests for loading the seg elements in the OSIS WLC (morphhb), in both its older and newer (2021) forms.
"""
import unittest
import tempfile
from pathlib import Path

from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.Formats.OSISXMLBible import OSISXMLBible, clean, decodeCharacterCodes


def bookText( verse:str, osisBkCode:str='Deut' ) -> str:
    return f'''<?xml version="1.0" encoding="UTF-8"?>
<osis xmlns="http://www.bibletechnologies.net/2003/OSIS/namespace">
  <osisText osisIDWork="WLC" osisRefWork="Bible" xml:lang="he">
    <header><work osisWork="WLC"><title>Test</title></work></header>
    <div type="book" osisID="{osisBkCode}">
      <chapter osisID="{osisBkCode}.6">
        <verse osisID="{osisBkCode}.6.4">{verse}</verse>
      </chapter>
    </div>
  </osisText>
</osis>
'''

WORD = '<w ID="i1" lemma="3068" morph="HNp">יְהוָ֥ה</w>'


class OSISWLCSegsTestCase(unittest.TestCase):

    def setUp(self) -> None:
        self.maxProcesses = BibleOrgSysGlobals.maxProcesses

    def tearDown(self) -> None:
        BibleOrgSysGlobals.setStrictCheckingFlag( False )
        BibleOrgSysGlobals.maxProcesses = self.maxProcesses

    def load( self, verse:str, *, paragraph:bool=False ) -> tuple[str,list[str]]:
        """
        Returns the text of the verse (without the word attributes) and the load errors.

        Like the WLC, there's a file for each book, so in strict mode it's loaded by the Python code (not the Rust parser).
        """
        BibleOrgSysGlobals.setup( 'test_OSISWLCSegs', '0.1' )
        BibleOrgSysGlobals.preloadCommonData()
        BibleOrgSysGlobals.maxProcesses = 1 # So that errors are raised here
        with tempfile.TemporaryDirectory() as folder:
            deuteronomy = bookText( verse )
            if paragraph: deuteronomy = deuteronomy.replace( '<verse', '<p><verse' ).replace( '</verse>', '</verse></p>' )
            Path( folder ).joinpath( 'Deut.xml' ).write_text( deuteronomy, encoding='utf-8' )
            Path( folder ).joinpath( 'Exod.xml' ).write_text( bookText( WORD, 'Exod' ), encoding='utf-8' )
            bible = OSISXMLBible( folder )
            bible.loadBooks()
        text = ' '.join( entry.getFullText() for entry in bible.books['DEU']._processedLines if entry.getMarker() in ('v','v~') )
        while '|' in text: # Remove the word attributes
            start = text.index( '|' )
            text = text[:start] + text[text.index( '\\w*', start ):]
        return text, bible.checkResultsDictionary.get( 'Load Errors', [] )

    def test_largeLetterInsideWord(self) -> None:
        """ As in DEU 6:4 -- the seg is part of the word, so there's no warning about joining words. """
        with self.assertNoLogs( level='CRITICAL' ):
            text, errors = self.load( f'<w ID="i0" lemma="8085" morph="HVqv2ms">שְׁמַ֖<seg type="x-large">ע</seg></w> {WORD}' )
        self.assertEqual( text, '4 \\w שְׁמַ֖ע\\w* \\w יְהוָ֥ה\\w*' )
        self.assertEqual( errors, [] )

    def test_ketivMaqaf(self) -> None:
        """ Older and newer morphhb mark the maqaf in a Ketiv reading differently, but should give the same text. """
        texts = []
        for seg in ('<seg type="x-maqqef" subType="x-ketiv">־</seg>', '<seg subType="x-maqqef" type="x-ketiv">־</seg>'):
            with self.subTest( seg ):
                text, errors = self.load( f'<w ID="i0" type="x-ketiv" lemma="c/3808" morph="HC/Tn">ו/לא</w>{seg}{WORD}' )
                self.assertIn( '\\w*־\\w יְהוָ֥ה', text )
                self.assertFalse( any( 'x-ketiv' in error or 'ID' in error for error in errors ), errors )
                texts.append( text )
        self.assertEqual( *texts )

    def test_unknownSegType(self) -> None:
        """ The text is kept and the problem recorded, except in strict mode which stops. """
        verse = f'{WORD}<seg type="x-unknown">׀</seg> {WORD}'
        with self.assertLogs( level='ERROR' ) as logs:
            text, errors = self.load( verse )
        self.assertIn( '\\w*׀ \\w', text )
        self.assertEqual( len( [line for line in logs.output if 'x-unknown' in line] ), 1, logs.output )
        self.assertEqual( len( [error for error in errors if 'x-unknown' in error] ), 1, errors ) # Errors from inside a book are kept
        BibleOrgSysGlobals.setStrictCheckingFlag( True )
        with self.assertRaisesRegex( ValueError, 'x-unknown' ): self.load( verse )


    def test_xmlLayoutIsNotALoadError(self) -> None:
        """ Line breaks and indents are just the layout of the XML file, but other multiple spaces or tabs might be mistakes. """
        for text,expected,numErrors in (('\n        ', ' ', 0), ('one\n    two', 'one two', 0), ('\t\tone\n\t\ttwo\n', ' one two', 0),
                                        ('one  two', 'one two', 1), ('one\ttwo', 'one two', 1), ('one\n  two  three', 'one two three', 1)):
            with self.subTest( text ):
                errors:list[str] = []
                self.assertEqual( clean( text, errors ), expected )
                self.assertEqual( len(errors), numErrors, errors )
        # The WLC-like layout gives no load errors at all
        _text, errors = self.load( f'\n          {WORD}\n          {WORD}\n        ' )
        self.assertEqual( errors, [] )

    def test_characterCodes(self) -> None:
        """ Codes like \\u05c4 in the WLC footnotes would look like USFM markers, so they're converted by both the Python and Rust loaders. """
        note = '<note n="4">Puncta -- a \\u05c4 is above and a \\u05c5 is below.</note>'
        for strict in (False, True):
            with self.subTest( strict=strict ):
                BibleOrgSysGlobals.setStrictCheckingFlag( strict )
                with self.assertLogs( level='WARNING' ) as logs: text, errors = self.load( f'{WORD}{note}' )
                self.assertIn( 'Puncta -- a \u05c4 is above and a \u05c5 is below.', text )
                self.assertEqual( len( [line for line in logs.output if 'DEU 6:4 Converted character codes' in line] ), 1, logs.output )
                self.assertEqual( len( [error for error in errors if '\\u05c4, \\u05c5' in error] ), 1, errors )
        for text in ('\\u005cp', '\\u005c', '\\u000a', '\\ud83d', '\\u007c', '\\untr x\\untr*', '\\u05c4a'): # Left unchanged
            self.assertEqual( decodeCharacterCodes( text ), (text, []) )

    def test_verseStartingWithText(self) -> None:
        """ Everything after the first text must be loaded by both the Python (strict mode) and Rust loaders, whether or not the verse is inside a paragraph. """
        for verse,expected in (
                ('Day one.', '4 Day one.'),
                ('\n  Day\n  one.\n', '4 Day one.'),
                ('Day\n<hi type="bold">one</hi>\n  <hi type="bold">two</hi>\nand <hi type="bold">three\n</hi>more', # Line breaks can be the only space between words
                    '4 Day \\bd one\\bd* \\bd two\\bd* and \\bd three\\bd* more'),
                ('Day\n<w lemma="1">one</w>\n<w lemma="2">two</w>.\n<note n="1">Plain.</note>Then.\n', '4 Day \\w one\\w* \\w two\\w*.\\f 1 \\ft Plain.\\f* Then.'),
                ('Day one.<note n="1">Plain.</note>', '4 Day one.\\f 1 \\ft Plain.\\f*'),
                ('Day <w lemma="1">one</w> and more<note n="1">Plain.</note> here.', '4 Day \\w one\\w* and more\\f 1 \\ft Plain.\\f* here.'),
                ('And <transChange type="added">it</transChange> was <divineName>Lord</divineName> of <hi type="italic">all</hi> things',
                    '4 And \\add it\\add* was \\nd Lord\\nd* of \\it all\\it* things') ):
            for paragraph in (False, True):
                for strict in (False, True):
                    with self.subTest( verse, paragraph=paragraph, strict=strict ):
                        BibleOrgSysGlobals.setStrictCheckingFlag( strict )
                        text, errors = self.load( verse, paragraph=paragraph )
                        self.assertEqual( text, expected )
                        self.assertEqual( errors, [] )


if __name__ == '__main__':
    unittest.main()
