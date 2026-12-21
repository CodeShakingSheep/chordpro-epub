#!python3
# -*- encoding: utf-8 -*-

# Copyright(c) 2019-2023 Paul Ferrand

# Permission is hereby granted, free of charge, to any person obtaining a copy
# of this software and associated documentation files(the "Software"), to deal
# in the Software without restriction, including without limitation the rights
# to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
# copies of the Software, and to permit persons to whom the Software is
# furnished to do so, subject to the following conditions:

# The above copyright notice and this permission notice shall be included in all
# copies or substantial portions of the Software.

# THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
# IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
# FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
# AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
# LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
# OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
# SOFTWARE.

import logging
from enum import Enum
from html.parser import HTMLParser

import pyparsing as pp
import html
import shlex
import re

class GridHTMLParser(HTMLParser):
    """Allow safe inline HTML in grid chord cells."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.output = []

    def handle_starttag(self, tag, attrs):
        if tag.lower() == "span":
            color = dict(attrs).get("color", "")

            if re.fullmatch(
                r"(?:[a-zA-Z]+|#[0-9a-fA-F]{3,8})",
                color
            ):
                self.output.append(
                    f'<span style="color:{color}">'
                )
            else:
                self.output.append("<span>")

        else:
            self.output.append(
                html.escape(self.get_starttag_text())
            )

    def handle_endtag(self, tag):
        if tag.lower() == "span":
            self.output.append("</span>")
        else:
            self.output.append(
                html.escape(f"</{tag}>")
            )

    def handle_data(self, data):
        self.output.append(html.escape(data))

    def handle_entityref(self, name):
        self.output.append(f"&amp;{name};")

    def get_html(self):
        return "".join(self.output)


def render_grid_html(value, transpose=0):
    # Transpose chord names while preserving surrounding HTML.
    if transpose:
        value = re.sub(
            r'(?<![A-Za-z0-9])([A-G](?:#|b)?'
            r'(?:m|maj|min|dim|aug|sus|add)?'
            r'[0-9]*(?:[#b][0-9]+)?'
            r'(?:/[A-G](?:#|b)?)?)',
            lambda match: transpose_chord(match.group(1), transpose),
            value
        )

    # Convert ChordPro color spans to HTML.
    value = re.sub(
        r'<span\s+color=["\']([^"\']+)["\']\s*>',
        r'<span style="color: \1">',
        value,
        flags=re.IGNORECASE
    )

    return value

def grid_to_html(grid: str, transpose: int = 0) -> str:
    """Convert a ChordPro grid block into beat-aligned HTML."""

    shape_match = re.search(
        r'\bshape\s*=\s*["\'](\d+)x(\d+)["\']',
        grid
    )
    measure_size = int(shape_match.group(2)) if shape_match else 4

    rows = []

    for line in grid.splitlines():
        line = line.strip().rstrip("\\").strip()
        line = line.replace(r"\|", "|")
        line = line.replace(r"\<", "<").replace(r"\>", ">")
        line = line.replace(r"\*", "*")

        if "|" not in line:
            continue

        measures = [
            part.strip()
            for part in line.split("|")[1:-1]
        ]

        if not measures:
            continue

        # Detect and remove the optional strumming marker.
        is_strumming = measures[0].lower().startswith("s ")
        if is_strumming:
            measures[0] = measures[0][1:].strip()

        measure_cells = [
            [
                re.sub(r"^\\?\*", "", token) if re.match(r"^\\?\*\d+$", token) else token
                for token in re.findall(r'<span\b[^>]*>.*?</span>|\S+', measure)
            ]
            for measure in measures
        ]

        first_token = next(
            (
                cell
                for measure in measure_cells
                for cell in measure
            ),
            ""
        )

        if is_strumming:
            row_type = "strumming"
        elif first_token.startswith("*"):
            row_type = "beats"
        else:
            row_type = "chords"

        rows.append({
            "type": row_type,
            "measures": measure_cells
        })

    if not rows:
        return ""

    measure_count = max(
        len(row["measures"]) for row in rows
    )

    def get_cell(row, measure, beat):
        measures = row["measures"]

        if measure >= len(measures):
            return ""

        cells = measures[measure]

        if beat >= len(cells):
            return ""

        return cells[beat]

    def render_strumming(value):
        if not value or value == ".":
            return ""

        value = value.replace("*", "")

        arrows = {
            "dn": ("↓", False, False),
            "d":  ("↓", False, False),
            "u":  ("↑", False, False),
            "up": ("↑", False, False),
            "d+": ("↓", True, False),
            "u+": ("↑", True, False),
            "dx": ("↓", False, True),
            "ux": ("↑", False, True),
        }

        parts = [
            part.strip().lower()
            for part in value.split("~")
        ]

        # Every beat has exactly four subdivision positions.
        parts = (parts + ["."] * 4)[:4]

        output = []

        for part in parts:
            if part == ".":
                output.append(
                    '<span class="grid-arrow-slot"></span>'
                )
                continue

            arrow, thick, marker = arrows.get(
                part,
                (html.escape(part), False, False)
            )

            classes = ["grid-arrow"]

            if thick:
                classes.append("grid-arrow-thick")

            if marker:
                classes.append("grid-arrow-x")

            if arrow == "↓":
                classes.append("grid-arrow-down")
            elif arrow == "↑":
                classes.append("grid-arrow-up")

            output.append(
                '<span class="grid-arrow-slot">'
                f'<span class="{" ".join(classes)}">{arrow}</span>'
                '</span>'
            )

        return (
            '<span class="grid-arrow-group">'
            + "".join(output)
            + '</span>'
        )

    def render_cell(value, row_type):
        value = value.strip()

        if value == ".":
            return ""

        if row_type == "beats":
            return html.escape(value.lstrip("\\*"))

        if row_type == "strumming":
            return render_strumming(value)

        return f'<span class="grid-chord">{render_grid_html(value, transpose)}</span>'

    output = ['<div class="chordpro-grid">']
    output.append('<table class="grid-table">')

    for row in rows:
        row_type = row["type"]

        output.append(
            f'<tr class="grid-{row_type}">'
        )

        for measure in range(measure_count):
            for beat in range(measure_size):
                value = get_cell(row, measure, beat)
                content = render_cell(value, row_type)

                classes = ["grid-cell"]

                if beat == 0:
                    classes.append("grid-measure-start")

                if measure == measure_count - 1 and beat == measure_size - 1:
                    classes.append("grid-end")

                output.append(
                    f'<td class="{" ".join(classes)}">'
                    f'{content}'
                    '</td>'
                )

        output.append("</tr>")

    output.append("</table>")
    output.append("</div>")

    return "\n".join(output)

def expand_chorus_references(song):
    directive = re.compile(
        r"\{\s*(start_of_chorus|soc|end_of_chorus|eoc|chorus)"
        r"(?:\s*:[^}]*)?\s*\}",
        re.IGNORECASE
    )

    output = []
    saved_chorus = None
    chorus_start = None
    last_pos = 0

    for match in directive.finditer(song):
        token = match.group(1).lower()

        output.append(song[last_pos:match.start()])

        if token in ("start_of_chorus", "soc"):
            chorus_start = match.end()
            output.append(match.group())

        elif token in ("end_of_chorus", "eoc"):
            if chorus_start is not None:
                saved_chorus = song[chorus_start:match.start()].strip("\r\n")
                chorus_start = None

            output.append(match.group())

        elif token == "chorus":
            if saved_chorus is not None:
                output.append(saved_chorus)
            else:
                output.append(match.group())

        last_pos = match.end()

    output.append(song[last_pos:])

    return "".join(output)

def transpose_chord(chord, semitones):
    """Transpose a chord name by a number of semitones."""

    if not semitones or chord.upper() in ("N.C.", "NC"):
        return chord

    notes = {
        "C": 0, "C#": 1, "Db": 1,
        "D": 2, "D#": 3, "Eb": 3,
        "E": 4, "F": 5, "F#": 6,
        "Gb": 6, "G": 7, "G#": 8,
        "Ab": 8, "A": 9, "A#": 10,
        "Bb": 10, "B": 11,
    }

    sharp_names = [
        "C", "C#", "D", "D#", "E", "F",
        "F#", "G", "G#", "A", "A#", "B"
    ]

    def transpose_note(note):
        match = re.fullmatch(r"([A-G](?:#|b)?)", note)

        if not match or note not in notes:
            return note

        return sharp_names[(notes[note] + semitones) % 12]

    # Handle slash chords, e.g. C/E or Dm/F#.
    parts = chord.split("/")

    match = re.match(r"^([A-G](?:#|b)?)(.*)$", parts[0])

    if not match:
        return chord

    root, suffix = match.groups()
    new_root = transpose_note(root)

    if len(parts) > 1:
        bass_match = re.match(r"^([A-G](?:#|b)?)(.*)$", parts[1])

        if bass_match:
            bass_root, bass_suffix = bass_match.groups()
            parts[1] = transpose_note(bass_root) + bass_suffix

    parts[0] = new_root + suffix

    return "/".join(parts)

def chordpro2html(song: str, wrap_chords: bool = True, image_handler=None) -> str:
    """Converts a ChordPro file to HTML

    Args:
        song (str): The ChordPro file content
        wrap_chords (bool, optional): Wrap chords. Defaults to True.

    Returns:
        str: the HTML formatted ChordPro file
    """
    song = expand_chorus_references(song)

    transpose_match = re.search(
        r"\{\s*transpose\s*:\s*([+-]?\d+)\s*\}",
        song,
        re.IGNORECASE
    )

    transpose = int(transpose_match.group(1)) if transpose_match else 0

    # Remove transpose directives so they are not parsed as song text.
    song = re.sub(
        r"\{\s*transpose\s*:\s*[+-]?\d+\s*\}",
        "",
        song,
        flags=re.IGNORECASE
    )

    song = "".join(
        line
        for line in song.splitlines(keepends=True)
        if not line.lstrip().startswith("#")
    )
    
    title = "Unknown Title"
    artist = "Unknown Artist"
    output = ""

    SongState = Enum("SongState", "NONE VERSE CHORUS TAB BRIDGE")
    song_state = SongState.NONE
    text_buffer = ""

    # pyparsing parse-action handler

    def handle_image_directive(t):
        try:
            parts = shlex.split(t[1].strip())
            attrs = {}

            for part in parts:
                key, separator, value = part.partition("=")
                if separator:
                    attrs[key.lower()] = value

            if not attrs.get("src"):
                logging.warning("Image directive without src attribute")
                return ""

            if image_handler:
                return image_handler(attrs)

            # Fallback when no image handler is provided
            allowed = ("src", "height", "width", "alt")
            rendered = " ".join(
                f'{key}="{html.escape(attrs[key], quote=True)}"'
                for key in allowed if key in attrs
            )
            return f"<img {rendered} />"

        except ValueError as error:
            logging.warning(f"Could not parse image directive: {error}")
            return ""

    def div(cls, content):
        return f'<div class="{cls}">{content}</div>'

    def handle_empty_line(t):  # switch-bak songState
        nonlocal song_state
        if song_state == SongState.VERSE:  # reset from default state
            song_state = SongState.NONE
            return "</div>\n<br>"
        else:
            return "<br>"

    def handle_song_line(t):  # postponed handling of total line
        nonlocal text_buffer, song_state
        line_has_text = len(text_buffer.strip()) > 0
        text_buffer = ""  # not needed any longer
        line = ""  # prepare output-line

        if song_state == SongState.NONE:  # default state!
            song_state = SongState.VERSE
            line += '<div class="verse">'

        line += '<div class="songline">'

        for item in t:
            if not all(key in ["text", "chord"] for key in item.keys()):
                logging.info(f"Unexpected keys in item: {list(item.keys())}")
                continue

            if "chord" in item:
                chord_name = item.chord[1:-1]
                chord_name = transpose_chord(chord_name, transpose)

                chord = (
                    f"[{chord_name}]"
                    if wrap_chords
                    else chord_name
                )
                chord_div = div("chord", chord)

            text = ""
            text_div = ""

            if line_has_text:
                if "text" not in item:
                    text = "&nbsp;"
                else:
                    text = item.text
                    if text and text[-1].isspace():
                        text = text[:-1] + "&nbsp;"

                text_div = div("text", text)

            if "chord" in item:
                if text:
                    line += div("chordbox", chord_div + text_div)
                else:
                    line += div("chordbox", chord_div)
            elif text_div:
                line += div("chordbox", text_div)

        line += "</div>"  # ...songLine
        return line

    def handle_text(t):  # store text in shadow buffer for later analysis
        nonlocal text_buffer
        text_buffer += t[0]
        return t

    def handle_env_directive(t):  # switch songState
        nonlocal song_state
        token = t[0].strip().lower()
        str_return = ""

        if song_state != SongState.NONE:  # force switching!
            song_state = SongState.NONE
            str_return += "</div>"

        if token in ["start_of_chorus", "soc"]:
            song_state = SongState.CHORUS
            str_return += '<div class="chorus">'
        elif token in ["start_of_tab", "sot"]:
            song_state = SongState.TAB
            str_return += '<div class="tab">'

        return str_return

    def handle_form_directive(t):  # only comments so far....
        token = t[0].strip().lower()
        arg = t[1].strip()
        if token in ["comment", "c"]:
            arg = arg.replace("\n", "<br>")
            return div("comment", arg)
        elif token in ["comment_box", "cb"]:
            arg = arg.replace("\n", "<br>")
            return div("commentbox", arg)
        else:  # unhandled...
            logging.info(f"Unhandled form directive: {t.dump()}")

    def handle_meta_directive(t):
        nonlocal title, artist
        token = t[0].strip().lower()
        arg = t[1].strip()
        if token in ["title", "t"]:
            title = arg
            return div("title", arg)
        elif token in ["artist", "a"]:
            artist = arg
            return div("artist", arg)
        else:  # unhandled...
            logging.info(f"Unhandled meta directive: {t.dump()}")

    def handle_grid(t):
        return grid_to_html(t[0], transpose=transpose)

    # pyparsing grammar definition: directives
    pp.ParserElement.setDefaultWhitespaceChars("")

    # lyricCharSet = pp.alphanums+pp.alphas8bit+",-_:;.!?#+*^°§$%&/|()='`´\\\"\t "
    # everything but "{}[]"
    lyric_char_set = pp.pyparsing_unicode.Latin1.printables + "\t "
    chord_char_set = pp.alphanums + " -#(%)/='`´."

    cmd = pp.oneOf("title t artist a")
    arg = pp.SkipTo("}")
    meta_directive = pp.Suppress("{") + cmd + pp.Suppress(":") + arg
    meta_directive.setParseAction(handle_meta_directive)

    cmd = pp.oneOf("comment c comment_box cb")
    arg = pp.SkipTo("}")
    form_directive = pp.Suppress("{") + cmd + pp.Suppress(":") + arg
    form_directive.setParseAction(handle_form_directive)

    cmd = pp.oneOf(
        "start_of_chorus soc end_of_chorus eoc "
        "start_of_tab sot end_of_tab eot"
    )

    env_directive = (
        pp.Suppress("{")
        + cmd
        + pp.Optional(pp.Suppress(":") + pp.SkipTo("}"))
        + pp.Suppress("}")
    )
    env_directive.setParseAction(handle_env_directive)
    image_directive = (
        pp.Suppress("{")
        + pp.Keyword("image")
        + pp.SkipTo("}")
    )
    image_directive.setParseAction(handle_image_directive)
    
    # ChordPro grid blocks.
    grid_block = pp.Regex(
        r"\{start_of_grid\b[^}]*\}.*?\{end_of_grid\}",
        flags=re.DOTALL
    )
    grid_block.setParseAction(handle_grid)

    directives = meta_directive | form_directive | env_directive | image_directive

    # pyparsing grammar definition: chordlines

    white_spaces = pp.Word(" \t")
    empty_line = pp.LineStart() + pp.Optional(white_spaces) + pp.LineEnd()  # incl. whiteSpaces
    empty_line.setParseAction(handle_empty_line)

    line_start = pp.LineStart()
    line_end = pp.Suppress(pp.LineEnd())  ####### needs Unix type line-endings (at the moment...)

    chord = pp.Combine("[" + pp.Word(chord_char_set) + "]")  # leave square brackets there....
    text = pp.Word(lyric_char_set, excludeChars="[]{}")
    text.setParseAction(handle_text)

    chord_box = pp.Group(
        (chord("chord") + white_spaces("text"))  # Lone chord with white space afterwards
        | (chord("chord") + text("text"))  # standard chordbox with chord AND text
        | chord("chord")  # single chord w/o text
        | text("text")  # single text w/o chord
    )

    song_line = line_start + pp.OneOrMore(chord_box) + line_end
    song_line.setParseAction(handle_song_line)

    markup = (
        grid_block | empty_line | song_line | directives
    )  # >emptyLine< MUST be bofore >songLine< to catch emptyLine-action

    for result in markup.searchString(song):
        output += result[0] + "\n"

    # logging.info(output)
    return output, title, artist
