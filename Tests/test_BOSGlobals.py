import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.BibleOrgSysGlobals import fnPrint, vPrint, dPrint

DEBUGGING_THIS_MODULE = False


class BOSGlobalsTestCase(unittest.TestCase):

    def test_applyStringAdjustments(self) -> None:
        longText = "The quick brown fox jumped over the lazy brown dog."
        adjustments = [(36,'lazy','fat'),(0,'The','A'),(20,'jumped','tripped'),(4,'','very '),(10,'brown','orange')]
        result = BibleOrgSysGlobals.applyStringAdjustments( longText, adjustments )
        self.assertEqual( result, "A very quick orange fox tripped over the fat brown dog." )

    def test_makeSafeString(self) -> None:
        self.assertEqual( BibleOrgSysGlobals.makeSafeString( '' ), '' )
        self.assertEqual( BibleOrgSysGlobals.makeSafeString( 'OET-RV' ), 'OET-RV' )
        self.assertEqual( BibleOrgSysGlobals.makeSafeString( '<b>bad</b>' ), '_LT_b_GT_bad_LT_/b_GT_' )
        self.assertEqual( BibleOrgSysGlobals.makeSafeString( '<b>bad</b>' ), '_LT_b_GT_bad_LT_/b_GT_' ) # cache hit, same result
        self.assertEqual( BibleOrgSysGlobals.makeSafeString( 'a<b>c' ), 'a_LT_b_GT_c' )

    def test_backupAnyExistingFile(self) -> None:
        with TemporaryDirectory() as folder:
            filepath = Path( folder ).joinpath( 'log.txt' )
            for n in range( 5 ):
                filepath.write_text( str(n) )
                BibleOrgSysGlobals.backupAnyExistingFile( filepath, numBackups=3 )
            self.assertEqual( { path.name:path.read_text() for path in Path( folder ).iterdir() }, {'log.txt.bak':'4', 'log.txt.bak2':'3', 'log.txt.bak3':'2'} )
            with patch.object( BibleOrgSysGlobals.os, 'access', lambda *_args: True ): # Another program renames them first
                BibleOrgSysGlobals.backupAnyExistingFile( Path( folder ).joinpath( 'other.txt' ), numBackups=3 )

    def test_removeAccents(self) -> None:
        self.assertEqual( BibleOrgSysGlobals.removeAccents( '' ), '' )
        self.assertEqual( BibleOrgSysGlobals.removeAccents( 'Matthew' ), 'Matthew' )
        self.assertEqual( BibleOrgSysGlobals.removeAccents( 'éàü' ), 'eau' )
        self.assertEqual( BibleOrgSysGlobals.removeAccents( 'ābrahām' ), 'abraham' )
        self.assertEqual( BibleOrgSysGlobals.removeAccents( 'Ābrahām' ), 'Ābraham' ) # uppercase macron not in ACCENT_DICT
        self.assertEqual( BibleOrgSysGlobals.removeAccents( 'Ælfréd' ), 'AElfred' )
