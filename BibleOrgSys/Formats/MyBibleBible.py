#!/usr/bin/env -S uv run
# -\*- coding: utf-8 -\*-
# SPDX-License-Identifier: MPL-2.0
#
# MyBibleBible.py
#
# Module handling "MyBible" Bible module files
#
# Copyright (C) 2016-2024 Robert Hunt
# Author: Robert Hunt <Freely.Given.org+BOS@gmail.com>
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

"""
Module reading and loading MyBible Bible databases.
These can be downloaded from: http://mybible.zone/b-eng.php?q=mybible&k=bibles&qq=2&q=bbl
The format can be found from: http://mybible.zone/creat-eng.php
    and was here: https://docs.google.com/document/d/12rf4Pqy13qhnAW31uKkaWNTBDTtRbNW0s7cM0vcimlA/edit?pref=2&pli=1

The filename.SQLite3 is the module abbreviation.

A MyBible Bible module file has three tables
    TABLE info (name TEXT, value TEXT);
    TABLE "books" ("book_color" TEXT, "book_number" NUMERIC, "short_name" TEXT, "long_name" TEXT);
    TABLE "verses" ("book_number" NUMERIC, "chapter" NUMERIC, "verse" NUMERIC, "text" TEXT);
    UNIQUE INDEX verses_index on "verses" (book_number, chapter, verse);

Here is a typical info table:
    PRAGMA foreign_keys=OFF;
    BEGIN TRANSACTION;
    CREATE TABLE info (name TEXT, value TEXT);
    INSERT INTO "info" VALUES('description','International Standard Version');
    INSERT INTO "info" VALUES('chapter_string','Chapter');
    INSERT INTO "info" VALUES('language','en');
    INSERT INTO "info" VALUES('language_iso639-2b','eng');
    INSERT INTO "info" VALUES('russian_numbering','false');
    INSERT INTO "info" VALUES('strong_numbers','false');
    INSERT INTO "info" VALUES('right_to_left','false');
    COMMIT;

Should look for books_all table first.
Here is a typical books table:
    PRAGMA foreign_keys=OFF;
    BEGIN TRANSACTION;
    CREATE TABLE "books" ("book_color" TEXT, "book_number" NUMERIC, "short_name" TEXT, "long_name" TEXT);
    INSERT INTO "books" VALUES('#ccccff',10,'Gen','Genesis');
    INSERT INTO "books" VALUES('#ccccff',20,'Exo','Exodus');
    INSERT INTO "books" VALUES('#ccccff',30,'Lev','Leviticus');
    INSERT INTO "books" VALUES('#ccccff',40,'Num','Numbers');
    INSERT INTO "books" VALUES('#ccccff',50,'Deu','Deuteronomy');
    INSERT INTO "books" VALUES('#ffcc99',60,'Josh','Joshua');
    …
    INSERT INTO "books" VALUES('#00ff00',710,'3Jn','3 John');
    INSERT INTO "books" VALUES('#00ff00',720,'Jud','Jude');
    INSERT INTO "books" VALUES('#ff7c80',730,'Rev','Revelation');
    COMMIT;

Here is a typical verses table segment (one verse per SQLite3 table row):
    …
    INSERT INTO "verses" VALUES(730,22,17,'<n>{Concluding Invitation}</n> d The Spirit and the bride say, "Come!" Let everyone who hears this say, "Come!" Let everyone who is thirsty come! Let anyone who wants the water of life take it as a gift! ');
    INSERT INTO "verses" VALUES(730,22,18,'<n>{Concluding Warning}</n> d I warn everyone who hears the words of the prophecy in this book: If anyone adds anything to them, God will strike him with the plagues that are written in this book. ');
    INSERT INTO "verses" VALUES(730,22,19,'If anyone takes away any words from the book of this prophecy, God will take away his portion of the tree of life and the holy city that are described in this book. ');
    INSERT INTO "verses" VALUES(730,22,20,'<n>{Epilogue}</n> d The one who is testifying to these things says, "Yes, I am coming soon!" Amen! Come, Lord Jesus! ');
    INSERT INTO "verses" VALUES(730,22,21,'May the grace of the Lord Jesus be with all the saints. Amen. <n>{Other mss. lack Amen}</n> ');
    CREATE UNIQUE INDEX verses_index on "verses" (book_number, chapter, verse);
    COMMIT;

NOTE that MyBible can put different parts of the translation into different databases/files,
    e.g., a main (plain) text module, plus having footnotes, subheadings, and cross-references in separate modules.
    This code does not (yet?) handle combining multiple MyBible databases into one InternalBible,
        i.e., you can only have the text module OR the footnote module, but not both together.
"""
import html
import logging
import os
import sqlite3
import re
import multiprocessing
from random import randrange
from pathlib import Path

# BibleOrgSys imports
import bos_books_codes_py
from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.BibleOrgSysGlobals import fnPrint, vPrint, dPrint
from BibleOrgSys.Internals.NotKept import countNotKept
from BibleOrgSys.Bible import Bible, BibleBook
from BibleOrgSys.Internals.InlineMarkup import MULTIPLE_SPACES_RE, USFM_TABLE_CELL_RE, removeMilestonesAndAttributes, removeOptionalLineBreaks, simplifyStudyNotes
from BibleOrgSys.Reference.BibleOrganisationalSystems import BibleOrganisationalSystem
from BibleOrgSys.Reference.BookCode import BookCode


LAST_MODIFIED_DATE = '2026-12-31' # by Claude for RJH
SHORT_PROGRAM_NAME = "MyBibleBible"
PROGRAM_NAME = "MyBible Bible format handler"
PROGRAM_VERSION = '0.40'
PROGRAM_NAME_VERSION = f'{SHORT_PROGRAM_NAME} v{PROGRAM_VERSION}'

DEBUGGING_THIS_MODULE = False


FILENAME_ENDINGS_TO_ACCEPT = ( '.SQLITE3', ) # Must be UPPERCASE
BIBLE_FILENAME_ENDINGS_TO_ACCEPT = ( '.SQLITE3', '.COMMENTARIES.SQLITE3', ) # Must be UPPERCASE
FILENAME_PARTS_TO_REJECT = ( '.DICTIONARY.', '.COMMENTARIES.', '.CROSSREFERENCES.', '.SUBHEADINGS.', '.DEVOTIONS.', '.PLAN.', '.WORDS.', ) # Must be UPPERCASE


KNOWN_INFO_FIELD_NAMES = ( 'description',
                          'chapter_string', 'chapter_string_ot', 'chapter_string_nt', 'chapter_string_ps',
                            'language', 'language_iso639-2b', 'region', 'russian_numbering',
                            'strong_numbers', 'strong_numbers_prefix',
                            'right_to_left', 'right_to_left_ot', 'right_to_left_nt',
                            'localized_book_abbreviations', 'contains_accents',
                            'detailed_info', 'introduction_string', 'Introduction',
                            'is_footnotes', )


# NOTE that color values can vary between modules
BOOK_TABLE = { # with Russian and English book names and abbreviations
    'GEN': ( '#ccccff', 10, 'Быт', 'Бытие', 'Gen', 'Genesis'),
    'EXO': ( '#ccccff', 20, 'Исх', 'Исход', 'Exo', 'Exodus'),
    'LEV': ( '#ccccff', 30, 'Лев', 'Левит', 'Lev', 'Leviticus'),
    'NUM': ( '#ccccff', 40, 'Чис', 'Числа', 'Num', 'Numbers'),
    'DEU': ( '#ccccff', 50, 'Втор', 'Второзаконие', 'Deu', 'Deuteronomy'),
    'JOS': ( '#ffcc99', 60, 'Нав', 'Иисус Навин', 'Josh', 'Joshua'),
    'JDG': ( '#ffcc99', 70, 'Суд', 'Судьи', 'Judg', 'Judges'),
    'RUT': ( '#ffcc99', 80, 'Руфь', 'Руфь', 'Ruth', 'Ruth'),
    'SA1': ( '#ffcc99', 90, '1Цар', '1-я Царств', '1Sam', '1 Samuel'),
    'SA2': ( '#ffcc99', 100, '2Цар', '2-я Царств', '2Sam', '2 Samuel'),
    'KI1': ( '#ffcc99', 110, '3Цар', '3-я Царств', '1Kin', '1 Kings'),
    'KI2': ( '#ffcc99', 120, '4Цар', '4-я Царств', '2Kin', '2 Kings'),
    'JDT': ( '#ffcc99', 180, 'Иудф', 'Иудифь', 'Jdth', 'Judith'),
    'CH1': ( '#ffcc99', 130, '1Пар', '1-я Паралипоменон', '1Chr', '1 Chronicles'),
    'CH2': ( '#ffcc99', 140, '2Пар', '2-я Паралипоменон', '2Chr', '2 Chronicles'),
    'EZR': ( '#ffcc99', 150, 'Ездр', 'Ездра', 'Ezr', 'Ezra'),
    'NEH': ( '#ffcc99', 160, 'Неем', 'Неемия', 'Neh', 'Nehemiah'),
    'GES': ( '#ffcc99', 165, '2Езд', '2-я Ездры', '1Esd', '1 Esdras'), # The Greek book of nine chapters (called 2 Ezra in Russian Bibles)
    'TOB': ( '#ffcc99', 170, 'Тов', 'Товит', 'Tob', 'Tobit'),
    'EST': ( '#ffcc99', 190, 'Есф', 'Есфирь', 'Esth', 'Esther'),
    'ESG': ( '#ffcc99', 192, 'ЕсфГр', 'Есфирь (греч.)', 'EstGr', 'Greek Esther'),
    'JOB': ( '#66ff99', 220, 'Иов', 'Иов', 'Job', 'Job'),
    'PSA': ( '#66ff99', 230, 'Пс', 'Псалтирь', 'Ps', 'Psalms'),
    'PS2': ( '#66ff99', 232, 'Пс151', 'Псалом 151', 'Ps151', 'Psalm 151'),
    'PRO': ( '#66ff99', 240, 'Прит', 'Притчи', 'Prov', 'Proverbs'),
    'ECC': ( '#66ff99', 250, 'Еккл', 'Екклесиаст', 'Eccl', 'Ecclesiastes'),
    'SNG': ( '#66ff99', 260, 'Песн', 'Песня Песней', 'Song', 'Song of Solomon'),
    'WIS': ( '#66ff99', 270, 'Прем', 'Премудрость Соломона', 'Wis', 'Wisdom of Solomon'),
    'SIR': ( '#66ff99', 280, 'Сир', 'Сирах', 'Sir', 'Sirach'),
    'ISA': ( '#ff9fb4', 290, 'Ис', 'Исаия', 'Isa', 'Isaiah'),
    'JER': ( '#ff9fb4', 300, 'Иер', 'Иеремия', 'Jer', 'Jeremiah'),
    'PAZ': ( '#ff9fb4', 305, '???', '???', 'Azar', 'Azariah'),
    'LAM': ( '#ff9fb4', 310, 'Плач', 'Плач Иеремии', 'Lam', 'Lamentations'),
    'LJE': ( '#ff9fb4', 315, 'Посл', 'Послание Иеремии', 'Let', 'Letter of Jeremiah'),
    'BAR': ( '#ff9fb4', 320, 'Вар', 'Варух', 'Bar', 'Baruch'),
    'SUS': ( '#ff9fb4', 325, '???', '???', 'Sus', 'Susanna'),
    'EZE': ( '#ff9fb4', 330, 'Иез', 'Иезекииль', 'Ezek', 'Ezekiel'),
    'DAN': ( '#ff9fb4', 340, 'Дан', 'Даниил', 'Dan', 'Daniel'),
    'DNG': ( '#ff9fb4', 341, 'ДанГр', 'Даниил (греческий)', 'DanGr', 'Greek Daniel'), # Number as used by BibleMultiConverter (we haven't found it in any genuine modules)
    'BEL': ( '#ff9fb4', 345, '???', '???', 'Bel', 'Bel and Dragon'),
    'HOS': ( '#ffff99', 350, 'Ос', 'Осия', 'Hos', 'Hosea'),
    'JOL': ( '#ffff99', 360, 'Иоил', 'Иоиль', 'Joel', 'Joel'),
    'AMO': ( '#ffff99', 370, 'Ам', 'Амос', 'Am', 'Amos'),
    'OBA': ( '#ffff99', 380, 'Авд', 'Авдий', 'Oba', 'Obadiah'),
    'JNA': ( '#ffff99', 390, 'Ион', 'Иона', 'Jona', 'Jonah'),
    'MIC': ( '#ffff99', 400, 'Мих', 'Михей', 'Mic', 'Micah'),
    'NAH': ( '#ffff99', 410, 'Наум', 'Наум', 'Nah', 'Nahum'),
    'HAB': ( '#ffff99', 420, 'Авв', 'Аввакум', 'Hab', 'Habakkuk'),
    'ZEP': ( '#ffff99', 430, 'Соф', 'Софония', 'Zeph', 'Zephaniah'),
    'HAG': ( '#ffff99', 440, 'Агг', 'Аггей', 'Hag', 'Haggai'),
    'ZEC': ( '#ffff99', 450, 'Зах', 'Захария', 'Zech', 'Zechariah'),
    'MAL': ( '#ffff99', 460, 'Мал', 'Малахия', 'Mal', 'Malachi'),
    'MA1': ( '#d3d3d3', 462, '1Мак', '1-я Маккавейская', '1Mac', '1 Maccabees'), # Was 200
    'MA2': ( '#d3d3d3', 464, '2Мак', '2-я Маккавейская', '2Mac', '2 Maccabees'), # Was 210
    'MA3': ( '#d3d3d3', 466, '3Мак', '3-я Маккавейская', '3Mac', '3 Maccabees'), # MAN appears at 466 in KJ-1769
    'MA4': ( '#d3d3d3', 467, '4Мак', '4-я Маккавейская', '4Mac', '4 Maccabees'),
    'LES': ( '#d3d3d3', 468, '3Езд', '3-я Ездры', '2Esd', '2 Esdras'), # The Latin book of sixteen chapters (called 3 Ezra in Russian Bibles)
    'MAT': ( '#ff6600', 470, 'Мат', 'От Матфея', 'Mat', 'Matthew'),
    'MRK': ( '#ff6600', 480, 'Мар', 'От Марка', 'Mar', 'Mark'),
    'LUK': ( '#ff6600', 490, 'Лук', 'От Луки', 'Luk', 'Luke'),
    'JHN': ( '#ff6600', 500, 'Ин', 'От Иоанна', 'John', 'John'),
    'ACT': ( '#00ffff', 510, 'Деян', 'Деяния', 'Acts', 'Acts'),
    'JAM': ( '#00ff00', 660, 'Иак', 'Иакова', 'Jam', 'James'),
    'PE1': ( '#00ff00', 670, '1Пет', '1-е Петра', '1Pet', '1 Peter'),
    'PE2': ( '#00ff00', 680, '2Пет', '2-е Петра', '2Pet', '2 Peter'),
    'JN1': ( '#00ff00', 690, '1Ин', '1-е Иоанна', '1Jn', '1 John'),
    'JN2': ( '#00ff00', 700, '2Ин', '2-е Иоанна', '2Jn', '2 John'),
    'JN3': ( '#00ff00', 710, '3Ин', '3-е Иоанна', '3Jn', '3 John'),
    'JDE': ( '#00ff00', 720, 'Иуд', 'Иуды', 'Jud', 'Jude'),
    'ROM': ( '#ffff00', 520, 'Рим', 'К Римлянам', 'Rom', 'Romans'),
    'CO1': ( '#ffff00', 530, '1Кор', '1-е Коринфянам', '1Cor', '1 Corinthians'),
    'CO2': ( '#ffff00', 540, '2Кор', '2-е Коринфянам', '2Cor', '2 Corinthians'),
    'GAL': ( '#ffff00', 550, 'Гал', 'К Галатам', 'Gal', 'Galatians'),
    'EPH': ( '#ffff00', 560, 'Еф', 'К Ефесянам', 'Eph', 'Ephesians'),
    'PHP': ( '#ffff00', 570, 'Флп', 'К Филиппийцам', 'Phil', 'Philippians'),
    'COL': ( '#ffff00', 580, 'Кол', 'К Колоссянам', 'Col', 'Colossians'),
    'TH1': ( '#ffff00', 590, '1Фес', '1-е Фессалоникийцам', '1Ths', '1 Thessalonians'),
    'TH2': ( '#ffff00', 600, '2Фес', '2-е Фессалоникийцам', '2Ths', '2 Thessalonians'),
    'TI1': ( '#ffff00', 610, '1Тим', '1-е Тимофею', '1Tim', '1 Timothy'),
    'TI2': ( '#ffff00', 620, '2Тим', '2-е Тимофею', '2Tim', '2 Timothy'),
    'TIT': ( '#ffff00', 630, 'Тит', 'К Титу', 'Tit', 'Titus'),
    'PHM': ( '#ffff00', 640, 'Флм', 'К Филимону', 'Phlm', 'Philemon'),
    'HEB': ( '#ffff00', 650, 'Евр', 'К Евреям', 'Heb', 'Hebrews'),
    'REV': ( '#ff7c80', 730, 'Откр', 'Откровение', 'Rev', 'Revelation'),
    'LAO': ( '#00ff00', 780, 'Лаод', 'К Лаодикийцам', 'Lao', 'Letter to the Laodiceans'),
    'MAN': ( '#66ff99', 790, 'Мол', 'Молитва Манассии', 'Man', 'Prayer of Manasseh'), # Can also appear at 466
    }
