#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-FileCopyrightText: © 2026 Robert Hunt <Freely.Given.org+BOS@gmail.com>
# SPDX-License-Identifier: GPL-3.0-or-later
#
# test_LoadedInformation.py
#
# Test that information in the source files (including the extra files beside them) is either kept or reported

import sys
import unittest
import contextlib
import io
import logging
import os
from pathlib import Path
import pickle
import tempfile

sys.path.append( os.path.abspath( os.path.join( os.path.dirname(__file__), '../' ) ) )
from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.Formats.OSISXMLBible import OSISXMLBible
from BibleOrgSys.Formats.USFMBible import USFMBible
from BibleOrgSys.Formats.USFM2Bible import USFM2Bible


OSIS = '''<?xml version="1.0" encoding="utf-8"?>
<osis xmlns="http://www.bibletechnologies.net/2003/OSIS/namespace"><osisText osisRefWork="Bible" xml:lang="he" osisIDWork="TEST"><header>
<work osisWork="TEST"><title>Test Bible</title><contributor role="edt">Editor{0}</contributor><rights>Free</rights></work><work osisWork="Strong"><title>Lexicon</title></work></header>
<div type="book" osisID="{0}"><chapter osisID="{0}.1"><verse osisID="{0}.1.1">Text</verse></chapter></div></osisText></osis>'''
USFM = '\\id {0} <<x>> <y>\n\\h {0}\n\\mt1 {0}\n\\c 1\n\\p\n{1}'
MANIFEST = "dublin_core:\n  identifier: 'abc'\n  title: 'A Bible'\n  issued: '2026-12-08'\nchecking:\n  checking_level: '3'\nprojects: []\n"


