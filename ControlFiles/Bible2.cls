% Bible2.cls
%   Last modified: 2026-12-31 by RJH (also update date in ProvidesClass below)
%
% XeTeX class for layout of two-column Bibles
%
% Copyright (C) 2013 Robert Hunt
% Author: Robert Hunt <Freely.Given.org+BOS@gmail.com>
% This Source Code Form is subject to the terms of the Mozilla Public
% License, v. 2.0. If a copy of the MPL was not distributed with this
% file, You can obtain one at https://mozilla.org/MPL/2.0/.

\NeedsTeXFormat{LaTeX2e}
\ProvidesClass{Bible}[2026/12/31 custom Bible class]
\LoadClass{book}
\RequirePackage{xltxtra} % Extra customizations for XeLaTeX -- automatically loads fontspec and xunicode
\RequirePackage{color}
\RequirePackage{lettrine} % Finds lettrine.sty

\RequirePackage{multicol}


\setmainfont[Ligatures=TeX]{Charis SIL}

% Fonts for any Greek and Hebrew words, because Charis SIL doesn't have all of those characters
%   (uses the first one that's installed, or else just the main font)
\newcommand{\BibleGreekFont}{}
\newcommand{\BibleHebrewFont}{}
\newif\ifBibleFontFound
\newcommand{\BibleTryGreekFont}[1]{\ifBibleFontFound\else\IfFontExistsTF{#1}{\BibleFontFoundtrue\renewfontfamily\BibleGreekFont{#1}}{}\fi}
\newcommand{\BibleTryHebrewFont}[1]{\ifBibleFontFound\else\IfFontExistsTF{#1}{\BibleFontFoundtrue\renewfontfamily\BibleHebrewFont[Script=Hebrew]{#1}}{}\fi}
\BibleTryGreekFont{Gentium Plus}
\BibleTryGreekFont{Gentium}
\BibleTryGreekFont{SBL Greek}
\BibleTryGreekFont{FreeSerif}
\BibleTryGreekFont{DejaVu Serif}
\BibleFontFoundfalse
\BibleTryHebrewFont{Ezra SIL}
\BibleTryHebrewFont{SBL Hebrew}
\BibleTryHebrewFont{Noto Serif Hebrew}
\BibleTryHebrewFont{FreeSerif}
\BibleTryHebrewFont{DejaVu Sans}
\TeXXeTstate=1 % Allow right-to-left text
\DeclareRobustCommand{\BibleGreekText}[1]{{\BibleGreekFont #1}}
\DeclareRobustCommand{\BibleHebrewText}[1]{{\BibleHebrewFont\beginR #1\endR}}

% Fonts for other scripts and for symbols
%   (toTeX only puts \BibleTryScriptFont{script}{options}{font} in the .tex file for the scripts that are used)
\newcommand{\BibleTryScriptFont}[3]{\ifBibleFontFound\else\IfFontExistsTF{#3}{\BibleFontFoundtrue\expandafter\newfontfamily\csname Bible#1Font\endcsname[#2,AutoFakeSlant=0.15]{#3}}{}\fi}
\newcommand{\BibleLineBreakLocale}[1]{\XeTeXlinebreaklocale "#1"\XeTeXlinebreakskip=0pt plus 1pt\relax}
\DeclareRobustCommand{\BibleScriptText}[2]{{\csname Bible#1Font\endcsname #2}}
\DeclareRobustCommand{\BibleRTLScriptText}[2]{{\csname Bible#1Font\endcsname\beginR #2\endR}}
\DeclareRobustCommand{\BibleSymbolText}[1]{\iffontchar\font`#1 #1\else{\csname BibleSymbolFont\endcsname #1}\fi}


% Line breaking
\DeclareRobustCommand{\BibleWordBreak}{\penalty\exhyphenpenalty\hskip0pt\relax} % Used inside long joined words, e.g., the_surface_of
\DeclareRobustCommand{\BibleSyllableBreak}{\discretionary{}{}{}} % For scripts without hyphenation patterns, e.g., Tamil
\DeclareRobustCommand{\BibleHyphenBreak}{\-} % For alphabets without hyphenation patterns, e.g., Cyrillic
\setlength{\emergencystretch}{3em} % Loose lines are better than text in the margin


% Colours
\definecolor{headingColour}{rgb}{1,0.5,0}
\definecolor{verseNumberColour}{rgb}{0,0.5,1}
\definecolor{wordsOfJesusColour}{rgb}{0.8,0,0}


% \newenvironment{center}{\center}


% \RequirePackage{titlesec}

% \titleformat{\section}
%   {\Large\scshape\raggedright}
%   {}{0em}
%   {}
%   [\titlerule]
%
%   \titleformat{\subsection}
%   {\large\scshape\raggedright}
%   {}{0em}
%   {}
%
%   \newcommand{\datedsection}[2]{
%   \section[#1]{#1 \hfill #2}
% }


% Book structure
\newcommand{\BibleBookName}{} % Shown at the top of each page
\newcommand{\BibleHeader}[1]{#1}
\newcommand{\BibleHeaderDirection}{R} % Only used in right-to-left Bibles (and toTeX changes it to L if the book name is in English, etc.)
\newcommand{\BibleBook}[2][]{% The optional parameter is a shorter name for the top of each page
  \newpage
  \renewcommand{\BibleBookName}{#1}
  \ifx\BibleBookName\empty\renewcommand{\BibleBookName}{#2}\fi
  \markboth{\BibleBookName}{\BibleBookName}
  {\centering\Huge #2\par} % Long names can take several lines
}
\makeatletter
\renewcommand{\@pnumwidth}{2em} % Wide enough for three digits
\renewcommand{\@tocrmarg}{3em}
\makeatother
\newcommand{\BibleBookTableOfContents}{
  \pagenumbering{roman} % So that the number of Contents pages doesn't change the page numbers in it
  \tableofcontents
  \newpage
  \pagenumbering{arabic}
  \markboth{\BibleBookName}{\BibleBookName} % Not Contents
}
\newcommand{\BibleTitlePage}{
  \begin{titlepage}
  \begin{center}
}
\newcommand{\BibleTitlePageEnd}{
  \end{center}
  \end{titlepage}
}
\newcommand{\BibleIntro}{
  \par
}
\newcommand{\BibleText}{
  \par
  \begin{multicols}{2}
}
\newcommand{\BibleTextEnd}{
  \end{multicols}
}
\newcommand{\BibleBookEnd}{
  \par
}


% Headings
\newcommand{\BibleHeadingText}[1]{\textcolor{headingColour}{#1}}
\newcommand{\BibleMainSectionHeading}[1]{\section*{\BibleHeadingText{#1}}}
\newcommand{\BibleMainSectionHeadingTwo}[1]{\subsection*{\BibleHeadingText{#1}}}
\newcommand{\BibleMainSectionHeadingThree}[1]{\subsection*{\BibleHeadingText{#1}}}
\newcommand{\BibleSectionHeading}[1]{\subsection*{\BibleHeadingText{#1}}}
\newcommand{\BibleSectionHeadingTwo}[1]{\subsubsection*{\BibleHeadingText{#1}}}
\newcommand{\BibleSectionHeadingThree}[1]{\subsubsection*{\BibleHeadingText{#1}}}
\newcommand{\BibleSectionHeadingFour}[1]{\subsubsection*{\BibleHeadingText{#1}}}
\newcommand{\BibleIntroSectionHeading}[1]{\subsection*{#1}}
\newcommand{\BibleIntroSectionHeadingTwo}[1]{\subsubsection*{#1}}
\newcommand{\BibleSectionReference}[1]{\par{\centering\emph{#1}\par}}
\newcommand{\BibleSectionCrossReference}[1]{\par{\centering\emph{#1}\par}}
\newcommand{\BibleDescriptiveTitle}[1]{\par{\noindent\emph{#1}\par}} % e.g., Psalm titles
\newcommand{\BibleAcrosticHeading}[1]{\par{\noindent\textbf{#1}\par}}
\newcommand{\BibleSpeaker}[1]{\par{\noindent\emph{#1}\par}}
\newcommand{\BibleChapterDescription}[1]{\par{\noindent\emph{#1}\par}}
\newcommand{\BibleSemanticDivision}[1]{\par\medskip}


% Chapter and verse numbers
\newcommand{\BibleChapterLabel}[2]{% The number for the page headers, and the label to display instead of it, e.g., Psalm 3
  \markboth{\BibleBookName\ #1}{\BibleBookName\ #1}%
  \par\medskip{\centering\textbf{#2}\par}\nobreak}
\newcommand{\chapterNumber}[1]{%
  \markboth{\BibleBookName\ #1}{\BibleBookName\ #1}%
  \lettrine[lines=2,nindent=0pt]{#1}{}%
}
\newcommand{\verseNumber}[1]{%
  \textsuperscript{\textcolor{verseNumberColour}{#1}}~%
}


% Titles
\newcommand{\BibleMainTitle}[1]{{\Huge #1\par}}
\newcommand{\BibleTitleTwo}[1]{{\huge #1\par}}
\newcommand{\BibleTitleThree}[1]{{\LARGE #1\par}}
\newcommand{\BibleTitleFour}[1]{{\Large #1\par}}
\newcommand{\BibleMainEndTitle}[1]{\par{\centering\Large #1\par}}
\newcommand{\BibleEndTitleTwo}[1]{\par{\centering\large #1\par}}
\newcommand{\BibleIntroTitle}[1]{\par{\centering\LARGE #1\par}}
\newcommand{\BibleIntroTitleTwo}[1]{\par{\centering\Large #1\par}}
\newcommand{\BibleIntroTitleThree}[1]{\par{\centering\large #1\par}}
\newcommand{\BibleIntroTitleFour}[1]{\par{\centering\large #1\par}}
\newcommand{\BibleIntroMainEndTitle}[1]{\par{\centering\Large #1\par}}
\newcommand{\BibleIntroEndTitleTwo}[1]{\par{\centering\large #1\par}}


% Paragraph styles
%   \BibleParagraph{whole paragraph indent}{extra first line indent}
\newcommand{\BibleParagraph}[2]{\par\hangindent=#1\hangafter=0\noindent\hspace*{#2}}
\newcommand{\BibleRightParagraph}{\par\noindent\hfill}
\newcommand{\BibleBlankLine}{\par\medskip}
\newcommand{\BibleTableCellSeparator}{\quad}
% Introduction
\newcommand{\BibleParagraphStyleIP}{\BibleParagraph{0em}{1.5em}}
\newcommand{\BibleParagraphStyleIPI}{\BibleParagraph{1.5em}{1.5em}}
\newcommand{\BibleParagraphStyleIM}{\BibleParagraph{0em}{0em}}
\newcommand{\BibleParagraphStyleIMI}{\BibleParagraph{1.5em}{0em}}
\newcommand{\BibleParagraphStyleIPQ}{\BibleParagraph{1.5em}{1.5em}}
\newcommand{\BibleParagraphStyleIMQ}{\BibleParagraph{1.5em}{0em}}
\newcommand{\BibleParagraphStyleIPR}{\BibleRightParagraph}
\newcommand{\BibleParagraphStyleIPC}{\BibleParagraph{0em}{0em}}
\newcommand{\BibleParagraphStyleIQ}{\BibleParagraph{3em}{-1em}}
\newcommand{\BibleParagraphStyleIQQ}{\BibleParagraph{3em}{0em}}
\newcommand{\BibleParagraphStyleIQQQ}{\BibleParagraph{3em}{1em}}
\newcommand{\BibleParagraphStyleIOT}{\BibleParagraph{0em}{0em}}
\newcommand{\BibleParagraphStyleIO}{\BibleParagraph{1.5em}{0em}}
\newcommand{\BibleParagraphStyleIOO}{\BibleParagraph{3em}{0em}}
\newcommand{\BibleParagraphStyleIOOO}{\BibleParagraph{4.5em}{0em}}
\newcommand{\BibleParagraphStyleIOOOO}{\BibleParagraph{6em}{0em}}
\newcommand{\BibleParagraphStyleIEX}{\BibleParagraph{0em}{1.5em}}
\newcommand{\BibleParagraphStyleILI}{\BibleParagraph{3em}{-1.5em}}
\newcommand{\BibleParagraphStyleILII}{\BibleParagraph{4.5em}{-1.5em}}
% Text
\newcommand{\BibleParagraphStyleP}{\BibleParagraph{0em}{1.5em}}
\newcommand{\BibleParagraphStyleM}{\BibleParagraph{0em}{0em}}
\newcommand{\BibleParagraphStylePO}{\BibleParagraph{0em}{1.5em}}
\newcommand{\BibleParagraphStylePC}{\BibleParagraph{0em}{0em}}
\newcommand{\BibleParagraphStylePR}{\BibleRightParagraph}
\newcommand{\BibleParagraphStyleCLS}{\BibleRightParagraph}
\newcommand{\BibleParagraphStyleLIT}{\BibleRightParagraph}
\newcommand{\BibleParagraphStyleNB}{} % Continue the previous paragraph
\newcommand{\BibleParagraphStyleMI}{\BibleParagraph{1.5em}{0em}}
\newcommand{\BibleParagraphStylePI}{\BibleParagraph{1.5em}{1.5em}}
\newcommand{\BibleParagraphStylePII}{\BibleParagraph{3em}{1.5em}}
\newcommand{\BibleParagraphStylePIII}{\BibleParagraph{4.5em}{1.5em}}
\newcommand{\BibleParagraphStylePH}{\BibleParagraph{1.5em}{-1.5em}}
\newcommand{\BibleParagraphStylePHH}{\BibleParagraph{3em}{-1.5em}}
\newcommand{\BibleParagraphStylePHHH}{\BibleParagraph{4.5em}{-1.5em}}
\newcommand{\BibleParagraphStylePM}{\BibleParagraph{1.5em}{1.5em}}
\newcommand{\BibleParagraphStylePMO}{\BibleParagraph{1.5em}{0em}}
\newcommand{\BibleParagraphStylePMC}{\BibleParagraph{1.5em}{0em}}
\newcommand{\BibleParagraphStylePMR}{\BibleRightParagraph}
\newcommand{\BibleParagraphStyleQ}{\BibleParagraph{3em}{-1em}}
\newcommand{\BibleParagraphStyleQQ}{\BibleParagraph{3em}{0em}}
\newcommand{\BibleParagraphStyleQQQ}{\BibleParagraph{3em}{1em}}
\newcommand{\BibleParagraphStyleQQQQ}{\BibleParagraph{3em}{2em}}
\newcommand{\BibleParagraphStyleQR}{\BibleRightParagraph}
\newcommand{\BibleParagraphStyleQC}{\BibleParagraph{3em}{0em}}
\newcommand{\BibleParagraphStyleQD}{\BibleParagraph{0em}{0em}}
\newcommand{\BibleParagraphStyleQM}{\BibleParagraph{1em}{0em}}
\newcommand{\BibleParagraphStyleQMM}{\BibleParagraph{2em}{0em}}
\newcommand{\BibleParagraphStyleQMMM}{\BibleParagraph{3em}{0em}}
\newcommand{\BibleParagraphStyleLH}{\BibleParagraph{0em}{0em}}
\newcommand{\BibleParagraphStyleLF}{\BibleParagraph{0em}{0em}}
\newcommand{\BibleParagraphStyleLI}{\BibleParagraph{3em}{-1.5em}}
\newcommand{\BibleParagraphStyleLII}{\BibleParagraph{4.5em}{-1.5em}}
\newcommand{\BibleParagraphStyleLIII}{\BibleParagraph{6em}{-1.5em}}
\newcommand{\BibleParagraphStyleLIIII}{\BibleParagraph{7.5em}{-1.5em}}
\newcommand{\BibleParagraphStyleLIM}{\BibleParagraph{4.5em}{-1.5em}}
\newcommand{\BibleParagraphStyleLIMM}{\BibleParagraph{6em}{-1.5em}}
\newcommand{\BibleParagraphStyleTR}{\BibleParagraph{0em}{0em}}


% Biblical character styles
\newcommand{\BibleCharacterStyleADD}[1]{\textit{#1}} % Added words
\newcommand{\BibleCharacterStyleBD}[1]{\textbf{#1}}
\newcommand{\BibleCharacterStyleBDIT}[1]{\textbf{\textit{#1}}}
\newcommand{\BibleCharacterStyleBK}[1]{\emph{#1}} % Book name
\newcommand{\BibleCharacterStyleCA}[1]{(#1)} % Alternate chapter number
\newcommand{\BibleCharacterStyleEM}[1]{\emph{#1}}
\newcommand{\BibleCharacterStyleIOR}[1]{#1} % Introduction outline reference range
\newcommand{\BibleCharacterStyleIT}[1]{\textit{#1}}
\newcommand{\BibleCharacterStyleKW}[1]{\textbf{#1}} % Keyword
\newcommand{\BibleCharacterStyleND}[1]{\textsc{#1}} % Name of deity
\newcommand{\BibleCharacterStyleNO}[1]{\textnormal{#1}}
\newcommand{\BibleCharacterStyleQAC}[1]{\textbf{#1}} % Acrostic letter
\newcommand{\BibleCharacterStyleQS}[1]{\emph{#1}} % Selah
\newcommand{\BibleCharacterStyleQT}[1]{\textit{#1}} % Quoted text
\newcommand{\BibleCharacterStyleSC}[1]{\textsc{#1}}
\newcommand{\BibleCharacterStyleSIG}[1]{\textit{#1}} % Signature
\newcommand{\BibleCharacterStyleSUP}[1]{\textsuperscript{#1}}
\newcommand{\BibleCharacterStyleTL}[1]{\textit{#1}} % Transliterated words
\newcommand{\BibleCharacterStyleVA}[1]{\textsuperscript{(#1)}} % Alternate verse number
\newcommand{\BibleCharacterStyleWJ}[1]{\textcolor{wordsOfJesusColour}{#1}} % Words of Jesus


% Biblical footnotes and cross-references
\newcommand{\BibleFootnote}[1]{\footnote{#1}}
\newcommand{\BibleFootnoteAnchor}[1]{\textbf{#1} }
\newcommand{\BibleCrossReference}[1]{\footnote{#1}}
\newcommand{\BibleCrossReferenceAnchor}[1]{\textbf{#1} }


% Right-to-left Bibles
%   (toTeX puts this in the preamble of the .tex file if most of the text is right-to-left.)
%   The bidi package would do this and more, but it's often not installed.
%   Colours have to belong to the font, because XeTeX puts the parts of a right-to-left line into the PDF in the wrong order for \textcolor.
\newcommand{\BibleFontColour}{} % So that it's kept when the font changes inside the coloured text
\DeclareRobustCommand{\BibleColouredText}[2]{{\renewcommand{\BibleFontColour}{\addfontfeatures{Color=#1}}\BibleFontColour #2}}
\DeclareRobustCommand{\BibleLTRText}[1]{\beginL #1\endL} % Several words in English, etc.
\makeatletter
\newcommand{\BibleRightToLeft}{
  \AddToHook{para/begin}{\beginR} % XeTeX ends it at the end of the paragraph
  \ifdefined\RLmulticolcolumns\RLmulticolcolumns\fi % Only loaded for the two-column style
  \DeclareRobustCommand{\BibleHebrewText}[1]{{\BibleHebrewFont\BibleFontColour\beginR ##1\endR}}
  \DeclareRobustCommand{\BibleRTLScriptText}[2]{{\csname Bible##1Font\endcsname\BibleFontColour\beginR ##2\endR}}
  \renewcommand{\BibleParagraph}[2]{\par\hangindent=-##1\hangafter=0\noindent\hspace*{##2}}
  \renewcommand{\BibleHeader}[1]{\csname begin\BibleHeaderDirection\endcsname ##1\csname end\BibleHeaderDirection\endcsname}
  \renewcommand{\BibleHeadingText}[1]{\BibleColouredText{FF8000}{##1}}
  \renewcommand{\BibleCharacterStyleWJ}[1]{\BibleColouredText{CC0000}{##1}}
  \renewcommand{\verseNumber}[1]{\textsuperscript{\BibleColouredText{0080FF}{##1}}~}
  \renewcommand{\BibleChapterLabel}[2]{%
    \markboth{\BibleHeader{\BibleBookName\ ##1}}{\BibleHeader{\BibleBookName\ ##1}}%
    \par\medskip{\centering\textbf{##2}\par}\nobreak}
  \renewcommand{\chapterNumber}[1]{% A drop capital would be on the wrong side
    \markboth{\BibleHeader{\BibleBookName\ ##1}}{\BibleHeader{\BibleBookName\ ##1}}%
    {\Huge ##1}~}
  \renewcommand{\footnoterule}{\kern-3pt\hbox to\columnwidth{\hfil\vrule width .4\columnwidth height .4pt}\kern 2.6pt}
  \renewcommand*{\l@section}[2]{{\parindent=0pt\parfillskip=0pt\leavevmode ##1\nobreak\leaders\hbox{$\m@th\mkern 4.5mu\hbox{.}\mkern 4.5mu$}\hfill\nobreak\hbox to\@pnumwidth{##2\hss}\par}}
}
\makeatother


% Figures (just the caption for now)
\newcommand{\BibleFigure}[1]{\footnote{#1}}


% \newcommand{\contact}[5]{
%     #1 {\large\textperiodcentered} #2 {\large\textperiodcentered} #3
%     {\Large} #4 \ {\Large} #5
% }
%
% \newcommand{\longcontact}[5]{
%     \center{#1 \hfill {\large\textperiodcentered} \hfill #2 \hfill {\large\textperiodcentered} \hfill #3}
%     \center{ {\Large} #4 \hfill {\Large} #5}
% }
%
% \newcommand{\workitems}[3]{
%     \begin{itemize}
%     \item #1
%     \item #2
%     \item #3
%     \end{itemize}
% }

% end of Bible2.cls