# Create a pivot table by book number
BOOKNUMBER_TABLE = {}
# Check the table
for bBBB,bStuff in BOOK_TABLE.items():
    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, bBBB, bStuff )
    assert len(bStuff) == 6
    for someField in bStuff: assert someField # shouldn't be blank
    if DEBUGGING_THIS_MODULE: assert bos_books_codes_py.get_reference_number(bBBB)
    bkColor, bkNumber, rusAbbrev, rusName, engAbbrev, engName = bStuff
    assert bkNumber not in BOOKNUMBER_TABLE
    BOOKNUMBER_TABLE[bkNumber] = (bBBB,bkColor,rusAbbrev,rusName,engAbbrev,engName)
assert len(BOOKNUMBER_TABLE) == len(BOOK_TABLE)
# We only use the BOOKNUMBER_TABLE for CREATING modules -- not for reading



def balanceWJ( line:str ) -> str:
    """
    Close and reopen any \\wj fields (words of Jesus) that extend over more than one paragraph or poetry line,
        because each of our lines has to contain complete character fields.

    The parts of the line are separated by \\n and might start with a paragraph marker.
    """
    if '\n' not in line or '\\wj' not in line: return line
    newParts, isOpen = [], False
    for part in line.split( '\n' ):
        match = re.match( r'\s*\\(?:p|m|qm1|li1) ?', part )
        start, text = (match.group(0),part[match.end():]) if match else ('',part)
        isHeading = not match and re.match( r'\s*\\(?:s1|qa|sp|d|ms1|ms2|mr) ', part )
        if isOpen and not isHeading: text = f'\\wj {text}'
        if not isHeading: isOpen = text.rfind( '\\wj ' ) > text.rfind( '\\wj*' )
        if isOpen and not isHeading: text = f'{text.rstrip()}\\wj*'
        newParts.append( start + re.sub( r'\\wj \s*\\wj\*', '', text ) )
    return '\n'.join( newParts )
# end of balanceWJ


# The text after these is normally in a following v~ field
MYBIBLE_EMPTY_PARAGRAPH_MARKERS = ('m','p','b','pi1','pi2','pi3','pmc','pc','pr','pmr','cls','nb','ib','mi1','pm','pmo',
                                    'q1','q2','q3','q4','qm1','qm2','qm3','qr','qc','qd',)


def getBBBsFromBookNumbers( bookNumbers:list ) -> list[BookCode]|None:
    """
    Convert the (standard) MyBible book numbers of a 66-book Bible to our book codes.
        (The order of the rows can't be used, because James follows Acts in many Russian Bibles.)

    Returns None if the numbers aren't all standard ones.
    """
    if len( set( bookNumbers ) ) != len( bookNumbers ) or any( bookNumber not in BOOKNUMBER_TABLE for bookNumber in bookNumbers ): return None
    return [BOOKNUMBER_TABLE[bookNumber][0] for bookNumber in bookNumbers]
# end of getBBBsFromBookNumbers


def MyBibleBibleFileCheck( givenFolderName, strictCheck:bool=True, autoLoad:bool=False, autoLoadBooks:bool=False ) -> 'bool | MyBibleBible | int | None':
    """
    Given a folder, search for MyBible Bible files or folders in the folder and in the next level down.

    Returns False if an error is found.

    if autoLoad is false (default)
        returns None, or the number of Bibles found.

    if autoLoad is true and exactly one MyBible Bible is found,
        returns the loaded MyBibleBible object.
    """
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
        fnPrint( DEBUGGING_THIS_MODULE, f"MyBibleBibleFileCheck( {givenFolderName}, {strictCheck}, {autoLoad}, {autoLoadBooks} )" )
    if BibleOrgSysGlobals.debugFlag:
        assert givenFolderName and isinstance( givenFolderName, (str,Path) )
        assert autoLoad in (True,False,)

    # Check that the given folder is readable
    if not os.access( givenFolderName, os.R_OK ):
        logging.critical( f"MyBibleBibleFileCheck: Given {givenFolderName!r} folder is unreadable" )
        return False
    if not os.path.isdir( givenFolderName ):
        logging.critical( f"MyBibleBibleFileCheck: Given {givenFolderName!r} path is not a folder" )
        return False

    # Find all the files and folders in this folder
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
        vPrint( 'Verbose', DEBUGGING_THIS_MODULE, f" MyBibleBibleFileCheck: Looking for files in given {givenFolderName}" )
    foundFolders, foundFiles = [], []
    for something in os.listdir( givenFolderName ):
        somepath = os.path.join( givenFolderName, something )
        if os.path.isdir( somepath ):
            if something in BibleOrgSysGlobals.COMMONLY_IGNORED_FOLDERS:
                continue # don't visit these directories
            foundFolders.append( something )
        elif os.path.isfile( somepath ):
            somethingUpper = something.upper()
            somethingUpperProper, somethingUpperExt = os.path.splitext( somethingUpper )
            ignore = False
            for stuff in FILENAME_PARTS_TO_REJECT:
                if stuff in somethingUpper: ignore=True; break
            if ignore: continue
            #if not somethingUpperExt[1:] in EXTENSION_TO_IGNORE: # Compare without the first dot
            if somethingUpperExt in FILENAME_ENDINGS_TO_ACCEPT:
                foundFiles.append( something )

    # See if there's an MyBibleBible project here in this given folder
    numFound = 0
    looksHopeful = False
    lastFilenameFound = None
    for thisFilename in sorted( foundFiles ):
        lastFilenameFound = thisFilename
        numFound += 1
    if numFound:
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, "MyBibleBibleFileCheck got", numFound, givenFolderName, lastFilenameFound )
        if numFound == 1 and (autoLoad or autoLoadBooks):
            MyBB = MyBibleBible( givenFolderName, lastFilenameFound )
            if autoLoad or autoLoadBooks: MyBB.preload()
            if autoLoadBooks: MyBB.loadBooks() # Load and process the database
            return MyBB
        return numFound
    elif looksHopeful and BibleOrgSysGlobals.verbosityLevel > 2: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "    Looked hopeful but no actual files found" )

    # Look one level down
    numFound = 0
    foundProjects = []
    for thisFolderName in sorted( foundFolders ):
        tryFolderName = os.path.join( givenFolderName, thisFolderName+'/' )
        if not os.access( tryFolderName, os.R_OK ): # The subfolder is not readable
            logging.warning( f"MyBibleBibleFileCheck: {tryFolderName!r} subfolder is unreadable" )
            continue
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
            vPrint( 'Verbose', DEBUGGING_THIS_MODULE, f"    MyBibleBibleFileCheck: Looking for files in {tryFolderName}" )
        foundSubfolders, foundSubfiles = [], []
        try:
            for something in os.listdir( tryFolderName ):
                somepath = os.path.join( givenFolderName, thisFolderName, something )
                if os.path.isdir( somepath ): foundSubfolders.append( something )
                elif os.path.isfile( somepath ):
                    somethingUpper = something.upper()
                    somethingUpperProper, somethingUpperExt = os.path.splitext( somethingUpper )
                    ignore = False
                    for stuff in FILENAME_PARTS_TO_REJECT:
                        if stuff in somethingUpper: ignore=True; break
                    if ignore: continue
                    #if not somethingUpperExt[1:] in EXTENSION_TO_IGNORE: # Compare without the first dot
                    if somethingUpperExt in FILENAME_ENDINGS_TO_ACCEPT:
                        foundSubfiles.append( something )
        except PermissionError: pass # can't read folder, e.g., system folder

        # See if there's an MyBible project here in this folder
        for thisFilename in sorted( foundSubfiles ):
            foundProjects.append( (tryFolderName, thisFilename,) )
            lastFilenameFound = thisFilename
            numFound += 1
    if numFound:
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, "MyBibleBibleFileCheck foundProjects", numFound, foundProjects )
        if numFound == 1 and (autoLoad or autoLoadBooks):
            if BibleOrgSysGlobals.debugFlag: assert len(foundProjects) == 1
            MyBB = MyBibleBible( foundProjects[0][0], foundProjects[0][1] )
            if autoLoad or autoLoadBooks: MyBB.preload()
            if autoLoadBooks: MyBB.loadBooks() # Load and process the database
            return MyBB
        return numFound
# end of MyBibleBibleFileCheck



MYBIBLE_PLAIN_CHARACTER_FIELDS_RE = re.compile( r'\\\+?([a-z]+[0-9]*)(?: |\*)' ) # e.g., \\pn or \\pn*
MYBIBLE_INITIAL_HEADING_RE = re.compile( r'^(?:<pb/>)?(?:<br/><t>|<h>)(.*?)(?:</t><br/>|</h>)' ) # i.e., before the verse text
MYBIBLE_MAJOR_HEADING_RE = re.compile( r'(?:<(?:br|pb)/>)*<t>(?:<b><i>((?:(?!</?t>).)+)</i></b>|<i><b>((?:(?!</?t>).)+)</b></i>)</t><br/>' ) # From our own exporter
MYBIBLE_MAJOR_RANGE_RE = re.compile( r'<t>((?:(?!</?t>|<[bi]>).)+)</t><br/>' ) # Only straight after a major heading

