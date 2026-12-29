#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
"""
Check that the extensive checks find real problems, and don't complain about things that are ok.
"""
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.append( str( Path( __file__ ).resolve().parent.parent ) )
from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.Formats.USFMBible import USFMBible
from BibleOrgSys.Internals.ExtensiveChecks import runExtensiveChecks, FilledOptions, isOneLetterDifferent, fromRomanNumeral

from BibleOrgSys.Internals.ProperNames import loadProperNames


def makeChapters( numChapters:int, numVerses:int=20 ) -> dict[tuple[int,int],str]:
    return { (C,V):f'Then Zedekiah went up to look at verse {V}.' for C in range( 1, numChapters+1 ) for V in range( 1, numVerses+1 ) }

def makeBook( code:str, name:str, verses:dict[tuple[int,int],str], shortName:str|None=None, headings:dict[tuple[int,int],str]={}, extraHeader:str='' ) -> str:
    lines = [f'\\id {code}', f'\\h {name}', f'\\toc1 {name}', f'\\toc2 {name}', f'\\toc3 {shortName or name}', f'{extraHeader}\\mt1 {name}']
    for (C,V),text in verses.items():
        if V == 1: lines += [f'\\c {C}', '\\p']
        if (C,V) in headings: lines += [*headings[(C,V)].split( '\n' ), '\\p']
        lines.append( f'\\v {V} {text}' )
    return '\n'.join( lines ) + '\n'


