# SPDX-License-Identifier: MPL-2.0
"""SB version adapters, real text round trips, and publication integrity."""
import copy
import hashlib
from importlib.util import find_spec
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
import zipfile

from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.Formats.ScriptureBurritoBible import (
    ScriptureBurritoBible, ScriptureBurritoBibleFileCheck, _validate_schema)
from BibleOrgSys.Formats.USJBible import convertUSJToUSX
from BibleOrgSys.Reference.VerseReferences import SimpleVerseKey


USFM = '\\id 2JN\n\\usfm 3.0\n\\h Second John\n\\c 1\n\\p\n\\v 1 The elder, to the chosen lady.\n\\v 2 Because of the truth.\n'
USX = '<usx version="3.0"><book code="2JN" style="id"/><chapter number="1" style="c" sid="2JN 1"/><para style="p"><verse number="1" style="v" sid="2JN 1:1"/>The elder, to the chosen lady.<verse eid="2JN 1:1"/><verse number="2" style="v" sid="2JN 1:2"/>Because of the truth.<verse eid="2JN 1:2"/></para><chapter eid="2JN 1"/></usx>'
USJ = {'type': 'USJ', 'version': '3.0', 'content': [
    {'type': 'book', 'marker': 'id', 'code': '2JN'},
    {'type': 'chapter', 'marker': 'c', 'number': '1', 'sid': '2JN 1'},
    {'type': 'para', 'marker': 'p', 'content': [
        {'type': 'verse', 'marker': 'v', 'number': '1', 'sid': '2JN 1:1'},
        'The elder, to the chosen lady.', {'type': 'verse', 'eid': '2JN 1:1'},
        {'type': 'verse', 'marker': 'v', 'number': '2', 'sid': '2JN 1:2'},
        'Because of the truth.', {'type': 'verse', 'eid': '2JN 1:2'}]},
    {'type': 'chapter', 'eid': '2JN 1'}]}


def template() -> dict:
    return {'meta': {'version': '1.0.0', 'category': 'source', 'defaultLocale': 'en'},
        'idAuthorities': {'x-test': {'id': 'https://example.org'}},
        'identification': {'name': {'en': 'Test Bible'}, 'abbreviation': {'en': 'TEST'},
            'primary': {'x-test': {'test-bible': {'revision': 'draft-1', 'timestamp': '2026-10-27T00:00:00Z'}}}},
        'languages': [{'tag': 'en', 'name': {'en': 'English'}}],
        'confidential': False, 'copyright': {'publicDomain': True},
        'type': {'flavorType': {'name': 'scripture', 'flavor': {'name': 'textTranslation',
            'projectType': 'standard', 'translationType': 'newTranslation', 'audience': 'common', 'usfmVersion': '3.0'}}}}


class ScriptureBurritoTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        BibleOrgSysGlobals.preloadCommonData()
        cls.oldVerbosity = BibleOrgSysGlobals.verbosityLevel
        BibleOrgSysGlobals.verbosityLevel = 0

    @classmethod
    def tearDownClass(cls) -> None:
        BibleOrgSysGlobals.verbosityLevel = cls.oldVerbosity

    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def bundle(self, metadata=None, ingredients=None):
        metadata = copy.deepcopy(metadata or template())
        if ingredients is None:
            ingredients = {'books/arbitrary-name.sfm': (USFM, {'mimeType': 'text/x-usfm', 'scope': {'2JN': []}})}
        metadata['ingredients'] = {}
        for name, (text, descriptor) in ingredients.items():
            path = self.root/name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding='utf-8')
            metadata['ingredients'][name] = descriptor
        (self.root/'metadata.json').write_text(json.dumps(metadata), encoding='utf-8')
        return metadata

    def assert_text(self, bible) -> None:
        self.assertEqual(bible.getVerseText(SimpleVerseKey('JN2', '1', '1')), '¶The elder, to the chosen lady.')
        self.assertEqual(bible.getVerseText(SimpleVerseKey('JN2', '1', '2')), 'Because of the truth.')

    def test_historical_and_future_metadata_versions(self) -> None:
        for version in ('0.1', '0.1.0-beta', '0.2.0', '0.2.0-beta.2', '0.3.0-alpha',
                        '0.3.0', '0.3.1', '1.0.0-beta1', '1.0.0-rc1', '1.0.0-rc2', '1.0.0', '2.0.0', '9.0.0'):
            with self.subTest(version=version):
                metadata = template()
                metadata['meta']['version'] = version
                if version.startswith('0.1'):
                    metadata['schemaVersion'] = version
                    del metadata['meta']
                    ingredient = {'mimeType': 'text/x-burrito-sfm', 'scopeOrRole': '2JN 1:1-2'}
                else:
                    ingredient = {'mimeType': 'text/x-usfm', 'scope': {'2JN': ['1:1-2']}}
                self.bundle(metadata, {'elsewhere/a.sfm': (USFM, ingredient)})
                bible = ScriptureBurritoBible(self.root)
                bible.load()
                self.assert_text(bible)
                self.assertEqual(bible.sbVersion, version)

    def test_xml_01_metadata(self) -> None:
        (self.root/'book.sfm').write_text(USFM)
        xml = '''<burritoMetadata schemaVersion="0.1"><identification><name lang="fr">Texte</name></identification><type><flavor>scriptureText</flavor><flavorType>scripture</flavorType></type><ingredients><ingredient><path>book.sfm</path><mimeType>text/x-burrito-sfm</mimeType><scopeOrRole>2JN 1:1-2</scopeOrRole></ingredient></ingredients></burritoMetadata>'''
        (self.root/'metadata.xml').write_text(xml)
        bible = ScriptureBurritoBibleFileCheck(self.root, autoLoadBooks=True)
        self.assertEqual(bible.name, 'Texte')
        self.assertEqual(bible.suppliedMetadata['SBXML'], xml)
        self.assert_text(bible)

    def test_localized_optional_and_unknown_metadata(self) -> None:
        metadata = template()
        metadata['meta'] = {'version': '0.3.0', 'defaultLanguage': 'fr'}
        metadata['identification'] = {'name': {'fr': 'Français', 'de': 'Deutsch'}}
        metadata['x-new'] = {'nested': [False, 0, None, {'more': ['text', 2]}]}
        expected = self.bundle(metadata)
        bible = ScriptureBurritoBible(self.root)
        bible.load()
        self.assertEqual(bible.name, 'Français')
        self.assertIsNone(bible.abbreviation)
        self.assertEqual(bible.suppliedMetadata['SB'], expected)

    def test_usx_generic_xml_and_ancillary_ingredients(self) -> None:
        self.bundle(ingredients={'release/arbitrary.xml': (USX, {'mimeType': 'application/xml', 'scope': {'2JN': []}}),
            'en.ldml': ('<ldml/>', {'mimeType': 'application/xml', 'role': 'localedata'}),
            'timings.xml': ('<timings/>', {'mimeType': 'application/xml', 'role': 'timing', 'scope': {'2JN': []}}),
            'custom.xml': ('<custom/>', {'mimeType': 'application/xml', 'scope': {'2JN': []}}),
            'license.txt': ('Test license', {'mimeType': 'text/plain'}),
            'versification.json': ('{}', {'mimeType': 'application/json', 'role': 'versification'})})
        bible = ScriptureBurritoBibleFileCheck(self.root, autoLoadBooks=True)
        self.assert_text(bible)

    def test_usj_and_mixed_text_formats(self) -> None:
        self.bundle(ingredients={'book.json': (json.dumps(USJ), {'mimeType': 'application/json', 'role': 'text', 'scope': {'2JN': []}}),
            '3jn.usfm': (USFM.replace('2JN', '3JN'), {'mimeType': 'text/x-usfm', 'scope': {'3JN': []}})})
        bible = ScriptureBurritoBible(self.root)
        bible.load()
        self.assertEqual(set(bible.books), {'JN2', 'JN3'})
        self.assert_text(bible)

    def test_draft_usj_preserves_inline_markup_and_notes(self) -> None:
        document = copy.deepcopy(USJ)
        document['version'] = '3.1'
        document['content'][2]['content'][1] = 'The elder, to the '
        document['content'][2]['content'][2:2] = [
            {'type': 'char', 'marker': 'it', 'content': ['chosen lady']}, '.',
            {'type': 'note', 'marker': 'f', 'caller': '+', 'content': [
                {'type': 'char', 'marker': 'ft', 'content': ['A note about the lady.']}]}]
        metadata = template()
        metadata['meta']['version'] = '2.0.0'
        self.bundle(metadata, {'text.json': (json.dumps(document),
            {'mimeType': 'application/json', 'role': 'text', 'scope': {'2JN': ['1:1-2']}})})
        bible = ScriptureBurritoBible(self.root)
        bible.load()
        text = bible.getVerseText(SimpleVerseKey('JN2', '1', '1'), fullTextFlag=True)
        self.assertIn('chosen lady', text)
        entries, _ = bible.getContextVerseData(SimpleVerseKey('JN2', '1', '1'))
        extras = [extra.noteText for entry in entries for extra in (entry.getExtras() or [])]
        self.assertTrue(any('A note about the lady.' in text for text in extras))

    def test_unknown_usj_node_is_not_silently_discarded(self) -> None:
        with self.assertRaisesRegex(ValueError, 'Unsupported USJ'):
            convertUSJToUSX({'type': 'USJ', 'content': [{'type': 'newthing', 'content': ['important']}]})

    def test_multibook_usfm(self) -> None:
        self.bundle(ingredients={'combined.sfm': (USFM + USFM.replace('2JN', '3JN'),
            {'mimeType': 'text/x-usfm', 'scope': {'2JN': [], '3JN': []}})})
        bible = ScriptureBurritoBible(self.root)
        bible.load()
        self.assertEqual(set(bible.books), {'JN2', 'JN3'})
        self.assert_text(bible)

    def test_multibook_usx(self) -> None:
        combined = USX.replace('</usx>', '') + USX.replace('2JN', '3JN').split('>', 1)[1]
        self.bundle(ingredients={'combined.usx': (combined,
            {'mimeType': 'application/xml', 'scope': {'2JN': [], '3JN': []}})})
        bible = ScriptureBurritoBible(self.root)
        bible.load()
        self.assertEqual(set(bible.books), {'JN2', 'JN3'})
        self.assert_text(bible)

    def test_duplicate_representations_and_conflicting_editions(self) -> None:
        self.bundle(ingredients={'book.usfm': (USFM, {'mimeType': 'text/x-usfm', 'scope': {'2JN': []}}),
            'book.usx': (USX, {'mimeType': 'text/x-usx', 'scope': {'2JN': []}})})
        for preferred in ('USFM', 'USX'):
            bible = ScriptureBurritoBible(self.root, preferredFormat=preferred)
            bible.load()
            self.assertEqual(bible.ingredientFormats['JN2'], preferred)
            self.assert_text(bible)
        self.bundle(ingredients={'one.sfm': (USFM, {'mimeType': 'text/x-usfm'}),
            'two.sfm': (USFM.replace('truth', 'love'), {'mimeType': 'text/x-usfm'})})
        with self.assertRaisesRegex(ValueError, 'Ambiguous'):
            ScriptureBurritoBible(self.root).load()

    def test_zip_wrapped_and_root_and_one_level_discovery(self) -> None:
        self.bundle()
        for prefix in ('', 'wrapped/'):
            archive = self.root/'bible.zip'
            with zipfile.ZipFile(archive, 'w') as output:
                for name in ('metadata.json', 'books/arbitrary-name.sfm'):
                    output.write(self.root/name, prefix+name)
            self.assert_text(ScriptureBurritoBibleFileCheck(archive, autoLoadBooks=True))
        parent = self.root/'parent'
        child = parent/'bundle'
        child.mkdir(parents=True)
        (child/'metadata.json').write_bytes((self.root/'metadata.json').read_bytes())
        self.assertEqual(ScriptureBurritoBibleFileCheck(parent), 1)

    def test_development_wrapper_directory_and_zip(self) -> None:
        self.bundle()
        child = self.root/'editions'/'text'
        child.mkdir(parents=True)
        (self.root/'metadata.json').rename(child/'metadata.json')
        (self.root/'books').rename(child/'books')
        wrapper = {'format': 'scripture burrito wrapper', 'meta': {'version': '0.0.1'},
            'contents': {'burritos': [{'id': 'text', 'path': 'editions/text', 'role': 'source'}]}}
        (self.root/'metadata.json').write_text(json.dumps(wrapper))
        self.assert_text(ScriptureBurritoBibleFileCheck(self.root, autoLoadBooks=True))
        archive = self.root/'wrapper.zip'
        with zipfile.ZipFile(archive, 'w') as output:
            for path in sorted(self.root.rglob('*')):
                if path.is_file() and path != archive:
                    output.write(path, str(path.relative_to(self.root)))
        self.assert_text(ScriptureBurritoBibleFileCheck(archive, autoLoadBooks=True))
        bible = ScriptureBurritoBible(archive, burritoPath='editions/text')
        bible.load()
        self.assert_text(bible)
        with self.assertRaisesRegex(ValueError, 'wrapper'):
            ScriptureBurritoBible(archive).load()

    def test_wrapper_does_not_merge_editions(self) -> None:
        self.bundle()
        metadata = (self.root/'metadata.json').read_bytes()
        for edition in ('lv', 'rv'):
            path = self.root/edition
            (path/'books').mkdir(parents=True)
            (path/'metadata.json').write_bytes(metadata)
            (path/'books/arbitrary-name.sfm').write_text(USFM)
        wrapper = {'format': 'scripture burrito wrapper', 'meta': {'version': '0.0.1'},
            'contents': {'burritos': [{'id': e, 'path': e, 'role': 'source'} for e in ('lv', 'rv')]}}
        (self.root/'metadata.json').write_text(json.dumps(wrapper))
        self.assertEqual(ScriptureBurritoBibleFileCheck(self.root, autoLoadBooks=True), 2)
        bible = ScriptureBurritoBible(self.root, burritoPath='lv')
        bible.load()
        self.assert_text(bible)

    def test_unsafe_paths_and_symlink_escape(self) -> None:
        self.bundle()
        for name in ('../secret.usfm', '/tmp/secret.usfm', 'C:/secret.usfm', 'a\\b.usfm'):
            metadata = template()
            metadata['ingredients'] = {name: {'mimeType': 'text/x-usfm'}}
            (self.root/'metadata.json').write_text(json.dumps(metadata))
            with self.assertRaises(ValueError): ScriptureBurritoBible(self.root).preload()
        self.bundle()
        (self.root/'books/arbitrary-name.sfm').unlink()
        (self.root/'books/arbitrary-name.sfm').symlink_to('/etc/passwd')
        with self.assertRaisesRegex(ValueError, 'symlink'):
            ScriptureBurritoBible(self.root).preload()
        archive = self.root/'bad.zip'
        with zipfile.ZipFile(archive, 'w') as output:
            output.writestr('../metadata.json', '{}')
        with self.assertRaises(ValueError): ScriptureBurritoBible(archive).preload()

    def test_integrity_and_scope_mismatch(self) -> None:
        self.bundle(ingredients={'book.sfm': (USFM, {'mimeType': 'text/x-usfm', 'size': 1})})
        with self.assertRaisesRegex(ValueError, 'size mismatch'):
            ScriptureBurritoBible(self.root, verifyIntegrity=True).preload()
        self.bundle(ingredients={'book.sfm': (USFM, {'mimeType': 'text/x-usfm', 'checksum': {'md5': '0'*32}})})
        with self.assertRaisesRegex(ValueError, 'checksum mismatch'):
            ScriptureBurritoBible(self.root, verifyIntegrity=True).preload()
        self.bundle(ingredients={'book.sfm': (USFM, {'mimeType': 'text/x-usfm', 'scope': {'GEN': []}})})
        with self.assertRaisesRegex(ValueError, 'declared scope'):
            ScriptureBurritoBible(self.root).preload()

    def test_nontext_bundle_and_invalid_metadata(self) -> None:
        self.bundle(ingredients={'audio.mp3': ('audio', {'mimeType': 'audio/mpeg'})})
        self.assertIsNone(ScriptureBurritoBibleFileCheck(self.root))
        with self.assertRaisesRegex(ValueError, 'no supported'):
            ScriptureBurritoBible(self.root).load()
        (self.root/'metadata.json').write_text('{broken')
        self.assertIsNone(ScriptureBurritoBibleFileCheck(self.root))

    def test_writer_preserves_bytes_and_round_trips(self) -> None:
        self.bundle()
        bible = ScriptureBurritoBible(self.root)
        bible.load()
        metadata = template()
        original = copy.deepcopy(metadata)
        licensePath = self.root/'license.txt'
        licensePath.write_text('Permission granted for this test.\n')
        metadata['copyright'] = {'licenses': [{'ingredient': 'license.txt'}]}
        metadata['agencies'] = [{'id': 'x-test::owner', 'name': {'en': 'Test'}, 'roles': ['rightsHolder']}]
        original = copy.deepcopy(metadata)
        output = bible.toScriptureBurrito(self.root/'out', metadata,
            sourceFiles={'JN2': self.root/'books/arbitrary-name.sfm'},
            extraIngredients={'license.txt': {'source': licensePath, 'mimeType': 'text/plain', 'role': 'copyrightStatement'}})
        self.assertEqual(metadata, original)
        with zipfile.ZipFile(output) as archive:
            result = json.loads(archive.read('metadata.json'))
            self.assertEqual(result['meta']['version'], '1.0.0')
            self.assertEqual(result['type']['flavorType']['currentScope'], {'2JN': ['1:1-2']})
            self.assertEqual(set(archive.namelist()), {'metadata.json', 'ingredients/2JN.usfm', 'license.txt'})
            self.assertEqual(archive.read('ingredients/2JN.usfm'), USFM.encode())
            for name, descriptor in result['ingredients'].items():
                data = archive.read(name)
                self.assertEqual(descriptor['size'], len(data))
                self.assertEqual(descriptor['checksum']['md5'], hashlib.md5(data).hexdigest())
                self.assertEqual(descriptor['checksum']['sha3-256'], hashlib.sha3_256(data).hexdigest())
        loaded = ScriptureBurritoBible(output, verifyIntegrity=True)
        loaded.load()
        self.assert_text(loaded)
        schema = os.environ.get('SB_SCHEMA')
        if schema: _validate_schema(result, schema)

    def test_writer_generates_usfm_from_bible(self) -> None:
        self.bundle()
        bible = ScriptureBurritoBible(self.root)
        bible.load()
        output = bible.toScriptureBurrito(self.root/'out', template())
        loaded = ScriptureBurritoBible(output, verifyIntegrity=True)
        loaded.load()
        self.assert_text(loaded)

    def test_writer_requires_metadata_and_preserves_old_zip_on_failure(self) -> None:
        self.bundle()
        bible = ScriptureBurritoBible(self.root)
        bible.load()
        with self.assertRaisesRegex(ValueError, 'metadata'):
            bible.toScriptureBurrito(self.root/'out')
        output = bible.toScriptureBurrito(self.root/'out', template(), sourceFiles={'JN2': self.root/'books/arbitrary-name.sfm'})
        old = output.read_bytes()
        bad = template()
        bad['copyright'] = {'licenses': [{'ingredient': 'absent.txt'}]}
        bad['agencies'] = [{'id': 'x-test::owner', 'name': {'en': 'Test'}, 'roles': ['rightsHolder']}]
        with self.assertRaisesRegex(ValueError, 'Missing license'):
            bible.toScriptureBurrito(self.root/'out', bad, sourceFiles={'JN2': self.root/'books/arbitrary-name.sfm'})
        self.assertEqual(output.read_bytes(), old)
        bad = template()
        bad['meta']['version'] = '2.0.0'
        with self.assertRaisesRegex(ValueError, 'cannot claim'):
            bible.toScriptureBurrito(self.root/'out', bad)

    def test_unknown_bible_detects_manifest_and_export_zip(self) -> None:
        from BibleOrgSys.UnknownBible import UnknownBible
        self.bundle()
        bible = UnknownBible(self.root).search(autoLoadBooks=True)
        self.assertIsInstance(bible, ScriptureBurritoBible)
        self.assert_text(bible)
        output = bible.toScriptureBurrito(self.root/'out', template(),
            sourceFiles={'JN2': self.root/'books/arbitrary-name.sfm'})
        self.assert_text(UnknownBible(output).search(autoLoadBooks=True))

    def test_schema_validation_and_usx_export(self) -> None:
        self.bundle(ingredients={'any.xml': (USX, {'mimeType': 'application/xml', 'scope': {'2JN': []}})})
        bible = ScriptureBurritoBible(self.root)
        bible.load()
        path = self.root/'2JN.usx'
        path.write_text(USX)
        output = bible.toScriptureBurrito(self.root/'out', template(), sourceFiles={'JN2': path},
            validationSchema=os.environ.get('SB_SCHEMA'))
        self.assert_text(ScriptureBurritoBibleFileCheck(output, autoLoadBooks=True))

    def test_writer_can_target_rc2_explicitly(self) -> None:
        self.bundle()
        bible = ScriptureBurritoBible(self.root)
        bible.load()
        output = bible.toScriptureBurrito(self.root/'out', template(),
            sourceFiles={'JN2': self.root/'books/arbitrary-name.sfm'}, schemaVersion='1.0.0-rc2',
            validationSchema=os.environ.get('SB_RC2_SCHEMA'))
        with zipfile.ZipFile(output) as archive:
            self.assertEqual(json.loads(archive.read('metadata.json'))['meta']['version'], '1.0.0-rc2')

    def test_writer_frontmatter_and_partial_scope(self) -> None:
        frontmatter = '\\id FRT\n\\h Front matter\n\\ip Publication introduction.\n'
        partial = USFM + '\\c 3\n\\p\n\\v 4 A further verse.\n\\v 7-8 Bridged verses.\n'
        self.bundle(ingredients={'text.sfm': (partial, {'mimeType': 'text/x-usfm'}),
                                 'front.sfm': (frontmatter, {'mimeType': 'text/x-usfm'})})
        bible = ScriptureBurritoBible(self.root)
        bible.load()
        output = bible.toScriptureBurrito(self.root/'out', template(),
            sourceFiles={'JN2': self.root/'text.sfm', 'FRT': self.root/'front.sfm'},
            validationSchema=os.environ.get('SB_SCHEMA'))
        with zipfile.ZipFile(output) as archive:
            metadata = json.loads(archive.read('metadata.json'))
            self.assertEqual(metadata['type']['flavorType']['currentScope'], {'2JN': ['1:1-2', '3:4', '3:7-8']})
            self.assertEqual(metadata['ingredients']['ingredients/FRT.usfm']['role'], 'preface')
        loaded = ScriptureBurritoBible(output)
        loaded.load()
        self.assertEqual(set(loaded.books), {'JN2', 'FRT'})

    @unittest.skipUnless(find_spec('BibleOrgSys.Apps.Bible2ScriptureBurrito'), 'Bible2ScriptureBurrito.py is not available')
    def test_cli_packages_publication_files(self) -> None:
        from BibleOrgSys.Apps.Bible2ScriptureBurrito import run
        self.bundle()
        metadata = self.root/'template.json'
        metadata.write_text(json.dumps(template()))
        output = run([str(self.root/'books'), '--metadata', str(metadata), '--output', str(self.root/'out'),
                      '--revision', 'draft-2', '--timestamp', '2026-10-27T12:00:00Z'])
        with zipfile.ZipFile(output) as archive:
            result = json.loads(archive.read('metadata.json'))
            self.assertEqual(result['identification']['primary']['x-test']['test-bible']['revision'], 'draft-2')
            self.assertEqual(archive.read('ingredients/2JN.usfm'), USFM.encode())

    @unittest.skipUnless(os.environ.get('SB_UPSTREAM_ROOT'), 'Set SB_UPSTREAM_ROOT for upstream history checks')
    def test_actual_upstream_historical_metadata(self) -> None:
        upstream = Path(os.environ['SB_UPSTREAM_ROOT'])
        tags = subprocess.check_output(['git', '-C', str(upstream), 'tag'], text=True).splitlines()
        refs = tags + ['HEAD']
        for branch in ('origin/develop', 'upstream/develop'):
            if subprocess.run(['git', '-C', str(upstream), 'rev-parse', '--verify', '--quiet', branch],
                              stdout=subprocess.DEVNULL).returncode == 0:
                refs.append(branch)
        for tag in refs:
            with self.subTest(tag=tag):
                legacy = tag.startswith('v0.1')
                filename = 'docs/json_examples/scripture_text.json' if legacy else 'docs/examples/artifacts/textTranslation.json'
                metadata = json.loads(subprocess.check_output(['git', '-C', str(upstream), 'show', f'{tag}:{filename}']))
                # Upstream metadata examples reference unshipped/dummy content.
                # Retain all other metadata, supply a real tiny Scripture file.
                if not legacy: metadata['type']['flavorType']['currentScope'] = {'2JN': ['1:1-2']}
                descriptor = {'mimeType': 'text/x-burrito-sfm', 'scopeOrRole': '2JN'} if legacy else {'mimeType': 'text/x-usfm', 'scope': {'2JN': []}}
                self.bundle(metadata, {'text.sfm': (USFM, descriptor)})
                bible = ScriptureBurritoBible(self.root)
                bible.load()
                self.assert_text(bible)
                if legacy:
                    xml = subprocess.check_output(['git', '-C', str(upstream), 'show', f'{tag}:docs/examples/scripture_text.xml'])
                    import xml.etree.ElementTree as ET
                    root = ET.fromstring(xml)
                    ingredients = root.find('ingredients')
                    ingredients.clear()
                    ingredient = ET.SubElement(ingredients, 'ingredient')
                    for key, value in {'path': 'text.sfm', **descriptor}.items(): ET.SubElement(ingredient, key).text = value
                    (self.root/'metadata.json').unlink()
                    ET.ElementTree(root).write(self.root/'metadata.xml')
                    self.assert_text(ScriptureBurritoBibleFileCheck(self.root, autoLoadBooks=True))
                    (self.root/'metadata.xml').unlink()

    @unittest.skipUnless(os.environ.get('SB_MINIMAL_ROOT'), 'Set SB_MINIMAL_ROOT for upstream minimal examples')
    def test_actual_minimal_examples_preserve_metadata(self) -> None:
        for path in Path(os.environ['SB_MINIMAL_ROOT']).glob('*/metadata.json'):
            with self.subTest(path=path.parent.name):
                bible = ScriptureBurritoBible(path.parent)
                bible.preload()
                self.assertEqual(bible.suppliedMetadata['SB'], json.loads(path.read_text()))
                # The examples deliberately contain text.txt, not a USFM book.
                self.assertFalse(bible.availableBBBs)


if __name__ == '__main__':
    unittest.main()