class MyBibleBible( Bible ):
    """
    Class for reading, validating, and converting MyBibleBible files.
    """
    def __init__( self, sourceFolder, givenFilename, encoding:str='utf-8' ) -> None:
        """
        Constructor: just sets up the Bible object.
        """
         # Setup and initialise the base class first
        Bible.__init__( self )
        self.objectNameString = 'MyBible Bible object'
        self.objectTypeString = 'MyBible'

        # Now we can set our object variables
        self.sourceFolder, self.sourceFilename, self.encoding = sourceFolder, givenFilename, encoding
        self.sourceFilepath =  os.path.join( self.sourceFolder, self.sourceFilename )

        # Do a preliminary check on the readability of our file
        if not os.access( self.sourceFilepath, os.R_OK ):
            logging.critical( f"MyBibleBible: File {self.sourceFilepath!r} is unreadable" )

        filenameBits = os.path.splitext( self.sourceFilename )
        self.name = self.abbreviation = filenameBits[0]
        self.fileExtension = filenameBits[1]

        #if self.fileExtension.upper().endswith('X'):
            #logging.warning( f"MyBibleBible: File {self.sourceFilepath!r} is encrypted" )
    # end of MyBibleBible.__init__


    def preload( self ) -> None:
        """
        Load the metadata from the SQLite3 database.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, "preload()…" )

        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, f"Preloading {self.sourceFilepath}…" )

        fileExtensionUpper = self.fileExtension.upper()
        if fileExtensionUpper not in FILENAME_ENDINGS_TO_ACCEPT:
            logging.critical( f"{self.sourceFilename} doesn't appear to be a MyBible file" )
        elif not self.sourceFilename.upper().endswith( BIBLE_FILENAME_ENDINGS_TO_ACCEPT[0] ):
            logging.critical( f"{self.sourceFilename} doesn't appear to be a MyBible Bible file" )

        connection = sqlite3.connect( self.sourceFilepath )
        connection.row_factory = sqlite3.Row # Enable row names
        self.cursor = connection.cursor()

        # First get the settings
        if self.suppliedMetadata is None: self.suppliedMetadata = {}
        self.suppliedMetadata['MyBible'] = {}
        self.cursor.execute( 'select * from info' )
        rows = self.cursor.fetchall()
        for row in rows:
            assert len(row) == 2 # name, value
            name, value = row
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 5:
                vPrint( 'Never', DEBUGGING_THIS_MODULE, '  INFO', name, repr(value) )
            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag:
                assert name in KNOWN_INFO_FIELD_NAMES
            # NOTE: detailed_info may contain HTML formatting
            if value == 'false': value = False
            elif value == 'true': value = True
            self.suppliedMetadata['MyBible'][name] = value
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, self.suppliedMetadata['MyBible'] ); assert False, "We want to stop here"

        if self.getSetting('language') in ('ru','rus',) \
        or self.getSetting('Language') in ('ru','rus',) \
        or self.getSetting('LanguageName') in ('Russian',) \
        or self.getSetting('ISOLanguageCode') in ('rus',) \
        or self.getSetting('language_iso639-2b') in ('rus',):
            self.BibleOrganisationalSystem = BibleOrganisationalSystem( 'GENERIC-80-RUS' )
        else: self.BibleOrganisationalSystem = BibleOrganisationalSystem( 'GENERIC-ENG' ) # All possible books

        # Now get the book info -- try the books_all table first to see if it exists
        self.suppliedMetadata['MyBible']['BookInfo'] = {}

        loadedBookInfo = False
        try:
            self.cursor.execute( 'select * from books_all' )
            rows = self.cursor.fetchall()
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "  BOOKS_ALL rows", len(rows) )
            # The columns can be in different orders, and some modules have extra ones like sorting_order
            columnNames = [column[0].lower() for column in self.cursor.description]
            numberedBBBs = getBBBsFromBookNumbers( [row[columnNames.index( 'book_number' )] for row in rows] ) if len(rows)==66 and 'book_number' in columnNames else None
            for j, row in enumerate( rows ):
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"{list(row)}" )
                rowDict = dict( zip( columnNames, row ) )
                try: bookNumber, shortName, longName = rowDict['book_number'], rowDict['short_name'] or '', rowDict['long_name'] or ''
                except KeyError as err: raise ValueError( f"Missing column in MyBible BOOKS_ALL table: {err} (only have {columnNames})" ) from err
                title, bookColor, isPresent = rowDict.get( 'title' ), rowDict.get( 'book_color' ), rowDict.get( 'is_present', True )
                longName = longName.strip() # Some have a \n at the end
                if numberedBBBs: BBB = numberedBBBs[j]
                elif len(rows) == 66: BBB = bos_books_codes_py.get_bos_book_code_from_reference_number( j+1 )
                else:
                    BBB = 'DNG' if bookNumber==BOOK_TABLE['DNG'][1] else self.BibleOrganisationalSystem.getBBBFromText( longName ) # Might not work for other languages
                    if BBB is None: BBB = self.BibleOrganisationalSystem.getBBBFromText( shortName ) # Might not work for other languages
                    if BBB in self.suppliedMetadata['MyBible']['BookInfo']: BBB = None # Can't be right
                if BBB is None and bookNumber in BOOKNUMBER_TABLE: BBB = BOOKNUMBER_TABLE[bookNumber][0]
                if BBB is None or BBB in self.suppliedMetadata['MyBible']['BookInfo']:
                    logging.critical( f"MyBibleBible.preload: Skipped {bookNumber} {longName!r} because can't determine the book code" )
                    countNotKept( 'books with an unknown name or number' )
                    continue
                self.suppliedMetadata['MyBible']['BookInfo'][BBB] = \
                    { 'bookNumber':bookNumber, 'longName':longName, 'shortName':shortName, 'title':title, 'bookColor':bookColor, 'isPresent':isPresent } \
                        if 'title' in rowDict else \
                    { 'bookNumber':bookNumber, 'longName':longName, 'shortName':shortName, 'isPresent':isPresent, 'bookColor':bookColor }
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"  Loaded book info ({len(rows)}) from BOOKS_ALL table" )
            loadedBookInfo = True
        except sqlite3.OperationalError: pass # Table is not in older module versions

        if not loadedBookInfo: # from newer books_all table
            try:
                self.cursor.execute( 'select * from books' )
                rows = self.cursor.fetchall()
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "  BOOKS rows", len(rows) )
                isPresent = True
                numberedBBBs = getBBBsFromBookNumbers( [row[1] for row in rows] ) if len(rows)==66 else None
                for j, row in enumerate( rows ):
                    try: bookColor, bookNumber, shortName, longName = row
                    except ValueError: bookColor, bookNumber, shortName, longName, isPresent = row
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, bookColor, bookNumber, shortName, longName, isPresent )
                    if BibleOrgSysGlobals.debugFlag: assert bookNumber in BOOKNUMBER_TABLE
                    longName = longName.strip() # Why do some have a \n at the end???
                    if numberedBBBs: BBB = numberedBBBs[j]
                    elif len(rows) == 66: BBB = bos_books_codes_py.get_bos_book_code_from_reference_number( j+1 )
                    else:
                        BBB = self.BibleOrganisationalSystem.getBBBFromText( longName ) # Might not work for other languages
                        if BBB is None: BBB = self.BibleOrganisationalSystem.getBBBFromText( shortName ) # Might not work for other languages
                        if BBB is None and shortName=='3Ма': BBB = 'MA3' # Cant't track down why this fails ???
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "  Got2 BBB", BBB, repr(longName), repr(shortName) )
                    assert BBB
                    self.suppliedMetadata['MyBible']['BookInfo'][BBB] = { 'bookNumber':bookNumber, 'longName':longName,
                                                    'shortName':shortName, 'isPresent':isPresent, 'bookColor':bookColor }
                if BibleOrgSysGlobals.verbosityLevel > 1:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  Loaded book info ({len(rows)}) from (old) BOOKS table" )
                loadedBookInfo = True
            except sqlite3.OperationalError: pass # Table is not in older module versions

        if loadedBookInfo:
            self.availableBBBs.update( self.suppliedMetadata['MyBible']['BookInfo'].keys() )
        else: # no book info loaded
            if '.commentaries.' not in self.sourceFilename:
                logging.critical( f"MyBibleBible.preload for {self.sourceFilename} had no books table" )
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, self.suppliedMetadata['MyBible'] ); assert False, "We want to stop here"
        self.preloadDone = True
    # end of MyBibleBible.preload


    def loadBooks( self ) -> None:
        """
        Load all the books out of the SQLite3 database.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, "loadBooks()…" )
        assert self.preloadDone

        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, f"Loading {self.sourceFilepath}…" )

        for BBB in self.suppliedMetadata['MyBible']['BookInfo']:
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, 'isPresent', self.suppliedMetadata['MyBible']['BookInfo'][BBB]['isPresent'] )
            if self.suppliedMetadata['MyBible']['BookInfo'][BBB]['isPresent']:
                self.loadBook( BBB )
            else: vPrint( 'Info', DEBUGGING_THIS_MODULE, f"   {BBB} is not present in this Bible" )

        self.cursor.close()
        del self.cursor
        self.applySuppliedMetadata( 'MyBible' ) # Copy some to self.settingsDict
        self.doPostLoadProcessing()
    # end of MyBibleBible.loadBooks


    def loadBook( self, BBB:BookCode ) -> None:
        """
        Load the requested book out of the SQLite3 database.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, f"loadBook( {BBB} )" )
        assert self.preloadDone

        if BBB in self.books:
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 1:
                dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  {BBB} is already loaded -- returning" )
            return # Already loaded
        if BBB in self.triedLoadingBook:
            logging.warning( f"We had already tried loading MyBibleBible {BBB} for {self.name}" )
            return # We've already attempted to load this book
        self.triedLoadingBook[BBB] = True
        self.bookNeedsReloading[BBB] = False
        if BibleOrgSysGlobals.verbosityLevel > 2 or BibleOrgSysGlobals.debugFlag: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"MyBibleBible: Loading {BBB} from {self.sourceFilepath}…" )

        if '.commentaries.' in self.sourceFilename: self.__loadBibleCommentaryBook( BBB )
        else: self.__loadBibleBook( BBB )
    # end of MyBibleBible.loadBook


    def __loadBibleBook( self, BBB:BookCode ) -> None:
        """
        Load the requested Bible book out of the SQLite3 database.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, f"__loadBibleBook( {BBB} )" )

        lastC = lastBridge = None
        def importVerseLine( name, BBB:BookCode, C:str, V:str, originalLine, bookObject ) -> None:
            """
            Change MyBible format codes to our codes
                and then add the line to the given bookObject
            """
            nonlocal lastC, lastBridge

            #if BibleOrgSysGlobals.debugFlag and DEBUGGING_THIS_MODULE:
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"importVerseLine( {V!r}, {name} {BBB}:{C}, {originalLine!r}, … )" )

            if originalLine is None: # We don't have an entry for this C:V
                return

            while originalLine and originalLine[-1] in '\r\n': # RHB
                originalLine = originalLine[:-1]
            assert '\n' not in originalLine and '\r' not in originalLine
            line = originalLine

            if line.endswith( '<BR>' ): line = line[:-4] # CSLU

            # Our own exporter's major section headings (and any following reference range)
            majorHeadings = [] # Of (marker, text) before the verse text
            while match := MYBIBLE_MAJOR_HEADING_RE.match( line ):
                majorHeadings.append( ('ms1',match.group(1)) if match.group(1) else ('ms2',match.group(2)) )
                line = line[match.end():]
                if match := MYBIBLE_MAJOR_RANGE_RE.match( line ):
                    majorHeadings.append( ('mr',match.group(1)) )
                    line = line[match.end():]
            def convertMajorHeading( match ) -> str:
                return ( f"\n\\ms1 {match.group(1)}" if match.group(1) else f"\n\\ms2 {match.group(2)}" ) + ( f"\n\\mr {match.group(3)}" if match.group(3) else '' ) + '\n\\m '
            line = re.sub( f'{MYBIBLE_MAJOR_HEADING_RE.pattern}(?:{MYBIBLE_MAJOR_RANGE_RE.pattern})?', convertMajorHeading, line ) # Any in the middle of a verse

            # Our own exporter's Psalm titles, acrostic headings, and speakers (which can be in the middle of a verse)
            headingMarker = 'sp' if BBB in ('SNG','JOB') else 'qa' if BBB in ('PSA','PRO','LAM') else 's1'
            if BBB in ('PSA','PS2','HAB'): line = re.sub( r'^(?:<(?:br|pb)/>)*<t><i>((?:(?!</?i>).)*)</i></t>(?:<pb/>)?', '\n\\\\d \\1\n\\\\m ', line ) # Psalm titles
            if BBB=='PSA' and V in (1,'1'): line = re.sub( r'^<t>((?:(?!</?t>).)*)</t><pb/>(?=<t>)', '\n\\\\d \\1\n\\\\m ', line ) # NRT Psalm titles
            line = re.sub( r'(?:<(?:br|pb)/>)*<t><b>((?:(?!</?b>).)*)</b></t><br/>(?:<pb/>)?', f'\n\\\\{headingMarker} \\1\n\\\\m ', line )

            # Change MyBible format codes
            def convertCharacterCodes( line:str ) -> str:
                line = line.replace( '<n>{', '\\f ' ).replace( '}</n>', '\\f*' ) # ISV
                line = line.replace( '<n>', '\\f ' ).replace( '</n>', '\\f*' )
                line = line.replace( '<f>', '\\fn ' ).replace( '</f>', '\\fn*' ) # BTI
                line = line.replace( '<i>', '\\add ' ).replace( '</i>', '\\add*' )
                line = line.replace( '<b>', '\\bd ' ).replace( '</b>', '\\bd*' ) # RHB
                line = line.replace( '<e>', '\\em ' ).replace( '</e>', '\\em*' )
                line = line.replace( '<J>', '\\wj ' ).replace( '</J>', '\\wj*' ).replace( '<J/>', '\\wj*' ) # ¥­£¥
                line = line.replace( '<S>', '\\str ' ).replace( '</S>', '\\str*' )
                line = line.replace( '<sup>', '\\sup ' ).replace( '</sup>', '\\sup*' )
                return line
            line = convertCharacterCodes( line )

            # Split the headings and paragraphs out (\n is our temporary newline character)
            headings = []
            def saveHeading( match ) -> str: headings.append( match.group(1).strip() ); return ''
            line = MYBIBLE_INITIAL_HEADING_RE.sub( saveHeading, line )
            preverseText = None
            if match := re.match( r'<t>\\add ((?:(?!</?t>).)+)\\add\*</t>', line ): # Our own exporter's text before the first verse of a chapter
                preverseText, line = match.group(1).strip(), line[match.end():]
            line = re.sub( r'<h>(.*?)</h>', '\n\\\\s1 \\1\n\\\\p ', line )
            line = line.replace( '<t>', '\n\\qm1 ' ).replace( '</t>', '\n\\m ' )
            line = re.sub( '<(?:br|BR)/?>', '\n\\\\m ', line )
            line = re.sub( '<(?:pb|p)/?>', '\n\\\\p ', line )
            line = re.sub( r'(?:^|\n\\[mp] )• *', '\n\\\\li1 ', line )

            # Check for left-overs
            if '<' in line or '>' in line: # or '{' in line or '}' in line: RSTI has braces
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"importVerseLine( {V!r} failed at {name} {BBB}:{C} {line!r} from {originalLine!r} )" )
                if DEBUGGING_THIS_MODULE: assert False, "We want to stop here"

            line = line.replace( '&lt;', '<' ).replace( '&gt;', '>' ) # As escaped by our own exporter

            # Ok, use the adjusted info
            if C!=lastC:
                bookObject.addLine( 'c', str(C) )
                lastC = C
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, BBB, C, V, repr(line) )
            for marker,heading in majorHeadings: bookObject.addLine( marker, convertCharacterCodes( heading ).replace( '&lt;', '<' ).replace( '&gt;', '>' ).strip() )
            for heading in headings: bookObject.addLine( 's1', heading.replace( '&lt;', '<' ).replace( '&gt;', '>' ) )
            if preverseText: bookObject.addLine( 'p', preverseText.replace( '&lt;', '<' ).replace( '&gt;', '>' ) )
            match = re.match( r'\\sup \((\d+[-–]\d+)\)\\sup\* *', line ) # That's how our own exporter gives a verse range
            if match:
                if (C,match.group(1)) == lastBridge: return # It's repeated for each verse in the range
                lastBridge = (C,match.group(1))
                V, line = match.group(1), line[match.end():]
            else: lastBridge = None

            segments = [] # Of (marker, text)
            for segment in balanceWJ( line ).split( '\n' ):
                marker, _space, text = segment.strip().partition( ' ' )
                segments.append( (marker[1:],text.strip()) if marker in ('\\p','\\m','\\qm1','\\s1','\\qa','\\sp','\\d','\\li1','\\ms1','\\ms2','\\mr') else ('',segment.strip()) )
            while segments: # Handle headings and paragraphs that start before the verse text
                marker, text = segments[0]
                if marker in ('s1','qa','sp','d','ms1','ms2','mr') or marker and not text:
                    if marker != 'm': bookObject.addLine( marker, text )
                    segments.pop( 0 )
                elif marker: bookObject.addLine( marker, '' ); break
                elif text: break
                else: segments.pop( 0 )
            bookObject.addLine( 'v', f"{V} {segments[0][1] if segments else ''}".rstrip() )
            for j,(marker,text) in enumerate( segments[1:], start=2 ):
                if text or (marker=='p' and j==len(segments)): bookObject.addLine( marker, text )
        # end of importVerseLine


        # Main code for loadBook()
        if BBB not in self.suppliedMetadata['MyBible']['BookInfo'] \
        or not self.suppliedMetadata['MyBible']['BookInfo'][BBB]['isPresent']:
            return

        # Create the empty book
        thisBook = BibleBook( self, BBB )
        thisBook.objectNameString = 'MyBible Bible Book object'
        thisBook.objectTypeString = 'MyBible'

        C = V = 1

        #ourGlobals = {}
        #continued = ourGlobals['haveParagraph'] = False
        haveLines = False
        mbBookNumber = self.suppliedMetadata['MyBible']['BookInfo'][BBB]['bookNumber']
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, repr(mbBookNumber) )
        self.cursor.execute('select chapter,verse,text from verses where book_number=?', (mbBookNumber,) )
        for row in self.cursor.fetchall():
            C, V, line = row
            #try:
                #row = self.cursor.fetchone()
                #C, V, line = row
            #except TypeError: # This reference is missing (row is None)
                ##dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "something wrong at", BBB, C, V )
                ##if BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                ##dPrint( 'Quiet', DEBUGGING_THIS_MODULE, row )
                #line = None
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, mbBookNumber, BBB, C, V, "MyBib file line is", repr(line) )
            if line is None: logging.warning( f"MyBibleBible.loadBibleBook: Have missing verse line at {BBB} {C}:{V}" )
            else: # line is not None
                if not line: logging.warning( f"MyBibleBible.loadBibleBook: Found blank verse line at {BBB} {C}:{V}" )
                else:
                    haveLines = True

                    ## Some modules end lines with \r\n or have it in the middle!
                    ##   (We just ignore these for now)
                    #while line and line[-1] in '\r\n': line = line[:-1]
                    #if '\r' in line or '\n' in line: # (in the middle)
                        #logging.warning( f"MyBibleBible.load: Found CR or LF characters in verse line at {BBB} {C}:{V}" )
                    #line = line.replace( '\r\n', ' ' ).replace( '\r', ' ' ).replace( '\n', ' ' )

            importVerseLine( self.name, BBB, C, V, line, thisBook ) # handle any formatting and save the line

        if haveLines:
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
                vPrint( 'Info', DEBUGGING_THIS_MODULE, "  MyBible loadBibleBook saving", BBB )
            self.stashBook( thisBook )
        #else: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Not saving", BBB )

        #if ourGlobals['haveParagraph']:
            #thisBook.addLine( 'p', '' )
            #ourGlobals['haveParagraph'] = False
    # end of MyBibleBible.__loadBibleBook


    def __loadBibleCommentaryBook( self, BBB:BookCode ) -> None:
        """
        Load the requested Bible book out of the SQLite3 database.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, f"__loadBibleCommentaryBook( {BBB} )" )

        lastC = None
        def importCommentaryLine( name, BBB:BookCode, C:str, V:str, footnoteNumber, originalLine, bookObject ) -> None:
            """
            Change MyBible format codes to our codes
                and then add the line to the given bookObject
            """
            nonlocal lastC

            #if BibleOrgSysGlobals.debugFlag and DEBUGGING_THIS_MODULE:
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"importCommentaryLine( {V!r}, {name} {BBB}:{C}, {footnoteNumber!r},{originalLine!r}, … )" )

            if originalLine is None: # We don't have an entry for this C:V
                return
            assert '\n' not in originalLine and '\r' not in originalLine
            line = originalLine

            # Change MyBible format codes
            line = line.replace( '<n>{', '\\f ' ).replace( '}</n>', '\\f*' ) # ISV
            line = line.replace( '<n>', '\\f ' ).replace( '</n>', '\\f*' )
            line = line.replace( '<i>', '\\add ' ).replace( '</i>', '\\add*' )
            line = line.replace( '<e>', '\\em ' ).replace( '</e>', '\\em*' )
            line = line.replace( '<J>', '\\wj ' ).replace( '</J>', '\\wj*' )
            line = line.replace( '<S>', '\\str ' ).replace( '</S>', '\\str*' )
            line = line.replace( '<t>', '\\qm ' ).replace( '</t>', '\\m ' )
            line = line.replace( '<br/>', '\\m ' ).replace( '<pb/>', '\\p ' )

            # Check for left-overs
            if '<' in line or '>' in line or '=' in line or '{' in line or '}' in line:
                if '<a ' not in line:
                    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"importCommentaryLine( {V!r} failed at {name} {BBB}:{C} {line!r} from {originalLine!r} )" )
                    if DEBUGGING_THIS_MODULE:
                        assert False, "We want to stop here"

            # Ok, use the adjusted info
            if C!=lastC:
                bookObject.addLine( 'c', str(C) )
                lastC = C
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, BBB, C, V, repr(line) )
            bookObject.addLine( 'v', f'{V} {line}' )
        # end of importCommentaryLine


        # Main code for loadBook()
        #if BBB not in self.suppliedMetadata['MyBible']['BookInfo'] \
        #or not self.suppliedMetadata['MyBible']['BookInfo'][BBB]['isPresent']:
            #return

        # Create the empty book
        thisBook = BibleBook( self, BBB )
        thisBook.objectNameString = 'MyBible Bible Book object'
        thisBook.objectTypeString = 'MyBible'

        C = V = 1

        #ourGlobals = {}
        #continued = ourGlobals['haveParagraph'] = False
        haveLines = False
        footnoteMarker = None
        mbBookNumber = BOOK_TABLE[BBB][1]
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, repr(mbBookNumber) )
        if self.suppliedMetadata['MyBible']['is_footnotes']:
            self.cursor.execute('select chapter_number_from,verse_number_from,chapter_number_to,verse_number_to,marker,text from commentaries where book_number=?', (mbBookNumber,) )
        else:
            self.cursor.execute('select chapter_number_from,verse_number_from,chapter_number_to,verse_number_to,text from commentaries where book_number=?', (mbBookNumber,) )
        for row in self.cursor.fetchall():
            if self.suppliedMetadata['MyBible']['is_footnotes']:
                C, V, C2, V2, footnoteMarker, line = row
                if footnoteMarker: countNotKept( 'footnote markers' )
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f'{C!r}:{V!r}-{C2!r}:{V2!r} {footnoteMarker!r}:{line!r}' )
            else: # not footnotes
                C, V, C2, V2, line = row
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f'{C!r}:{V!r}-{C2!r}:{V2!r} {line!r}' )
            if C2 is not None or V2 is not None:
                if C2 is None or C2==C:
                    assert V2 > V
                    V = f'{V}-{V2}' # Make a verse bridge
                else: assert False, "We want to stop here" # it's across a chapter boundary -- not finished
            #try:
                #row = self.cursor.fetchone()
                #C, V, line = row
            #except TypeError: # This reference is missing (row is None)
                ##dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "something wrong at", BBB, C, V )
                ##if BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                ##dPrint( 'Quiet', DEBUGGING_THIS_MODULE, row )
                #line = None
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, mbBookNumber, BBB, C, V, "MyBib file line is", repr(line) )
            if line is None: logging.warning( f"MyBibleBible.loadBibleCommentaryBook: Have missing commentary line at {BBB} {C}:{V}" )
            else: # line is not None
                if not line: logging.warning( f"MyBibleBible.loadBibleCommentaryBook: Found blank commentary line at {BBB} {C}:{V}" )
                else:
                    haveLines = True

                    ## Some modules end lines with \r\n or have it in the middle!
                    ##   (We just ignore these for now)
                    #while line and line[-1] in '\r\n': line = line[:-1]
                    #if '\r' in line or '\n' in line: # (in the middle)
                        #logging.warning( f"MyBibleBible.load: Found CR or LF characters in verse line at {BBB} {C}:{V}" )
                    #line = line.replace( '\r\n', ' ' ).replace( '\r', ' ' ).replace( '\n', ' ' )

            importCommentaryLine( self.name, BBB, C, V, footnoteMarker, line, thisBook ) # handle any formatting and save the line

        if haveLines:
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
                vPrint( 'Info', DEBUGGING_THIS_MODULE, "  MyBible loadBibleCommentaryBook saving", BBB )
            self.stashBook( thisBook )
        #else: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Not saving", BBB )

        #if ourGlobals['haveParagraph']:
            #thisBook.addLine( 'p', '' )
            #ourGlobals['haveParagraph'] = False
    # end of MyBibleBible.__loadBibleCommentaryBook
# end of MyBibleBible class



def createMyBibleModule( self, outputFolder, controlDict ) -> bool:
    """
    Create a SQLite3 database module for the Android program MyBible.

    self here is a Bible object with _processedLines
    """
    import zipfile
    from usfm_markers_py import OFTEN_IGNORED_USFM_HEADER_MARKERS, USFM_ALL_INTRODUCTION_MARKERS, USFM_BIBLE_PARAGRAPH_MARKERS, remove_usfm_character_field, replace_usfm_character_fields, is_internal_marker
    from BibleOrgSys.Internals.InternalBibleBook import BOS_CUSTOM_NESTING_MARKERS, BOS_NESTING_MARKERS
    from BibleOrgSys.Formats.theWordBible import theWordOTBookLines, theWordNTBookLines, theWordBookLines, theWordIgnoredIntroMarkers

    from BibleOrgSys.Formats.theWordBible import convertUSFMWordFields
    from BibleOrgSys.Internals.InlineMarkup import getStrongsLanguage
    strongsNumbersFound = [False] # Set by adjustLine (if there are USFM 3 \\w fields with Strong's numbers)

    def removePlainCharacterMarker( match:re.Match ) -> str:
        """
        Remove any other character marker, e.g., \\pn or \\png*, but not a custom \\z one, or one that we don't know.
        """
        return '' if match.group(1) in BibleOrgSysGlobals.USFMAllExpandedCharacterMarkers or match.group(1) == 'xt' else match.group(0)
    # end of toMyBible.removePlainCharacterMarker

    def adjustLine( BBB:BookCode, C:str, V:str, originalLine ):
        """
        Handle pseudo-USFM markers within the line (cross-references, footnotes, and character formatting).

        Parameters are the Scripture reference (for error messages)
            and the line (string) containing the backslash codes.

        Returns a string with the backslash codes replaced by MyBible RTF formatting codes.
        """
        line = originalLine.replace( '<', '&lt;' ).replace( '>', '&gt;' ) # So they're not taken for MyBible tags (and keep a copy of the original line for error messages)
        line, foundStrongs = convertUSFMWordFields( line, 'MyBible', getStrongsLanguage( BBB ) ) # USFM 3 \\w fields, e.g., with Strong's numbers
        if foundStrongs: strongsNumbersFound[0] = True

        if '\\x' in line: # Remove cross-references completely (why???)
            #line = line.replace('\\x ','<RX>').replace('\\x*','<Rx>')
            line = remove_usfm_character_field( 'x', line, closed_flag=True ).lstrip() # Remove superfluous spaces

        if '\\f' in line: # Handle footnotes
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "originalLine", repr(originalLine) )
            while True: # fix internal footnote formatting
                match = re.search( r"\\f (.+?)\\f\*", line )
                if not match: break
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "line1", repr(line) )
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "1", match.group(1) )
                adjNote = match.group(1).replace('\\fqa*','\\ft ').replace('\\nd*','\\ft ').replace('\\add*','\\ft ')
                if '\\' in adjNote:
                    noteBits = adjNote.split( '\\' )
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "noteBits", noteBits )
                    newNote = ''
                    for n,noteBit in enumerate( noteBits ):
                        if noteBit in ( '+ ', '- ', '* ', '*  ', ): pass # Just ignore these -- '*  ' is for WEB
                        elif n==0 and re.fullmatch( r'\S{1,4} *', noteBit ): pass # Just ignore other callers
                        elif noteBit.startswith( '+ ' ): newNote += (' ' if newNote else '') + noteBit[2:]
                        elif noteBit.rstrip().isdigit(): pass # Just ignore footnote digits
                        elif noteBit.startswith( 'fr ' ): pass # Just ignore the origin markers (since we'll see the footnotes inline anyway)
                        elif noteBit.startswith( 'ft ' ): newNote += (' ' if newNote and not newNote[-1].isspace() else '') + noteBit[3:]
                        elif noteBit.startswith( 'fq ' ): newNote += '<i>' + noteBit[3:] + '</i>'
                        elif noteBit.startswith( 'fqa ' ): newNote += '<i>' + noteBit[4:] + '</i>'
                        elif noteBit.startswith( 'nd ' ): newNote += noteBit[3:]
                        elif noteBit.startswith( 'add ' ): newNote += noteBit[4:]
                        elif noteBit.startswith( '+wj ' ): newNote += '<J>' + noteBit[4:]
                        elif noteBit.startswith( '+wj*' ): newNote += '</J>' + noteBit[4:]
                        elif noteBit.startswith( ('fl ','fk ') ): newNote += '<i>' + noteBit[3:] + '</i>' # Label or keyword
                        elif noteBit.startswith( ('fw ','fv ') ): newNote += noteBit[3:] # Witness or verse number
                        elif noteBit.startswith( 'fdc ' ): newNote += (' ' if newNote and not newNote[-1].isspace() else '') + noteBit[4:]
                        elif noteBit.startswith( 'fp ' ): newNote += (' ' if newNote and not newNote[-1].isspace() else '') + noteBit[3:] # Paragraph (MyBible notes are one line)
                        elif noteBit.startswith( 'fm ' ): pass # Just ignore the reference mark (it points to another note)
                        elif re.match( r'\+?[a-z]+[1-9]?\*', noteBit ): newNote += noteBit[noteBit.index('*')+1:] # Any other closing marker
                        elif re.match( r'\+[a-z]+[1-9]? ', noteBit ): newNote += noteBit[noteBit.index(' ')+1:] # Keep the text of other nested character markers
                        elif (charMatch := re.match( r'([a-z]+[1-9]?) ', noteBit )) \
                        and (is_internal_marker( charMatch.group(1) ) or charMatch.group(1) in ('xt','xo','xq','xta','xop','xot','xnt','xdc')):
                            newNote += noteBit[charMatch.end():] # Keep the text of other character markers (e.g., sup) and of cross-reference parts (e.g., xt)
                        else:
                            logging.error( f"MyBible adjustLine: {self.abbreviation if self.abbreviation else self.name} {noteBit[:3]!r} footnote field not handled properly yet." )
                            newNote += '[[' + noteBit[3:] + ']]'
                            if BibleOrgSysGlobals.DEBUGGING_THIS_MODULE and DEBUGGING_THIS_MODULE: assert False, "We want to stop here"
                else: newNote = adjNote # No backslash fields inside note
                line = line[:match.start()] + '<n>' + newNote + '</n>' + line[match.end():]
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "line2", repr(line) )

            #line = remove_usfm_character_field( 'f', line, closed_flag=True ).lstrip() # Remove superfluous spaces
            ##for marker in ( 'fr', 'fm', ): # simply remove these whole field
                ##line = remove_usfm_character_field( marker, line, closed_flag=None )
            ##for marker in ( 'fq', 'fqa', 'fl', 'fk', ): # italicise these ones
                ##while '\\'+marker+' ' in line:
                    ###dPrint( 'Quiet', DEBUGGING_THIS_MODULE, BBB, C, V, marker, line.count('\\'+marker+' '), line )
                    ###dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "was", "'"+line+"'" )
                    ##ix = line.find( '\\'+marker+' ' )
                    ##assert ix != -1
                    ##ixEnd = line.find( '\\', ix+len(marker)+2 )
                    ##if ixEnd == -1: # no following marker so assume field stops at the end of the line
                        ##line = line.replace( '\\'+marker+' ', '<i>' ) + '</i>'
                    ##elif line[ixEnd:].startswith( '\\'+marker+'*' ): # replace the end marker also
                        ##line = line.replace( '\\'+marker+' ', '<i>' ).replace( '\\'+marker+'*', '</i>' )
                    ##else: # leave the next marker in place
                        ##line = line[:ixEnd].replace( '\\'+marker+' ', '<i>' ) + '</i>' + line[ixEnd:]
            ##for marker in ( 'ft', ): # simply remove these markers (but leave behind the text field)
                ##line = line.replace( '\\'+marker+' ', '' ).replace( '\\'+marker+'*', '' )
            ###for caller in '+*abcdefghijklmnopqrstuvwxyz': line.replace('\\f '+caller+' ','<RF>') # Handle single-character callers
            ##line = re.sub( r'(\\f [a-z+*]{1,4} )', '<RF>', line ) # Handle one to three character callers
            ##line = line.replace('\\f ','<RF>').replace('\\f*','<Rf>') # Must be after the italicisation
            ###if '\\f' in originalLine:
                ###dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "o", originalLine )
                ###dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "n", line )
                ###assert False, "We want to stop here"

        if '\\' in line: # Handle character formatting fields
            line = remove_usfm_character_field( 'fig', line, closed_flag=True ) # Remove figures
            #line = remove_usfm_character_field( 'str', line, closed_flag=True ) # Remove Strong's numbers
            line = remove_usfm_character_field( 'sem', line, closed_flag=True ) # Remove semantic tagging
            line = re.sub( r'\\(\+?)jmp ([^\\|]*)(?:\|[^\\]*)?\\\1jmp\*', r'\2', line ) # Keep the text of links (but not their targets)
            line = re.sub( r'\\(\+?)vp ([^\\]*?) *\\\1vp\* *', r'\2 ', line ) # Show published verse numbers as plain text (followed by one space)
            replacements = (
                ( ('add',), '<i>','</i>' ),
                ( ('qt',), '','' ),
                ( ('wj',), '<J>','</J>' ),
                ( ('ca','va',), '(',')' ),
                ( ('bdit',), '<b><i>','</i></b>' ),
                ( ('bd','em','k','pl',), '<b>','</b>' ),
                ( ('it','rq','bk','dc','qs','sig','sls','tl','wl',), '<i>','</i>' ),
                ( ('ta','rb',), '','' ),
                ( ('nd','sc',), '','' ),
                ( ('sup','ord','no',), '','' ), # MyBible has no superscript, e.g., OET-LV Yisrā\sup ʼēl\sup*
                #( ('f',), '<n>','</n>' ),
                ( ('str',), '<S>','</S>' ),
                )
            line = replace_usfm_character_fields( replacements, line ) # This function also handles USFM 2.4 nested character markers
            if '\\' in line: line = MYBIBLE_PLAIN_CHARACTER_FIELDS_RE.sub( removePlainCharacterMarker, line )
        if '\\' in originalLine and '\\nd' not in originalLine and '\\+nd' not in originalLine: # (Fields like \\w have already gone from line)
            line = line.replace('LORD', '<font size=-1>LORD</font>')

        #if '\\' in line: # Output simple HTML tags (with no semantic info)
            #line = line.replace('\\bdit ','<b><i>').replace('\\bdit*','</i></b>').replace('\\+bdit ','<b><i>').replace('\\+bdit*','</i></b>')
            #for marker in ( 'it', 'rq', 'bk', 'dc', 'qs', 'sig', 'sls', 'tl', ): # All these markers are just italicised
                #line = line.replace('\\'+marker+' ','<i>').replace('\\'+marker+'*','</i>').replace('\\+'+marker+' ','<i>').replace('\\+'+marker+'*','</i>')
            #for marker in ( 'bd', 'em', 'k', ): # All these markers are just bolded
                #line = line.replace('\\'+marker+' ','<b>').replace('\\'+marker+'*','</b>').replace('\\+'+marker+' ','<b>').replace('\\+'+marker+'*','</b>')
            #line = line.replace('\\sc ','<font size=-1>',).replace('\\sc*','</font>').replace('\\+sc ','<font size=-1>',).replace('\\+sc*','</font>')

        # Check what's left at the end
        if '\\' in line:
            logging.warning( f"toMyBible.adjustLine: Doesn't handle formatted line yet: {BBB} {C}:{V} {line!r}" )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"toMyBible.adjustLine: Doesn't handle formatted line yet: {BBB} {C}:{V} {line!r}" )
            if DEBUGGING_THIS_MODULE: assert False, "We want to stop here"
        return line
    # end of toMyBible.adjustLine


    #def handleIntroduction( BBB:str, bookData, ourGlobals ):
        #"""
        #Go through the book introduction (if any) and extract main titles for MyBible export.

        #Parameters are BBB (for error messages),
            #the actual book data, and
            #ourGlobals dictionary for persistent variables.

        #Returns the information in a composed line string.
        #"""
        #C = V = 0
        #composedLine = ''
        #while True:
            ##dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "toMyBible.handleIntroduction", BBB, C, V )
            #try: result = bookData.getContextVerseData( (BBB,'0',str(V),) ) # Currently this only gets one line
            #except KeyError: break # Reached the end of the introduction
            #verseData, context = result
            #assert len(verseData ) == 1 # in the introductory section
            #marker, text = verseData[0].getMarker(), verseData[0].getFullText()
            #if marker not in theWordIgnoredIntroMarkers and '¬' not in marker and marker not in BOS_CUSTOM_NESTING_MARKERS: # don't need added markers here either
                #if   marker in ('mt1','mte1',): composedLine += '<TS1>'+adjustLine(BBB,C,V,text)+'<Ts><pb/>'
                #elif marker in ('mt2','mte2',): composedLine += '<TS2>'+adjustLine(BBB,C,V,text)+'<Ts><pb/>'
                #elif marker in ('mt3',): composedLine += '<TS3>'+adjustLine(BBB,C,V,text)+'<Ts><pb/>'
                #elif marker in ('mt4',): composedLine += '<TS3>'+adjustLine(BBB,C,V,text)+'<Ts><pb/>'
                #elif marker=='ms1': composedLine += '<TS2>'+adjustLine(BBB,C,V,text)+'<Ts><pb/>'
                #elif marker in ('ms2','ms3'): composedLine += '<TS3>'+adjustLine(BBB,C,V,text)+'<Ts><pb/>'
                #elif marker=='mr': composedLine += '<TS3>'+adjustLine(BBB,C,V,text)+'<Ts><pb/>'
                #else:
                    #logging.warning( f"toMyBible.handleIntroduction: doesn't handle {BBB} {marker!r} yet" )
                    #if BibleOrgSysGlobals.debugFlag and DEBUGGING_THIS_MODULE:
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"toMyBible.handleIntroduction: doesn't handle {BBB} {marker!r} yet" )
                        #assert False, "We want to stop here"
                    #ourGlobals['unhandledMarkers'].add( marker + ' (in intro)' )
            #V += 1 # Step to the next introductory section "verse"

        ## Check what's left at the end
        #if '\\' in composedLine:
            #logging.warning( f"toMyBible.handleIntroduction: Doesn't handle formatted line yet: {BBB} {composedLine!r}" )
            #if BibleOrgSysGlobals.debugFlag and DEBUGGING_THIS_MODULE:
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"toMyBible.handleIntroduction: Doesn't handle formatted line yet: {BBB} {composedLine!r}" )
                #assert False, "We want to stop here"
        #return composedLine.replace( '~^~', '\\' )
    ## end of toMyBible.handleIntroduction


    def composeVerseLine( BBB:BookCode, C:str, V:str, verseData, ourGlobals ):
        """
        Composes a single line representing a verse.

        Parameters are the Scripture reference (for error messages),
            the verseData (a list of InternalBibleEntries: pseudo-USFM markers and their contents),
            and a ourGlobals dictionary for holding persistent variables (between calls).

        This function handles the paragraph/new-line markers;
            adjustLine (above) is called to handle internal/character markers.

        Returns the composed line.
        """
        #if BibleOrgSysGlobals.debugFlag and DEBUGGING_THIS_MODULE:
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"toMyBible.composeVerseLine( {BBB} {C}:{V} {verseData} {ourGlobals}" )

        composedLine = ourGlobals['line'] # We might already have some book headings to precede the text for this verse
        ourGlobals['line'] = '' # We've used them so we don't need them any more
        #marker = text = None

        vCount = 0
        lastMarker = gotVP = None
        #if BBB=='MAT' and C==4 and 14<V<18: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, BBB, C, V, ourGlobals, verseData )
        markersAndTexts = []
        for verseDataEntry in verseData:
            marker, text = verseDataEntry.getMarker(), verseDataEntry.getFullText()
            if text and marker in MYBIBLE_EMPTY_PARAGRAPH_MARKERS: # Then the source text has a mistake, e.g., an unpaired character marker
                logging.error( f"toMyBible.composeVerseLine: Unexpected text with {marker} marker at {BBB} {C}:{V} {text!r}" )
                markersAndTexts.append( (marker,'') )
                if not re.fullmatch( r'(?:\\[a-z0-9+-]+\*?\s*)+', text ): markersAndTexts.append( ('v~',text) ) # Don't lose any actual words
            else: markersAndTexts.append( (marker,text) )
        for marker, text in markersAndTexts:
            text, _ = removeMilestonesAndAttributes( text )
            text = simplifyStudyNotes( removeOptionalLineBreaks( text ) )
            if '\\t' in text: text = USFM_TABLE_CELL_RE.sub( ' ', text ) # MyBible has no tables (these can also be in v~ lines if a verse starts inside a table row)
            if '¬' in marker or marker in BOS_CUSTOM_NESTING_MARKERS: continue # Just ignore added markers -- not needed here
            if marker in ('c','c#','cl','cp','rem',): lastMarker = marker; continue  # ignore all of these for this
            if marker == 'v=': continue # The (non-printed) verse number that a following section heading belongs to

            if marker == 'vp#': # This precedes a v field and has the verse number to be printed
                gotVP = text # Just remember it for now
            elif marker == 'v': # handle versification differences here
                vCount += 1
                if vCount == 1: # Handle verse bridges
                    if text != str(V):
                        composedLine += '<sup>('+adjustLine(BBB,C,V,text)+')</sup> ' # Put the additional verse number into the text in parenthesis
                elif vCount > 1: # We have an additional verse number
                    if BibleOrgSysGlobals.debugFlag and DEBUGGING_THIS_MODULE: assert text != str(V)
                    composedLine += ' <sup>('+adjustLine(BBB,C,V,text)+')</sup>' # Put the additional verse number into the text in parenthesis
                lastMarker = marker
                continue

            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "toMyBible.composeVerseLine:", BBB, C, V, marker, text )
            if marker in theWordIgnoredIntroMarkers and marker != 'iex': # Intro/explanatory text can be inside a chapter
                logging.error( f"toMyBible.composeVerseLine: Found unexpected {marker} introduction marker at {BBB} {C}:{V} {repr(text)}" )
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "toMyBible.composeVerseLine:", BBB, C, V, marker, text, verseData )
                if BibleOrgSysGlobals.debugFlag and DEBUGGING_THIS_MODULE:
                    assert marker not in theWordIgnoredIntroMarkers # these markers shouldn't occur in verses

            if marker in ('ms1','ms2','ms3','ms4'): # Major section headings (and our importer recognises the bold italics)
                if text:
                    if ourGlobals['lastLine'] is not None and not composedLine: # i.e., don't do it for the very first line
                        ourGlobals['lastLine'] = ourGlobals['lastLine'].rstrip() + '<pb/>' # append the new paragraph marker to the previous line
                    startCode, endCode = ('<b><i>','</i></b>') if marker=='ms1' else ('<i><b>','</b></i>')
                    composedLine += '<br/><t>'+startCode+adjustLine(BBB,C,V,text)+endCode+'</t><br/>'
            elif marker == 's1':
                if ourGlobals['lastLine'] is not None and not composedLine: # i.e., don't do it for the very first line
                    ourGlobals['lastLine'] = ourGlobals['lastLine'].rstrip() + '<pb/>' # append the new paragraph marker to the previous line
                composedLine += '<br/><t>'+adjustLine(BBB,C,V,text)+'</t><br/>'
            #elif marker == 's2': composedLine += '~^~b~^~i~^~f0 '+adjustLine(BBB,C,V,text)+'~^~cf0~^~b0~^~i0<pb/>'
            elif marker in ( 's2', 's3','s4', 'sr', ): composedLine += '<t>'+adjustLine(BBB,C,V,text)+'</t>'
            elif marker == 'mr':
                if text: composedLine += '<t>'+adjustLine(BBB,C,V,text)+'</t><br/>'
            elif marker == 'd':
                if text: composedLine += '<t><i>'+adjustLine(BBB,C,V,text).replace('<i>','').replace('</i>','')+'</i></t>' # Psalm title (and our importer recognises the italics)
            elif marker in ( 'qa', 'sp', ): # Acrostic headings and speakers can be in the middle of a verse (and our importer recognises the bold)
                if text: composedLine += '<br/><t><b>'+adjustLine(BBB,C,V,text)+'</b></t><br/>'
            elif marker == 'r':
                if text and text[0]!='(' and text[-1]!=')': # Put parenthesis around this if not already there
                    text = '(' + text + ')'
                composedLine += '<br/><t>'+adjustLine(BBB,C,V,text)+'</t><br/>'
            elif marker in ( 'm', ):
                assert not text
                if ourGlobals['lastLine'] is not None and not composedLine: # i.e., don't do it for the very first line
                    ourGlobals['lastLine'] = ourGlobals['lastLine'].rstrip() + '<pb/>' # append the new paragraph marker to the previous line
                #if text:
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, 'm', repr(text), verseData )
                    #composedLine += '<pb/>'+adjustLine(BBB,C,V,text)
                    #if ourGlobals['pi1'] or ourGlobals['pi2'] or ourGlobals['pi3']:
                        #composedLine += '<pb/>'
                    #else: composedLine += '<pb/>'
                #else: # there is text
                    #composedLine += '~^~line'+adjustLine(BBB,C,V,text)
            elif marker in ( 'p', 'b', ):
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, marker, text )
                assert not text
                if ourGlobals['lastLine'] is not None and not composedLine: # i.e., don't do it for the very first line
                    ourGlobals['lastLine'] = ourGlobals['lastLine'].rstrip() + '<pb/>' # append the new paragraph marker to the previous line
                #else: composedLine += '<pb/>'
                #composedLine += adjustLine(BBB,C,V,text)
            elif marker in ( 'pi1', ):
                assert not text
            elif marker in ( 'pi2', ):
                assert not text
            elif marker in ( 'pi3', 'pmc', ):
                assert not text
            elif marker in ( 'pc', ):
                assert not text
            elif marker in ( 'pr', 'pmr', 'cls', ):
                assert not text
            elif marker in ( 'b','nb','ib', 'mi1', 'pm', 'pmo', ):
                assert not text
            elif marker in ( 'q1', 'qm1', 'qr', 'qc', 'qd', ): # qr (e.g., Selah) and qc can't be aligned here, so just start a new line
                assert not text
                if ourGlobals['lastLine'] is not None and not composedLine: # i.e., don't do it for the very first line
                    ourGlobals['lastLine'] += '<pb/>' # append the new quotation paragraph marker to the previous line
                else: composedLine += '<pb/>'
                #composedLine += adjustLine(BBB,C,V,text)
            elif marker in ( 'q2', 'qm2', ):
                assert not text
                if ourGlobals['lastLine'] is not None and not composedLine: # i.e., don't do it for the very first line
                    ourGlobals['lastLine'] += '<pb/>' # append the new quotation paragraph marker to the previous line
                else: composedLine += '<pb/>'
                #composedLine += '~^~line<PI2>'+adjustLine(BBB,C,V,text)
            elif marker in ( 'q3', 'qm3', ):
                assert not text
                if ourGlobals['lastLine'] is not None and not composedLine: # i.e., don't do it for the very first line
                    ourGlobals['lastLine'] += '<pb/>' # append the new quotation paragraph marker to the previous line
                else: composedLine += '<pb/>'
                #composedLine += '~^~line<PI3>'+adjustLine(BBB,C,V,text)
            elif marker in ( 'q4', ):
                assert not text
                if ourGlobals['lastLine'] is not None and not composedLine: # i.e., don't do it for the very first line
                    ourGlobals['lastLine'] += '<pb/>' # append the new quotation paragraph marker to the previous line
                else: composedLine += '<pb/>'
                #composedLine += '~^~line<PI4>'+adjustLine(BBB,C,V,text)
            elif marker == 'tr': # Put each table row on a new line
                if ourGlobals['lastLine'] is not None and not composedLine: # i.e., don't do it for the very first line
                    ourGlobals['lastLine'] = ourGlobals['lastLine'].rstrip() + '<br/>' # append the new line to the previous line
                else: composedLine += '<br/>'
                composedLine += adjustLine(BBB,C,V,text.strip())
            elif marker in ( 'li1', 'li2', 'li3', 'li4', ): # Put each list item on a new line
                composedLine += ('<br/>• ' if composedLine else '• ') + adjustLine(BBB,C,V,text)
            elif marker == 'cd': composedLine += '<i>'+adjustLine(BBB,C,V,text)+'</i>'
            elif marker in theWordIgnoredIntroMarkers and marker not in OFTEN_IGNORED_USFM_HEADER_MARKERS: # Mostly iex -- Don't lose the text, e.g., 'We have not yet translated 10:1b-4.'
                if text: composedLine += ('<br/>' if composedLine else '') + '<i>'+adjustLine(BBB,C,V,text).replace('<i>','').replace('</i>','').strip()+'</i><br/>'
            elif marker in ( 'v~', 'XXXp~', ):
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, lastMarker )
                if vCount==0 and marker=='v~': # Text before the first verse of a chapter, e.g., SIR 51 (and our importer recognises the italics)
                    if text: composedLine += '<t><i>'+adjustLine(BBB,C,V,text).replace('<i>','').replace('</i>','').strip()+'</i></t>'
                    lastMarker = marker
                    continue
                if lastMarker == 'p': composedLine += '<pb/>' # We had a continuation paragraph
                elif lastMarker == 'm': composedLine += '<br/>' # We had a continuation paragraph
                # NOTE: Other paragraph markers (e.g., q1) have already been handled above, so we only add the text (once) here
                composedLine += adjustLine(BBB,C,V, text )
            else:
                logging.warning( f"toMyBible.composeVerseLine: doesn't handle {marker!r} yet" )
                if BibleOrgSysGlobals.debugFlag and DEBUGGING_THIS_MODULE:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"toMyBible.composeVerseLine: doesn't handle {marker!r} yet" )
                    assert False, "We want to stop here"
                ourGlobals['unhandledMarkers'].add( marker )
            lastMarker = marker

        # Final clean-up
        #while '  ' in composedLine: # remove double spaces
            #composedLine = composedLine.replace( '  ', ' ' )

        # Check what's left at the end (but hide MyBible \line markers first)
        if '\\' in composedLine:
            logging.warning( f"toMyBible.composeVerseLine: Doesn't handle formatted line yet: {BBB} {C}:{V} {composedLine!r}" )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"toMyBible.composeVerseLine: Doesn't handle formatted line yet: {BBB} {C}:{V} {composedLine!r}" )
            if DEBUGGING_THIS_MODULE: assert False, "We want to stop here"
        return MULTIPLE_SPACES_RE.sub( ' ', composedLine.replace( '~^~', '\\' ) ).rstrip() # There can be a double space where a cross-reference was
    # end of toMyBible.composeVerseLine


    def writeMyBibleBook( sqlObject, BBB:BookCode, nBBB, bkData, ourGlobals ) -> bool:
        """
        Writes a book to the MyBible sqlObject file.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, f"writeMyBibleBook( …, {BBB}, {nBBB}, …, {ourGlobals} )" )

        try: verseList = BOS.getNumVersesList( BBB )
        except KeyError: verseList = [] # The KJV versification doesn't have this book
        getVerseData = versificationMapper.getBookVerseDataFunction( BBB, verseList, includeChapterHeadings=True ) # Puts verses into their KJV slots (if the versification is declared)
        isRemapped = BBB in versificationMapper.remappedBooks # Then versification anomalies are already handled
        if not isRemapped: # MyBible modules can have any verse numbers, so make sure that we don't lose any of ours, e.g., ROM 14:24-26 or REV 12:18
            verseList = list( verseList )
            for Cstr,Vstr in bkData._CVIndex:
                Vdigits = re.findall( r'\d+', Vstr )
                if not Cstr.isdigit() or int(Cstr)<1 or not Vdigits or int(Vdigits[-1])<1: continue
                while len(verseList) < int(Cstr): verseList.append( 1 )
                verseList[int(Cstr)-1] = max( verseList[int(Cstr)-1], int(Vdigits[-1]) )
        if not verseList: return False
        numC, numV = len(verseList), verseList[0]

        ourGlobals['line'], ourGlobals['lastLine'] = '', None
        if bkData:
            ## Write book headings (stuff before chapter 1)
            #ourGlobals['line'] = handleIntroduction( BBB, bkData, ourGlobals )

            # Write the verses
            C = V = 1
            heldHeadings = []
            ourGlobals['lastLine'] = ourGlobals['lastBCV'] = None
            while True:
                verseData = None
                if bkData:
                    verseData = getVerseData( C, V )
                    if verseData is None: # Just ignore missing verses
                        (logging.info if isRemapped else logging.warning)( f"BibleWriter.toMyBible: no source verse for {BBB} {C}:{V}{' (after mapping the versification)' if isRemapped else ''}" )
                    composedLine = ''
                    if verseData: # Major headings (and any headings before a chapter number) at the end of a verse belong to the next one
                        verseData, heldHeadings = splitTrailingHeadings( heldHeadings + list( verseData ) )
                        composedLine = composeVerseLine( BBB, C, V, verseData, ourGlobals )
                        #if composedLine: # don't bother writing blank (unfinished?) verses
                            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "toMyBible: Writing", BBB, nBBB, C, V, marker, repr(line) )
                            #sqlObject.execute( 'INSERT INTO "Bible" VALUES(?,?,?,?)', (nBBB,C,V,composedLine) )
                    if re.fullmatch( r'(?:<pb/>|<br/>)+', ourGlobals['lastLine'] or '' ): ourGlobals['lastLine'] = None # Don't write a missing verse that only had paragraph breaks appended
                    # Stay one line behind (because paragraph indicators get appended to the previous line)
                    #   but write it even if this verse is missing, else it gets lost
                    if ourGlobals['lastBCV'] is not None \
                    and ourGlobals['lastLine']: # don't bother writing blank (unfinished?) verses
                        try:
                            sqlObject.execute( 'INSERT INTO verses VALUES(?,?,?,?)', \
                            (ourGlobals['lastBCV'][0],ourGlobals['lastBCV'][1],ourGlobals['lastBCV'][2],ourGlobals['lastLine']) )
                        except Exception as e:
                            logging.critical( f"MyBible: error using {ourGlobals}: {e}" )
                            raise e # again
                        #lineCount += 1
                    ourGlobals['lastLine'] = composedLine
                ourGlobals['lastBCV'] = (nBBB,C,V)
                V += 1
                if V > numV:
                    C += 1
                    if C > numC:
                        break
                    else: # next chapter only
                        numV = verseList[C-1]
                        V = 1
            #assert not ourGlobals['line'] and not ourGlobals['lastLine'] #  We should have written everything

            if heldHeadings: # There's no following verse, so leave them at the end of the last one
                headingsLine = composeVerseLine( BBB, C, V, heldHeadings, ourGlobals )
                ourGlobals['lastLine'] = (ourGlobals['lastLine'] or '') + headingsLine

        # Write the last line of the file
        if ourGlobals['lastLine'] and not re.fullmatch( r'(?:<pb/>|<br/>)+', ourGlobals['lastLine'] ): # don't bother writing blank (unfinished?) verses
            sqlObject.execute( 'INSERT INTO verses VALUES(?,?,?,?)', \
                (ourGlobals['lastBCV'][0],ourGlobals['lastBCV'][1],ourGlobals['lastBCV'][2],ourGlobals['lastLine']) )
            #lineCount += 1
        return True
    # end of toMyBible.writeMyBibleBook


    # Set-up their Bible reference system
    BOS = BibleOrganisationalSystem( 'GENERIC-KJB-80-ENG' )
    from BibleOrgSys.Internals.ExportVersificationMapper import ExportVersificationMapper, splitTrailingHeadings
    versificationMapper = ExportVersificationMapper( self, 'KJV', 'createMyBibleModule' ) # Puts verses into their KJV slots (if the versification is declared)
    extension = '.SQLite3'
    #BRL = BibleReferenceList( BOS, BibleObject=None )

    ## Try to figure out if it's an OT/NT or what (allow for up to 4 extra books like FRT,GLS, etc.)
    #if len(self) <= (39+4) and self.containsAnyOT39Books() and not self.containsAnyNT27Books():
        #testament, startBBB, endBBB = 'OT', 'GEN', 'MAL'
        #booksExpected, textLineCountExpected, checkTotals = 39, 23145, theWordOTBookLines
    #elif len(self) <= (27+4) and self.containsAnyNT27Books() and not self.containsAnyOT39Books():
        #testament, startBBB, endBBB = 'NT', 'MAT', 'REV'
        #booksExpected, textLineCountExpected, checkTotals = 27, 7957, theWordNTBookLines
    #else: # assume it's an entire Bible
        #testament, startBBB, endBBB = 'BOTH', 'GEN', 'REV'
        #booksExpected, textLineCountExpected, checkTotals = 66, 31102, theWordBookLines

    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
        vPrint( 'Info', DEBUGGING_THIS_MODULE, "  Exporting to MyBible format…" )
    if BibleOrgSysGlobals.alreadyMultiprocessing:
        logging.warning( "writeMyBibleBook() can fail with multiprocessing if output filenames happen to coincide" )
    mySettings = {}
    mySettings['unhandledMarkers'] = set()
    handledBooks = []

    # Try to find a somewhat-descriptive filename
    workAbbreviation = self.getSetting( 'workAbbreviation' )
    if 'MyBibleOutputFilename' in controlDict: filename = controlDict['MyBibleOutputFilename']
    elif workAbbreviation: filename = workAbbreviation
    elif self.abbreviation: filename = self.abbreviation
    elif self.shortName: filename = self.shortName
    elif self.sourceFilename: filename = self.sourceFilename
    elif self.name: filename = self.name
    elif self.sourceFilename: filename = self.sourceFilename
    else: filename = 'export'
    filename = filename.replace( ' ', '_' )
    if BibleOrgSysGlobals.alreadyMultiprocessing: # Need to ensure filenames are unique so we don't get a conflict
        filename += f'_{randrange(9_999)}'
        logging.warning( f"writeMyBibleBook() used random filename '{filename}' but could still fail with multiprocessing" )

    if not filename.endswith( extension ): filename += extension # Make sure that we have the right file extension
    filepath = os.path.join( outputFolder, BibleOrgSysGlobals.makeSafeFilename( filename ) )
    if os.path.exists( filepath ): os.remove( filepath )
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
        vPrint( 'Info', DEBUGGING_THIS_MODULE, '  writeMyBibleBook: ' + f"Writing {filepath!r}…" )
    conn = sqlite3.connect( filepath )
    cursor = conn.cursor()


    # First write the settings info table
    cursor.execute( 'CREATE TABLE info (name TEXT, value TEXT)' )
    exeStr = 'INSERT INTO info VALUES(?,?)'

    description = self.getSetting( 'MyBibleDescription' )
    if not description: description = self.getSetting( 'Description' )
    if not description: description = self.getSetting( 'description' )
    if not description: description = self.name
    if not description: description = 'Unknown'
    cursor.execute( exeStr, ('description', description) )

    chapterString = self.getSetting( 'MyBibleChapterString' )
    if not chapterString: chapterString = 'Chapter'
    cursor.execute( exeStr, ('chapter_string', chapterString) )

    language = self.getSetting( 'MyBibleLanguage' )
    if not language: language = self.getMetadata().shortLanguageCode or 'en'
    cursor.execute( exeStr, ('language', language) )

    ISOLanguageCode = self.getExportSetting( 'ISOLanguageCode' )
    if not ISOLanguageCode: ISOLanguageCode = 'eng'
    cursor.execute( exeStr, ('language_iso639-2b', ISOLanguageCode) )

    detailedInfo = self.getSetting( 'detailed_info' ) or html.escape( self.getExportSetting( 'Comments' ), quote=False ) # Can contain HTML
    if detailedInfo: cursor.execute( exeStr, ('detailed_info', detailedInfo) )

    cursor.execute( exeStr, ('russian_numbering', 'false') )

    Strong = self.getSetting( 'Strong' )
    if not Strong: Strong = 'false' # Updated below if we find USFM 3 Strong's numbers
    cursor.execute( exeStr, ('strong_numbers', Strong) )

    rightToLeft = 'true' if self.getExportSetting( 'RightToLeft' ).lower() in ('true','1','yes','t','y') else 'false'
    cursor.execute( exeStr, ('right_to_left', rightToLeft) )
    conn.commit() # save (commit) the changes


    BOOKS_TO_IGNORE = ( 'FRT', 'INT', 'BAK', 'GLS', 'OTH', 'XXA','XXB','XXC','XXD','XXE','XXF','XXG', 'NDX', 'UNK', )

    # Greek Daniel goes in the usual Daniel slot (like in genuine modules) if that's not needed
    bookTable = BOOK_TABLE
    if 'DNG' in self.books and 'DAN' not in self.books:
        bookTable = BOOK_TABLE | { 'DNG':BOOK_TABLE['DAN'][:4]+('DanGr','Greek Daniel') }

    # Now create and fill the Bible books table
    cursor.execute( 'CREATE TABLE books_all(book_color TEXT, book_number NUMERIC, short_name TEXT, long_name TEXT, is_present NUMERIC)' )
    exeStr = 'INSERT INTO books_all VALUES(?,?,?,?,?)'
    unknownBooks = [bkData.BBB for bkData in self if bkData.BBB not in BOOKS_TO_IGNORE and bkData.BBB not in bookTable]
    if unknownBooks:
        logging.warning( f"createMyBibleModule: Ignoring books that we don't know how to encode in MyBible: {unknownBooks}" )
    for bkData in self:
        BBB = bkData.BBB
        if BBB in BOOKS_TO_IGNORE or BBB in unknownBooks: continue # No way to encode these books
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "LOOP1", self.name, BBB )
        adjBBB = BBB
        bookColor, bookNumber, rusAbbrev, rusName, engAbbrev, engName = bookTable[adjBBB]

        bookAbbrev = self.getSetting( BBB+'Abbreviation' )
        if not bookAbbrev: bookAbbrev = self.getSetting( BBB+'ShortName' )
        if not bookAbbrev: bookAbbrev = engAbbrev

        bookName = self.getSetting( BBB+'LongName' )
        if not bookName: bookName = self.getSetting( BBB+'ShortName' )
        if not bookName: bookName = engName

        cursor.execute( exeStr, (bookColor, bookNumber, bookAbbrev, bookName, 1) )
    conn.commit() # save (commit) the changes

    # Now create and fill the Bible verses table
    cursor.execute( 'CREATE TABLE verses (book_number NUMERIC, chapter NUMERIC, verse NUMERIC, text TEXT)' )
    #exeStr = 'INSERT INTO verses VALUES(?,?,?,?)'
    for bkData in self:
        BBB = bkData.BBB
        if BBB in BOOKS_TO_IGNORE or BBB in unknownBooks: continue # No way to encode these books
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "LOOP2", self.name, BBB )
        adjBBB = BBB
        bookColor, bookNumber, rusAbbrev, rusName, engAbbrev, engName = bookTable[adjBBB]
        #cursor.execute( exeStr, (bookNumber, C, V, adjustedLine) )
        if writeMyBibleBook( cursor, BBB, bookNumber, bkData, mySettings ):
            try: conn.commit() # save (commit) the changes
            except Exception as e:
                logging.critical( f"MyBible: error writing {filepath}: {e}" )
                raise e # again
            handledBooks.append( BBB )

    if strongsNumbersFound[0] and not self.getSetting( 'Strong' ): # adjustLine converted some USFM 3 Strong's numbers
        cursor.execute( "UPDATE info SET value='true' WHERE name='strong_numbers'" )

    # Now create the index to the verses
    cursor.execute( 'CREATE UNIQUE INDEX verses_index on "verses" (book_number, chapter, verse)' )
    conn.commit() # save (commit) the changes
    cursor.close() # All done

    if mySettings['unhandledMarkers']:
        logging.warning( f"BibleWriter.toMyBible: Unhandled markers were {mySettings['unhandledMarkers']}" )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "  " + f"WARNING: Unhandled toMyBible markers were {mySettings['unhandledMarkers']}" )
    unhandledBooks = []
    for BBB in self.getBookList():
        if BBB not in handledBooks: unhandledBooks.append( BBB )
    if unhandledBooks:
        logging.warning( f"toMyBible: Unhandled books were {unhandledBooks}" )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "  " + f"WARNING: Unhandled toMyBible books were {unhandledBooks}" )
    versificationMapper.logSummary()

    # Now create a zipped version
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
        vPrint( 'Info', DEBUGGING_THIS_MODULE, f"  Zipping {filename} MyBible file…" )
    zf = zipfile.ZipFile( filepath+'.zip', 'w', compression=zipfile.ZIP_DEFLATED )
    zf.write( filepath, filename )
    zf.close()

    if BibleOrgSysGlobals.verbosityLevel > 0 and BibleOrgSysGlobals.maxProcesses > 1:
        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "  BibleWriter.toMyBible finished successfully." )
    return True
# end of createMyBibleModule



def testMyBB( indexString:str, MyBBfolder, MyBBfilename:str ) -> None:
    """
    Crudely demonstrate the MyBible Bible class.

    Used by demo() for multiprocessing, etc. so must be at the outer level.
    """
    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "tMSB", MyBBfolder )
    from BibleOrgSys.Reference import VerseReferences
    #testFolder = Path( '/srv/Bibles/MyBible modules/' ) # Must be the same as below

    #TUBfolder = os.path.join( MyBBfolder, MyBBfilename )
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
        vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"Demonstrating the MyBible Bible class {indexString}…" )
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  Test folder/filename are {MyBBfolder!r} {MyBBfilename!r}" )
    MyBB = MyBibleBible( MyBBfolder, MyBBfilename )
    MyBB.preload()
    #MyBB.loadBooks() # Load and process the file
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
        vPrint( 'Normal', DEBUGGING_THIS_MODULE, MyBB ) # Just print a summary
    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, MyBB.suppliedMetadata['MyBible'] )
    if MyBB is not None:
        if BibleOrgSysGlobals.strictCheckingFlag: MyBB.check()
        for reference in ( ('OT','GEN','1','1'), ('OT','GEN','1','3'), ('OT','PSA','3','0'), ('OT','PSA','3','1'), \
                            ('OT','DAN','1','21'),
                            ('NT','MAT','3','5'), ('NT','JDE','1','4'), ('NT','REV','22','21'), \
                            ('DC','BAR','1','1'), ('DC','MA1','1','1'), ('DC','MA2','1','1',), ):
            (t, b, c, v) = reference
            if t=='OT' and len(MyBB)==27: continue # Don't bother with OT references if it's only a NT
            if t=='NT' and len(MyBB)==39: continue # Don't bother with NT references if it's only a OT
            if t=='DC' and len(MyBB)<=66: continue # Don't bother with DC references if it's too small
            svk = VerseReferences.SimpleVerseKey( b, c, v )
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, svk, ob.getVerseDataList( reference ) )
            try:
                shortText = svk.getShortText()
                verseText = MyBB.getVerseText( svk )
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                    vPrint( 'Normal', DEBUGGING_THIS_MODULE, f'    {shortText}\t{verseText!r}' )
            except KeyError:
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                    vPrint( 'Normal', DEBUGGING_THIS_MODULE, '  testMyBB', reference, "not found!!!" )
                #if BibleOrgSysGlobals.debugFlag and DEBUGGING_THIS_MODULE: raise

        #MyBB.loadBooks()
        if __name__ == '__main__':
            MyBB.doAllExports()

        if 0: # Now export the Bible and compare the round trip
            MyBB.toMyBible()
            #doaResults = MyBB.doAllExports( wantPhotoBible=False, wantODFs=False, wantPDFs=False )
            if BibleOrgSysGlobals.strictCheckingFlag: # Now compare the original and the derived USX XML files
                outputFolder = "BOSOutputFiles/BOS_MyBible_Reexport/"
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                    vPrint( 'Normal', DEBUGGING_THIS_MODULE, "\nComparing original and re-exported MyBible files…" )
                result = BibleOrgSysGlobals.fileCompare( MyBBfilename, MyBBfilename, MyBBfolder, outputFolder )
                if BibleOrgSysGlobals.debugFlag:
                    if not result: assert False, "We want to stop here"
# end of testMyBB


def exportMyBB( eIndexString:str, eFolder ) -> None:
    """
    Used by demo() for multiprocessing, etc. so must be at the outer level.
    """
    from BibleOrgSys.UnknownBible import UnknownBible
    uB = UnknownBible( eFolder )
    result = uB.search( autoLoadAlways=True, autoLoadBooks=True )
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
        vPrint( 'Info', DEBUGGING_THIS_MODULE, f"  {eIndexString} result is: {result}" )
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, uB )
    if isinstance( result, Bible ) and result.books:
        result.toMyBible()
        #try: result.toMyBible()
        #except AttributeError:
            #errorClass, exceptionInstance, traceback = sys.exc_info()
            ##dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f'{errorClass!r}  {exceptionInstance!r}  {traceback!r}' )
            #if "object has no attribute 'toMyBible'" in str(exceptionInstance):
                #logging.info( "No 'toMyBible()' function to export Bible" ) # Ignore errors
            #else: # it's some other attribute error in the loadBook function
                #raise
# end of exportMyBB


def briefDemo() -> None:
    """
    Main program to handle command line parameters and then run what they want.
    """
    BibleOrgSysGlobals.introduceProgram( __name__, PROGRAM_NAME_VERSION, LAST_MODIFIED_DATE )

    BiblesFolderpath = Path( '/srv/Bibles/' )


    if 1: # A: demo the file checking code
        testFolder = BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'MyBibleTest/' )
        result1 = MyBibleBibleFileCheck( testFolder )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "TestA1", result1 )
        result2 = MyBibleBibleFileCheck( testFolder, autoLoad=True )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "TestA2", result2 )
        result3 = MyBibleBibleFileCheck( testFolder, autoLoadBooks=True )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "TestA3", result3 )


    if 1: # B: individual modules in the test folder
        testFolder = BiblesFolderpath.joinpath( 'MyBible modules/' )
        names = ('CSLU',)
        for j, name in enumerate( names, start=1 ):
            fullname = name + '.SQLite3'
            pathname = os.path.join( testFolder, fullname )
            if os.path.exists( pathname ):
                indexString = f'B{j}'
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                    vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\nMyBib {indexString}/ Trying {fullname}" )
                testMyBB( indexString, testFolder, fullname )
                break


    if 1: # C: individual modules in the output folder
        testFolder = "BOSOutputFiles/BOS_MyBibleExport"
        names = ("Matigsalug",)
        for j, name in enumerate( names, start=1 ):
            fullname = name + '.SQLite3'
            pathname = os.path.join( testFolder, fullname )
            if os.path.exists( pathname ):
                indexString = f'C{j}'
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                    vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\nMyBib {indexString}/ Trying {fullname}" )
                testMyBB( indexString, testFolder, fullname )
                break


    if 0: # D: all discovered modules in the test folder
        testFolder = BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'theWordRoundtripTestFiles/' )
        foundFolders, foundFiles = [], []
        for something in os.listdir( testFolder ):
            somepath = os.path.join( testFolder, something )
            if os.path.isdir( somepath ): foundFolders.append( something )
            elif os.path.isfile( somepath ) and somepath.endswith('.SQLite3'):
                ignore = False
                somethingUpper = something.upper()
                for rejectStuff in FILENAME_PARTS_TO_REJECT:
                    if rejectStuff in somethingUpper: ignore=True; break
                if ignore: continue
                foundFiles.append( something )
                break

        if BibleOrgSysGlobals.maxProcesses > 1 \
        and not BibleOrgSysGlobals.alreadyMultiprocessing: # Get our subprocesses ready and waiting for work
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\nD: Trying all {len(foundFiles)} discovered modules…" )
            parameters = [('D'+str(j+1),testFolder,filename) for j,filename in enumerate(sorted(foundFiles))]
            BibleOrgSysGlobals.alreadyMultiprocessing = True
            with multiprocessing.Pool( processes=BibleOrgSysGlobals.maxProcesses ) as pool: # start worker processes
                results = pool.starmap( testMyBB, parameters ) # have the pool do our loads
                assert len(results) == len(parameters) # Results (all None) are actually irrelevant to us here
            BibleOrgSysGlobals.alreadyMultiprocessing = False
        else: # Just single threaded
            for j, someFile in enumerate( sorted( foundFiles ), start=1 ):
                indexString = f'D{j}'
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                    vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\nMyBib {indexString}/ Trying {someFile}" )
                #myTestFolder = os.path.join( testFolder, someFolder+'/' )
                testMyBB( indexString, testFolder, someFile )
                #break # only do the first one…temp

    if 1: # E: all discovered modules in the test folder
        testFolder = BiblesFolderpath.joinpath( 'MyBible modules/' )
        foundFolders, foundFiles = [], []
        for something in os.listdir( testFolder ):
            somepath = os.path.join( testFolder, something )
            if os.path.isdir( somepath ): foundFolders.append( something )
            elif os.path.isfile( somepath ) and somepath.endswith('.SQLite3'):
                ignore = False
                somethingUpper = something.upper()
                for rejectStuff in FILENAME_PARTS_TO_REJECT:
                    if rejectStuff in somethingUpper: ignore=True; break
                if ignore: continue
                foundFiles.append( something )
                break

        if BibleOrgSysGlobals.maxProcesses > 1 \
        and not BibleOrgSysGlobals.alreadyMultiprocessing: # Get our subprocesses ready and waiting for work
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\nMyBib E: Trying all {len(foundFiles)} discovered modules…" )
            parameters = [(f'E{j}',testFolder,filename) for j,filename in enumerate(sorted(foundFiles),start=1)]
            BibleOrgSysGlobals.alreadyMultiprocessing = True
            with multiprocessing.Pool( processes=BibleOrgSysGlobals.maxProcesses ) as pool: # start worker processes
                results = pool.starmap( testMyBB, parameters ) # have the pool do our loads
                assert len(results) == len(parameters) # Results (all None) are actually irrelevant to us here
            BibleOrgSysGlobals.alreadyMultiprocessing = False
        else: # Just single threaded
            for j, someFile in enumerate( sorted( foundFiles ), start=1 ):
                indexString = f'E{j}'
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                    vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\nMyBib {indexString}/ Trying {someFile}" )
                #myTestFolder = os.path.join( testFolder, someFolder+'/' )
                testMyBB( indexString, testFolder, someFile )
                #break # only do the first one…temp

    if 0: # F: test the export of various kinds of Bibles
        testFolders = ( os.path.join(
                    os.path.expanduser('~'), 'Logs/'), # Shouldn't have any Bibles here
                    BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'PTX7Test/' ),
                    BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'DBLTest/' ),
                    BiblesFolderpath.joinpath( 'theWord modules/' ),
                    BiblesFolderpath.joinpath( 'Biola Unbound modules/' ),
                    BiblesFolderpath.joinpath( 'EasyWorship Bibles/' ),
                    BiblesFolderpath.joinpath( 'OpenSong Bibles/' ),
                    BiblesFolderpath.joinpath( 'Zefania modules/' ),
                    BiblesFolderpath.joinpath( 'YET modules/' ),
                    BiblesFolderpath.joinpath( 'MyBible modules/' ),
                    Path( '/mnt/HDs/Matigsalug/Bible/MBTV/'),
                    Path( '/srv/AutoProcesses/Processed/' ),
                    BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'USFMTest1/' ), BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'USFMTest2/' ),
                    BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'USFM-OEB/' ), BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'USFM-WEB/' ),
                    BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'ESFMTest1/' ), BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'ESFMTest2/' ),
                    BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'DBLTest/' ),
                    BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'USXTest1/' ), BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'USXTest2/' ),
                    BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'USFXTest1/' ), BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'USFXTest2/' ),
                    BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'USFX-ASV/' ), BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'USFX-WEB/' ),
                    BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'OSISTest1/' ), BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'OSISTest2/' ),
                    BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'ZefaniaTest/' ), BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'HaggaiTest/' ),
                    BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'ZefaniaTest/' ), BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'VerseViewXML/' ),
                    BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'e-SwordTest/' ),
                    BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'MyBibleTest/' ),
                    BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'theWordTest/' ), BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'MySwordTest/' ),
                    BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'YETTest/' ), BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'PDBTest/' ),
                    BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'PierceOnlineBible/' ),
                    BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'EasyWorshipBible/' ),
                    BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'DrupalTest/' ),
                    BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'CSVTest1/' ), BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'CSVTest2/' ),
                    BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'VPLTest1/' ), BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'VPLTest2/' ), BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'VPLTest3/' ),
                    BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH, # Up a level
                    )
        if BibleOrgSysGlobals.maxProcesses > 1 \
        and not BibleOrgSysGlobals.alreadyMultiprocessing: # Get our subprocesses ready and waiting for work
            # This fails with "daemonic processes are not allowed to have children"
            #   -- InternalBible (used by UnknownBible) already uses pools for discovery (and possibly for loading)
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\n\nMyBib F: Export all {len(foundFiles)} discovered Bibles…" )
            parameters = [(f'F{j}',testFolder) for j,testFolder in enumerate( testFolders, start=1 )]
            BibleOrgSysGlobals.alreadyMultiprocessing = True
            with multiprocessing.Pool( processes=BibleOrgSysGlobals.maxProcesses ) as pool: # start worker processes
                results = pool.starmap( exportMyBB, parameters ) # have the pool do our loads
                assert len(results) == len(parameters) # Results (all None) are actually irrelevant to us here
            BibleOrgSysGlobals.alreadyMultiprocessing = False
        else: # Just single threaded
            for j, testFolder in enumerate( testFolders, start=1 ):
                indexString = f'F{j}'
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\ntoMyBible {indexString}/ Export MyBible module for {testFolder}…" )
                exportMyBB( indexString, testFolder )
                #uB = UnknownBible( testFolder )
                #result = uB.search( autoLoadAlways=True, autoLoadBooks=True )
                #dPrint( 'Info', DEBUGGING_THIS_MODULE, f"  {indexString} result is: {result}" )
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, uB )
                #try: result.toMyBible()
                #except AttributeError:
                    #errorClass, exceptionInstance, traceback = sys.exc_info()
                    ##dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f'{errorClass!r}  {exceptionInstance!r}  {traceback!r}' )
                    #if "object has no attribute 'toMyBible'" in str(exceptionInstance):
                        #logging.info( "No 'toMyBible()' function to export Bible" ) # Ignore errors
                    #else: # it's some other attribute error in the loadBook function
                        #raise
# end of MyBibleBible.briefDemo

def fullDemo() -> None:
    """
    Full demo to check class is working
    """
    BibleOrgSysGlobals.introduceProgram( __name__, PROGRAM_NAME_VERSION, LAST_MODIFIED_DATE )

    BiblesFolderpath = Path( '/srv/Bibles/' )


    if 1: # A: demo the file checking code
        testFolder = BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'MyBibleTest/' )
        result1 = MyBibleBibleFileCheck( testFolder )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "TestA1", result1 )
        result2 = MyBibleBibleFileCheck( testFolder, autoLoad=True )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "TestA2", result2 )
        result3 = MyBibleBibleFileCheck( testFolder, autoLoadBooks=True )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "TestA3", result3 )


    if 1: # B: individual modules in the test folder
        testFolder = BiblesFolderpath.joinpath( 'MyBible modules/' )
        names = ('CSLU',)
        for j, name in enumerate( names, start=1 ):
            fullname = name + '.SQLite3'
            pathname = os.path.join( testFolder, fullname )
            if os.path.exists( pathname ):
                indexString = f'B{j}'
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                    vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\nMyBib {indexString}/ Trying {fullname}" )
                testMyBB( indexString, testFolder, fullname )


    if 1: # C: individual modules in the output folder
        testFolder = "BOSOutputFiles/BOS_MyBibleExport"
        names = ("Matigsalug",)
        for j, name in enumerate( names, start=1 ):
            fullname = name + '.SQLite3'
            pathname = os.path.join( testFolder, fullname )
            if os.path.exists( pathname ):
                indexString = f'C{j}'
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                    vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\nMyBib {indexString}/ Trying {fullname}" )
                testMyBB( indexString, testFolder, fullname )


    if 0: # D: all discovered modules in the test folder
        testFolder = BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'theWordRoundtripTestFiles/' )
        foundFolders, foundFiles = [], []
        for something in os.listdir( testFolder ):
            somepath = os.path.join( testFolder, something )
            if os.path.isdir( somepath ): foundFolders.append( something )
            elif os.path.isfile( somepath ) and somepath.endswith('.SQLite3'):
                ignore = False
                somethingUpper = something.upper()
                for rejectStuff in FILENAME_PARTS_TO_REJECT:
                    if rejectStuff in somethingUpper: ignore=True; break
                if ignore: continue
                foundFiles.append( something )

        if BibleOrgSysGlobals.maxProcesses > 1 \
        and not BibleOrgSysGlobals.alreadyMultiprocessing: # Get our subprocesses ready and waiting for work
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\nD: Trying all {len(foundFiles)} discovered modules…" )
            parameters = [('D'+str(j+1),testFolder,filename) for j,filename in enumerate(sorted(foundFiles))]
            BibleOrgSysGlobals.alreadyMultiprocessing = True
            with multiprocessing.Pool( processes=BibleOrgSysGlobals.maxProcesses ) as pool: # start worker processes
                results = pool.starmap( testMyBB, parameters ) # have the pool do our loads
                assert len(results) == len(parameters) # Results (all None) are actually irrelevant to us here
            BibleOrgSysGlobals.alreadyMultiprocessing = False
        else: # Just single threaded
            for j, someFile in enumerate( sorted( foundFiles ), start=1 ):
                indexString = f'D{j}'
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                    vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\nMyBib {indexString}/ Trying {someFile}" )
                #myTestFolder = os.path.join( testFolder, someFolder+'/' )
                testMyBB( indexString, testFolder, someFile )
                #break # only do the first one…temp

    if 1: # E: all discovered modules in the test folder
        testFolder = BiblesFolderpath.joinpath( 'MyBible modules/' )
        foundFolders, foundFiles = [], []
        for something in os.listdir( testFolder ):
            somepath = os.path.join( testFolder, something )
            if os.path.isdir( somepath ): foundFolders.append( something )
            elif os.path.isfile( somepath ) and somepath.endswith('.SQLite3'):
                ignore = False
                somethingUpper = something.upper()
                for rejectStuff in FILENAME_PARTS_TO_REJECT:
                    if rejectStuff in somethingUpper: ignore=True; break
                if ignore: continue
                foundFiles.append( something )

        if BibleOrgSysGlobals.maxProcesses > 1 \
        and not BibleOrgSysGlobals.alreadyMultiprocessing: # Get our subprocesses ready and waiting for work
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\nMyBib E: Trying all {len(foundFiles)} discovered modules…" )
            parameters = [(f'E{j}',testFolder,filename) for j,filename in enumerate(sorted(foundFiles),start=1)]
            BibleOrgSysGlobals.alreadyMultiprocessing = True
            with multiprocessing.Pool( processes=BibleOrgSysGlobals.maxProcesses ) as pool: # start worker processes
                results = pool.starmap( testMyBB, parameters ) # have the pool do our loads
                assert len(results) == len(parameters) # Results (all None) are actually irrelevant to us here
            BibleOrgSysGlobals.alreadyMultiprocessing = False
        else: # Just single threaded
            for j, someFile in enumerate( sorted( foundFiles ), start=1 ):
                indexString = f'E{j}'
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                    vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\nMyBib {indexString}/ Trying {someFile}" )
                #myTestFolder = os.path.join( testFolder, someFolder+'/' )
                testMyBB( indexString, testFolder, someFile )
                #break # only do the first one…temp

    if 1: # F: test the export of various kinds of Bibles
        testFolders = ( os.path.join(
                    os.path.expanduser('~'), 'Logs/'), # Shouldn't have any Bibles here
                    BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'PTX7Test/' ),
                    BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'DBLTest/' ),
                    BiblesFolderpath.joinpath( 'theWord modules/' ),
                    BiblesFolderpath.joinpath( 'Biola Unbound modules/' ),
                    BiblesFolderpath.joinpath( 'EasyWorship Bibles/' ),
                    BiblesFolderpath.joinpath( 'OpenSong Bibles/' ),
                    BiblesFolderpath.joinpath( 'Zefania modules/' ),
                    BiblesFolderpath.joinpath( 'YET modules/' ),
                    BiblesFolderpath.joinpath( 'MyBible modules/' ),
                    Path( '/mnt/HDs/Matigsalug/Bible/MBTV/'),
                    Path( '/srv/AutoProcesses/Processed/' ),
                    BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'USFMTest1/' ), BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'USFMTest2/' ),
                    BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'USFM-OEB/' ), BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'USFM-WEB/' ),
                    BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'ESFMTest1/' ), BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'ESFMTest2/' ),
                    BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'DBLTest/' ),
                    BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'USXTest1/' ), BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'USXTest2/' ),
                    BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'USFXTest1/' ), BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'USFXTest2/' ),
                    BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'USFX-ASV/' ), BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'USFX-WEB/' ),
                    BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'OSISTest1/' ), BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'OSISTest2/' ),
                    BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'ZefaniaTest/' ), BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'HaggaiTest/' ),
                    BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'ZefaniaTest/' ), BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'VerseViewXML/' ),
                    BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'e-SwordTest/' ),
                    BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'MyBibleTest/' ),
                    BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'theWordTest/' ), BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'MySwordTest/' ),
                    BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'YETTest/' ), BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'PDBTest/' ),
                    BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'PierceOnlineBible/' ),
                    BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'EasyWorshipBible/' ),
                    BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'DrupalTest/' ),
                    BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'CSVTest1/' ), BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'CSVTest2/' ),
                    BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'VPLTest1/' ), BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'VPLTest2/' ), BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'VPLTest3/' ),
                    BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH, # Up a level
                    )
        if BibleOrgSysGlobals.maxProcesses > 1 \
        and not BibleOrgSysGlobals.alreadyMultiprocessing: # Get our subprocesses ready and waiting for work
            # This fails with "daemonic processes are not allowed to have children"
            #   -- InternalBible (used by UnknownBible) already uses pools for discovery (and possibly for loading)
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\n\nMyBib F: Export all {len(foundFiles)} discovered Bibles…" )
            parameters = [(f'F{j}',testFolder) for j,testFolder in enumerate(testFolders,start=1)]
            BibleOrgSysGlobals.alreadyMultiprocessing = True
            with multiprocessing.Pool( processes=BibleOrgSysGlobals.maxProcesses ) as pool: # start worker processes
                results = pool.starmap( exportMyBB, parameters ) # have the pool do our loads
                assert len(results) == len(parameters) # Results (all None) are actually irrelevant to us here
            BibleOrgSysGlobals.alreadyMultiprocessing = False
        else: # Just single threaded
            for j, testFolder in enumerate( testFolders, start=1 ):
                indexString = f'F{j}'
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\ntoMyBible {indexString}/ Export MyBible module for {testFolder}…" )
                exportMyBB( indexString, testFolder )
                #uB = UnknownBible( testFolder )
                #result = uB.search( autoLoadAlways=True, autoLoadBooks=True )
                #dPrint( 'Info', DEBUGGING_THIS_MODULE, f"  {indexString} result is: {result}" )
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, uB )
                #try: result.toMyBible()
                #except AttributeError:
                    #errorClass, exceptionInstance, traceback = sys.exc_info()
                    ##dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f'{errorClass!r}  {exceptionInstance!r}  {traceback!r}' )
                    #if "object has no attribute 'toMyBible'" in str(exceptionInstance):
                        #logging.info( "No 'toMyBible()' function to export Bible" ) # Ignore errors
                    #else: # it's some other attribute error in the loadBook function
                        #raise
# end of MyBibleBible.fullDemo

if __name__ == '__main__':
    multiprocessing.freeze_support() # Multiprocessing support for frozen Windows executables

    # Configure basic Bible Organisational System (BOS) set-up
    parser = BibleOrgSysGlobals.setup( SHORT_PROGRAM_NAME, PROGRAM_VERSION, LAST_MODIFIED_DATE )
    BibleOrgSysGlobals.addStandardOptionsAndProcess( parser )

    fullDemo()

    BibleOrgSysGlobals.closedown( PROGRAM_NAME, PROGRAM_VERSION )
# end of MyBibleBible.py