class LoadedInformationTests( unittest.TestCase ):
    def setUp( self ) -> None:
        temporaryFolder = tempfile.TemporaryDirectory()
        self.addCleanup( temporaryFolder.cleanup )
        self.folder = Path( temporaryFolder.name )
        self.addCleanup( setattr, BibleOrgSysGlobals, 'maxProcesses', BibleOrgSysGlobals.maxProcesses )
        self.addCleanup( BibleOrgSysGlobals.setMissionCriticalFlag, BibleOrgSysGlobals.missionCriticalFlag )
        logging.disable( logging.CRITICAL )
        self.addCleanup( logging.disable, logging.NOTSET )

    def load( self, bibleClass, files:dict[str,str] ):
        """ Load the files from a new folder """
        folder = Path( tempfile.mkdtemp( dir=self.folder ) )
        for filename,text in files.items(): folder.joinpath( filename ).write_text( text, encoding='utf-8' )
        with contextlib.redirect_stdout( io.StringIO() ):
            bible = bibleClass( folder, 'Test' )
            if hasattr( bible, 'preload' ) and bibleClass is not OSISXMLBible: bible.preload()
            bible.loadBooks()
        return bible

    def loadVerses( self, *verses:str, bibleClass=USFM2Bible ):
        bible = self.load( bibleClass, { '01-GEN.usfm':USFM.format( 'GEN', ''.join( f'\\v {j} {verse}\n' for j,verse in enumerate( verses, start=1 ) ) ) } )
        return bible.books['GEN']


    def test_OSIS_header_with_several_processes( self ) -> None:
        files = { f'{code}.xml':OSIS.format( code ) for code in ('Gen','Exod','Ruth','Jonah') }
        results = []
        for numProcesses in (1,3):
            BibleOrgSysGlobals.maxProcesses = numProcesses
            bible = self.load( OSISXMLBible, { **files, 'VerseMap.xml':'<x/>' } )
            self.assertEqual( list( bible.books ), ['GEN','EXO','RUT','JNA'] )
            self.assertEqual( bible.suppliedMetadata['OSIS']['Rights'], 'Free' )
            self.assertIn( 'Strong', bible.suppliedMetadata['OSISOtherWorks'] )
            self.assertEqual( [field['text'] for field in bible.suppliedMetadata['OSISHeader']['Fields'] if field['tag']=='contributor'],
                                ['EditorGen','EditorExod','EditorRuth','EditorJonah'] ) # But the title, etc. are only there once
            self.assertEqual( bible.getNotKeptCounts().get( 'unused files (‘VerseMap.xml’)' ), 1 )
            results.append( (bible.suppliedMetadata, bible.settingsDict, str( bible.getMetadata() )) )
        self.assertEqual( results[0], results[1] )


    def test_manifest_is_saved( self ) -> None:
        book = USFM.format( 'GEN', '\\v 1 Text\n' )
        bible = self.load( USFMBible, { '01-GEN.usfm':book, 'manifest.yaml':MANIFEST } )
        savedBible = pickle.loads( pickle.dumps( bible ) )
        savedBible.sourceFolder = None # The folder is often gone by then
        self.assertEqual( savedBible.suppliedMetadata['uW']['Manifest']['checking'], { 'checking_level':'3' } )
        self.assertEqual( str( savedBible.getMetadata() ), str( bible.getMetadata() ) )
        self.assertEqual( savedBible.getMetadata().abbreviation, 'ABC' )
        self.assertFalse( bible.getNotKeptCounts() )
        # Some other kind of manifest
        bible = self.load( USFMBible, { '01-GEN.usfm':book, 'manifest.yaml':'files: 3\n' } )
        self.assertFalse( bible.suppliedMetadata )
        self.assertEqual( bible.getNotKeptCounts(), { 'unused files (‘manifest.yaml’)':1 } )


    def test_unused_files( self ) -> None:
        files = { '01-GEN.usfm':USFM.format( 'GEN', '\\v 1 Text\n' ), 'copr.htm':'©', 'media.yaml':'a: 1', 'latin.css':'', 'old.BAK':'', '.hidden':'', 'x.txt~':'' }
        bible = self.load( USFMBible, files )
        self.assertEqual( bible.getNotKeptCounts(), { 'unused files (‘copr.htm’, ‘media.yaml’)':2 } )
        self.assertEqual( bible.getNotKeptSummary(), 'Not kept: 2 unused files (‘copr.htm’, ‘media.yaml’)' )
        with contextlib.redirect_stdout( io.StringIO() ): bible.countUnusedFiles( ['01-GEN.usfm'] )
        self.assertEqual( sum( bible.getNotKeptCounts().values() ), 2 ) # Not counted twice


    def test_single_angle_brackets( self ) -> None:
        verses = '<<Go, <now>,>> he said.\\f + \\ft Or, <quickly>\\f*', 'Particles of <dust/dirt>.'
        def results( *texts, **kwargs ):
            book = self.loadVerses( *texts, **kwargs )
            errors = [(priority,ref,message) for priority,message,ref in book.checkResultsDictionary['Priority Errors'] if 'angle' in message]
            return [entry.getCleanText() for entry in book._processedLines if entry.getMarker()=='v~'], errors

        texts, errors = results( *verses ) # They might be real characters, so they're only reported
        self.assertEqual( texts, ['“Go, <now>,” he said.','Particles of <dust/dirt>.'] )
        self.assertEqual( errors, [(17,('GEN','1','1'),'Single angle brackets (< or >) might be meant to be quote marks: 6 in 1:1, 1:2')] )
        self.assertEqual( results( '<<Go>>' ), (['“Go”'],[]) )
        self.assertEqual( results( verses[1], bibleClass=USFMBible ), ([verses[1]],[]) ) # Doesn't use this kind of quote marks

        BibleOrgSysGlobals.setMissionCriticalFlag()
        self.assertEqual( results( *verses ), (['“Go, ‘now’,” he said.','Particles of ‘dust/dirt’.'],[]) ) # The book uses << so they must be quote marks
        texts, errors = results( verses[1] )
        self.assertEqual( (texts,len(errors)), ([verses[1]],1) )


    def test_clean_notes_have_no_markers( self ) -> None:
        book = self.loadVerses( 'One\\f + \\fr 1:1 \\fq one \\ft or \\fqa first\\fqa*; see \\+xt Exo 1:2|EXO 1:2\\+xt*\\f* two\\x - \\xo 1:1 \\xt Gen 5\\x*' )
        notes = [extra.getCleanText() for entry in book._processedLines for extra in entry.getExtras() or []]
        self.assertEqual( notes, ['+ \\fr 1:1 one or first; see Exo 1:2','- \\xo 1:1 Gen 5'] )


    def test_nesting( self ) -> None:
        book = self.loadVerses( 'One\n\\li2 Deep\n\\li1 Shallow\n\\p', 'Two\n\\b\n\\b\n\\p more', 'Three' )
        markers = [f'{entry.getMarker()}{entry.getCleanText()}' if 'list' in entry.getMarker() else entry.getMarker() for entry in book._processedLines]
        self.assertEqual( [marker for marker in markers if 'li' in marker], ['list2','li2','¬li2','¬list2','list1','li1','¬li1','¬list1'] )
        self.assertEqual( (markers.count('v'),markers.count('¬v')), (3,3) )
# end of LoadedInformationTests class

if __name__ == '__main__':
    unittest.main()
