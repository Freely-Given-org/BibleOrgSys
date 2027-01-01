# SPDX-FileCopyrightText: © 2026 Robert Hunt <Freely.Given.org+BOS@gmail.com>
# SPDX-License-Identifier: MPL-2.0
"""
Supply the native text for each verse of a fixed export versification.

Some export formats (e.g., theWord, MySword, e-Sword, MyBible) have one slot per verse
    of a fixed versification (usually the KJV) and can't record any other.
If the Bible has a resolved versification declaration (see Documentation/BibleVersification.md),
    the BOS versification mappings are used to put each native verse into its
    corresponding slot, e.g., Hebrew Malachi 3:19 into KJV Malachi 4:1.
Native verse numbers are left in the entries, so the exporters still show them (in parentheses)
    where they differ from the slot.

Nothing is guessed: if the Bible has no resolved declaration (or it's the same as the export),
    or a book can't be mapped at all (e.g., KJV has no Apocrypha mappings),
    the verses are used with their native numbers, just as before.
Native verses that have no slot are put into the slot with the same number if that slot
    couldn't be mapped either and is still empty (e.g., English Nehemiah 7:68 which has no Hebrew counterpart),
    otherwise they're appended to the slot of the native verse before them, so no text is lost.

If a verse has a section heading in the middle of it (e.g., Song of Songs 1:4),
    the heading and the rest of the verse are kept with that verse (where our index puts them with the next one).

Psalm titles (\\d) that the mappings don't handle (e.g., KJV titles have no verse number)
    are put just before the first verse of the psalm.

If the native numbers are used and there's lettered verses (e.g., 1a and 1b, or 35 then 35a) that no whole number gets to,
    they're included with the numbered verse beside them, so no text is lost.

CHANGELOG:
    2027-01-02 Keep any table rows, and list headers and footers, at the end of a verse with that verse
    2027-01-01 Don't join verses that have the same numbers in both systems (e.g., the greetings in 2 Corinthians 13:12-13)
    2026-12-31 Don't lose lettered verses (e.g., 1b or 35a) when native numbers are used
    2026-12-29 Don't lose psalm titles that the versification mappings don't handle
    2026-12-27 Any headings just before a chapter number go with the first verse of that chapter
    2026-12-26 Keep all of a verse together if it has a section heading in the middle
    2026-12-20 First version (for theWord, MySword, e-Sword, and MyBible)
"""
from __future__ import annotations
import logging
import re

from BibleOrgSys.Internals.ExportHelpers import getVerseEndIndexes, splitOffPreviousVerse
from BibleOrgSys.Reference.BibleVersificationMappings import VersificationMappingError, get_default_mapping_engine
from BibleOrgSys.Reference.BookCode import BookCode
from BibleOrgSys.BibleOrgSysGlobals import vPrint


LAST_MODIFIED_DATE = '2027-01-02' # by Claude for RJH
SHORT_PROGRAM_NAME = "ExportVersificationMapper"
PROGRAM_NAME = "BOS export versification mapper"
PROGRAM_VERSION = '0.07'
PROGRAM_NAME_VERSION = f'{SHORT_PROGRAM_NAME} v{PROGRAM_VERSION}'

DEBUGGING_THIS_MODULE = False


MAJOR_HEADING_MARKERS = ('ms1','ms2','ms3','ms4','mr')
HEADING_MARKERS = (*MAJOR_HEADING_MARKERS, 's1','s2','s3','s4','r','sr')

def splitTrailingHeadings( verseData:list ) -> tuple[list,list]:
    """
    Our index puts a major heading (that's followed by another heading) at the end of the previous verse,
        so return the verse entries without any final major headings, plus the headings that belong to the next verse.

    Our index also puts any headings that come just before a chapter number (e.g., OEB Jonah 2) at the end of the previous verse.
        These follow a v= entry (because they belong to the next verse), unlike headings at the end of a book.
    """
    count = len( verseData )
    for index in range( count-1, -1, -1 ):
        marker = verseData[index].getMarker()
        if marker == 'v=': # Only headings (and end markers) come after this
            heldHeadings = [entry for entry in verseData[index+1:] if entry.getMarker() in HEADING_MARKERS]
            if heldHeadings:
                endMarkers = [entry for entry in verseData[index+1:] if entry.getMarker() not in HEADING_MARKERS]
                verseEntries, majorHeadings = splitTrailingHeadings( verseData[:index] )
                return verseEntries + endMarkers, majorHeadings + heldHeadings
            break
        if marker not in HEADING_MARKERS and '¬' not in marker: break
    while count and verseData[count-1].getMarker() in MAJOR_HEADING_MARKERS: count -= 1
    return list( verseData[:count] ), list( verseData[count:] )
