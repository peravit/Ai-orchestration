"""Export a local generated draft in a separate invisible Word instance."""
import sys
from pathlib import Path
import win32com.client

directory=Path(sys.argv[1]).resolve()
word=win32com.client.DispatchEx("Word.Application")
original=word.Options.UpdateLinksAtOpen
try:
    word.Visible=False
    word.DisplayAlerts=0
    word.AutomationSecurity=3
    word.Options.UpdateLinksAtOpen=False
    doc=word.Documents.Open(str(directory/"Final_Proposal.docx"),ReadOnly=True,
                            AddToRecentFiles=False,ConfirmConversions=False,Visible=False)
    try:
        doc.ExportAsFixedFormat(str(directory/"Final_Proposal.pdf"),17,OpenAfterExport=False)
    finally:
        doc.Close(False)
finally:
    word.Options.UpdateLinksAtOpen=original
    word.Quit(False)