class ExtensiveCheckTests( unittest.TestCase ):

    def setUp( self ) -> None:
        BibleOrgSysGlobals.verbosityLevel = 0
        # Most tests shouldn't depend on whether this computer has the names file
        self.namesFilepath = None
        patcher = patch( 'BibleOrgSys.Internals.ExtensiveChecks.findNamesFile', lambda: self.namesFilepath )
        patcher.start()
        self.addCleanup( patcher.stop )

    def check( self, *books:str, filledOptions:FilledOptions|None=None ):
        """ Returns the sections: origins, references, formats, headers, names, headings, major headings (but completeness is saved separately) """
        with tempfile.TemporaryDirectory() as folder:
            for book in books: Path( folder ).joinpath( f'{book[4:7]}.usfm' ).write_text( book, encoding='utf-8' )
            bible = USFMBible( folder, givenAbbreviation='TST' )
            bible.preload()
            bible.loadBooks()
            self.assertEqual( len(bible.books), len(books) )
            with tempfile.TemporaryDirectory() as outputFolder:
                self.assertEqual( bible.doExtensiveChecks( outputFolder ), {'extensiveChecks':'Extensive_Checks/index.html'} )
                self.html = Path( outputFolder ).joinpath( 'Extensive_Checks/index.html' ).read_text( encoding='utf-8' )
            self.completeness, *otherSections = runExtensiveChecks( bible, filledOptions=filledOptions )
            return otherSections

    def checkReferences( self, *references:str, marker:str='xt', numChapters:int=20 ) -> list[str]:
        """ Put the references into Genesis, and return the problem messages. """
        genesis, matthew, marc, micah = makeChapters( numChapters ), makeChapters( 12 ), makeChapters( 16 ), makeChapters( 7 )
        for V,reference in enumerate( references, start=1 ): genesis[(1,V)] += f'\\x + \\xo 1:{V} \\{marker} {reference}\\x*'
        self.sections = self.check( makeBook( 'GEN', 'Genesis', genesis, 'Gen' ), makeBook( 'MAT', 'Matthieu', matthew, 'Matt' ),
                                    makeBook( 'MRK', 'Marc', marc ), makeBook( 'MIC', 'Michée', micah ), makeBook( '1JN', '1 Jean', makeChapters( 5 ) ), filledOptions=FilledOptions( all=True ) )
        return [message for _place,message in self.sections[1].problems]

    def getFoundCount( self ) -> int: return int( self.sections[1].notes[0].split()[1] )

    def testGoodReferences( self ) -> None:
        self.assertEqual( self.checkReferences( 'Matt 5:3', 'Mat. 5:3-6; 6:7,9', 'Gen 1:20–2:3. 1 Jean 3:2, 3.', 'cf. (Gen 7:6-9. 1 Jn 5:1.) Mt 12:20', 'Gen 3; Michée 4-5', '2:3' ), [] )
        self.assertEqual( self.getFoundCount(), 13 )
        self.assertEqual( self.sections[1].tables, [] ) # No unknown names

    def testBadReferences( self ) -> None:
        problems = self.checkReferences( 'Matt 13:1', 'Matt 5:21', 'Gen 2:3, 25', 'Matt 5:6-4', 'Gen 21', 'Gen 1:2-3:33' )
        self.assertEqual( len(problems), 6, problems )
        self.assertIn( 'no chapter 13', problems[0] )
        self.assertIn( 'no verse 21 in chapter 5', problems[1] )
        self.assertIn( 'Gen 2:25', problems[2] )
        self.assertIn( 'backwards', problems[3] )
        self.assertIn( 'no chapter 21', problems[4] )
        self.assertIn( 'no verse 33 in chapter 3', problems[5] )
        self.assertNotIn( 'v~', self.html )

    def testMissingBooksAndUnknownNames( self ) -> None:
        self.assertEqual( self.checkReferences( 'Romans 3:4', 'Xyzzy 99:99; 88:88' ), [] )
        self.assertIn( 'Romans (1)', ' '.join( self.sections[1].notes ) )
        self.assertEqual( self.sections[1].tables[0][2], [['Xyzzy','2','Genesis 1:2']] )

    def testUncertainNames( self ) -> None:
        """ Mc is Micah in English, but it must be Marc here because there's a chapter 16 """
        self.assertEqual( self.checkReferences( 'Mc 16:1', 'Mc 15:2', 'Mc 14:3', 'Mc 13:4', 'Mc 12:5', 'Mc 1:6' ), [] )
        self.assertEqual( self.getFoundCount(), 6 )

    def testChapterBeforeNumberedName( self ) -> None:
        self.assertEqual( self.checkReferences( 'Gen 1. Matt 2:3', 'Gen 3:4. 1 Jean 2:3' ), [] )
        self.assertEqual( self.getFoundCount(), 4 )

    def testOtherStyles( self ) -> None:
        for references,count in ((('Gen 3,19.20; 7,5','Matt 4,5–6'),4), (('Gen. 1. 9.','Matt. 12. 5.'),2), (('Gen iv. 7','Gen vii. 1, &c.'),2), (('Gen 5 :7','Matt 9 :1-2'),2)):
            with self.subTest( references=references ):
                self.assertEqual( self.checkReferences( *references ), [] )
                self.assertEqual( self.getFoundCount(), count )

    def testNoteText( self ) -> None:
        """ Only look for obvious references in ordinary text """
        self.assertEqual( self.checkReferences( 'about 3:00 p.m. or 5:99 miles', 'See Matt 5:44.', 'KJB: Gen.3.99', marker='xta' ), ['\\xta Matt 5:44: there’s no verse 44 in chapter 5 (the last one is 20)'] )

    def testChapterWordsInNoteText( self ) -> None:
        """ Kap. 3,19 is in the same book unless there's another book name right before it """
        genesis = makeChapters( 7 )
        for V,note in enumerate( ('Vergl. Kap. 3,19.25; 7,5', 'S. die Anm. zu Kap. 6,30', 'Matt., Kap. 12,3', 'S. Kap. 9,4', 'wie Xyzzy. 4,5', 'ungefähr 3,5 Ellen', 'Etwa 20,000 Mann'), start=1 ):
            genesis[(1,V)] += f'\\f + \\fr 1,{V} \\ft {note}\\f*'
        section = self.check( makeBook( 'GEN', 'Genesis', genesis ), makeBook( 'MAT', 'Matthäus', makeChapters( 12 ), 'Matt' ), filledOptions=FilledOptions( all=True ) )[1]
        self.assertEqual( [place for place,_message in section.problems], ['Genesis 1:1','Genesis 1:2','Genesis 1:4'], section.problems )
        self.assertIn( '3:25: there’s no verse 25 in chapter 3', section.problems[0][1] )
        self.assertIn( 'Found 3 references', section.notes[0] ) # 3,19 and 7,5 and Matt 12,3
        self.assertEqual( section.tables[0][2], [['Xyzzy','1','Genesis 1:5']] )

    def testUnfinishedBook( self ) -> None:
        unfinished = { CV:text for CV,text in makeChapters( 12 ).items() if CV[0] in (2,7,12) }
        genesis = makeChapters( 5 )
        genesis[(1,1)] += '\\x + \\xo 1:1 \\xt Matt 3:4; 2:5\\x*'
        section = self.check( makeBook( 'GEN', 'Genesis', genesis ), '\n'.join( line for line in makeBook( 'MAT', 'Matt', unfinished ).splitlines() )+'\n' )[1]
        self.assertEqual( section.problems, [] )
        self.assertIn( '1 reference couldn’t be checked', ' '.join( section.notes ) )

    def testCompleteness( self ) -> None:
        jude = makeChapters( 1, 25 )
        jude[(1,3)] = ''
        jude[(1,4)] = '...'
        jude[(1,5)] = '\\f + \\fr 1:5 \\ft Only a note\\f*'
        del jude[(1,9)], jude[(1,10)]
        book = makeBook( 'JUD', 'Jude', jude )

        self.check( book ) # Not filled
        self.assertEqual( self.completeness.problems, [] )
        self.assertEqual( self.completeness.tables[0][2], [['Jude','80%','','1:9-10','1:3-4']] )
        self.assertIn( '26 New Testament books aren’t here (yet)', ' '.join( self.completeness.notes ) )

        self.check( book, filledOptions=FilledOptions( ot=True ) )
        self.assertEqual( len(self.completeness.problems), 39 ) # All the OT books are missing

        expected = [('Jude 1:9-10','These verses are missing (or might be joined to another verse)'), ('Jude 1:3-4','These verses don’t have any text'), ('Jude 1:5','This verse only has a footnote')]
        self.check( book, filledOptions=FilledOptions( all=True ) ) # But there might be more books to come
        self.assertEqual( self.completeness.problems, expected )

        self.check( book, filledOptions=FilledOptions( nt=True ) )
        self.assertEqual( self.completeness.problems[26:], expected )
        self.assertEqual( self.completeness.problems[0], ('Matthew','This book is missing') )

    def testLastVersesOfChapters( self ) -> None:
        # Some Bibles have 2 Cor 13:14 as part of verse 13, but none of them finish at verse 10
        verses = { (C,V):f'Verse {C} {V}' for C,number in enumerate( (24,17,18,18,21,18,16,24,15,18,33,21,14), start=1 ) for V in range( 1, number+1 ) }
        del verses[(13,14)]
        self.check( makeBook( '2CO', '2 Corinthians', verses ), filledOptions=FilledOptions( all=True ) )
        self.assertEqual( self.completeness.problems, [] )

        del verses[(13,13)], verses[(13,12)], verses[(13,11)]
        self.check( makeBook( '2CO', '2 Corinthians', verses ), filledOptions=FilledOptions( all=True ) )
        self.assertEqual( len(self.completeness.problems), 1 )
        self.assertIn( 'This chapter ends at verse 10', self.completeness.problems[0][1] )

        del verses[(13,5)] # This one isn't at the end
        self.check( makeBook( '2CO', '2 Corinthians', verses ), filledOptions=FilledOptions( all=True ) )
        self.assertEqual( len(self.completeness.problems), 2 )
        self.assertEqual( self.completeness.problems[1], ('2 Corinthians 13:5','This verse is missing (or might be joined to another verse)') )

    def testImpossibleReferenceToUnfinishedBook( self ) -> None:
        jude = makeChapters( 1, 10 )
        jude[(1,1)] += '\\x + \\xo 1:1 \\xt Jude 1:20; 1:26\\x*'
        section = self.check( makeBook( 'JUD', 'Jude', jude ) )[1]
        self.assertEqual( len(section.problems), 1, section.problems ) # Verse 20 might be coming, but there's never a verse 26
        self.assertIn( '1:26', section.problems[0][1] )

    def testFormats( self ) -> None:
        self.checkReferences( 'Matt 5:3', 'Matt 5.4', 'Matt 5:4-5', 'Matt 5:4-6', 'Matt 5:4–7', 'Matthieu 5:3' )
        messages = [message for _place,message in self.sections[2].problems]
        self.assertEqual( len(messages), 2, messages )
        self.assertIn( 'usually 12:13, not 12.13', messages[0] )
        self.assertIn( 'usually 2-3 (U+002D hyphen-minus), not 2–3 (U+2013 en dash)', messages[1] )
        self.assertEqual( [row[0] for row in self.sections[2].tables[1][2]], ['Matthew'] )

    def testOrigins( self ) -> None:
        genesis = makeChapters( 2 )
        genesis[(1,3)] += '\\f + \\fr 1:3 \\ft Good\\f*'
        genesis[(1,4)] += '\\f + \\fr 1:4 \\ft Good\\f*'
        genesis[(1,5)] += '\\f + \\fr 1:6 \\ft Wrong verse\\f*'
        genesis[(1,7)] += '\\f + \\ft No origin\\f*'
        self.assertEqual( self.check( makeBook( 'GEN', 'Genesis', genesis ) )[0].problems,
                          [('Genesis 1:5','\\fr 1:6 doesn’t match its verse'), ('Genesis 1:7','This footnote doesn’t have any \\fr origin')] )

    def testOriginsOfLetteredVerses( self ) -> None:
        kings = makeChapters( 2 )
        kings[(2,4)] += '\\f + \\fr 2:4 \\ft Good\\f*\n\\v 4l And more\\f + \\fr 2:4l \\ft Good\\f*'
        rows = dict( self.check( makeBook( '1KI', '1 Kings', kings ) )[2].tables[0][2] )
        self.assertEqual( rows['After the origins of footnotes'], 'nothing × 2' )

    def testHeaders( self ) -> None:
        verses = makeChapters( 2 )
        self.assertEqual( self.check( makeBook( '1TI', '1 Timothy', verses, '1Tim' ), makeBook( '2TI', '2 Timothy', verses, '2Tim' ) )[3].problems, [] )
        problems = self.check( makeBook( '1TI', '1 Timothy', verses, '1Tim', extraHeader='\\mt2 Letter\n' ), makeBook( '2TI', '2 Timothy', verses, '2 Tm' ) )[3].problems
        self.assertEqual( len(problems), 2, problems )
        self.assertIn( '\\toc3', problems[0][1] )
        self.assertIn( '\\mt2 is only in 1 Timothy', problems[1][1] )

    def testNames( self ) -> None:
        verses = makeChapters( 2 )
        verses[(1,2)] = 'Then Zedekaih came from Beth-El.'
        verses[(1,3)] = 'They saw Bethel and Bethel and Zedekiahs.'
        problems = self.check( makeBook( 'GEN', 'Genesis', verses ) )[4].problems
        self.assertEqual( len(problems), 2, problems )
        self.assertIn( 'Beth-El (× 1) only differs from Bethel', problems[0][1] )
        self.assertIn( 'Zedekaih (× 1) is only one letter different from Zedekiah', problems[1][1] )

    def checkKnownNames( self, changes:dict[int,str], originalOrLiteral:bool|None=None, text:str='und dann ging {} mit dem Knecht in das Haus', name:str='Zedekia' ):
        """ The name should be in verses 1-12, but not in the other verses of chapter 1 """
        def field( chapter:int ) -> str: return ' '.join( f'Gen.{chapter}.{V};' for V in range( 1, 13 ) )
        with tempfile.TemporaryDirectory() as folder:
            self.namesFilepath = Path( folder ).joinpath( 'TIPNR test.txt' )
            self.namesFilepath.write_text( '$========== PERSON(s)\n'
                f'- Named\tZedekiah@Gen.1.1\tH6667«H6667=צִדְקִיָּה\tZedekiah\thttps://\t{field( 1 )}\n'
                f'- Named\tBenaiah@Gen.2.1\tH1141«H1141=בְּנָיָה\tBenaiah\thttps://\t{field( 2 )}\n'
                'Greek\tMoses@Exo.2.10\tG3475«G3475=Μωϋσῆς, Μωσῆς\tMoses\thttps://\tGen.2.20;\n', encoding='utf-8' )
            verses = { (C,V):text.format( (name if C==1 else 'Benaja') if V <= 12 else 'er' ) for C,number in ((1,31),(2,25)) for V in range( 1, number+1 ) }
            for V,change in changes.items(): verses[(1,V)] = text.format( change )
            return self.check( makeBook( 'GEN', 'Genesis', verses ), filledOptions=FilledOptions( originalOrLiteral=originalOrLiteral ) )[4]

    def testKnownNames( self ) -> None:
        section = self.checkKnownNames( { 3:'Zedekai', 5:'er', 16:'Zedekia' } )
        self.assertEqual( section.problems, [('Genesis 1:3','Zedekai (× 1) is where we’d expect Zedekia (× 11), i.e., Zedekiah')] ) # Pronouns are ok

        section = self.checkKnownNames( { 3:'Zedekai', 5:'er', 18:'Zedekia' }, originalOrLiteral=True )
        self.assertEqual( section.problems[1:], [('Genesis 1:5','Zedekia (Zedekiah) seems to be missing from 1 verse'), ('Genesis 1:18','Zedekia (Zedekiah) seems to have been added to 1 verse')] )

    def testKnownNamesWithoutCapitals( self ) -> None:
        section = self.checkKnownNames( { 3:'यहोशपात', 5:'वह' }, text='तब {} अपने दास के साथ घर में गया', name='यहोशापात' )
        self.assertEqual( [place for place,_message in section.problems], ['Genesis 1:3'], section.problems )

    def testNamesFile( self ) -> None:
        with tempfile.TemporaryDirectory() as folder:
            filepath = Path( folder ).joinpath( 'TIPNR.txt' )
            filepath.write_text( '- Named\tZion@2Sa.5.7\tH6726«H6726=צִיּוֹן\t(Mount )Zion\thttps://\t2Sa.5.7; Joe.2.1;\nGreek\tMoses@Exo.2.10\tG3475G«G3475=Μωϋσῆς\tMoses\thttps://\tMat.8.4;\n- Mentioned\tSon@Mat.8.4\t\tnobody\n', encoding='utf-8' )
            names = loadProperNames( filepath )
        self.assertEqual( { key:name.verses for key,name in names.items() }, { ('H6726','Zion'):{('SA2',5,7),('JOL',2,1)}, ('G3475','Moses'):{('MAT',8,4)} } )

    def testHeadings( self ) -> None:
        section = self.check( makeBook( 'GEN', 'Genesis', makeChapters( 2 ), headings={ (1,4):'\\s A very long heading', (2,3):'\\s1 Short\n\\r (Gen 1:99)' } ) )
        self.assertEqual( section[5].tables[0][2], [['Genesis','2','2:3 Short (5 characters)','1:4 A very long heading (19 characters)']] )
        self.assertEqual( section[1].problems, [('Genesis 2:3','\\r Gen 1:99: there’s no verse 99 in chapter 1 (the last one is 20)')] )

    def testCrossingSections( self ) -> None:
        def getCrossing( headings:dict[tuple[int,int],str], verses=None ) -> list[list[str]]:
            section = self.check( makeBook( 'GEN', 'Genesis', verses or makeChapters( 4 ), headings=headings ) )[5]
            if len(section.tables) == 1: self.assertEqual( section.notes, ['No sections cross a chapter boundary.'] )
            return [row for table in section.tables[1:] for row in table[2]]
        self.assertEqual( getCrossing( { (1,1):'\\s1 A', (1,15):'\\s B', (2,4):'\\s1 C', (3,1):'\\s1 D', (4,1):'\\s1 E' } ), [['Genesis 1:15–2:3','\\s','B']] )
        self.assertIn( 'Sections that cross a chapter boundary', self.html )
        self.assertEqual( getCrossing( { (1,1):'\\s1 A', (2,1):'\\s1 B', (3,1):'\\s1 C', (4,1):'\\s1 D' } ), [] )
        # The last section goes to the end of the book
        self.assertEqual( getCrossing( { (3,5):'\\s1 A' } ), [['Genesis 3:5–4:20','\\s1','A']] )
        # Subsections don't end a section, but a higher heading ends a subsection, and a major heading ends everything
        self.assertEqual( getCrossing( { (1,1):'\\s1 A', (1,9):'\\s2 B', (2,1):'\\s2 C', (2,9):'\\s1 D', (3,1):'\\ms1 M', (4,1):'\\s1 E' } ), [['Genesis 1:1–2:8','\\s1','A']] )
        # Two levels of headings for the same verses are only listed once
        self.assertEqual( getCrossing( { (3,5):'\\s1 A\n\\s4 B' } ), [['Genesis 3:5–4:20','\\s1, \\s4','A / B']] )
        # Only the last of two headings at the same place has any verses
        self.assertEqual( getCrossing( { (1,1):'\\s1 A', (1,9):'\\s1 B\n\\s1 C', (2,2):'\\s1 D', (3,1):'\\s1 E', (4,1):'\\s1 F' } ), [['Genesis 1:9–2:1','\\s1','C']] )

    def testParentheses( self ) -> None:
        genesis = makeChapters( 2 )
        rows = dict( self.check( makeBook( 'GEN', 'Genesis', genesis, headings={ (1,4):'\\s1 One\n\\r (Gen 1:9)', (2,3):'\\s1 Two\n\\r (Gen 1:8)' } ) )[2].tables[0][2] )
        self.assertEqual( rows['Parentheses around \\r lines'], 'with × 2, without × 0' )
        rows = dict( self.check( makeBook( 'GEN', 'Genesis', genesis, headings={ (1,4):'\\s1 One\n\\r Gen 1:9', (2,3):'\\s1 Two\n\\r (Gen 1:8)' } ) )[2].tables[0][2] )
        self.assertEqual( rows['Parentheses around \\r lines'], 'without × 1, with × 1' )

    def testMajorHeadings( self ) -> None:
        section = self.check( makeBook( 'GEN', 'Genesis', makeChapters( 2 ), headings={ (1,4):'\\ms1 First part\n\\mr (1:4–2:2)\n\\s1 Heading', (2,3):'\\ms2 Last part\n\\s1 Heading' } ) )[6]
        self.assertEqual( section.tables[0][2], [['Genesis 1:4','\\ms1','First part','(1:4–2:2)'], ['Genesis 2:3','\\ms2','Last part','']] )
        self.assertEqual( section.problems, [] )
        self.assertIn( 'Major headings</a>: list', self.html )
        self.assertEqual( self.check( makeBook( 'GEN', 'Genesis', makeChapters( 2 ) ) )[6].notes, ['This Bible doesn’t have any major headings.'] )

    def testLinks( self ) -> None:
        def getLinks( text:str ): return self.check( makeBook( 'GEN', 'Genesis', makeChapters( 2 ) | { (1,3):text } ) )[7]
        section = getLinks( 'See \\jmp the \\+add notes\\+add*|link-href="https://x.org/a"\\jmp*.\\f + \\fr 1:3 \\ft And \\jmp here|https://x.org/b?c=d\\jmp*.\\f*' )
        self.assertEqual( section.problems, [] )
        self.assertEqual( section.tables[0][2], [['Genesis 1:3','the notes','https://x.org/a'], ['Genesis 1:3','here','https://x.org/b?c=d']] )
        self.assertIn( 'Links</a>: list', self.html )
        self.assertIn( '<a href="https://x.org/a">https://x.org/a</a>', self.html )
        self.assertEqual( getLinks( 'None' ).notes, ['This Bible doesn’t have any links.'] )
        for link,problem in ( ('a|link-href="https://x.org#V1\\jmp*','has attributes that aren’t formatted correctly (maybe a missing quote mark): link-href="https://x.org#V1'),
                              ('a|link-href="https://x.org"','isn’t closed with \\jmp*: https://x.org'),
                              ('a|link-href=""\\jmp*','doesn’t have a target (link-href)'), ('a\\jmp*','doesn’t have a target (link-href)'),
                              ('|link-href="https://x.org"\\jmp*','doesn’t have any text to click on: https://x.org'),
                              ('a|link-href="https:/x.org"\\jmp*','has a target that doesn’t start correctly: https:/x.org'),
                              ('a|link-href="x.org/b"\\jmp*','has a target that doesn’t start with https://: x.org/b'),
                              ('a|link-href="https://x.org/a b"\\jmp*','has a space in its target: https://x.org/a b') ):
            with self.subTest( link=link ):
                name = '' if link[0]=='|' else 'a'
                self.assertEqual( getLinks( f'See \\jmp {link} more' ).problems, [('Genesis 1:3',f'\\jmp ‘{name}’ {problem}')] )
        self.assertEqual( getLinks( 'See \\jmp |link-id="here"\\jmp* and \\jmp Ruth|link-href="RUT 1:1"\\jmp*' ).problems, [] )

    def testSmallFunctions( self ) -> None:
        self.assertTrue( isOneLetterDifferent( 'Bethel', 'Bethal' ) and isOneLetterDifferent( 'Bethel', 'Bethl' ) and isOneLetterDifferent( 'Bethel', 'Behtel' ) )
        self.assertFalse( isOneLetterDifferent( 'Bethel', 'Bethel' ) or isOneLetterDifferent( 'Bethel', 'Babel' ) )
        self.assertEqual( [fromRomanNumeral( text ) for text in ('iv','xxiii','xl','cxix','day','')], [4,23,40,119,None,None] )


if __name__ == '__main__': unittest.main()
