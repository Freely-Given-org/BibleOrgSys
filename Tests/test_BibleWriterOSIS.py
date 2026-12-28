"""
Tests for the module-level OSIS and Sword helper functions (in Formats/OSISXMLBible.py and Formats/SwordBible.py).
"""
import re
import unittest
import struct
import tempfile
from pathlib import Path

from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.Formats.OSISXMLBible import convertUSFMCharacterMarkersToOSIS, makeOSISWorkName
from BibleOrgSys.Formats.SwordBible import writeSwordRawTextModule, chooseSwordVersification, SwordVersificationLayout


class OSISHelpersTestCase(unittest.TestCase):

    @classmethod
    def setUpClass(cls) -> None:
        BibleOrgSysGlobals.setup( 'test_BibleWriterOSIS', '0.1' )

    def test_characterMarkers(self) -> None:
        self.assertEqual( convertUSFMCharacterMarkersToOSIS( 'No markers' ), 'No markers' )
        self.assertEqual( convertUSFMCharacterMarkersToOSIS( 'He said \\wj Come\\wj* now' ), 'He said <q who="Jesus" marker="">Come</q> now' )
        self.assertEqual( convertUSFMCharacterMarkersToOSIS( '\\em a\\em* \\sc b\\sc* y\\sup e\\sup*' ),
                          '<hi type="emphasis">a</hi> <hi type="small-caps">b</hi> y<hi type="super">e</hi>' )
        self.assertEqual( convertUSFMCharacterMarkersToOSIS( 'Selah \\qs Selah.\\qs*' ), 'Selah <seg type="x-selah">Selah.</seg>' )
        self.assertEqual( convertUSFMCharacterMarkersToOSIS( '\\add a \\+nd LORD\\+nd* b\\add*' ),
                          '<transChange type="added">a <divineName>LORD</divineName> b</transChange>' )
        self.assertEqual( convertUSFMCharacterMarkersToOSIS( '\\zz custom\\zz*' ), '<seg type="x-zz">custom</seg>' )

    def test_unbalancedMarkers(self) -> None: # e.g., \\wj continuing over a verse boundary
        self.assertEqual( convertUSFMCharacterMarkersToOSIS( 'end\\wj* more' ), '<q who="Jesus" marker="">end</q> more' )
        self.assertEqual( convertUSFMCharacterMarkersToOSIS( '\\wj start' ), '<q who="Jesus" marker="">start</q>' )

    def test_contexts(self) -> None: # Elements that the OSIS schema doesn't allow in the context become segments (or just text)
        self.assertEqual( convertUSFMCharacterMarkersToOSIS( '\\sig Paul\\sig*', 'l' ), '<seg type="x-sig">Paul</seg>' )
        self.assertEqual( convertUSFMCharacterMarkersToOSIS( '\\it a \\+add b\\+add*\\it*' ), '<hi type="italic">a <seg type="x-add">b</seg></hi>' )
        self.assertEqual( convertUSFMCharacterMarkersToOSIS( '\\bd Jesus\\bd*', 'speaker' ), 'Jesus' )
        # OSIS doesn't allow transChange or q inside signed (e.g., OET-RV PHM 1:19)
        self.assertEqual( convertUSFMCharacterMarkersToOSIS( '\\sig I will pay \\add it\\add* back\\sig*' ),
                          '<signed>I will pay <seg type="x-add">it</seg> back</signed>' )
        self.assertEqual( convertUSFMCharacterMarkersToOSIS( '\\sig I will pay \\+add it\\+add* back\\sig*' ),
                          '<signed>I will pay <seg type="x-add">it</seg> back</signed>' )
        self.assertEqual( convertUSFMCharacterMarkersToOSIS( '\\sig \\+wj Come\\+wj*\\sig*' ), '<signed><seg type="x-wj">Come</seg></signed>' )
        # Note markers are left for the note processing
        self.assertEqual( convertUSFMCharacterMarkersToOSIS( '+ \\fr 1:1 \\ft \\+bd TR\\+bd* \\xt Rom 9:10\\xt*', 'note' ),
                          '+ \\fr 1:1 \\ft <hi type="bold">TR</hi> \\xt Rom 9:10\\xt*' )

    def test_attributes(self) -> None:
        self.assertEqual( convertUSFMCharacterMarkersToOSIS( '\\w gracious|lemma="grace" strong="H1234"\\w*' ),
                          '<w lemma="strong:H1234 lemma:grace">gracious</w>' )
        self.assertEqual( convertUSFMCharacterMarkersToOSIS( '\\w word|grace\\w*' ), '<w lemma="lemma:grace">word</w>' )
        self.assertEqual( convertUSFMCharacterMarkersToOSIS( '\\w not|strong="G3756,G3361"\\w*' ), '<w lemma="strong:G3756 strong:G3361">not</w>' )
        self.assertEqual( convertUSFMCharacterMarkersToOSIS( '\\w x|lemma="a b" strong="b:H7225"\\w*' ), '<w lemma="strong:H7225 lemma:a_b">x</w>' ) # From unfoldingWord
        self.assertEqual( convertUSFMCharacterMarkersToOSIS( '\\w x|strong="G09760"\\w* \\w y|lemma="b" strong="G41775"\\w* \\w z|strong="l"\\w*' ),
                          '<w lemma="strong:G976">x</w> <w lemma="lemma:b">y</w> <w>z</w>' ) # ditto
        self.assertEqual( convertUSFMCharacterMarkersToOSIS( 'Quote \\qt-s |who="Pilate"\\*text\\qt-e\\*' ), 'Quote text' )

    def test_makeOSISWorkName(self) -> None:
        self.assertEqual( makeOSISWorkName( 'KJV' ), 'KJV' )
        self.assertEqual( makeOSISWorkName( 'eng-web_usfx.xml' ), 'eng_web_usfx.xml' )
        self.assertEqual( makeOSISWorkName( 'World English Bible (British Edition)' ), 'World_English_Bible_British_Edition' )
        self.assertEqual( makeOSISWorkName( '' ), 'Bible' )



