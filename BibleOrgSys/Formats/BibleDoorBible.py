#!/usr/bin/env -S uv run
# -\*- coding: utf-8 -\*-
# SPDX-License-Identifier: MPL-2.0
#
# BibleDoorBible.py
#
# Module exporting a Bible for the BibleDoor app
#
# Copyright (C) 2010-2026 Robert Hunt
# Author: Robert Hunt <Freely.Given.org+BOS@gmail.com>
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

"""
Module for exporting a Bible as the files used by the BibleDoor (Android) app,
    and the older JSON and CHTML (compressed HTML) files used by the MS-Bible app.

    createBibleDoorTextFiles( BibleObject, outputFolderpath:Path )
    createBibleDoorCHTMLFiles( BibleObject, outputFolderpath:Path )
    createBibleDoorBible( BibleObject, outputFolderpath:Path )

The code was moved here from BibleWriter.py in December 2026.
"""
from datetime import datetime
from pathlib import Path
import json
import logging
import os
import re
import tarfile
import zipfile

from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.BibleOrgSysGlobals import vPrint, dPrint
from BibleOrgSys.BibleWriter import PROGRAM_NAME_VERSION as BW_PROGRAM_NAME_VERSION
from BibleOrgSys.Formats.HTML5Bible import HTML_TABLE_CELL_RE, HTML_TABLE_CELL_PLACEHOLDER_RE, formatHTMLVerseText, hideAngleBrackets, showAngleBrackets, \
                                            ipHTMLClassDict, pqHTMLClassDict
from BibleOrgSys.Internals.InlineMarkup import removeMilestonesAndAttributes, replaceTableCellMarkers, advancePrechapterV
from BibleOrgSys.Internals.InternalBibleBook import BOS_CUSTOM_NESTING_MARKERS
from BibleOrgSys.Reference.BookCode import BookCode
import bos_books_codes_py
from bible_organisational_system import withPublishedVerseNumbers
from usfm_markers_py import OFTEN_IGNORED_USFM_HEADER_MARKERS, USFM_PRECHAPTER_MARKERS, USFM_ALL_BIBLE_PARAGRAPH_MARKERS, \
                            USFM_ALL_SECTION_HEADING_MARKERS, USFM_ALL_TITLE_MARKERS


LAST_MODIFIED_DATE = '2027-01-01' # by Claude for RJH
SHORT_PROGRAM_NAME = "BibleDoorBible"
PROGRAM_NAME = "BibleDoor Bible exporter"
PROGRAM_VERSION = '0.08'
PROGRAM_NAME_VERSION = f'{SHORT_PROGRAM_NAME} v{PROGRAM_VERSION}'

DEBUGGING_THIS_MODULE = False


logger = logging.getLogger( SHORT_PROGRAM_NAME )


