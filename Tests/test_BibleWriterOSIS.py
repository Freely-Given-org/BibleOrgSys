"""
Tests for the module-level OSIS helper functions in BibleWriter.
"""
import unittest

from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.BibleWriter import convertUSFMCharacterMarkersToOSIS, makeOSISWorkName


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
        # Note markers are left for the note processing
        self.assertEqual( convertUSFMCharacterMarkersToOSIS( '+ \\fr 1:1 \\ft \\+bd TR\\+bd* \\xt Rom 9:10\\xt*', 'note' ),
                          '+ \\fr 1:1 \\ft <hi type="bold">TR</hi> \\xt Rom 9:10\\xt*' )

    def test_attributes(self) -> None:
        self.assertEqual( convertUSFMCharacterMarkersToOSIS( '\\w gracious|lemma="grace" strong="H1234"\\w*' ),
                          '<w lemma="strong:H1234 lemma:grace">gracious</w>' )
        self.assertEqual( convertUSFMCharacterMarkersToOSIS( '\\w word|grace\\w*' ), '<w lemma="lemma:grace">word</w>' )
        self.assertEqual( convertUSFMCharacterMarkersToOSIS( 'Quote \\qt-s |who="Pilate"\\*text\\qt-e\\*' ), 'Quote text' )

    def test_makeOSISWorkName(self) -> None:
        self.assertEqual( makeOSISWorkName( 'KJV' ), 'KJV' )
        self.assertEqual( makeOSISWorkName( 'eng-web_usfx.xml' ), 'eng_web_usfx.xml' )
        self.assertEqual( makeOSISWorkName( 'World English Bible (British Edition)' ), 'World_English_Bible_British_Edition' )
        self.assertEqual( makeOSISWorkName( '' ), 'Bible' )


if __name__ == '__main__':
    unittest.main()
