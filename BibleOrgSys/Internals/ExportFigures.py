# SPDX-FileCopyrightText: © 2026 Robert Hunt <Freely.Given.org+BOS@gmail.com>
# SPDX-License-Identifier: MPL-2.0
"""
Helpers for exporting the figures (pictures) in a Bible, i.e., the USFM \\fig fields.

The source text only has the name of the picture file (plus maybe a caption, copyright, etc.),
    and the picture files often aren't supplied with the text.
So FigureFinder looks for them beside the source files, and then an exporter can
    include the picture with its caption if we have the file,
    otherwise just show the caption as a footnote.

SECURITY: The exports might be put on a public website, and the names come from the source text (which might be from anybody),
    so we only ever use files that are inside the source folder, and that really are pictures.

CHANGELOG:
    2026-12-30 First version
"""
from __future__ import annotations
from dataclasses import dataclass
import logging
from pathlib import Path
import re
import shutil

from BibleOrgSys.Internals.InlineMarkup import getFigureFields


LAST_MODIFIED_DATE = '2026-12-30' # by Claude for RJH
SHORT_PROGRAM_NAME = "ExportFigures"
PROGRAM_NAME = "BOS export figures"
PROGRAM_VERSION = '0.01'
PROGRAM_NAME_VERSION = f'{SHORT_PROGRAM_NAME} v{PROGRAM_VERSION}'

DEBUGGING_THIS_MODULE = False


# The folders (inside the source folder) where we look for a picture if it's not where its name says
PICTURE_FOLDER_NAMES = ('figures','images','pictures','logos','illustrations')
MAX_PICTURE_BYTES = 50_000_000 # Not sensible in a Bible module or on a webpage

# Only the types that web browsers and e-readers can all show, except not SVG because that can contain scripts
PICTURE_MEDIA_TYPES = { '.jpg':'image/jpeg', '.png':'image/png', '.gif':'image/gif', '.webp':'image/webp' }
PICTURE_FILE_EXTENSIONS = (*PICTURE_MEDIA_TYPES, '.jpeg')

USFM_MARKER_RE = re.compile( r'\\(?:\+?[a-z][a-z0-9-]*[ *]?)?' ) # e.g., \\+nd and \\+nd* in a caption (or any other backslash)


def getPictureType( filepath:Path ) -> str|None:
    """
    Returns the usual file extension for the type of picture (from the contents of the file, not from its name),
        or None if it's not one that we can use.
    """
    try:
        if not 0 < filepath.stat().st_size <= MAX_PICTURE_BYTES: return None
        with open( filepath, 'rb' ) as pictureFile: start = pictureFile.read( 12 )
    except OSError: return None
    if start.startswith( b'\xff\xd8\xff' ): return '.jpg'
    if start.startswith( b'\x89PNG\r\n\x1a\n' ): return '.png'
    if start.startswith( (b'GIF87a',b'GIF89a') ): return '.gif'
    if start.startswith( b'RIFF' ) and start[8:12] == b'WEBP': return '.webp'
    return None
# end of ExportFigures.getPictureType


@dataclass
class Figure:
    """
    The information from one \\fig field.
    """
    source:str # The name of the picture file from the source text
    size:str
    location:str
    copyright:str
    caption:str
    reference:str
    description:str # For anyone who can't see the picture
    filepath:Path|None = None # Where the picture file is (if we have it)
    outputFilename:str = '' # A unique and safe name to use for our copy of the file (if we have it)

    @property
    def alternativeText( self ) -> str:
        """ What to say to anyone who can't see the picture. """
        return self.description or self.caption or 'Picture'

    @property
    def captionLine( self ) -> str:
        """ What to show with the picture, e.g., 'Jesus was baptised by John. (© Sweet Publishing)' """
        rights = self.copyright
        if rights and self.caption: rights = f'({rights})'
        return f'{self.caption} {rights}'.strip()

    @property
    def mediaType( self ) -> str:
        return PICTURE_MEDIA_TYPES[Path( self.outputFilename ).suffix]

    def getUSFMNote( self, C:str, V:str ) -> str:
        """
        Returns the contents of a USFM footnote with the caption (for when we don't have the picture file),
            or nothing if there's no caption.
        """
        if not self.caption: return ''
        origin = f'\\fr {C}:{V} ' if C.strip() not in ('','-1','0') and V.strip() not in ('','-1','0') else ''
        return f'+ {origin}\\ft {self.caption}'
# end of class Figure