def createBibleDoorTextFiles( BibleObject, outputFolderpath:Path ) -> bool:
    """
    Adjust the pseudo USFM and write the text and index files (by book) to be used by the Bible Door app.
        (This is a newer format than the older CHTML format used by the MS-Bible app.

    Text is chunked into sections if possible, else chapters.

    Each section is broken into paragraphs if possible, else verses.
    Paragraph markers (without backslashes) are placed at the beginning of each chunk
            followed by an equals sign.
        Note: some markers (like 'b') don't have any text after the equals sign.
        Also, uncompleted Bibles might have blank fields (or maybe just a series of verse markers).
        Hopefully each line in the output file will start with a paragraph marker and equals sign.
    Chapter and verse numbers are placed inline in {} fields at the display position, e.g., {c1}{v1}.
    USFM footnote and character formatting remains unchanged
        (because they already have both start and END markers for easy parsing)

    The output format looks like this (with backslashes escaped here but not in the file):
        mt2=Ka igkarangeb ne sulat ni
        mt1=Huwan
        is1=Igpewun-a
        ip=Seini ka igkarangeb ne sulat ni Apustul Huwan ne sabeka te me hibateen ni Hisus. Impeendiye din ka seini ne sulat te malitan ne in-alam te Manama wey diye degma te me anak din. Ne kema ke punduk buwa te migmalintutuu ka igpasabut din kayi. Seini se malepet ne sulat, mighangyu te keilangan ne eg-ikul te kamalehetan wey egpaheyinaweey ka tagse sabeka, wey migpaney-paney degma seini meyitenged te me etew ne migpanulu ne ware kun migpekeetew si Hisu Kristu.
        iot=Ka nenasulat te seini ne baseen
        io1=Pegpangemusta \\ior 1-3\\ior*
        io1=Ka kamalehetan wey ka geyinawa \\ior 4-6\\ior*
        io1=Pegpaney-paney meyitenged te kene ne malehet ne pegpanulu \\ior 7-11\\ior*
        io1=Ka katammanan \\ior 12-13\\ior*
        p={c1}{v1}Sikeddiey si Huwan ka igbuyag te migmalintutuu ka migpeuyan te seini ne sulat. Egpangemusta a te malitan\\f + \\fr 1:1 \\ft Iyan buwa igpasabut te “malitan” ka sabeka ne punduk te migmalintutuu.\\f* ne in-alam te Manama wey diye degma te me anak din. Miggeyinawaan ku sikaniyu langun due te kamalehetan, ne kene ne sikeddiey re, ke kene, ka langun degma ne nakataha te kamalehetan,{v2}tenged su kayid e te pusung ta ka kamalehetan wey kenad e egkaawe te minsan ken-u.
        p={v3}Ka keupiya, keyid-u, wey keupianan ne egpuun te Manama ne Amey wey te Anak din ne si Hisu Kristu, egkaangken niyu. Igbehey sika te Manama te seeye se egdawat te kamalehetan wey te geyinawa.
        s1=Ka kamalehetan wey ka geyinawa
        p={v4}Amana a nahale te pegkanengnengi ku ne due me anak nu ne mig-ikul te kamalehetan, sumale te insuhu kanta te Amey.{v5}\\x + \\xo 5: \\xt Huw 13:34; 15:12,17.\\x*Ne kuntee, eghangyuen ku sikeykew atebey, ne paheyinaweey ki ka tagse sabeka. Kene ne iyam sika ne suhu, ke kene, tapey e sika puun pad te bunsuranan.{v6}Egkakita ka geyinawa ne egkahiyen ku pinaahi te pegtuman ta te me suhu din. Tapey niyud e ne narineg ka sika ne suhu puun pad te bunsuranan, ne keilangan ne egbatasanen niyu ka peggeyinawa.
        b=
        p={v7}Masulug ka nanginguma kayi te kalibutan ne eg-akal te me etew. Kene egpalintutuu sikandan ne migpekeetew si Hisu Kristu. Ka me etew ne iling due, talag-akal wey kuntere ni Kristu!{v8}Bantey kew ne kene egkalaag ka ingkalasey ta su eyew kene egkasalinan ka dasag ne egkarawat niyu.
        p={v9}Ka minsan hentew ne ware mig-ikul te impanulu ni Kristu piru nasi migtimul kayi, ware diye te kandin ka Manama. Piru ka minsan hentew ne mig-ikul te impanulu ni Kristu, due te kandin ka Amey wey ka Anak degma.{v10}Ke due eggendue te kaniyu ne kene egpanulu te impanulu ni Kristu, kene niyu sikandin palasura diye te baley niyu, wey kene niyu banasali.{v11}Su seeye se egbanasal kandin, egpakaruma te mareet ne himu rin.
        s1=Ka pegpanaha-taha
        p={v12}Masulug pad perem ka iglalag ku kaniyu, piru kena a egkeupian ne igsulat ku pad seini. Igkeupii ku ne egpakapanumbaley e pad kaniyu wey egpakiglalag iya kaniyu su eyew amana ki egkahale.
        p={v13}Egpangemusta degma keykew ka me anak te suled nu\\f + \\fr 1:13 \\ft Iyan buwa igpasabut te “anak te suled nu ne malitan” ka me sakup te lein ne punduk te migmalintutuu.\\f* ne in-alam degma te Manama.

    with a separate index entry (by section) like this:
        index {('Iv0'): 742, ('1v0'): 1412, ('1v3'): 2665, …}

    """
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
        vPrint( 'Normal', DEBUGGING_THIS_MODULE, "Running BibleWriter:_toBibleDoorText…" )
    if BibleObject.doExtraChecking: assert BibleObject.books

    BDDataFormatVersion = 1 # Increment this when the data files / arrays change
    jsonIndent = 1 # Keep files small for small phones
    paragraphDelimiter = '='

    if not os.access( outputFolderpath, os.F_OK ): os.makedirs( outputFolderpath ) # Make the empty folder if there wasn't already one there
    #if not controlDict: controlDict = {}; ControlFiles.readControlFile( 'ControlFiles', "To_XXX_controls.txt", controlDict )
    #assert controlDict and isinstance( controlDict, dict )
    bookOutputFolder = os.path.join( outputFolderpath, f'ByBook.{BDDataFormatVersion}.BDTXT/' )
    if not os.access( bookOutputFolder, os.F_OK ): os.makedirs( bookOutputFolder ) # Make the empty folder if there wasn't already one there

    ignoredMarkers, unhandledMarkers = set(), set()


    def savePreviousSection() -> None:
        """
        Updates bookIndexDict, bookIndexList
            and the bookText (concatenated sections of text)
            plus various variables ready for the next section.
        """
        nonlocal bookText, savedC, savedV, savedText, currentText, sectionCV

        if BibleObject.doExtraChecking:
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"After {BibleObject.abbreviation} {BBB} {C}:{V} '{pseudoMarker}': saving index entry {savedC}:{savedV}—{lastC}:{lastV} @ {len(bookText):,} with sectionCV={sectionCV}" )
            for j,line in enumerate( currentText.splitlines() ):
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  {j+1}/ {line}" )
                assert line.index(paragraphDelimiter) <= 5 # Should start with a paragraph marker, e.g., imte1
            if savedText: assert len(savedText) > 30 # Can be a short ms1=xxx entry
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"currentText ({len(currentText)}) = '{currentText}'" )
            assert len(currentText) > 50 or 'ms1=' in currentText # Can be as short as one verse at Neh 1:1
        if BibleObject.doExtraChecking: assert sectionCV not in bookIndexDict
        elif sectionCV in bookIndexDict:
            logger.error( f"_toBibleDoorText has more than one section starting at {sectionCV} in {BBB} (now at {C}:{V}): {currentText[:60]!r}" )
        bookIndexDict[sectionCV] = len(bookText)
        bookIndexList.append( (savedC,savedV, lastC,lastV, len(bookText),len(currentText)) )
        bookText += currentText
        savedC, savedV, savedText = C, V, currentText
        currentText = currentParagraphMarker = ''
        sectionCV = f'{C}v{V}'
    # end of createBibleDoorTextFiles.savePreviousSection


    # Main loop for _toBibleDoorText
    # Adjust the extracted outputs
    paragraphMarkers = USFM_ALL_TITLE_MARKERS + USFM_ALL_SECTION_HEADING_MARKERS \
                            + USFM_ALL_BIBLE_PARAGRAPH_MARKERS \
                            + ['cl','cd','r','d','ms1','ms2','ms3','ms4','mr','sr','sp','ib','b','nb','cl¤','tr']
    headingMarkers = ('','cl','cd','s1','s2','s3','s4','r','ms1','ms2','ms3','ms4','mr','sr') # Verse text can't go directly into these
    keepWithNextMarkers = ('cl','cd','ms1','ms2','ms3','ms4','mr','s1','sr','r') # These (including the first of two \s1 lines) belong with the following section
    if 'discoveryResults' not in BibleObject.__dict__: BibleObject.discover() # We need to know which books have section headings
    for BBB,bookObject in BibleObject.books.items():
        haveSectionHeadingsForBook = BibleObject.discoveryResults[BBB]['haveSectionHeadings']
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "\nhaveSectionHeadingsForBook", BBB, haveSectionHeadingsForBook ) #, BibleObject.discoveryResults[BBB] )
        needToSaveByChapter = not haveSectionHeadingsForBook \
                              or not bos_books_codes_py.continues_through_chapters(BBB)
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"{BBB} needToSaveByChapter={needToSaveByChapter} haveSectionHeadingsForBook={haveSectionHeadingsForBook} continuesThroughChapters={bos_books_codes_py.continues_through_chapters(BBB)}" )

        internalBibleBookData = bookObject._processedLines
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "\ninternalBibleBookData", internalBibleBookData[:50] ); assert False, "We want to stop here"

        # TODO: This code is HORRIFIC — rewrite!!!
        bookText, bookIndexDict, bookIndexList = '', {}, []
        inField = None
        C, V = 'I', '-1' # So first/id line starts at I:0
        lastC = savedC = C
        lastV = savedV = '1'
        sectionCV = f'{C}v{V}'
        currentText = savedText = currentParagraphMarker = ''
        gotChapterText = None
        pendingChapterText = '' # A chapter number that comes after a heading waits for the next paragraph (e.g., before Psalm \d)
        for processedBibleEntry in internalBibleBookData:
            pseudoMarker, fullText, cleanText = processedBibleEntry.getMarker(), processedBibleEntry.getFullText(), processedBibleEntry.getCleanText()
            fullText, _ = removeMilestonesAndAttributes( fullText, keepCustomMarkers=True )
            if '¬' in pseudoMarker or pseudoMarker in BOS_CUSTOM_NESTING_MARKERS: continue # Just ignore most added markers — not needed here
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"{C}:{V} {pseudoMarker}={cleanText}" )
            if pseudoMarker == 'c' and not cleanText.isdigit(): # e.g., '20\\k' from a mistake in the file
                logger.error( f"_toBibleDoorText {BibleObject.abbreviation} has a bad chapter number {cleanText!r} after {BBB} {C}:{V}" )
                cleanText = cleanText[:len(cleanText)-len(cleanText.lstrip('0123456789'))]
                if not cleanText: continue
            if pseudoMarker in USFM_PRECHAPTER_MARKERS \
            or C == 'I': # This second part also copes with misuse of
                if BibleObject.doExtraChecking:
                    assert C=='I' or pseudoMarker=='rem' or pseudoMarker.startswith('mte')
                V = advancePrechapterV( V )
                lastV = V
            if pseudoMarker in ('id','usfm','ide','h','toc1','toc2','toc3','rem','ie'): continue # don't need these
            isPeriph = pseudoMarker == 'periph'
            if isPeriph: # The title of a peripheral division (e.g., Preface) is a major heading
                fullText = fullText.split( '|', 1 )[0].strip()
                if not fullText: continue
                pseudoMarker = 'ms1'
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"_toBibleDoorText processing {BibleObject.abbreviation!r} {pseudoMarker!r} {fullText[:60]+('…' if len(fullText)>60 else '')}" )
            if pseudoMarker in ('vp#',):
                ignoredMarkers.add( pseudoMarker )
                continue
            #fullText = cleanText # (temp)
            #dPrint( 'Never', DEBUGGING_THIS_MODULE, f"toUSFM: pseudoMarker = {pseudoMarker!r} fullText = {fullText!r}" )
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, 'BDText2', BBB, pseudoMarker, repr(fullText) )

            if (BBB=='FRT' and pseudoMarker=='is1') \
            or pseudoMarker == 's1' or isPeriph \
            or (pseudoMarker == 'c' \
                and ((C in ('I','0') or needToSaveByChapter) \
                    or (BBB=='PRO' and cleanText in ('11','12','13','14','15','16','17','18','19','20','21','22','26','27','28','29')))
                ):
                headingOnly = currentText and all( line.split( paragraphDelimiter, 1 )[0] in keepWithNextMarkers for line in currentText.split( '\n' ) )
                if headingOnly and (pseudoMarker=='s1' or isPeriph or C not in ('I','0')): # e.g., \ms1 and \mr before the first \s1 of a chapter, two \s1 lines together, or \s1 before \c
                    pass # Keep the earlier heading with this section (rather than making it a section on its own)
                elif currentText: # start a new section
                    if pseudoMarker=='s1':
                        assert haveSectionHeadingsForBook
                        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 5:
                            vPrint( 'Never', DEBUGGING_THIS_MODULE, "Saving at s1 section heading" )
                    elif pseudoMarker=='c':
                        assert C in ('I','0') or needToSaveByChapter or BBB=='PRO'
                        if DEBUGGING_THIS_MODULE:
                            if C=='I': vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Saving at first chapter after intro" )
                            elif C=='0': vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Saving chapter zero" )
                            elif needToSaveByChapter: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Saving by chapter" )
                            elif BBB=='PRO': vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Saving PROVERBS chapter" )
                            else: assert False, "We want to stop here"
                        assert cleanText.isdigit() # Chapter number only
                        C = cleanText
                        V = '1' # Catch up on the chapter number
                        #if savedV == '0': savedV = '1' # Assume no intro so get a more likely verse number
                    if C == 'I' and V.isdigit(): lastV = str( int(V) - 1 ) # This line starts the next section
                    textLines, heldLines = currentText.split( '\n' ), []
                    while pseudoMarker != 'c' and textLines and textLines[-1].split( paragraphDelimiter, 1 )[0] in ('cl','cd'):
                        heldLines.insert( 0, textLines.pop() ) # These belong with the first section of the new chapter
                    currentText = '\n'.join( textLines )
                    savePreviousSection()
                    currentText = '\n'.join( heldLines )
                else: # Nothing to save, e.g., an \s1 straight after a \c (which has already saved the previous section)
                    logger.debug( f"_toBibleDoorText {BibleObject.abbreviation} had no text to save for an index entry around {BBB} {C}:{V}" )

            if pseudoMarker == 'c':
                assert cleanText.isdigit() # Chapter number only
                C, V = cleanText, '1' # doesn't handle footnotes on chapter numbers
                if C in ('0', '1'):
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"currentText={currentText}" )
                    if currentText: # e.g., verses before the first chapter marker because of a mistake in the file
                        logger.error( f"_toBibleDoorText {BibleObject.abbreviation} has unexpected text before {BBB} chapter {C}" )
                        savePreviousSection()
                    savedC, savedV = C, V
                    sectionCV = f'{C}v{V}'
                elif currentText and all( line.split( paragraphDelimiter, 1 )[0] in keepWithNextMarkers for line in currentText.split( '\n' ) ):
                    # The heading came before the chapter number (e.g., OEB Jonah 2) so the section starts here
                    savedC, savedV = C, V
                    sectionCV = f'{C}v{V}'
            elif pseudoMarker == 'c#':
                chapterText = f'{{c{cleanText}}}'
                if gotChapterText: # e.g., an alternate chapter number
                    chapterText += f'{gotChapterText} '
                    gotChapterText = None
                if currentParagraphMarker in headingMarkers: # e.g., \s1 then \d in Psalms
                    pendingChapterText = chapterText # Put it at the start of the next paragraph
                else: currentText += chapterText
            elif pseudoMarker == 'c~': # Anything after the chapter number, e.g., \\ca 4\\ca* (written after the chapter number at c#)
                if fullText: gotChapterText = fullText
            elif pseudoMarker in ('v=','v'): # v= precedes the following section heading, etc.
                if C=='I': C = '1' # Some single chapter books don't have a chapter one marker
                V = cleanText
                if '-' in V: V = V[:V.index('-')]
                elif '–' in V: V = V[:V.index('–')] # en dash
                if pseudoMarker == 'v': # only (not v=)
                    lastC, lastV = C, V
                    if currentParagraphMarker in headingMarkers: # No paragraph marker before the verse
                        if currentParagraphMarker: # (It's normal at the start of a book without paragraphs)
                            logger.warning( f"_toBibleDoorText {BibleObject.abbreviation} {BBB} had a verse following {currentParagraphMarker!r} (with no paragraph marker) around {C}:{V}" )
                        if currentText: currentText += '\n'
                        currentText += f'm{paragraphDelimiter}' # Put in a margin paragraph
                        currentParagraphMarker = 'm'
                    currentText += f'{pendingChapterText}{{v{cleanText}}}' # ignores footnotes on verse numbers
                    pendingChapterText = ''
            elif pseudoMarker in paragraphMarkers:
                if (pseudoMarker == 's1' or isPeriph) and not currentText and (bookText or C != 'I'): # (If there's text, it's a major heading for this section, and the first introduction section always starts at 1)
                    savedC, savedV = C, V
                    sectionCV = f'{C}v{V}'
                if currentText: currentText += '\n'
                if pseudoMarker in headingMarkers:
                    currentText += f'{pseudoMarker}{paragraphDelimiter}{fullText}'
                else: # The paragraph can take any chapter number waiting after a heading
                    currentText += f'{pseudoMarker}{paragraphDelimiter}{pendingChapterText}{fullText}'
                    pendingChapterText = ''
                currentParagraphMarker = pseudoMarker
            elif pseudoMarker == 'v~':
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Ooops {pseudoMarker!r} {currentText[-4:]!r} {currentParagraphMarker!r}" )
                # NOTE: Usually follows a verse marker, but not after a section heading in the middle of a verse (e.g., Gen 2:4b)
                if currentParagraphMarker in headingMarkers:
                    logger.warning( f"_toBibleDoorText {BibleObject.abbreviation} {BBB} had verse text following {currentParagraphMarker!r} (with no paragraph marker) around {C}:{V}" )
                    if currentText: currentText += '\n'
                    currentText += f'm{paragraphDelimiter}{pendingChapterText}' # Put in a margin paragraph
                    pendingChapterText = ''
                    currentParagraphMarker = 'm'
                currentText += fullText
            elif pseudoMarker == 'XXXp~':
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Ooops", repr(currentText[-4:]) )
                assert currentText[-1] == paragraphDelimiter
                assert currentParagraphMarker not in ('','s1','r')
                currentText += fullText
            else:
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, 'BDText3 remainder!', BBB, pseudoMarker, repr(fullText) )
                unhandledMarkers.add( pseudoMarker )

        if len(currentText) > 0: # save the final index entry
            if not haveSectionHeadingsForBook: savedC, V = C, '1' # Catch up on the chapter number
            savePreviousSection()
            #if BibleObject.doExtraChecking:
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"At {BBB} {C}:{V} '{pseudoMarker}': saving final index entry {savedC}:{savedV} @ {len(bookText):,} with sectionCV={sectionCV}" )
                #for j,line in enumerate( currentText.splitlines() ):
                    ##dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  {j+1}/ {line}" )
                    #assert line.index(paragraphDelimiter) <= 5 # Should start with a paragraph marker, e.g., imte1
            #assert sectionCV not in bookIndexDict
            #bookIndexDict[sectionCV] = len(bookText)
            #bookIndexList.append( (savedC,savedV, lastC,lastV, len(bookText),len(currentText)) )
            #bookText += currentText

        ## Adjust the bookText output
        #bookText = noisyRegExDeleteAll( bookText, '\\\\str .+?\\\str\\*' )
        #if BibleObject.doExtraChecking:
            #assert '\\str' not in bookText
            #assert '&quot;' not in bookText
            #assert '&amp;' not in bookText
            #assert '&lt;' not in bookText and '&gt;' not in bookText

        # Write the bookText output
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "BDText", bookText[:4000] )
        filename = f'{BBB}.{BDDataFormatVersion}.bd.txt'
        filepath = os.path.join( bookOutputFolder, BibleOrgSysGlobals.makeSafeFilename( filename ) )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, '  toBDText: ' + f"Writing {filepath!r}…" )
        with open( filepath, 'wt', encoding='utf-8' ) as myFile:
            myFile.write( bookText )

        ## Write the index dict
        ##dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "index", bookIndex )
        #filename = f"{BBB}.{BDDataFormatVersion}.bd.d.idx"
        #filepath = os.path.join( bookOutputFolder, BibleOrgSysGlobals.makeSafeFilename( filename ) )
        #dPrint( 'Info', DEBUGGING_THIS_MODULE, '  toBDText: ' + f"Writing {filepath!r}…" )
        #outputBytes = json.dumps( bookIndexDict, ensure_ascii=False, indent=jsonIndent ).encode( 'utf-8' )
        #with open( filepath, 'wb' ) as jsonFile:
            #jsonFile.write( outputBytes )

        # Write the index list
        newBookIndexList = []
        for startC,startV,endC,endV,fileOffset,length in bookIndexList: # Convert strings to integers for the JSON index
            if startC=='I': startC = -1
            if endC=='I': endC = -1
            def leadingInt( value ) -> int: # Handles verses like '4b' (where there's a section heading in the middle of the verse)
                match = re.match( r'-?\d+', str(value) )
                return int( match.group() ) if match else 0
            intStartC, intStartV = leadingInt( startC ), leadingInt( startV )
            intEndC, intEndV = leadingInt( endC ), leadingInt( endV )
            if intEndC==intStartC: newBookIndexList.append( (intStartC,intStartV, fileOffset,length, intEndV) )
            else: newBookIndexList.append( (intStartC,intStartV, fileOffset,length, intEndV,intEndC) )
        if C != 'I': # Check the index list
            #logger.info( f"_toBibleDoorText: Found {C!r} chapters in {BBB}" )
            numChapters = int(C)
            #logger.info( f"_toBibleDoorText: Found {numChapters!r} chapters in {BBB}" )
            if needToSaveByChapter and len(newBookIndexList) < numChapters: # something went wrong (but sections can span chapters if we're not saving by chapter)
                logger.critical( f"_toBibleDoorText: Why did {BBB} ({'with' if haveSectionHeadingsForBook else 'without'} section headings) with {numChapters} chapters only have {len(newBookIndexList)} sections???" )
        # Write the index list
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "index", bookIndex )
        filename = f'{BBB}.{BDDataFormatVersion}.bd.idx'
        filepath = os.path.join( bookOutputFolder, BibleOrgSysGlobals.makeSafeFilename( filename ) )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, '  toBDText: ' + f"Writing {filepath!r}…" )
        outputBytes = json.dumps( newBookIndexList, ensure_ascii=False, indent=jsonIndent ).encode( 'utf-8' )
        with open( filepath, 'wb' ) as jsonFile:
            jsonFile.write( outputBytes )

    if ignoredMarkers:
        logger.info( f"_toBibleDoorText: Ignored markers were {ignoredMarkers}" )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, "  " + f"WARNING: Ignored _toBibleDoorText markers were {ignoredMarkers}" )
    if unhandledMarkers:
        logger.error( f"_toBibleDoorText: Unhandled markers were {unhandledMarkers}" )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, "  " + f"WARNING: Unhandled _toBibleDoorText markers were {unhandledMarkers}" )

    # Now create the bz2 file
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
        vPrint( 'Info', DEBUGGING_THIS_MODULE, "  BZipping BDText files…" )
    tar = tarfile.open( os.path.join( bookOutputFolder, 'AllBDTextFiles.bz2' ), 'w:bz2' )
    for filename in os.listdir( bookOutputFolder ):
        if filename.endswith( '.bd.txt' ) or filename.endswith( '.bd.idx' ):
            filepath = os.path.join( bookOutputFolder, filename )
            tar.add( filepath, arcname=filename, recursive=False )
    tar.close()

    if BibleOrgSysGlobals.maxProcesses > 1:
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "  BibleWriter._toBibleDoorText finished successfully." )
    return True