SAMPLE_OSIS = """<?xml version="1.0" encoding="UTF-8"?>
<osis><osisText osisIDWork="T" osisRefWork="Bible" xml:lang="en"><header><work osisWork="T"/></header>
<div type="book" osisID="Gen">
  <title type="main">Genesis</title>
  <chapter sID="Gen.1" osisID="Gen.1"/>
  <div type="section"><title>Creation</title>
  <p><verse sID="Gen.1.1" osisID="Gen.1.1"/>In the beginning <note osisRef="Gen.1.1" osisID="Gen.1.1!footnote.1">fn</note> God created.<verse eID="Gen.1.1"/>
  <verse sID="Gen.1.2" osisID="Gen.1.2 Gen.1.3"/>Two and three.<verse eID="Gen.1.2"/></p>
  <lg><l level="1"><verse sID="Gen.1.32" osisID="Gen.1.32"/>Not in KJV.<verse eID="Gen.1.32"/></l></lg>
  </div>
  <chapter eID="Gen.1"/>
</div>
<div type="book" osisID="Tob"><chapter sID="Tob.1" osisID="Tob.1"/><p><verse sID="Tob.1.1" osisID="Tob.1.1"/>Tobit.<verse eID="Tob.1.1"/></p><chapter eID="Tob.1"/></div>
<div type="book" osisID="Matt"><chapter sID="Matt.1" osisID="Matt.1"/><p><verse sID="Matt.1.1" osisID="Matt.1.1"/>Jesus.<verse eID="Matt.1.1"/></p><chapter eID="Matt.1"/></div>
</osisText></osis>"""

