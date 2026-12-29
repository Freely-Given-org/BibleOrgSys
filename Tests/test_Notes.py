#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
"""
Test the parts of notes, and the references, links, speeches, and pictures in the text of a book.
"""
from pathlib import Path
import logging
import sys
import tempfile
import unittest

sys.path.append( str( Path( __file__ ).resolve().parent.parent ) )
from bible_organisational_system import parseReferenceTarget
from BibleOrgSys.Formats.ESFMBible import ESFMBible
from BibleOrgSys.Formats.OSISXMLBible import OSISXMLBible, convertUSFMCharacterMarkersToOSIS, getOSISRefFromTarget
from BibleOrgSys.Formats.USFMBible import USFMBible


MARK = '''\\id MRK
\\usfm 3.1
\\h Mark
\\mt1 Mark
\\c 1
\\s1 Heading
\\r (\\ref Mat 1:1-3|MAT 1:1-3\\ref*; Luke 3:4)
\\p
\\v 1 He \\add said\\add*, \\qt-s |sid="q1" who="Pilate"\\*“What is \\nd truth\\nd*?”\\qt-e |eid="q1"\\* See \\ref Mic 6:8|MIC 6:8\\ref* now\\f + \\fr 1:1 \\fk truth: \\ft See \\xt Gen 1:2|GEN 1:2\\xt* and \\+ref Mic 6:9|MIC 6:9\\+ref* or \\fqa fact\\fqa*.\\f* and\\x - \\xo 1:1 \\xt Exo 3:4; Lev 5:6\\x* more \\jmp here|link-href="https://x.org"\\jmp*.
\\q1
\\v 2 \\wj “Go,”\\wj* he said.\\ef a \\cat People\\cat*\\fr 1:2 \\fq go: \\ft Study \\fp Next para.\\ef* \\fig cap|src="a.jpg" size="col" ref="1:2"\\fig*
\\p \\qt1-s |who="Bob"\\*Hello
\\s1 Not said
\\p
\\v 3 there\\qt1-e\\*.\\fe + \\fr 1.3 \\ft End.\\fe* \\fig |b.jpg|span||©|Boat|1:3\\fig*
'''