# end of BibleDoorBible.createBibleDoorTextFiles


def createBibleDoorCHTMLFiles( BibleObject, outputFolderpath:Path ) -> bool:
    """
    Write the now deprecated JSON and CHTML compressed HTML files used by the MS-Bible (Android) app.
    """
    import hashlib

    BDDataFormatVersion = 1 # Increment this when the data files / arrays change
    jsonIndent = 1 # Keep files small for small phones

    bookOutputFolderJSON = os.path.join( outputFolderpath, f'ByBook.{BDDataFormatVersion}.JSON/' )
    if not os.access( bookOutputFolderJSON, os.F_OK ): os.makedirs( bookOutputFolderJSON ) # Make the empty folder if there wasn't already one there
    chapterOutputFolderJSON = os.path.join( outputFolderpath, f'ByChapter.{BDDataFormatVersion}.JSON/' )
    if not os.access( chapterOutputFolderJSON, os.F_OK ): os.makedirs( chapterOutputFolderJSON ) # Make the empty folder if there wasn't already one there
    bookOutputFolderCHTML = os.path.join( outputFolderpath, f'BySection.{BDDataFormatVersion}.CHTML/' )
    if not os.access( bookOutputFolderCHTML, os.F_OK ): os.makedirs( bookOutputFolderCHTML ) # Make the empty folder if there wasn't already one there
    bookOutputFolderZippedHTML = os.path.join( outputFolderpath, f'BySection.{BDDataFormatVersion}.HTML.zip/' )
    if not os.access( bookOutputFolderZippedHTML, os.F_OK ): os.makedirs( bookOutputFolderZippedHTML ) # Make the empty folder if there wasn't already one there
    if BibleOrgSysGlobals.debugFlag: # Write HTML sections uncompressed in a separate folder (for debugging)
        debugBookOutputFolderHTML = os.path.join( outputFolderpath, f'BySection.{BDDataFormatVersion}.debug.HTML/' )
        if not os.access( debugBookOutputFolderHTML, os.F_OK ): os.makedirs( debugBookOutputFolderHTML ) # Make the empty folder if there wasn't already one there

    headerFilename = 'BDHeader.json'
    headerFilepath = os.path.join( outputFolderpath, headerFilename )
    checksumFilepath = os.path.join( outputFolderpath, f'BDChecksums.{BDDataFormatVersion}.json' )
    divisionNamesFilename = f'BDDivisionNames.{BDDataFormatVersion}.json'
    divisionNamesFilepath = os.path.join( outputFolderpath, divisionNamesFilename )
    bookNamesFilename = f'BDBookNames.{BDDataFormatVersion}.json'
    bookNamesFilepath = os.path.join( outputFolderpath, bookNamesFilename )
    compressionDictFilename = f'BDCmprnDict.{BDDataFormatVersion}.json'
    compressionDictFilepath = os.path.join( bookOutputFolderCHTML, compressionDictFilename )
    compressedIndexFilename = f'BD-BCV-CHTML-Index.{BDDataFormatVersion}.json'
    compressedIndexFilepath = os.path.join( bookOutputFolderCHTML, compressedIndexFilename )
    uncompressedIndexFilename = f'BD-BCV-ZHTML-Index.{BDDataFormatVersion}.json'
    uncompressedIndexFilepath = os.path.join( bookOutputFolderZippedHTML, uncompressedIndexFilename )
    destinationCHTMLFilenameTemplate = f"BDBook.{'{}'}.{BDDataFormatVersion}.chtml" # Missing the BBB
    destinationCHTMLFilepathTemplate = os.path.join( bookOutputFolderCHTML, destinationCHTMLFilenameTemplate ) # Missing the BBB
    destinationZippedHTMLFilenameTemplate = f"BDBook.{'{}'}.{BDDataFormatVersion}.html" # Missing the BBB
    destinationZippedHTMLFilepathTemplate = os.path.join( bookOutputFolderZippedHTML, destinationZippedHTMLFilenameTemplate+'.zip' ) # Missing the BBB
    if BibleOrgSysGlobals.debugFlag: # Write HTML sections uncompressed in a separate folder (for debugging)
        debugDestinationHTMLFilepathTemplate = os.path.join( debugBookOutputFolderHTML, f"BDBook.{'{}'}C{'{}'}V{'{}'}.{BDDataFormatVersion}.html" ) # Missing the BBB, C, V

    checksums = {}
    ignoredMarkers, unhandledMarkers = set(), set()

    BDCompressions = (
        ('@A','<h1 class="mainTitle'), # numbered
        ('@B','<h2 class="introductionSectionHeading'), # numbered
        ('@C','<section class="introSection">'),
        ('@D','<p class="introductoryParagraph">'),
        ('@E','<h3 class="outlineTitle">'),
        ('@F','<p class="outlineEntry'), # numbered
        ('@G','<section class="regularSection">'),
        ('@u','<section class="chapterSection">'),
        ('@H','<section class="regularSection"><h3 class="sectionHeading1">'),
        ('@I','<p class="sectionCrossReference">'),
        ('@J','<span class="chapterStart" id="C'),
        #('@F','<p class="sectionHeading1">'),
        ('@K','<span class="chapterNumber" id="C'),
        ('@L','</span><span class="chapterNumberPostspace">&nbsp;</span><span class="verse" id="C'),
        #('@M','</span><span class="chapterNumberPostspace">&nbsp;</span>'),
        ('@M','</span></span><span class="verse" id="C'),
        ('@s','<span class="verse" id="C'),
        ('@N','"><span class="verseOnePrespace"> </span><span class="verseOneNumber">1</span><span class="verseOnePostspace">&nbsp;</span>'),
        ('@z','"><span class="verseNumberPrespace"> </span><span class="verseNumber">'),
        #('@Y','</span><span class="verseNumberPrespace"> </span><span class="verseNumber" id="C'), # Makes bigger! Why???
        ('@O','</span><span class="verseNumberPostspace">&nbsp;</span>'),
        ('@P','</span><span class="verseNumberPostspace">&nbsp;</span><span class="verseText">'),
        ('@U','</span><span class="verseNumberPostspace">&nbsp;</span><span class="verseText"><a class="xrefLinkSymbol" title="'),
        ('@Q','<span class="verseText">'),
        ('@R','<p class="proseParagraph"><span class="chapterNumber" id="C'),
        ('@S','<p class="proseParagraph">'),
        ('@T','<p class="proseParagraph"><span class="verse" id="C'),
        #('@T','<p class="proseParagraph"><span class="verseNumberPrespace"> </span><span class="verseNumber" id="C'),
        #('@U','</h3><p class="proseParagraph"><span class="verse" id="C'),
        #('@U','</h3><p class="proseParagraph"><span class="verseNumberPrespace"> </span><span class="verseNumber" id="C'),
        ('@V','<p class="poetryParagraph1">'),
        ('@W','<p class="poetryParagraph1"><span class="verse" id="C'),
        #('@W','<p class="poetryParagraph1"><span class="verseNumberPrespace"> </span><span class="verseNumber" id="C'),
        #('@X','<p class="poetryParagraph1"><span class="verseText">'),
        ('@Y','<p class="poetryParagraph2">'),
        ('@Z','<p class="poetryParagraph3">'),
        ('@a','<p class="poetryParagraph4">'),
        ('@r','<p class="flushLeftParagraph"><span class="verse" id="C'),
        ('@b','<p class="flushLeftParagraph">'),
        ('@c','<p class="list'), # numbered
        ('@d','<span class="listItem'), # numbered

        ('@e','<a class="footnoteLinkSymbol" title="'),
        ('@f','" href="#FNote'),
        ('@g','">[fn]</a>'),
        ('@h','<a class="xrefLinkSymbol" title="'),
        ('@i','" href="#XRef'),
        ('@j','">[xr]</a>'),

        ('@k','<span class="'), # For relatively rare character formatting which doesn't deserve its own compression entry
        ('@l','</section>'),
        ('@m','</h1>'),
        ('@n','</h3>'),
        ('@o','</p>'),
        ('@p','</span>'),
        ('@y','</span></span>'),
        ('@q','</span></p>'),
        ('@t','</span></span></p>'),
        ('^','">'),

        ('~~','@'), # Must be last
    )

    usageCount = {}
    codeSet, dataSet, reversedCompressions = [], [], []
    for shortString, longString in BDCompressions:
        usageCount[shortString] = 0
        if shortString in codeSet: # check for duplicates
            logger.critical( f"Duplicate {shortString!r} in compression dict" )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 1:
                dPrint( 'Quiet', DEBUGGING_THIS_MODULE, shortString, codeSet )
            assert False, "We want to stop here"
        codeSet.append( shortString )
        if longString in dataSet: # check for duplicates
            logger.critical( f"Duplicate {longString!r} in compression dict" )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 1:
                dPrint( 'Quiet', DEBUGGING_THIS_MODULE, longString, dataSet )
            assert False, "We want to stop here"
        dataSet.append( longString )
        if longString != '@':
            reversedCompressions.append( (longString,shortString,) )
    reversedCompressions = sorted( reversedCompressions, key=lambda s: -len(s[0]) ) # Longest string length first
    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, len(reversedCompressions), reversedCompressions )


    def writeCompressions() -> None:
        """
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "  Writing compression entries…" )
        #filepath = os.path.join( outputFolderpath, 'BDHeader.json' )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, "    _toBibleDoorJSONCHTML " +  f"Exporting index to {compressionDictFilepath}…" )
        outputBytes = json.dumps( BDCompressions, ensure_ascii=False, indent=jsonIndent ).encode( 'utf-8' )
        with open( compressionDictFilepath, 'wb' ) as jsonFile:
            jsonFile.write( outputBytes )
        checksums[compressionDictFilename] = hashlib.md5(outputBytes).hexdigest()
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, f"    {len(BDCompressions)} compression entries written." )
    # end of createBibleDoorCHTMLFiles.writeCompressions


    bytesRaw = bytesCompressed = 0
    def compress( entry:str ) -> str:
        """
        entry is a string

        Returns a compressed string
            but has side-effects as updates the two above byte variables
        """
        nonlocal bytesRaw, bytesCompressed
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, '\nBDCompress', repr(entry) )
        #if C=='4': assert False, "We want to stop here"
        bytesRaw += len( entry.encode('UTF8') )
        result = entry
        if '@' in result:
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, 'have@', entry )
            result = result.replace( '@', '~~' )
            usageCount['~~'] += 1
        if '^' in result: # This is used in the compressions (for '">'), so write any in the text (e.g., OET-RV NAH intro) as an HTML entity
            result = result.replace( '^', '&#94;' )
        for longString, shortString in reversedCompressions:
            if longString in result:
                result = result.replace( longString, shortString )
                usageCount[shortString] += 1
        bytesCompressed += len( result.encode('UTF8') )
        return result
    # end of createBibleDoorCHTMLFiles.compress


    def decompress( entry:str ) -> str:
        """
        entry is a string

        Returns a decompressed string
        """
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, '\nBDDecompress', repr(entry) )
        result = entry
        for shortString, longString in BDCompressions:
            result = result.replace( shortString, longString )
        return result
    # end of createBibleDoorCHTMLFiles.decompress


    def writeBDHeader() -> None:
        """
        """
        headerDict = {}
        headerDict['Data format version'] = BDDataFormatVersion
        headerDict['Conversion date'] = datetime.today().strftime("%Y-%m-%d")
        headerDict['Conversion program'] = BW_PROGRAM_NAME_VERSION
        workTitle = BibleObject.getSetting( 'WorkTitle' )
        headerDict['Version name'] = workTitle if workTitle else BibleObject.name
        workAbbreviation = BibleObject.getSetting( 'WorkAbbreviation' )
        headerDict['Version abbreviation'] = workAbbreviation if workAbbreviation else BibleObject.abbreviation
        headerDict['Has section headings'] = haveAnySectionHeadings
        headerDict['Shareable'] = True
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, headerDict )

        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, "  " +  f"Exporting BD header to {headerFilepath}…" )
        outputBytes = json.dumps( headerDict, ensure_ascii=False, indent=jsonIndent ).encode( 'utf-8' )
        with open( headerFilepath, 'wb' ) as jsonFile:
            jsonFile.write( outputBytes )
        checksums[headerFilename] = hashlib.md5(outputBytes).hexdigest()
    # end of createBibleDoorCHTMLFiles.writeBDHeader


    def writeChecksums() -> None:
        """
        After we've written all the other files,
            we write a json dictionary/map of md5 checksums (written as 32 hex characters in a string)
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, "  " +  f"Exporting BD checksums to {checksumFilepath}…" )
        with open( checksumFilepath, 'wt', encoding='utf-8' ) as jsonFile:
            json.dump( checksums, jsonFile, ensure_ascii=False, indent=jsonIndent )
    # end of createBibleDoorCHTMLFiles.writeChecksums


    def writeBDBookNames() -> None:
        """
        Writes the two files:
            list of division names
            list of book names and abbreviations
        """
        def getDivisionName( BBB:BookCode, doneAny=None, doneBooks=None ):
            """ Given a book code, return the division name. """
            result = ''
            if bos_books_codes_py.is_old_testament_nr( BBB ) or BBB == 'PS2':
                result = BibleObject.getSetting( 'OldTestamentName' )
                if not result: result = "Old Testament"
            elif bos_books_codes_py.is_new_testament_nr( BBB ):
                result = BibleObject.getSetting( 'NewTestamentName' )
                if not result: result = "New Testament"
            elif bos_books_codes_py.is_deuterocanon_nr( BBB ) or BBB in ('MA3','MA4'):
                result = BibleObject.getSetting( 'DeuterocanonName' )
                if not result: result = "Deuterocanon"
            elif doneAny == False:
                result = BibleObject.getSetting( 'FrontMatterName' )
                if not result: result = "Front Matter"
            elif doneBooks == True:
                result = BibleObject.getSetting( 'BackMatterName' )
                if not result: result = "Back Matter"
            return result
        # end of writeBDBookNames.getDivisionName

        # Main code for _toBibleDoorJSONCHTML.writeBDBookNames
        # Make a list of division names and write them to a very small JSON file
        divisionData = []
        doneAny = doneBooks = False
        for BBB,bookObject in BibleObject.books.items():
            divisionName = getDivisionName( BBB, doneAny, doneBooks )
            if divisionName and divisionName not in divisionData:
                divisionData.append( divisionName )
            if bos_books_codes_py.is_old_testament_nr(BBB) or bos_books_codes_py.is_new_testament_nr(BBB) or bos_books_codes_py.is_deuterocanon_nr(BBB):
                doneAny = doneBooks = True
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, divisionData )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, "  " + f"Exporting division names to {divisionNamesFilepath}…" )
        outputBytes = json.dumps( divisionData, ensure_ascii=False, indent=jsonIndent ).encode( 'utf-8' )
        with open( divisionNamesFilepath, 'wb' ) as jsonFile:
            jsonFile.write( outputBytes )
        checksums[divisionNamesFilename] = hashlib.md5(outputBytes).hexdigest()

        # Make a list of book data including names and abbreviations and write them to a JSON file
        bkData = []
        doneAny = doneBooks = False
        for BBB,bookObject in BibleObject.books.items():
            abbreviation = BibleObject.getBooknameAbbreviation( BBB )
            if not abbreviation: abbreviation = BBB
            shortName = BibleObject.getShortTOCName( BBB )
            longName = BibleObject.getAssumedBookName( BBB )
            if not shortName: shortName = longName
            if not longName: longName = shortName # to be safe
            divisionNumber = divisionData.index( getDivisionName( BBB, doneAny, doneBooks ) )
            #except: divisionNumber = -1
            numChapters = ''
            for dataLine in bookObject._processedLines:
                if dataLine.getMarker() == 'c':
                    numChapters = dataLine.getCleanText()
            try: intNumChapters = int( numChapters )
            except ValueError:
                logger.error( f"_toBibleDoorJSONCHTML: no chapters in {BBB}" )
                intNumChapters = 0
            bkData.append( (BBB,abbreviation,shortName,longName,intNumChapters,numSectionsDict[BBB],divisionNumber) )
            if bos_books_codes_py.is_old_testament_nr(BBB) or bos_books_codes_py.is_new_testament_nr(BBB) or bos_books_codes_py.is_deuterocanon_nr(BBB):
                doneAny = doneBooks = True
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, bkData )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, "  " + f"Exporting book names to {bookNamesFilepath}…" )
        outputBytes = json.dumps( bkData, ensure_ascii=False, indent=jsonIndent ).encode( 'utf-8' )
        with open( bookNamesFilepath, 'wb' ) as jsonFile:
            jsonFile.write( outputBytes )
        checksums[bookNamesFilename] = hashlib.md5(outputBytes).hexdigest()
    # end of createBibleDoorCHTMLFiles.writeBDBookNames


    def writeBDBookAsJSON( BBB:BookCode, bookData ) -> None:
        """
        Creates json data files for the entire book in one folder,
            and for each chapter (for RAM challenged devices) in another folder.
        """
        def writeBDChapter( BBB:BookCode, chapter:str, cData ) -> None:
            """
            """
            filepath = os.path.join( chapterOutputFolderJSON, f'{BBB}_{chapter}.{BDDataFormatVersion}.json' )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
                vPrint( 'Info', DEBUGGING_THIS_MODULE, "  " + f"Exporting {BBB}_{chapter} chapter to {filepath}…" )
            with open( filepath, 'wt', encoding='utf-8' ) as jsonFile:
                json.dump( cData, jsonFile, ensure_ascii=False, indent=jsonIndent )
        # end of writeBDChapter

        outputData, chapterOutputData = [], []
        lastC = '0'
        for dataLine in bookData:
            marker, text, extras = dataLine.getMarker(), dataLine.getAdjustedText(), dataLine.getExtras()
            text, extras = removeMilestonesAndAttributes( text, extras, keepCustomMarkers=True )
            marker = marker.replace( '¬', '~' ) # Encodes cleaner in JSON
            if marker == 'c':
                C = text
                writeBDChapter( BBB, lastC, chapterOutputData ) # Write the previous chapter (if any)
                chapterOutputData = [] # Start afresh
                lastC = C
            extrasList = []
            if extras:
                for extra in extras:
                    extrasList.append( (extra.getType(),extra.getIndex(),extra.getText()) )
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, extra )
            if extrasList:
                chapterOutputData.append( (marker,text,extrasList) )
                outputData.append( (marker,text,extrasList) )
            elif text is None: # Try to keep filesizes down for mobile devices by omitting this often empty field
                chapterOutputData.append( (marker,) )
                outputData.append( (marker,) )
            else:
                chapterOutputData.append( (marker,text) )
                outputData.append( (marker,text) )
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, outputData )
        writeBDChapter( BBB, lastC, chapterOutputData ) # Write the last chapter

        filename = f'{BBB}.{BDDataFormatVersion}.json'
        filepath = os.path.join( bookOutputFolderJSON, filename )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, "  " + f"Exporting {BBB} book to {filepath}…" )
        outputBytes = json.dumps( outputData, ensure_ascii=False, indent=jsonIndent ).encode( 'utf-8' )
        with open( filepath, 'wb' ) as jsonFile:
            jsonFile.write( outputBytes )
        checksums[filename] = hashlib.md5(outputBytes).hexdigest()
    # end of createBibleDoorCHTMLFiles.writeBDBookAsJSON


    def writeBDBookAsHTML( BBB:BookCode, bookData, currentUncompressedIndex, currentCompressedIndex ) -> None:
        """
        If the book has section headings, breaks it by section
            otherwise breaks the book by chapter.

        Returns the number of sections written.
        """
        numBDSections = 0
        BDGlobals = {}
        BDGlobals['nextFootnoteIndex'] = BDGlobals['nextEndnoteIndex'] = BDGlobals['nextXRefIndex'] = 0
        BDGlobals['footnoteHTML5'], BDGlobals['endnoteHTML5'], BDGlobals['xrefHTML5'] = [], [], []

        def handleBDSection( BCV, sectionHTML, outputCHTMLFile ) -> None:
            """
            First 3-tuple parameter contains BBB,C,V variables representing the first verse in this section.
            Next parameter is the HTML5 segment for the section

            XXXReturns the number of bytes written.
            """
            nonlocal numBDSections, BDHash, uncompressedFileOffset, compressedFileOffset
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  _toBibleDoorJSONCHTML.handleBDSection() {BBB} haveAnySectionHeadings={haveAnySectionHeadings}" )
            assert BCV
            assert sectionHTML

            sectionBBB, sectionC, sectionV = BCV
            numBDSections += 1
            #if BBB == 'GLS': vPrint( 'Quiet', DEBUGGING_THIS_MODULE, BBB, sectionHTML ); assert False, "We want to stop here"
            if '\\' in sectionHTML: # shouldn't happen
                ix = sectionHTML.index( '\\' )
                segment = sectionHTML[ix-10 if ix>10 else 0 : ix+30]
                logger.error( f"_toBibleDoorJSONCHTML programming error: unprocessed backslash code in {sectionBBB} {sectionC}:{sectionV} section: …{segment!r}…" )
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"_toBibleDoorJSONCHTML: unprocessed backslash code in {sectionBBB} {sectionC}:{sectionV} section: …{segment!r}…" )
                if BibleOrgSysGlobals.debugFlag and DEBUGGING_THIS_MODULE: assert False, "We want to stop here"
            HTMLSections.append( sectionHTML )
            indexEntry1 = sectionBCV[0],sectionBCV[1],sectionBCV[2],lastC,lastV,uncompressedFileOffset,len(sectionHTML)
            currentUncompressedIndex.append( indexEntry1 )
            uncompressedFileOffset += len(sectionHTML)

            compressedHTML = compress( sectionHTML )
            if BibleOrgSysGlobals.debugFlag: # Write this HTML section uncompressed in a separate folder (for debugging)
                with open( debugDestinationHTMLFilepathTemplate.format( sectionBBB, sectionC, sectionV ), 'wt', encoding='utf-8' ) as debugOutputFile:
                    debugOutputFile.write( '<html><head>' \
                                           '<meta http-equiv="Content-Type" content="text/html;charset=utf-8">' \
                                           '<meta name="viewport" content="width=device-width, initial-scale=1.0">' \
                                           '<link rel="stylesheet" type="text/css" href="BibleBook.css">' \
                                           '<title>Bible Section</title></head><body>' \
                                        + sectionHTML + '</body></html>' )
                checkHTML = decompress( compressedHTML )
                if checkHTML != sectionHTML:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\noriginal: {len(sectionHTML)} {sectionHTML!r}" )
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\ndecompressed: {len(checkHTML)} {checkHTML!r}" )
                    for ix in range( min( len(sectionHTML), len(checkHTML) ) ):
                        if checkHTML[ix] != sectionHTML[ix]:
                            if ix > 10: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, '\n', repr(sectionHTML[ix-10:ix+2]), '\n', repr(checkHTML[ix-10:ix+2]) )
                            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, ix, repr(sectionHTML[ix]), repr(checkHTML[ix]) ); break
                    assert False, "We want to stop here"
                #compressedHTML = sectionHTML # Leave it uncompressed so we can easily look at it
                compressedHTML += '\n'
            bytesToWrite = compressedHTML.encode('UTF8')
            BDHash.update( bytesToWrite )
            numBytesWritten = outputCHTMLFile.write( bytesToWrite )
            #return numBytesWritten
            indexEntry2 = sectionBCV[0],sectionBCV[1],sectionBCV[2],lastC,lastV,compressedFileOffset,numBytesWritten
            currentCompressedIndex.append( indexEntry2 )
            compressedFileOffset += numBytesWritten
        # end of writeBDBookAsHTML.handleBDSection


        # Main code for _toBibleDoorJSONCHTML.writeBDBookAsHTML
        HTMLSections = []
        chtmlFile = open( destinationCHTMLFilepathTemplate.format( BBB ), 'wb' ) # Note: binary not text
        uncompressedFileOffset = compressedFileOffset = 0
        BDHash = hashlib.md5()

        lastHTML = sectionHTML = outputHTML = ''
        lastMarker = gotVP = gotChapterText = None
        C, V = '-1', '-1' # So first/id line starts at -1:0
        lastC, lastV = '0', '999' # For introduction section
        overallChapterLabel = None
        sOpen = sJustOpened = pOpen = vOpen = tableOpen = False
        majorHeadingPending = False # Set after \ms so that it stays with the following section
        listOpen = {}
        sectionBCV = (BBB,'0','0')
        for dataLine in bookData:
            thisHTML = ''
            marker, text, extras = dataLine.getMarker(), dataLine.getAdjustedText(), dataLine.getExtras()
            text, extras = removeMilestonesAndAttributes( text, extras )
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f" toBD: {BBB} {C}:{V} {marker}:{text!r}" )
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "   sectionBCV", sectionBCV )
            if '¬' in marker or marker in BOS_CUSTOM_NESTING_MARKERS or marker in ('usfm','v='):
                continue # Just ignore added markers — not needed here
            if marker in USFM_PRECHAPTER_MARKERS:
                if BibleObject.doExtraChecking:
                    assert C=='-1' or marker=='rem' or marker.startswith('mte')
                V = advancePrechapterV( V )

            # Markers usually only found in the introduction
            if marker in OFTEN_IGNORED_USFM_HEADER_MARKERS or marker in ('ie','v='): # Just ignore these lines
                ignoredMarkers.add( marker )
            elif marker in ('mt1','mt2','mt3','mt4', 'imt1','imt2','imt3','imt4',):
                if pOpen:
                    logger.warning( f"_toBibleDoorJSONCHTML: didn't expect {marker} field with paragraph still open at {BBB} {C}:{V}" )
                    thisHTML += '</p>'; pOpen = False
                    if BibleOrgSysGlobals.debugFlag: thisHTML += '\n'
                if not sOpen:
                    thisHTML += '<section class="introSection">'
                    sOpen = sJustOpened = True
                    sectionBCV = (BBB,C,V)
                tClass = 'mainTitle' if marker in ('mt1','mt2','mt3','mt4',) else 'introductionMainTitle'
                thisHTML += f'<h1 class="{tClass}{marker[2]}">{formatHTMLVerseText( BBB, C, V, text, extras, BDGlobals ) if text or extras else ""}</h1>'
            elif marker in ('is1','is2',):
                if pOpen:
                    logger.warning( f"_toBibleDoorJSONCHTML: didn't expect {marker} field with paragraph still open at {BBB} {C}:{V}" )
                    thisHTML += '</p>'; pOpen = False
                    if BibleOrgSysGlobals.debugFlag: thisHTML += '\n'
                if BBB == 'FRT' and marker == 'is1':
                    if sOpen: lastHTML += '</section>'; sOpen = False
                    if lastHTML or sectionHTML:
                        sectionHTML += lastHTML
                        lastHTML = ''
                        handleBDSection( sectionBCV, sectionHTML, chtmlFile )
                        sectionHTML = ''
                        #indexEntry = sectionBCV[0],sectionBCV[1],sectionBCV[2],lastC,lastV,compressedFileOffset,bytesWritten
                        #currentCompressedIndex.append( indexEntry )
                        #compressedFileOffset += bytesWritten
                if not sOpen:
                    thisHTML += '<section class="introSection">'
                    sOpen = sJustOpened = True
                    sectionBCV = (BBB,C,V)
                thisHTML += f'<h2 class="introductionSectionHeading{marker[2]}">{formatHTMLVerseText( BBB, C, V, text, extras, BDGlobals ) if text or extras else ""}</h2>'
            elif marker in ('ip','ipi','ipq','ipr', 'im','imi','imq', 'iq1','iq2','iq3', 'iex', ):
                for lx in ('4','3','2','1'): # Close any open lists
                    if listOpen and lx in listOpen and listOpen[lx]: thisHTML += '</p>'; del listOpen[lx]
                if pOpen:
                    logger.warning( f"_toBibleDoorJSONCHTML: didn't expect {marker} field with paragraph still open at {BBB} {C}:{V}" )
                    thisHTML += '</p>'; pOpen = False
                    if BibleOrgSysGlobals.debugFlag: thisHTML += '\n'
                if not sOpen:
                    thisHTML += '<section class="introSection">'
                    sOpen = sJustOpened = True
                    sectionBCV = (BBB,C,V)
                #if not text and not extras: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"{marker} at {BBB} {C}:{V} has nothing!" );assert False, "We want to stop here"
                if text or extras:
                    thisHTML += f'<p class="{ipHTMLClassDict[marker]}">{formatHTMLVerseText( BBB, C, V, text, extras, BDGlobals )}</p>'
            elif marker == 'iot':
                if pOpen:
                    logger.warning( f"_toBibleDoorJSONCHTML: didn't expect {marker} field with paragraph still open at {BBB} {C}:{V}" )
                    thisHTML += '</p>'; pOpen = False
                    if BibleOrgSysGlobals.debugFlag: thisHTML += '\n'
                if not sOpen:
                    thisHTML += '<section class="introSection">'
                    sOpen = sJustOpened = True
                    sectionBCV = (BBB,C,V)
                thisHTML += f'<h3 class="outlineTitle">{formatHTMLVerseText( BBB, C, V, text, extras, BDGlobals ) if text or extras else ""}</h3>'
            elif marker in ('io1','io2','io3','io4',):
                if pOpen:
                    logger.warning( f"_toBibleDoorJSONCHTML: didn't expect {marker} field with paragraph still open at {BBB} {C}:{V}" )
                    thisHTML += '</p>'; pOpen = False
                    if BibleOrgSysGlobals.debugFlag: thisHTML += '\n'
                if not sOpen:
                    thisHTML += '<section class="introSection">'
                    sOpen = sJustOpened = True
                    sectionBCV = (BBB,C,V)
                if text or extras:
                    thisHTML += f'<p class="introductionOutlineEntry{marker[2]}">{formatHTMLVerseText( BBB, C, V, text, extras, BDGlobals )}</p>'
            elif marker == 'ib':
                if BibleObject.doExtraChecking: assert not text and not extras
                thisHTML += '<p class="introductionBlankParagraph"></p>'
            elif marker == 'periph':
                if pOpen:
                    if BibleObject.doExtraChecking: assert sOpen
                    thisHTML += '</p>'; pOpen = False
                    if BibleOrgSysGlobals.debugFlag: thisHTML += '\n'
                if BibleOrgSysGlobals.debugFlag:
                    assert BBB in ('FRT','INT','BAK','OTH',)
                    assert text and not extras
                thisHTML += f'<p class="peripheralContent">{showAngleBrackets( hideAngleBrackets( text ) )}</p>'
            elif marker in ('mte1','mte2', 'imte1','imte2',):
                if pOpen:
                    if BibleObject.doExtraChecking: assert sOpen
                    thisHTML += '</p>'; pOpen = False
                    if BibleOrgSysGlobals.debugFlag: thisHTML += '\n'
                if BibleObject.doExtraChecking: assert sOpen
                thisHTML += f'<h1 class="endTitle{marker[3]}">{formatHTMLVerseText( BBB, C, V, text, extras, BDGlobals ) if text or extras else ""}</h1>'

            # Now markers in the main text
            elif marker == 'c':
                if vOpen: lastHTML += '</span>'; vOpen = False
                #if extras: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "have extras at c at",BBB,C); assert False, "We want to stop here"
                C, V = text, '0'
                chapterLabel = None
                if not haveAnySectionHeadings: # Treat each chapter as a new section
                    if pOpen: lastHTML += '</p>'; pOpen = False
                    if sOpen: lastHTML += '</section>'; sOpen = False
                    if lastHTML or sectionHTML:
                        sectionHTML += lastHTML
                        lastHTML = ''
                        handleBDSection( sectionBCV, sectionHTML, chtmlFile )
                        sectionHTML = ''
                        #indexEntry = sectionBCV[0],sectionBCV[1],sectionBCV[2],lastC,lastV,compressedFileOffset,bytesWritten
                        #currentCompressedIndex.append( indexEntry )
                        #compressedFileOffset += bytesWritten
                    thisHTML += '<section class="chapterSection">'
                    sOpen = sJustOpened = True
                    sectionBCV = (BBB,C,V)
                elif C=='1': # Must be the end of the introduction — so close that section
                    if pOpen: lastHTML += '</p>'; pOpen = False
                    if sOpen: lastHTML += '</section>'; sOpen = False
                # What should we put in here — we don't need/want to display it, but it's a place to jump to
                # NOTE: If we include the next line, it usually goes at the end of a section where it's no use
                if overallChapterLabel is not None: # a general chapter label for this book
                    thisHTML += f'<p class="chapterLabel" id="CT{C}">{overallChapterLabel} {C}</p>'
                else: # must be an ordinary chapter number
                    thisHTML += f'<span class="chapterStart" id="CT{C}"></span>'
            elif marker == 'cp': # ignore this for now
                ignoredMarkers.add( marker )
            elif marker == 'cl': # a specific chapter label for this chapter
                chapterLabel = formatHTMLVerseText( BBB, C, V, text, extras, BDGlobals ) if text or extras else ''
                thisHTML += f'<p class="chapterLabel" id="CS{C}">{chapterLabel}</p>'
            elif marker == 'c~': # Anything after the chapter number, e.g., \\ca 4\\ca* (written after the chapter number below)
                if text or extras: gotChapterText = formatHTMLVerseText( BBB, C, V, text, extras, BDGlobals )
            elif marker == 'c#':
                #if extras: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "have extras at c# at",BBB,C); assert False, "We want to stop here"
                if chapterLabel is None and overallChapterLabel is None: # must be an ordinary chapter number
                    thisHTML += f'<span class="chapterNumber" id="CS{C}">{text}</span>'
                    #thisHTML += f'<span class="chapterNumber">{text}</span>'
                    thisHTML += '<span class="chapterNumberPostspace">&nbsp;</span>'
                if gotChapterText:
                    thisHTML += f'<span class="chapterText">{gotChapterText} </span>'
                    gotChapterText = None
            elif marker == 'vp#': # This precedes a v field and has the verse number to be printed
                gotVP = text # Just remember it for now
            elif marker == 'v':
                if vOpen: lastHTML += '</span>'; vOpen = False
                V = text
                if gotVP: # this is a replacement verse number for publishing
                    text = gotVP
                    gotVP = None
                if sJustOpened: sectionBCV = (BBB,C,V)
                thisHTML += f'<span class="verse" id="C{C}V{V}">'
                vOpen = True
                if V == '1': # Different treatment for verse 1
                    if not sectionBCV:
                        sectionBCV = (BBB,C,V) # Normally a section heading would have caused sectionBCV to be set
                    thisHTML += '<span class="verseOnePrespace"> </span>'
                    thisHTML += f'<span class="verseOneNumber">{text}</span>'
                    thisHTML += '<span class="verseOnePostspace">&nbsp;</span>'
                else: # not verse one
                    thisHTML += '<span class="verseNumberPrespace"> </span>'
                    thisHTML += f'<span class="verseNumber">{text}</span>'
                    thisHTML += '<span class="verseNumberPostspace">&nbsp;</span>'
                sJustOpened = majorHeadingPending = False
                lastC, lastV = C, V

            elif marker in ('ms1','ms2','ms3',):
                if vOpen: lastHTML += '</span>'; vOpen = False
                if pOpen: lastHTML += '</p>'; pOpen = False
                if sOpen: lastHTML += '</section>'; sOpen = False
                if lastHTML or sectionHTML:
                    sectionHTML += lastHTML
                    lastHTML = ''
                    handleBDSection( sectionBCV, sectionHTML, chtmlFile )
                    sectionHTML = ''
                    #indexEntry = sectionBCV[0],sectionBCV[1],sectionBCV[2],lastC,lastV,compressedFileOffset,bytesWritten
                    #currentCompressedIndex.append( indexEntry )
                    #compressedFileOffset += bytesWritten
                thisHTML += f'<h2 class="majorSectionHeading{marker[2]}">{formatHTMLVerseText( BBB, C, V, text, extras, BDGlobals ) if text or extras else ""}</h2>'
                sectionBCV = (BBB,C,V)
                majorHeadingPending = True
            elif marker in ('s1','s2','s3','s4'):
                if BibleObject.doExtraChecking: assert haveAnySectionHeadings
                if vOpen: lastHTML += '</span>'; vOpen = False
                if marker == 's1':
                    if pOpen: lastHTML += '</p>'; pOpen = False
                    if sOpen: lastHTML += '</section>'; sOpen = False
                    if (lastHTML or sectionHTML) and not majorHeadingPending: # Keep any major heading with this section
                        sectionHTML += lastHTML
                        lastHTML = ''
                        handleBDSection( sectionBCV, sectionHTML, chtmlFile )
                        sectionHTML = ''
                        #indexEntry = sectionBCV[0],sectionBCV[1],sectionBCV[2],lastC,lastV,compressedFileOffset,bytesWritten
                        #currentCompressedIndex.append( indexEntry )
                        #compressedFileOffset += bytesWritten
                    thisHTML += '<section class="regularSection">'
                    sOpen = sJustOpened = True
                    if not majorHeadingPending: sectionBCV = (BBB,C,V)
                    majorHeadingPending = False
                if text or extras:
                    thisHTML += f'<h3 class="sectionHeading{marker[1]}">{formatHTMLVerseText( BBB, C, V, text, extras, BDGlobals )}</h3>'
                    if BibleOrgSysGlobals.debugFlag: thisHTML += '\n'
            elif marker in ('r', 'sr', 'mr',):
                if BibleObject.doExtraChecking: assert not vOpen
                if vOpen: lastHTML += '</span>'; vOpen = False
                if pOpen: lastHTML += '</p>'; pOpen = False
                if marker == 'mr' and majorHeadingPending: pass # It goes with the major heading (before the section opens)
                elif not sOpen:
                    logger.warning( f"_toBibleDoorJSONCHTML: Have {marker} section reference {text} outside a section in {BBB} {C}:{V}" )
                    thisHTML += '<section class="regularSection">'
                    sOpen = sJustOpened = True
                    sectionBCV = (BBB,C,V)
                if marker == 'r': rClass = 'sectionCrossReference'
                elif marker == 'sr': rClass = 'sectionReferenceRange'
                elif marker == 'mr': rClass = 'majorSectionReferenceRange'
                thisHTML += f'<p class="{rClass}">{showAngleBrackets( hideAngleBrackets( text ) )}</p>'
            elif marker == 'd': # descriptive title or Hebrew subtitle
                if text or extras:
                    thisHTML = f'<p class="descriptiveTitle">{formatHTMLVerseText( BBB, C, V, text, extras, BDGlobals )}</p>'
            elif marker == 'qa': # acrostic heading, e.g., in PSA 119
                if text or extras:
                    thisHTML = f'<p class="acrosticHeading">{formatHTMLVerseText( BBB, C, V, text, extras, BDGlobals )}</p>'
            elif marker == 'cd': # chapter description
                if text or extras:
                    thisHTML += f'<p class="chapterDescription">{formatHTMLVerseText( BBB, C, V, text, extras, BDGlobals )}</p>'
            elif marker == 'sp': # speaker
                if text or extras:
                    thisHTML = f'<p class="speaker">{formatHTMLVerseText( BBB, C, V, text, extras, BDGlobals )}</p>'

            elif marker in ('p','po','m','pmo','pm','pmc','pmr','pi1','pi2','pi3','mi1','mi2','mi3','cls','pc','pr','ph1','ph2','ph3','lit',) \
            or marker in ('q1','q2','q3','q4','qr','qc','qd','qm1','qm2','qm3',):
                for lx in ('4','3','2','1'): # Close any open lists
                    if listOpen and lx in listOpen and listOpen[lx]: thisHTML += '</p>'; del listOpen[lx]
                if vOpen: lastHTML += '</span>'; vOpen = False
                if tableOpen: lastHTML += '</table>'; tableOpen = False
                if pOpen:
                    if BibleObject.doExtraChecking: assert sOpen
                    thisHTML += '</p>'; pOpen = False
                    if BibleOrgSysGlobals.debugFlag: thisHTML += '\n'
                elif not sOpen:
                    if lastHTML or sectionHTML:
                        sectionHTML += lastHTML
                        lastHTML = ''
                        handleBDSection( sectionBCV, sectionHTML, chtmlFile )
                        sectionHTML = ''
                        #indexEntry = sectionBCV[0],sectionBCV[1],sectionBCV[2],lastC,lastV,compressedFileOffset,bytesWritten
                        #currentCompressedIndex.append( indexEntry )
                        #compressedFileOffset += bytesWritten
                        sectionBCV = (BBB,C,V)
                    thisHTML += '<section class="regularSection">'
                    sOpen = sJustOpened = True
                    sectionBCV = (BBB,C,V)
                if BibleObject.doExtraChecking: assert not text
                thisHTML += f'<p class="{pqHTMLClassDict[marker]}">'
                pOpen = True
            elif marker in ('v~','XXXp~',):
                #if BibleOrgSysGlobals.debugFlag and marker=='v~': assert vOpen
                if '\\t' in text: text, extras = replaceTableCellMarkers( text, extras, ' ', startsRow=False ) # e.g., if a verse starts inside a table row
                if text or extras:
                    if not vOpen:
                        thisHTML += f'<span class="verse" id="C{C}V{V}b">'; vOpen = True
                    thisHTML += f'<span class="verseText">{formatHTMLVerseText( BBB, C, V, text, extras, BDGlobals )}</span>'
                sJustOpened = False
            elif marker in ('li1','li2','li3','li4','ili1','ili2'):
                if marker.startswith('li'): level, pClass, iClass = marker[2], 'list'+marker[2], 'listItem'+marker[2]
                else: level, pClass, iClass = marker[3], 'introductionList'+marker[3], 'introductionListItem'+marker[3]
                if listOpen and level not in listOpen:
                    for lx in ('4','3','2','1'): # Close the last open list
                        if lx!=level and lx in listOpen and listOpen[lx]:
                            thisHTML += '</p>'
                            del listOpen[lx]; break
                if not listOpen or level not in listOpen or not listOpen[level]:
                    thisHTML += f'<p class="{pClass}">'; listOpen[level] = True
                if marker.startswith('li'):
                    if BibleObject.doExtraChecking: assert not text
                    thisHTML += f'<span class="{iClass}">'
                elif text: thisHTML += f'<span class="{iClass}">{formatHTMLVerseText( BBB, C, V, text, extras, BDGlobals )}</span>'
                sJustOpened = False
            elif marker == 'tr':
                if vOpen: lastHTML += '</span>'; vOpen = False
                if pOpen:
                    if BibleObject.doExtraChecking: assert sOpen
                    thisHTML += '</p>'; pOpen = False
                    if BibleOrgSysGlobals.debugFlag: thisHTML += '\n'
                if not tableOpen:
                    thisHTML += '<table>'; tableOpen = True
                # e.g., '\th1 Me kabuhalan \th2 Me pangulu \tc3 Kasuluhan' '\tc1 Huda \tc2 Naasun \tc3 74,600'
                # The cell markers keep their length (so the extras still fit) but lose their backslash while the text is formatted
                rowHTML = formatHTMLVerseText( BBB, C, V,
                                HTML_TABLE_CELL_RE.sub( lambda match: '\x1e'+match.group(0)[1:], text ), extras, BDGlobals )
                cellBits = HTML_TABLE_CELL_PLACEHOLDER_RE.split( rowHTML ) # Gives leading text, then (h/c, alignment, cell text) for each cell
                thisHTML += '<tr>'
                for cellIndex in range( 1, len(cellBits), 3 ):
                    cellType, cellAlignment, cellText = 'th' if cellBits[cellIndex]=='h' else 'td', cellBits[cellIndex+1], cellBits[cellIndex+2].strip()
                    cellClass = ' class="tableCellRight"' if cellAlignment=='r' else ' class="tableCellCentre"' if cellAlignment=='c' else ''
                    thisHTML += f'<{cellType}{cellClass}>{cellText}</{cellType}>'
                thisHTML += '</tr>'
            elif marker == 'b':
                if vOpen: lastHTML += '</span>'; vOpen = False
                if tableOpen: lastHTML += '</table>'; tableOpen = False
                if pOpen:
                    if BibleObject.doExtraChecking: assert sOpen
                    thisHTML += '</p>'; pOpen = False
                    if BibleOrgSysGlobals.debugFlag: thisHTML += '\n'
                if BibleObject.doExtraChecking: assert not text and not extras
                thisHTML += '<p class="blankParagraph"></p>'

            elif marker in ('nb','cl',): # These are the markers that we can safely ignore for this export
                if BibleObject.doExtraChecking and marker=='nb':
                    assert not text and not extras
            else:
                if text:
                    logger.critical( f"_toBibleDoorJSONCHTML: {BibleObject.abbreviation} lost text in '{marker}' field in {BBB} {C}:{V} '{text}'" )
                    if BibleOrgSysGlobals.debugFlag and DEBUGGING_THIS_MODULE: assert False, "We want to stop here"
                if extras:
                    logger.critical( f"_toBibleDoorJSONCHTML: {BibleObject.abbreviation} lost extras in {marker} field in {BBB} {C}:{V}" )
                    if BibleOrgSysGlobals.debugFlag and DEBUGGING_THIS_MODULE: assert False, "We want to stop here"
                unhandledMarkers.add( marker )
            if extras and marker not in ('v~','XXXp~','s1','s2','s3','s4','ms1','ms2','ms3','d','qa','sp','cl','cd','c~','tr', 'ip','ipi','ipq','ipr', 'im','imi','imq', 'iq1','iq2','iq3', 'iex',):
                logger.critical( f"_toBibleDoorJSONCHTML: extras not handled for {marker} at {BBB} {C}:{V}" )
                if BibleOrgSysGlobals.debugFlag and DEBUGGING_THIS_MODULE: assert False, "We want to stop here"

            sectionHTML += lastHTML
            lastMarker, lastHTML = marker, thisHTML

        for lx in ('4','3','2','1'): # Close any open lists
            if listOpen and lx in listOpen and listOpen[lx]: lastHTML += '</p>'; del listOpen[lx]
        if vOpen: lastHTML += '</span>'
        if pOpen: lastHTML += '</p>'
        if sOpen: lastHTML += '</section>'
        sectionHTML += lastHTML
        if sectionHTML:
            handleBDSection( sectionBCV, sectionHTML, chtmlFile )
            #indexEntry = sectionBCV[0],sectionBCV[1],sectionBCV[2],lastC,lastV,compressedFileOffset,bytesWritten
            #currentCompressedIndex.append( indexEntry )

        chtmlFile.close()
        checksums[destinationCHTMLFilenameTemplate.format( BBB )] = BDHash.hexdigest()

        # Write the zipped version
        completeHTMLString = ''
        for sectionHTML in HTMLSections:
            completeHTMLString += sectionHTML
        filename = destinationZippedHTMLFilenameTemplate.format( BBB )
        filepath = destinationZippedHTMLFilepathTemplate.format( BBB )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, f"  Zipping {filename} HTML file…" )
        zf = zipfile.ZipFile( filepath, 'w', compression=zipfile.ZIP_DEFLATED )
        zf.writestr( filename, completeHTMLString )
        zf.close()

        return numBDSections
        #if BibleOrgSysGlobals.verbosityLevel > 2 or BibleOrgSysGlobals.debugFlag:
            #for key,count in usageCount.items():
                #if count == 0: logger.error( f"Compression code {key} is unused" )
                #elif count < 20: logger.warning( f"Compression code {key} is rarely used" )
                #elif count < 100: logger.warning( f"Compression code {key} is under-used" )

            #if bytesRaw and BibleOrgSysGlobals.verbosityLevel > 2:
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  {BBB} compression ratio: {round( bytesCompressed / bytesRaw, 3 )}" )
                #if BibleOrgSysGlobals.verbosityLevel > 2:
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"    {BBB} raw bytes: {bytesRaw}" )
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"    {BBB} compressed bytes: {bytesCompressed}" )
        #if BibleOrgSysGlobals.debugFlag: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Finished", BBB ); assert False, "We want to stop here"
    # end of createBibleDoorCHTMLFiles.writeBDBookAsHTML


    # Start of main code for _toBibleDoorJSONCHTML
    if 'discoveryResults' not in BibleObject.__dict__: BibleObject.discover()
    haveAnySectionHeadings = BibleObject.discoveryResults['ALL']['haveSectionHeadings'] > 0
    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, haveAnySectionHeadings, BBB ) #, BibleObject.discoveryResults[BBB] )
    writeBDHeader()

    # Write the books
    uncompressedHTMLIndex, compressedHTMLIndex = [], []
    numSectionsDict = {}
    for BBB,bookObject in BibleObject.books.items():
        internalBibleBookData = bookObject._processedLines
        writeBDBookAsJSON( BBB, internalBibleBookData )
        numSections = writeBDBookAsHTML( BBB, withPublishedVerseNumbers( internalBibleBookData ), uncompressedHTMLIndex, compressedHTMLIndex )
        numSectionsDict[BBB] = numSections

    writeBDBookNames()

    if uncompressedHTMLIndex: # Sort the main uncompressed index and write it
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "  Fixing and writing main uncompressed index…" )

        def toInt( CVstring ) -> int:
            try: return int( CVstring )
            except ValueError:
                #if BibleObject.doExtraChecking: assert CVstring
                newCV = '0'
                for char in CVstring:
                    if char.isdigit(): newCV += char
                    else: break
                return int( newCV )
        # end of toInt

        newHTMLIndex = []
        for B,C1,V1,C2,V2,fO,rL in uncompressedHTMLIndex: # Convert strings to integers for the JSON index
            intC1, intC2 = toInt( C1 ), toInt( C2 )
            intV1, intV2 = toInt( V1 ), toInt( V2 )
            newHTMLIndex.append( (B,intC1,intV1,intC2,intV2,fO,rL) )
        #compressedHTMLIndex = sorted(compressedHTMLIndex)
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"    _toBibleDoorJSONCHTML: {len(newHTMLIndex)} index entries created." )
        #filepath = os.path.join( outputFolderpath, 'BDHeader.json' )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, "    _toBibleDoorJSONCHTML: " +  f"Exporting uncompressed index to {uncompressedIndexFilepath}…" )
        outputBytes = json.dumps( newHTMLIndex, ensure_ascii=False, indent=jsonIndent ).encode( 'utf-8' )
        with open( uncompressedIndexFilepath, 'wb' ) as jsonFile:
            jsonFile.write( outputBytes )
        checksums[uncompressedIndexFilename] = hashlib.md5(outputBytes).hexdigest()

    if compressedHTMLIndex: # Sort the main uncompressed index and write it
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "  Fixing and writing main compressed index…" )

        def toInt( CVstring ) -> int:
            try: return int( CVstring )
            except ValueError:
                #if BibleObject.doExtraChecking: assert CVstring
                newCV = '0'
                for char in CVstring:
                    if char.isdigit(): newCV += char
                    else: break
                return int( newCV )
        # end of toInt

        newHTMLIndex = []
        for B,C1,V1,C2,V2,fO,rL in compressedHTMLIndex: # Convert strings to integers for the JSON index
            intC1, intC2 = toInt( C1 ), toInt( C2 )
            intV1, intV2 = toInt( V1 ), toInt( V2 )
            newHTMLIndex.append( (B,intC1,intV1,intC2,intV2,fO,rL) )
        #compressedHTMLIndex = sorted(compressedHTMLIndex)
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"    _toBibleDoorJSONCHTML: {len(newHTMLIndex)} index entries created." )
        #filepath = os.path.join( outputFolderpath, 'BDHeader.json' )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, "    _toBibleDoorJSONCHTML: " +  f"Exporting compressed index to {compressedIndexFilepath}…" )
        outputBytes = json.dumps( newHTMLIndex, ensure_ascii=False, indent=jsonIndent ).encode( 'utf-8' )
        with open( compressedIndexFilepath, 'wb' ) as jsonFile:
            jsonFile.write( outputBytes )
        checksums[compressedIndexFilename] = hashlib.md5(outputBytes).hexdigest()
        writeCompressions()

    writeChecksums()

    if ignoredMarkers:
        logger.info( f"_toBibleDoorJSONCHTML: Ignored markers were {ignoredMarkers}" )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, "  " + f"WARNING: Ignored _toBibleDoorJSONCHTML markers were {ignoredMarkers}" )
    if unhandledMarkers:
        logger.warning( f"_toBibleDoorJSONCHTML: Unhandled markers were {unhandledMarkers}" )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "  " + f"WARNING: Unhandled _toBibleDoorJSONCHTML markers were {unhandledMarkers}" )

    # Display compression info
    if BibleOrgSysGlobals.verbosityLevel > 2 or BibleOrgSysGlobals.debugFlag:
        for key,count in usageCount.items():
            if count == 0: logger.error( f"Compression code {key} is unused" )
            elif count < 20: logger.warning( f"Compression code {key} is rarely used" )
            elif count < 100: logger.warning( f"Compression code {key} is under-used" )
        if bytesRaw and BibleOrgSysGlobals.verbosityLevel > 2:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  Compression ratio: {round( bytesCompressed / bytesRaw, 3 )}" )
            vPrint( 'Info', DEBUGGING_THIS_MODULE, f"    Raw bytes: {bytesRaw:,}" )
            vPrint( 'Info', DEBUGGING_THIS_MODULE, f"    Compressed bytes: {bytesCompressed:,}" )
# end of BibleDoorBible.createBibleDoorCHTMLFiles


def createBibleDoorBible( BibleObject, outputFolderpath:Path ) -> bool:
    """
    Write both sets of files for the BibleDoor (Android) app.

    Called by BibleWriter.toBibleDoor (which does the set-up).
    """
    createBibleDoorCHTMLFiles( BibleObject, outputFolderpath ) # Do the older JSON and compressed HTML outputs (used by the MS-Bible app)
    createBibleDoorTextFiles( BibleObject, outputFolderpath ) # Do our newer customised text outputs (used by the BibleDoor app)

    if BibleOrgSysGlobals.maxProcesses > 1:
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "  BibleWriter.toBibleDoor finished successfully." )
    return True
# end of BibleDoorBible.createBibleDoorBible