# end of splitTrailingHeadings


class ExportVersificationMapper:
    """
    Finds the native verse data for each (C,V) of a fixed export versification.

    Usage:
        mapper = ExportVersificationMapper( BibleObject, 'KJV', 'toTheWord' )
        getVerseData = mapper.getBookVerseDataFunction( BBB, verseList ) # verseList from BOS.getNumVersesList( BBB )
        verseData = getVerseData( C, V ) # list of entries or None
    """
    def __init__( self, BibleObject, targetSystemName:str, exporterName:str ) -> None:
        self.BibleObject, self.targetSystemName, self.exporterName = BibleObject, targetSystemName, exporterName
        self.sourceSystemName = None
        self.active = False
        self.remappedBooks:list[BookCode] = []
        self.unmappedBooks:list[BookCode] = [] # Books that the mapping data couldn't handle (so native numbers were used)
        self.movedVerseCount = self.appendedVerseCount = 0
        try: declaration = BibleObject.getVersificationDeclaration()
        except AttributeError: return # Not a BOS Bible with versification support
        if declaration['status'] != 'declared' or not declaration['system']: return # Nothing to go on, so don't guess
        self.sourceSystemName = declaration['system']
        if self.sourceSystemName == targetSystemName: return # Native numbers are already right
        if targetSystemName not in get_default_mapping_engine().get_system_names():
            logging.error( f"{exporterName}: Unknown export versification {targetSystemName!r} so using native verse numbers" )
            return
        self.active = True
    # end of ExportVersificationMapper.__init__


    def getBookVerseDataFunction( self, BBB:BookCode, targetVerseList:list[int], includeChapterHeadings:bool=False ):
        """
        Returns a function getVerseData( C:int, V:int ) -> list of entries or None
            for the given book of the export versification (with targetVerseList from BOS.getNumVersesList).

        Chapter-zero and verse-zero (e.g., KJV Psalm titles) slots aren't returned:
            any text that maps there is put at the start of verse one.

        If includeChapterHeadings is set, major headings (and their ranges) and table rows
            that come between a chapter number and its first verse are put at the start of verse one.
        """
        bookObject = self.BibleObject.books.get( BBB )
        verseContinuations = ({},set()) if bookObject is None else self._getVerseContinuations( BBB, bookObject )

        letteredNeighbours = {} if bookObject is None else self._getLetteredNeighbours( BBB, bookObject )

        def getVerseEntries( C:str, Vlabel:str ) -> list|None:
            try: entries = list( bookObject.getContextVerseData( (BBB,C,Vlabel,) )[0] )
            except KeyError: return None
            return self._keepVerseTogether( C, entries, verseContinuations )
        # end of getVerseEntries

        def getNativeVerseData( C:int, V:int|str ):
            """ V can also be an actual native verse label, e.g., '35a', but then we return only that verse. """
            if bookObject is None: return None
            if (entries := getVerseEntries( str(C), str(V) )) is None: return None
            firstLabel = str(V)
            if isinstance( V, int ) and (str(C),V) in letteredNeighbours:
                before, after = letteredNeighbours[(str(C),V)]
                entries = [entry for label in before for entry in getVerseEntries( str(C), label ) or []] \
                        + entries \
                        + [entry for label in after for entry in getVerseEntries( str(C), label ) or []]
            if isinstance( V, int ): # Allow for the first verse being something like 1-2 or 1a
                firstLabel = next( ((entry.getCleanText() or '').strip() for entry in entries if entry.getMarker()=='v'), firstLabel )
                if self._getVerseNumbers( firstLabel )[:1] != [V]: firstLabel = str(V)
            if includeChapterHeadings and self._isFirstVerse( bookObject, str(C), firstLabel ):
                return self._getChapterHeadings( BBB, bookObject, str(C) ) + entries
            return entries
        # end of getNativeVerseData

        if not self.active or bookObject is None: return getNativeVerseData
        plan = self._makeBookPlan( BBB, bookObject, targetVerseList, verseContinuations, includeChapterHeadings )
        if plan is None:
            self.unmappedBooks.append( BBB )
            return getNativeVerseData
        self.remappedBooks.append( BBB )
        return lambda C, V: plan.get( (int(C),int(V)) )
    # end of ExportVersificationMapper.getBookVerseDataFunction


    @staticmethod
    def _getVerseNumbers( Vlabel:str ) -> list[int]:
        """ Returns the first and last verse numbers from a verse label, e.g., '7-8a' gives [7,8] """
        return [int(digits) for digits in re.findall( r'\d+', Vlabel )]

    def _getLetteredNeighbours( self, BBB:BookCode, bookObject ) -> dict[tuple[str,int],tuple[list[str],list[str]]]:
        """
        Finds the native verses that can't be found by looking up any whole verse number, e.g., 35a if there's also a 35,
                or 1b if there's also a 1a (because looking up 1 gives 1a).

        Returns a dict of (C,V) -> (labels of any that come before that verse, labels of any that come after it).
        """
        neighbours:dict[tuple[str,int],tuple[list[str],list[str]]] = {}
        if all( V.isdigit() for _C,V in bookObject._CVIndex ): return neighbours # This is the usual case
        nativeKeys = [key for key,_entry in sorted( bookObject._CVIndex.items(), key=lambda item:item[1].getEntryIndex() )]
        keyIndexes = { key:index for index,key in enumerate( nativeKeys ) }

        def findLabel( C:str, V:int ) -> str|None:
            """ Which native verse do we get if we look up this number? """
            if (C,str(V)) in keyIndexes: return str(V)
            try: entries = bookObject.getContextVerseData( (BBB,C,str(V),) )[0]
            except KeyError: return None
            return next( (label for entry in entries if entry.getMarker()=='v' and (C,label:=(entry.getCleanText() or '').strip()) in keyIndexes), None )
        # end of findLabel

        for C,Vlabel in nativeKeys:
            if not C.isdigit() or C=='0' or Vlabel.isdigit(): continue
            numbers = self._getVerseNumbers( Vlabel )
            if not numbers or numbers[0] < 1: continue
            foundLabels = [findLabel( C, V ) for V in range( numbers[0], max( numbers[-1], numbers[0] )+1 )]
            if Vlabel in foundLabels: continue
            foundIndex, V = next( ((ix,numbers[0]+ix) for ix,label in enumerate( foundLabels ) if label), (None,None) )
            if foundIndex is None:
                logging.error( f"{self.exporterName}: {BBB} {C}:{Vlabel} can't be put with any numbered verse" )
                continue
            foundLabel = foundLabels[foundIndex]
            before, after = neighbours.setdefault( (C,(self._getVerseNumbers( foundLabel ) or [V])[0]), ([],[]) )
            (before if keyIndexes[(C,Vlabel)] < keyIndexes[(C,foundLabel)] else after).append( Vlabel )
        return neighbours
    # end of ExportVersificationMapper._getLetteredNeighbours

    @staticmethod
    def _isFirstVerse( bookObject, C:str, Vlabel:str ) -> bool:
        """ Is this the first verse that we have in the (native) chapter? """
        return Vlabel == next( (V for thisC,V in bookObject._CVIndex if thisC==C and V!='0'), None )

    @staticmethod
    def _getChapterHeadings( BBB:BookCode, bookObject, C:str ) -> list:
        """ Returns any major headings, ranges, and table rows between the (native) chapter number and the first verse. """
        try: entries = bookObject.getContextVerseData( (BBB,C,'0',) )[0]
        except KeyError: return []
        return [entry for entry in entries if entry.getMarker() in (*MAJOR_HEADING_MARKERS,'tr') and entry.getCleanText()]


    @staticmethod
    def _getPsalmTitles( BBB:BookCode, bookObject, C:str, firstVlabel:str ) -> list:
        """ Returns any title entries before the first verse of the (native) chapter. (Our index can have them in verse zero or verse one.) """
        titles = []
        for V in ('0',firstVlabel):
            try: entries = bookObject.getContextVerseData( (BBB,C,V,) )[0]
            except KeyError: continue
            for entry in entries:
                if entry.getMarker() == 'v': break
                if entry.getMarker() == 'd' and entry.getCleanText(): titles.append( entry )
        return titles
    # end of ExportVersificationMapper._getPsalmTitles

    @staticmethod
    def _insertPsalmTitles( entries:list, titles:list, Vlabel:str ) -> None:
        """ Put the title entries into the (target) verse entries, after any headings but before the paragraph with the given (native) verse. """
        index = next( (n for n,entry in enumerate( entries ) if entry.getMarker()=='v' and (entry.getCleanText() or '').strip()==Vlabel), 0 )
        while index:
            marker = entries[index-1].getMarker()
            if marker in HEADING_MARKERS or marker in ('v','v~','v=','c','c#','d') or '¬' in marker: break
            index -= 1
        entries[index:index] = titles
    # end of ExportVersificationMapper._insertPsalmTitles


    @staticmethod
    def _getVerseContinuations( BBB:BookCode, bookObject ) -> tuple[dict[tuple[str,str],list],set[tuple[str,str]]]:
        """
        Returns a dict of (native) (C,verse number text) -> list of entries,
            for those verses that continue after a section heading in the middle of the verse (or in a table, or a list header or footer),
            plus the set of (C,verse number text) of the verses that our index put those entries at the beginning of.
        """
        processedLines = bookObject._processedLines
        if not any( processedLines[lineIndex].getMarker() != '¬v' for lineIndex in getVerseEndIndexes( processedLines ) ):
            return {}, set() # This is the usual case
        continuations:dict[tuple[str,str],list] = {}
        continuedAfter:set[tuple[str,str]] = set()
        lastC = lastLabel = None
        for (C,V),_entry in sorted( bookObject._CVIndex.items(), key=lambda item:item[1].getEntryIndex() ):
            try: entries = bookObject.getContextVerseData( (BBB,C,V,) )[0]
            except KeyError: continue
            labels = [(entry.getCleanText() or '').strip() for entry in entries if entry.getMarker() == 'v']
            if not labels: continue
            if C == lastC and labels[0] != lastLabel:
                previousEntries, _entries = splitOffPreviousVerse( entries )
                if previousEntries:
                    continuations[(C,lastLabel)] = previousEntries
                    continuedAfter.add( (C,labels[0]) )
            lastC, lastLabel = C, labels[-1]
        return continuations, continuedAfter
    # end of ExportVersificationMapper._getVerseContinuations

    @staticmethod
    def _keepVerseTogether( C:str, entries:list, verseContinuations:tuple[dict,set] ) -> list:
        """ Returns the entries without any text from the previous verse, but with any that our index put with the next verse. """
        continuations, continuedAfter = verseContinuations
        if not continuations: return entries
        labels = [(entry.getCleanText() or '').strip() for entry in entries if entry.getMarker() == 'v']
        if not labels: return entries
        if (C,labels[0]) in continuedAfter: _previousEntries, entries = splitOffPreviousVerse( entries )
        return entries + continuations.get( (C,labels[-1]), [] )
    # end of ExportVersificationMapper._keepVerseTogether


    def _makeBookPlan( self, BBB:BookCode, bookObject, targetVerseList:list[int], verseContinuations:tuple[dict,set], includeChapterHeadings:bool=False ) -> dict|None:
        """
        Returns a dict of (targetC,targetV) -> list of native entries,
            or None if nothing in the book could be mapped.
        """
        def portionKey( portion ) -> tuple[str,str]:
            """ The native (C,Vlabel) of a stored verse (including bridges like 5-7) """
            for entry in portion.entries:
                if entry.getMarker() == 'v': return portion.reference[1], (entry.getCleanText() or '').strip()
            return portion.reference[1], portion.reference[2]

        def headingsBefore( key:tuple[str,str] ) -> list:
            """ Chapter headings to go before this native verse (unless verse zero has already been placed) """
            if includeChapterHeadings and (key[0],'0') not in placedAt and self._isFirstVerse( bookObject, *key ):
                return self._getChapterHeadings( BBB, bookObject, key[0] )
            return []

        plan:dict[tuple[int,int],list] = {}
        placedAt:dict[tuple[str,str],tuple[int,int]] = {} # native (C,Vlabel) -> target (C,V)
        mappedCount = 0
        unmappableSlots:set[tuple[int,int]] = set() # Target slots that the mapping data can't connect to anything
        for targetC, numVerses in enumerate( targetVerseList, start=1 ):
            for targetV in range( 0, numVerses+1 ): # Verse zero is for Psalm titles, etc.
                try:
                    passage = self.BibleObject.getMappedPassage( self.targetSystemName, [(BBB,targetC,targetV)], expandGroups=True, allowAbsent=True )
                except (VersificationMappingError, KeyError, ValueError):
                    if targetV: unmappableSlots.add( (targetC,targetV) )
                    continue # Unmapped, invalid, or missing text: any native text gets placed below
                if not passage.portions: # e.g., a verse with no counterpart in the reference versification
                    if targetV: unmappableSlots.add( (targetC,targetV) )
                    continue
                mappedCount += 1
                # A group is needed if the reference joins these verses, but they might be separate (with the same numbers) in both systems
                sameNumbers = set( passage.mapping.references ) == set( passage.mapping.source_references )
                for portion in passage.portions:
                    key = portionKey( portion )
                    if key in placedAt: continue # Already used (by an earlier verse of a split or bridge)
                    slot, moved = (targetC, max(1,targetV)), key != (str(targetC),str(targetV))
                    if sameNumbers and moved and key[0].isdigit() and key[1].isdigit() \
                    and 1 <= int(key[0]) <= len(targetVerseList) and 1 <= int(key[1]) <= targetVerseList[int(key[0])-1]:
                        slot, moved = (int(key[0]), int(key[1])), False
                    placedAt[key] = slot
                    plan.setdefault( slot, [] ).extend( headingsBefore( key ) + self._keepVerseTogether( key[0], list( portion.entries ), verseContinuations ) )
                    if moved: self.movedVerseCount += 1
        if not mappedCount: return None

        # Make sure that we haven't lost any native verses
        nativeKeys = [key for key,_entry in sorted( bookObject._CVIndex.items(), key=lambda item:item[1].getEntryIndex() )
                        if key[0] not in ('-1','0') and key[1] != '0']
        lastSlot, pending, appendedKeys = None, [], []
        for key in nativeKeys:
            if key in placedAt: lastSlot = placedAt[key]; continue
            try: entries = headingsBefore( key ) + self._keepVerseTogether( key[0], list( bookObject.getContextVerseData( (BBB,key[0],key[1],) )[0] ), verseContinuations )
            except KeyError: continue
            if key[0].isdigit() and key[1].isdigit() \
            and (sameSlot := (int(key[0]),int(key[1]))) in unmappableSlots and sameSlot not in plan:
                plan[sameSlot] = entries; placedAt[key] = sameSlot # Neither side has a mapping, so keep its own number
                lastSlot = sameSlot
                continue
            self.appendedVerseCount += 1; appendedKeys.append( ':'.join(key) )
            if lastSlot is None: pending.append( (key,entries) ) # No earlier verse so put it in the first slot later
            else:
                plan.setdefault( lastSlot, [] ).extend( entries )
                placedAt[key] = lastSlot
        if pending:
            firstSlot = min( plan ) if plan else (1,1)
            plan[firstSlot] = [entry for _key,entries in pending for entry in entries] + plan.get( firstSlot, [] )

        # Make sure that we haven't lost any psalm titles (which getMappedPassage() removes from the first verse)
        checkedChapters = set()
        for C,Vlabel in nativeKeys:
            if C in checkedChapters: continue
            checkedChapters.add( C ) # because this was the first verse
            slot = placedAt.get( (C,Vlabel) ) or (min( plan ) if plan else None)
            if slot is None or not (titles := self._getPsalmTitles( BBB, bookObject, C, Vlabel )): continue
            placedTexts = [entry.getCleanText() for thisSlot in {slot, placedAt.get( (C,'0'), slot )} for entry in plan.get( thisSlot, [] ) if entry.getMarker() == 'd']
            missingTitles = [entry for entry in titles if entry.getCleanText() not in placedTexts]
            if missingTitles:
                plan[slot] = list( plan.get( slot, [] ) )
                self._insertPsalmTitles( plan[slot], missingTitles, Vlabel )
        if appendedKeys:
            logging.info( f"{self.exporterName}: {BBB} native verse(s) {appendedKeys[:10]}{'…' if len(appendedKeys)>10 else ''} had no {self.targetSystemName} slot so were appended to the previous verse" )
        return plan
    # end of ExportVersificationMapper._makeBookPlan


    def logSummary( self ) -> None:
        """ Log what was done (once the export is finished) """
        if not self.active:
            if self.sourceSystemName is None:
                message = f"No declared versification so verses keep their own numbers in the {self.targetSystemName} verse slots"
                logging.info( f"{self.exporterName}: {message}" )
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"  {self.exporterName}: {message}" )
            return
        message = f"Mapped the declared {self.sourceSystemName} versification to the {self.targetSystemName} verse slots for {len(self.remappedBooks)} books:" \
                  f" {self.movedVerseCount:,} verses moved and {self.appendedVerseCount:,} appended to the previous verse"
        logging.info( f"{self.exporterName}: {message}" )
        vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"  {self.exporterName}: {message}" )
        if self.unmappedBooks:
            logging.warning( f"{self.exporterName}: No {self.sourceSystemName}→{self.targetSystemName} mappings for {self.unmappedBooks} so used native verse numbers" )
    # end of ExportVersificationMapper.logSummary
# end of class ExportVersificationMapper

# end of ExportVersificationMapper.py