class SwordModuleTestCase(unittest.TestCase):

    @classmethod
    def setUpClass(cls) -> None:
        BibleOrgSysGlobals.setup( 'test_BibleWriterOSIS', '0.1' )

    def readEntries( self, folderpath:Path, testament:str ) -> list[str]:
        """ Read all the entries of one testament of a RawText module. """
        text = folderpath.joinpath( testament ).read_bytes()
        index = folderpath.joinpath( testament+'.vss' ).read_bytes()
        return [ text[offset:offset+size].decode( 'utf-8' ) for offset,size in struct.iter_unpack( 'IH', index ) ]

    def test_writeSwordRawTextModule(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            folderpath = Path( folder )
            moduleDriver, versificationName, counts = writeSwordRawTextModule( SAMPLE_OSIS, folderpath, 'Test', versificationName='KJV' )
            self.assertEqual( (moduleDriver, versificationName), ('RawText', 'KJV') )
            self.assertEqual( counts, {'appendedVerses':1, 'skippedBooks':1, 'skippedVerses':0, 'linkedVerses':1} )
            OT, NT = self.readEntries( folderpath, 'ot' ), self.readEntries( folderpath, 'nt' )
            self.assertEqual( (len(OT), len(NT)), (24115, 8246) ) # The KJV versification
            self.assertEqual( OT[0], '' )
            self.assertIn( 'x-importer', OT[1] )
            self.assertEqual( OT[2], '<div type="book" osisID="Gen" sID="gen1"/> <title type="main">Genesis</title>' ) # Book heading
            self.assertEqual( OT[3], '<chapter sID="Gen.1" osisID="Gen.1"/>' ) # Chapter heading
            self.assertEqual( OT[4], '<div type="x-milestone" subType="x-preverse" sID="pv1"/><div type="section" sID="gen2"/><title>Creation</title> '
                                        '<div type="x-p" sID="gen3"/><div type="x-milestone" subType="x-preverse" eID="pv1"/>'
                                        'In the beginning <note osisRef="Gen.1.1" osisID="Gen.1.1!footnote.1">fn</note> God created.' )
            self.assertEqual( OT[5], OT[6] ) # Linked verses
            self.assertTrue( OT[5].startswith( 'Two and three.' ) )
            self.assertIn( 'Not in KJV.', OT[5] ) # Gen 1:32 appended to the previous verse
            self.assertTrue( OT[5].endswith( '<chapter eID="Gen.1"/> <div eID="gen1" type="book"/>' ) )
            self.assertNotIn( 'Tobit', ''.join( OT + NT ) ) # Not in the versification
            self.assertEqual( NT[2], '<div type="book" osisID="Matt" sID="gen7"/>' )
            self.assertIn( 'Jesus.', NT[4] )

    def test_chooseSwordVersification(self) -> None:
        self.assertEqual( chooseSwordVersification( SAMPLE_OSIS ), 'KJVA' ) # Because it has Tobit
        self.assertEqual( chooseSwordVersification( SAMPLE_OSIS.replace( 'Tobit.', '' ).split( '<div type="book" osisID="Tob">' )[0] + '</div></osisText></osis>' ), 'KJV' )
        self.assertEqual( chooseSwordVersification( '<verse sID="Prov.23</l> <verse osisID="Tob.1.1">Tobit.</verse>' ), 'KJVA' ) # Broken and container verses

    def test_chooseSwordVersificationHebrewNumbering(self) -> None:
        def makeOSIS( chapterVerseCounts:dict[str,tuple[int,...]] ) -> str:
            return ''.join( f'<verse osisID="{book}.{C}.{V}">Text.</verse>'
                                for book,counts in chapterVerseCounts.items() for C,numVerses in enumerate( counts, start=1 ) for V in range( 1, numVerses+1 ) )
        HEBREW_MALACHI, KJV_MALACHI, JUDE = {'Mal':(14,17,24)}, {'Mal':(14,17,18,6)}, {'Jude':(25,)}
        self.assertEqual( chooseSwordVersification( makeOSIS( KJV_MALACHI ) ), 'KJV' )
        self.assertEqual( chooseSwordVersification( makeOSIS( HEBREW_MALACHI ) ), 'MT' ) # Hebrew numbering (Old Testament only)
        self.assertEqual( chooseSwordVersification( makeOSIS( HEBREW_MALACHI | JUDE ) ), 'German' ) # Hebrew Old Testament numbering with the New Testament
        self.assertEqual( chooseSwordVersification( makeOSIS( KJV_MALACHI | JUDE ) ), 'KJV' )
        layouts = { name: SwordVersificationLayout( name ) for name in ('KJV','KJVA','NRSVA') }
        self.assertEqual( [layout.testamentSizes for layout in layouts.values()], [[24115,8246], [30028,8246], [31027,8248]] ) # As osis2mod makes them
        self.assertEqual( layouts['NRSVA'].getKey( 'DanGr', 13, 64 ), layouts['NRSVA'].getKey( 'Sus', 1, 64 ) ) # Greek Daniel 13 is Susanna
        self.assertIsNone( layouts['NRSVA'].getKey( 'DanGr', 1, 1 ) ) # The rest of Greek Daniel isn't there
        self.assertIsNone( layouts['KJV'].getKey( 'DanGr', 13, 1 ) )

    def test_writeSwordRawTextModuleGreekDaniel(self) -> None:
        GREEK_DANIEL = '<div type="book" osisID="AddDan"><chapter sID="AddDan.1" osisID="AddDan.1"/><p><verse sID="AddDan.1.1" osisID="AddDan.1.1"/>Daniel one.<verse eID="AddDan.1.1"/></p><chapter eID="AddDan.1"/>' \
                        '<chapter sID="AddDan.13" osisID="AddDan.13"/><p><verse sID="AddDan.13.1" osisID="AddDan.13.1"/>Susanna.<verse eID="AddDan.13.1"/></p><chapter eID="AddDan.13"/>' \
                        '<chapter sID="AddDan.14" osisID="AddDan.14"/><p><verse sID="AddDan.14.1" osisID="AddDan.14.1"/>Bel.<verse eID="AddDan.14.1"/></p><chapter eID="AddDan.14"/></div>'
        DANIEL = '<div type="book" osisID="Dan"><chapter sID="Dan.1" osisID="Dan.1"/><p><verse sID="Dan.1.1" osisID="Dan.1.1"/>Hebrew Daniel.<verse eID="Dan.1.1"/></p><chapter eID="Dan.1"/></div>'
        layout = SwordVersificationLayout( 'NRSVA' )
        for haveDaniel in (False, True): # Greek Daniel only goes into Daniel if there isn't one already
            with self.subTest( haveDaniel=haveDaniel ), tempfile.TemporaryDirectory() as folder:
                osisText = SAMPLE_OSIS.replace( '<div type="book" osisID="Tob">', (DANIEL if haveDaniel else '') + GREEK_DANIEL + '<div type="book" osisID="Tob">' )
                folderpath = Path( folder )
                _moduleDriver, versificationName, counts = writeSwordRawTextModule( osisText, folderpath, 'Test', versificationName='NRSVA' )
                self.assertEqual( versificationName, 'NRSVA' )
                self.assertEqual( (counts['skippedBooks'], counts['skippedVerses']), (0, 1 if haveDaniel else 0) )
                OT = self.readEntries( folderpath, 'ot' )
                self.assertIn( 'Susanna.', OT[layout.getKey( 'Sus', 1, 1 )[1]] )
                self.assertIn( 'Bel.', OT[layout.getKey( 'Bel', 1, 1 )[1]] )
                self.assertIn( 'Hebrew Daniel.' if haveDaniel else 'Daniel one.', OT[layout.getKey( 'Dan', 1, 1 )[1]] )
                if haveDaniel: self.assertNotIn( 'Daniel one.', ''.join( OT ) )
                self.assertIn( 'Tobit.', OT[layout.getKey( 'Tob', 1, 1 )[1]] )



@unittest.skipUnless( Path( '/usr/bin/xmllint' ).is_file(), "Needs xmllint" )
class OSISValidationTestCase( unittest.TestCase ):
    """
    The OSIS schema imports http://www.w3.org/2001/xml.xsd, which newer xmllints can't fetch,
        so check that our local copy is used and the export really is validated.
    """
    def test_validation(self) -> None:
        from BibleOrgSys.Formats.USFMBible import USFMBible
        from Tests.test_ZefaniaXMLExport import SAMPLE_USFM
        BibleOrgSysGlobals.setup( 'test_BibleWriterOSIS', '0.1' )
        with tempfile.TemporaryDirectory() as tempFolderName:
            tempFolder = Path( tempFolderName )
            sourceFolder = tempFolder.joinpath( 'source' )
            sourceFolder.mkdir()
            sourceFolder.joinpath( '19PSATEST.SFM' ).write_text( SAMPLE_USFM, encoding='utf-8' )
            bible = USFMBible( sourceFolder, givenAbbreviation='TEST' )
            bible.load()
            schemaFilepath = Path( __file__ ).resolve().parent.parent.joinpath( 'ExternalSchemas', 'osisCore.2.1.1.xsd' )
            returnCode, _output, errorOutput = bible.toOSISXML( tempFolder.joinpath( 'out' ), validationSchema=schemaFilepath )
            self.assertNotIn( 'failed to compile', errorOutput )
            self.assertEqual( returnCode, 0, errorOutput )

    def test_wordAttributes(self) -> None: # e.g., Strong's numbers
        from BibleOrgSys.Formats.USFMBible import USFMBible
        verses = ( '\\v 1 \\w In|strong="G1722"\\w* the \\w start|strong="G746"\\w*\\f + \\fr 1:1 \\ft A note.\\f* \\w was|strong="G1510"\\w* \\nd \\+w God|strong="G2316"\\+w*\\nd*.',
                   '\\v 2 A <b> & \\w c&d|strong="G1"\\w*\\f + \\fr 1:2 \\ft Two.\\f*, \\add not \\+w even|strong="G3756,G3361"\\+w*\\add* \\w glossary\\w*.',
                   '\\v 3 \\wj “\\+w Come|strong="G2064"\\+w* now.”\\wj*' )
        USFM = '\n'.join( ('\\id JHN','\\h John','\\mt1 John','\\c 1','\\s1 \\w Light|strong="G5457"\\w*','\\p') + verses ) + '\n'
        results = []
        with tempfile.TemporaryDirectory() as tempFolderName:
            for name,text in ( ('with',USFM), ('without',re.sub( r'\|strong="[^"]*"', '', USFM )) ):
                sourceFolder = Path( tempFolderName, name )
                sourceFolder.mkdir()
                sourceFolder.joinpath( '43JHNTEST.SFM' ).write_text( text, encoding='utf-8' )
                bible = USFMBible( sourceFolder, givenAbbreviation='TEST' )
                bible.load()
                outputFolder = Path( tempFolderName, f'{name}Out' )
                schemaFilepath = Path( __file__ ).resolve().parent.parent.joinpath( 'ExternalSchemas', 'osisCore.2.1.1.xsd' )
                returnCode, _output, errorOutput = bible.toOSISXML( outputFolder, validationSchema=schemaFilepath )
                self.assertEqual( returnCode, 0, errorOutput )
                results.append( ''.join( path.read_text( encoding='utf-8' ) for path in sorted( outputFolder.rglob( '*' ) ) if path.suffix in ('.xml','.osis') ) )
        OSIS, plainOSIS = results
        self.assertIn( '<w lemma="strong:G746">start</w><note ', OSIS ) # The note is still straight after the word
        self.assertIn( '<divineName><w lemma="strong:G2316">God</w></divineName>', OSIS )
        self.assertIn( '&lt;b&gt; &amp; <w lemma="strong:G1">c&amp;d</w><note ', OSIS )
        self.assertIn( '<transChange type="added">not <w lemma="strong:G3756 strong:G3361">even</w></transChange> <w>glossary</w>.', OSIS )
        self.assertIn( '“<w lemma="strong:G2064">Come</w> now.”', OSIS )
        self.assertIn( '<w lemma="strong:G5457">Light</w></title>', OSIS )
        self.assertNotIn( '<w ', plainOSIS )
        self.assertEqual( *( re.sub( r'</?w\b[^>]*>', '', text ) for text in results ) ) # Nothing else changes


if __name__ == '__main__':
    unittest.main()
