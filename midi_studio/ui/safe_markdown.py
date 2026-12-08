"""Shared inert Qt Markdown rendering for reports and chat."""
from PySide6.QtGui import QTextDocument, QTextCursor, QTextCharFormat


class InertMarkdownDocument(QTextDocument):
    """Never delegate document resource lookup to Qt or the widget."""

    def loadResource(self, resource_type, url):
        return None


def render_markdown(document, source):
    features = QTextDocument.MarkdownFeature
    document.setMarkdown(
        source, features.MarkdownDialectGitHub | features.MarkdownNoHTML
    )
    # Remove active anchor metadata and replace image objects with inert text.
    edits = []
    block = document.begin()
    while block.isValid():
        iterator = block.begin()
        while not iterator.atEnd():
            fragment = iterator.fragment()
            if fragment.isValid():
                fmt = fragment.charFormat()
                if fmt.isImageFormat() or fmt.isAnchor():
                    edits.append((fragment.position(), fragment.length(), fmt))
            iterator += 1
        block = block.next()
    cursor = QTextCursor(document)
    for position, length, fmt in reversed(edits):
        cursor.setPosition(position)
        cursor.setPosition(position + length, QTextCursor.MoveMode.KeepAnchor)
        if fmt.isImageFormat():
            cursor.insertText("[Image omitted]", QTextCharFormat())
        else:
            fmt.setAnchor(False)
            fmt.setAnchorHref("")
            fmt.setAnchorNames([])
            cursor.setCharFormat(fmt)
