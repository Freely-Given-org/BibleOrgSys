% Bible2.cls
%   Last modified: 2026-12-17 by RJH (also update date in ProvidesClass below)
%
% XeTeX class for layout of two-column Bibles
%
% Copyright (C) 2013 Robert Hunt
% Author: Robert Hunt <Freely.Given.org+BOS@gmail.com>
% License: See gpl-3.0.txt
%
%   This program is free software: you can redistribute it and/or modify
%   it under the terms of the GNU General Public License as published by
%   the Free Software Foundation, either version 3 of the License, or
%   (at your option) any later version.
%
%   This program is distributed in the hope that it will be useful,
%   but WITHOUT ANY WARRANTY; without even the implied warranty of
%   MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
%   GNU General Public License for more details.
%
%   You should have received a copy of the GNU General Public License
%   along with this program.  If not, see <https://www.gnu.org/licenses/>.

\NeedsTeXFormat{LaTeX2e}
\ProvidesClass{Bible}[2026/12/17 custom Bible class]
\LoadClass{book}
\RequirePackage{xltxtra} % Extra customizations for XeLaTeX -- automatically loads fontspec and xunicode
\RequirePackage{color}
\RequirePackage{lettrine} % Finds lettrine.sty

\RequirePackage{multicol}


\setmainfont[Ligatures=TeX]{Charis SIL}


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
\newcommand{\BibleBook}[1]{
  \newpage
  \centerline{\Huge{#1}}
  \par
}
\newcommand{\BibleBookTableOfContents}{
  \tableofcontents
  \newpage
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
\newcommand{\BibleMainSectionHeading}[1]{\section*{\textcolor{headingColour}{#1}}}
\newcommand{\BibleMainSectionHeadingTwo}[1]{\subsection*{\textcolor{headingColour}{#1}}}
\newcommand{\BibleMainSectionHeadingThree}[1]{\subsection*{\textcolor{headingColour}{#1}}}
\newcommand{\BibleMainSectionHeadingFour}[1]{\subsection*{\textcolor{headingColour}{#1}}}
\newcommand{\BibleSectionHeading}[1]{\subsection*{\textcolor{headingColour}{#1}}}
\newcommand{\BibleSectionHeadingTwo}[1]{\subsubsection*{\textcolor{headingColour}{#1}}}
\newcommand{\BibleSectionHeadingThree}[1]{\subsubsection*{\textcolor{headingColour}{#1}}}
\newcommand{\BibleSectionHeadingFour}[1]{\subsubsection*{\textcolor{headingColour}{#1}}}
\newcommand{\BibleIntroSectionHeading}[1]{\subsection*{#1}}
\newcommand{\BibleIntroSectionHeadingTwo}[1]{\subsubsection*{#1}}
\newcommand{\BibleIntroSectionHeadingThree}[1]{\subsubsection*{#1}}
\newcommand{\BibleIntroSectionHeadingFour}[1]{\subsubsection*{#1}}
\newcommand{\BibleSectionReference}[1]{\par{\centering\emph{#1}\par}}
\newcommand{\BibleSectionCrossReference}[1]{\par{\centering\emph{#1}\par}}
\newcommand{\BibleDescriptiveTitle}[1]{\par{\noindent\emph{#1}\par}} % e.g., Psalm titles
\newcommand{\BibleAcrosticHeading}[1]{\par{\noindent\textbf{#1}\par}}
\newcommand{\BibleSpeaker}[1]{\par{\noindent\emph{#1}\par}}
\newcommand{\BibleChapterDescription}[1]{\par{\noindent\emph{#1}\par}}
\newcommand{\BibleSemanticDivision}[1]{\par\medskip}


% Chapter and verse numbers
\newcommand{\chapterNumber}[1]{%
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
\newcommand{\BibleEndTitleThree}[1]{\par{\centering\large #1\par}}
\newcommand{\BibleEndTitleFour}[1]{\par{\centering\large #1\par}}
\newcommand{\BibleIntroTitle}[1]{\par{\centering\LARGE #1\par}}
\newcommand{\BibleIntroTitleTwo}[1]{\par{\centering\Large #1\par}}
\newcommand{\BibleIntroTitleThree}[1]{\par{\centering\large #1\par}}
\newcommand{\BibleIntroTitleFour}[1]{\par{\centering\large #1\par}}
\newcommand{\BibleIntroMainEndTitle}[1]{\par{\centering\Large #1\par}}
\newcommand{\BibleIntroEndTitleTwo}[1]{\par{\centering\large #1\par}}
\newcommand{\BibleIntroEndTitleThree}[1]{\par{\centering\large #1\par}}
\newcommand{\BibleIntroEndTitleFour}[1]{\par{\centering\large #1\par}}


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
\newcommand{\BibleParagraphStyleIQQQQ}{\BibleParagraph{3em}{2em}}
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
\newcommand{\BibleParagraphStylePIIII}{\BibleParagraph{6em}{1.5em}}
\newcommand{\BibleParagraphStylePH}{\BibleParagraph{1.5em}{-1.5em}}
\newcommand{\BibleParagraphStylePHH}{\BibleParagraph{3em}{-1.5em}}
\newcommand{\BibleParagraphStylePHHH}{\BibleParagraph{4.5em}{-1.5em}}
\newcommand{\BibleParagraphStylePHHHH}{\BibleParagraph{6em}{-1.5em}}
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