class NotesTestCase( unittest.TestCase ):
    @classmethod
    def setUpClass( cls ) -> None:
        cls.folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup( cls.folder.cleanup )
        cls.book = cls.load( USFMBible, 'usfm', MARK )

    @classmethod
    def load( cls, BibleClass, extension:str, text:str ):
        folder = Path( cls.folder.name, extension ); folder.mkdir()
        folder.joinpath( f'42MRK.{extension}' ).write_text( text, encoding='utf-8' )
        bible = BibleClass( folder, 'Test' ); bible.preload(); bible.loadBooks()
        return bible.books['MRK']

    def test_notes( self ) -> None:
        notes = self.book.getNotes()
        self.assertEqual( [(note.C,note.V,note.marker,note.caller,note.category,note.origin,note.text) for note in notes],
            [('1','1','f','+','','1:1','truth: See Gen 1:2 and Mic 6:9 or fact.'), ('1','1','x','-','','1:1','Exo 3:4; Lev 5:6'),
             ('1','2','ef','a','People','1:2','go: Study Next para.'), ('1','3','fe','+','','1.3','End.')] )
        first = notes[0]
        self.assertEqual( first.parts, [('fk','truth:'),('ft','See'),('xt','Gen 1:2'),('ft','and Mic 6:9 or'),('fqa','fact'),('ft','.')] )
        self.assertEqual( [reference.target for reference in first.references], ['GEN 1:2','MIC 6:9'] )
        entry = self.book._processedLines[first.entryIndex]
        self.assertTrue( entry.getCleanText()[:first.position].endswith( 'Mic 6:8 now' ) )
        self.assertEqual( entry.getExtras()[first.noteIndex].getType(), 'fn' )
        self.assertEqual( [note.marker for note in self.book.getNotes( 1, 2 )], ['ef'] )
        self.assertEqual( self.book.getNotes( 7 ), [] )
        self.assertEqual( repr( notes[3] ), 'BibleNote(1:3 fe "End.")' )

    def test_references_and_links( self ) -> None:
        references = self.book.getSpans( kind='reference' )
        self.assertEqual( [(span.V,span.text,span.target,span.noteIndex) for span in references],
            [('0','Mat 1:1-3','MAT 1:1-3',None), ('1','Mic 6:8','MIC 6:8',None), ('1','Gen 1:2','GEN 1:2',0), ('1','Mic 6:9','MIC 6:9',0)] )
        self.assertEqual( references[0].targetRange, (('MAT','1','1'),('MAT','1','3')) )
        link, = self.book.getSpans( kind='link' )
        self.assertEqual( (link.text,link.target,link.targetRange), ('here','https://x.org',None) )

    def test_speeches( self ) -> None:
        speeches = self.book.getSpans( kind='speech' )
        self.assertEqual( [(span.V,span.who,span.subtype,span.text) for span in speeches],
            [('1','Pilate','','“What is truth?”'), ('2','Jesus','wordsOfJesus','“Go,”'), ('2','Bob','','Hello there')] )
        self.assertLess( speeches[2].entryIndex, speeches[2].endEntryIndex )
        self.assertEqual( speeches[0].attributes, {'sid':'q1','who':'Pilate'} )
        self.assertEqual( [span.who for span in self.book.getSpans( '1', '3', 'speech' )], ['Bob'] ) # It started in the verse before
        with self.assertRaises( ValueError ): self.book.getSpans( kind='speeches' )

    def test_pictures( self ) -> None:
        self.assertEqual( [(span.text,span.attributes) for span in self.book.getSpans( kind='picture' )],
            [('cap',{'src':'a.jpg','size':'col','ref':'1:2'}), ('Boat',{'src':'b.jpg','size':'span','copy':'©','ref':'1:3'})] )

    def test_ESFM_codes_are_not_in_the_text( self ) -> None:
        book = self.load( ESFMBible, 'ESFM', '\\id MRK\n\\usfm 3.0\n\\ide UTF-8\n\\rem ESFM v0.6 MRK\n\\rem WORDTABLE words.tsv\n\\h Mark\n\\toc1 Mark\n\\mt1 Mark\n\\c 1\n\\p\n'
                            '\\v 1 \\wj Go¦12 now¦13\\wj* word\\f + \\fr 1:1 \\ft Or \\+add the¦14\\+add* one¦15\\f*\n' )
        self.assertEqual( [span.text for span in book.getSpans( kind='speech' )], ['Go now'] )
        note, = book.getNotes()
        self.assertEqual( (note.text,note.parts), ('Or the one',[('ft','Or the one')]) )

    def test_targets( self ) -> None:
        self.assertEqual( parseReferenceTarget( 'MIC 6:8,9' ), (('MIC','6','8'),('MIC','6','9')) )
        self.assertIsNone( parseReferenceTarget( 'https://x.org' ) )
        for target,expected in (('MIC 6:8-9','Mic.6.8-Mic.6.9'), ('MIC 6','Mic.6'), ('1CO 6:8b','1Cor.6.8'), ('here',None)):
            self.assertEqual( getOSISRefFromTarget( target ), expected )

    def test_OSIS_references_keep_their_targets( self ) -> None:
        self.assertEqual( convertUSFMCharacterMarkersToOSIS( 'See \\ref 6:8|MIC 6:8\\ref* and \\rq \\+ref 2:4|GEN 2:4\\+ref*\\rq*' ),
                            'See <reference osisRef="Mic.6.8">6:8</reference> and <reference osisRef="Gen.2.4">2:4</reference>' )
        logging.disable( logging.CRITICAL ); self.addCleanup( logging.disable, logging.NOTSET ) # The pictures can't be exported
        folder = Path( self.folder.name, 'OSIS' ); folder.mkdir()
        bible = USFMBible( Path( self.folder.name, 'usfm' ), 'Test' ); bible.preload(); bible.loadBooks()
        bible.toOSISXML( folder )
        again = OSISXMLBible( folder, 'Test' ); again.load()
        targets = [(span.V,span.target,span.noteIndex is None) for span in again.books['MRK'].getSpans( kind='reference' )]
        for target in (('0','MAT 1:1-3',True), ('1','MIC 6:8',True), ('1','GEN 1:2',False), ('1','MIC 6:9',False)):
            with self.subTest( target=target ): self.assertIn( target, targets )


if __name__ == '__main__':
    unittest.main()
