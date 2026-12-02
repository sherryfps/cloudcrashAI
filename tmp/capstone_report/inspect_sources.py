from pathlib import Path
import zipfile, json, hashlib
from lxml import etree
from docx import Document
from pypdf import PdfReader
from pdf2image import convert_from_path

ROOT=Path(__file__).resolve().parent
ROOT.mkdir(parents=True,exist_ok=True)
sources=[Path(r'C:\Users\hrish\Downloads\Capstone_Report_Front_Pages.docx'),Path(r'C:\Users\hrish\Downloads\Capstone_Report_format (1).pdf')]
d=Document(sources[0])
ns={'w':'http://schemas.openxmlformats.org/wordprocessingml/2006/main'}
lines=[]
for i,p in enumerate(d.paragraphs):
    runs=[{'text':r.text,'font':r.font.name,'size':r.font.size.pt if r.font.size else None,'bold':r.bold} for r in p.runs]
    lines.append({'i':i,'text':p.text,'style':p.style.name,'alignment':str(p.alignment),'before':str(p.paragraph_format.space_before),'after':str(p.paragraph_format.space_after),'line':str(p.paragraph_format.line_spacing),'runs':runs})
info={'paragraphs':lines,'tables':[[[c.text for c in row.cells] for row in t.rows] for t in d.tables], 'sections':[{'width':s.page_width.inches,'height':s.page_height.inches,'left':s.left_margin.inches,'right':s.right_margin.inches,'top':s.top_margin.inches,'bottom':s.bottom_margin.inches,'header':s.header_distance.inches,'footer':s.footer_distance.inches,'type':str(s.start_type)} for s in d.sections]}
(ROOT/'docx_structure.json').write_text(json.dumps(info,indent=2),encoding='utf-8')
with zipfile.ZipFile(sources[0]) as z:
    inv=[{'path':n,'size':len(z.read(n)),'sha256':hashlib.sha256(z.read(n)).hexdigest()} for n in z.namelist()]
    (ROOT/'package_inventory.json').write_text(json.dumps(inv,indent=2),encoding='utf-8')
    for n in z.namelist():
        if n.startswith('word/media/'):
            (ROOT/Path(n).name).write_bytes(z.read(n))
    (ROOT/'reference_document.xml').write_bytes(z.read('word/document.xml'))
pdf=PdfReader(sources[1]); texts=[]
out=ROOT/'pdf_reference';out.mkdir(exist_ok=True)
for i,p in enumerate(pdf.pages):
    texts.append(f'\n=== PAGE {i+1} ===\n'+p.extract_text())
(ROOT/'pdf_text.txt').write_text(''.join(texts),encoding='utf-8')
print('PDF pages',len(pdf.pages))
print(''.join(texts))
print('DOCX sections',info['sections'])
for p in lines:
    print(p['i'],p['style'],repr(p['text']))
print('Tables',info['tables'])