class FigureFinder:
    """
    Gets the figures of one Bible for one export.
    """
    def __init__( self, BibleObject, exporterName:str ) -> None:
        self.exporterName = exporterName
        self.sourceFolder:Path|None = None
        try:
            if BibleObject.sourceFolder: self.sourceFolder = Path( BibleObject.sourceFolder ).resolve( strict=True )
        except (OSError, TypeError): pass # It doesn't exist any more
        if self.sourceFolder and not self.sourceFolder.is_dir(): self.sourceFolder = None
        self._figures:dict[str,Figure] = {} # So that we only look for each one once
        self._outputFilenames:dict[Path,str] = {}
        self._filepaths:dict[str,Path]|None = None # Those in the source folder and in the usual picture folders

    def getFigure( self, figureText:str ) -> Figure:
        """
        Get the information from the contents of a figure field (USFM2 or USFM3), i.e., without the \\fig and \\fig*
        """
        if figureText not in self._figures:
            fields = getFigureFields( figureText )
            source = fields[1].strip()
            description, _source, size, location, rights, caption, reference = (' '.join( USFM_MARKER_RE.sub( '', field ).split() ) for field in fields)
            figure = Figure( source, size, location, rights, caption, reference, description )
            if (found := self._findFile( source )):
                figure.filepath, extension = found
                figure.outputFilename = self._getOutputFilename( figure.filepath, extension )
            self._figures[figureText] = figure
        return self._figures[figureText]
    # end of FigureFinder.getFigure

    def _findFile( self, source:str ) -> tuple[Path,str]|None:
        """
        Returns the path to the picture and its type.
        """
        if not self.sourceFolder or not source or '\0' in source: return None
        def checkFile( filepath:Path ) -> tuple[Path,str]|None:
            try: filepath = filepath.resolve( strict=True )
            except (OSError, RuntimeError): return None # It doesn't exist
            if not filepath.is_file() or not filepath.is_relative_to( self.sourceFolder ): return None
            return (filepath,extension) if (extension := getPictureType( filepath )) else None

        name = source.replace( '\\', '/' )
        if '://' not in name and (found := checkFile( self.sourceFolder.joinpath( name ) )): return found # (joinpath ignores our folder if the name has a full path)

        # Look for the same name in the usual folders (but the source often names a TIF, where we might have a JPG)
        if self._filepaths is None:
            self._filepaths = {}
            try: folders = [self.sourceFolder] + sorted( path for path in self.sourceFolder.iterdir() if path.name.lower() in PICTURE_FOLDER_NAMES and path.is_dir() )
            except OSError: folders = []
            for folder in folders:
                try: filepaths = sorted( folder.iterdir() )
                except OSError: continue
                for filepath in filepaths:
                    if filepath.suffix.lower() in PICTURE_FILE_EXTENSIONS:
                        for key in (filepath.name.lower(), filepath.stem.lower()): self._filepaths.setdefault( key, filepath )
        basename = name.rsplit( '/', 1 )[-1].lower()
        for key in (basename, Path( basename ).stem):
            if key in self._filepaths and (found := checkFile( self._filepaths[key] )): return found
        return None
    # end of FigureFinder._findFile

    def _getOutputFilename( self, filepath:Path, extension:str ) -> str:
        """
        Get a unique name that's safe in a file system, a web address, and in Markdown.
        """
        if filepath not in self._outputFilenames:
            stem = re.sub( '[^A-Za-z0-9]+', '-', filepath.stem )[:80].strip( '-' ) or 'picture'
            usedNames = { name.lower() for name in self._outputFilenames.values() }
            filename, n = f'{stem}{extension}', 1
            while filename.lower() in usedNames: n += 1; filename = f'{stem}-{n}{extension}'
            self._outputFilenames[filepath] = filename
        return self._outputFilenames[filepath]
    # end of FigureFinder._getOutputFilename

    @property
    def foundFigures( self ) -> list[Figure]:
        """ The ones that we have picture files for (without any repeats of the same file). """
        return list( { figure.filepath:figure for figure in self._figures.values() if figure.filepath }.values() )

    def copyFiles( self, folderpath:Path|str ) -> None:
        """
        Copy the picture files that were found (if there's any) into the given folder.
        """
        for figure in self.foundFigures:
            Path( folderpath ).mkdir( parents=True, exist_ok=True )
            shutil.copyfile( figure.filepath, Path( folderpath ).joinpath( figure.outputFilename ) )
    # end of FigureFinder.copyFiles

    def reportMissing( self ) -> None:
        """
        Tell the user (once at the end) about any pictures that we couldn't include.
        """
        missing = sorted( { figure.source for figure in self._figures.values() if not figure.filepath } )
        if missing:
            logging.warning( f"{self.exporterName}: Couldn't find the files for {len(missing)} picture{'' if len(missing)==1 else 's'} (so only any captions are included): " \
                                f"{', '.join( missing[:5] )}{'…' if len(missing)>5 else ''}" )
    # end of FigureFinder.reportMissing
# end of class FigureFinder


def getAllFigureTexts( BibleObject, givenBookList=None ) -> list[str]:
    """
    Returns the contents of all of the figure fields in the loaded books.
    """
    return [extra.getText() for BBB,bookObject in BibleObject.books.items() if givenBookList is None or BBB in givenBookList
                            for entry in bookObject._processedLines for extra in (entry.getExtras() or ()) if extra.getType() == 'fig']
# end of ExportFigures.getAllFigureTexts

# end of ExportFigures.py
