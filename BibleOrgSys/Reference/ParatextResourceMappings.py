# SPDX-License-Identifier: MPL-2.0
"""Evidence checks for the individually reviewed local resource profiles.

These are edition profiles, not a general custom.vrs interpreter. In particular,
an omission or chapter length alone cannot establish where its text moved.
The compiled profiles retain those decisions and their evidence in bundled JSON.
"""
from functools import lru_cache
import hashlib
from importlib.resources import files
import json
from pathlib import Path
from xml.etree import ElementTree


@lru_cache(maxsize=1)
def _profiles() -> dict:
    resource = files('BibleOrgSys').joinpath('DataFiles', 'VersificationMappings', 'resource-mappings.json')
    return {profile['name']: profile for profile in json.loads(resource.read_text(encoding='utf-8'))['profiles']}


def validateResourceVersification(folder, profile):
    """Reject changed numbering metadata before applying a reviewed profile.

    Source text is never modified. This also runs before accepting a cached
    Bible, so a stale pickle cannot hide an added or changed custom VRS file.
    Returns the profile name; callers explicitly declare it on the Bible.
    """
    evidence = _profiles()[profile]['evidence']
    folder = Path(folder)
    settings = ElementTree.parse(folder / 'Settings.xml').getroot()
    actual = {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
              for p in folder.iterdir() if p.is_file() and p.suffix.lower() == '.vrs'}
    if (settings.findtext('Versification') != evidence['paratextVersification']
            or actual != evidence['vrsFiles']):
        raise ValueError(f'{folder}: versification metadata has changed since {profile} was reviewed; '
                         'review the resource before using this mapping profile.')
    return profile
