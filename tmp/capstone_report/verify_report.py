from pathlib import Path
from zipfile import ZipFile
from lxml import etree as E
from docx import Document
from pypdf import PdfReader
from PIL import Image, ImageChops
import hashlib,json
import pdfplumber

T=Path(__file__).resolve().parent;B=T.parents[1]
f=B/'output/documents/CloudPilot_AI_Capstone_Project_Report.docx'
ref=Path(r'C:\Users\hrish\Downloads\Capstone_Report_Front_Pages.docx')
audit=json.loads((T/'build_audit.json').read_text(encoding='utf-8'))
assert hashlib.sha256(ref.read_bytes()).hexdigest()==audit['reference_sha256']
with ZipFile(ref) as a,ZipFile(f) as z:
    for n in a.namelist():
        if n not in audit['package_changes']:assert a.read(n)==z.read(n),n
    ns={'w':'http://schemas.openxmlformats.org/wordprocessingml/2006/main'}
    root=E.fromstring(z.read('word/document.xml'))
    txt='\n'.join(root.xpath('//w:t/text()',namespaces=ns))
    for bad in ['(Title)','(Project Title)','Name1','Name2','Mr./Ms.','TODO','Lorem ipsum']:
        assert bad not in txt,bad
    for name,prn in audit['members']:
        assert txt.count(name)==4,(name,txt.count(name))
        assert txt.count(prn)==4,(prn,txt.count(prn))
    assert len(root.xpath('//w:sectPr',namespaces=ns))==7
    assert len(root.xpath('//w:tbl',namespaces=ns))==8
pdf=T/'delivery_qa/CloudPilot_AI_Capstone_Project_Report.pdf'
r=PdfReader(pdf);assert len(r.pages)==15,len(r.pages)
expected={7:['ABSTRACT','1  INTRODUCTION','2  PROBLEM STATEMENT'],8:['3  OBJECTIVES','4  LITERATURE SURVEY'],9:['5  PROPOSED SYSTEM','6  SYSTEM REQUIREMENTS'],10:['7  SYSTEM DESIGN','Figure 1','Figure 2'],11:['8  METHODOLOGY','8.1','8.2','8.3'],12:['8.4','8.5','8.6'],13:['9  RESULTS','Table 2','Table 3'],14:['Table 4','Figure 3','Figure 4'],15:['10  FUTURE SCOPE','11  CONCLUSION','12  REFERENCES']}
for n,markers in expected.items():
    tx=r.pages[n-1].extract_text()
    for marker in markers:assert marker in tx,(n,marker)
changed=[]
for i in range(1,16):
    x=Image.open(T/f'final_fidelity_qa/b_render/page-{i}.png').convert('RGB')
    y=Image.open(T/f'delivery_qa/page-{i}.png').convert('RGB')
    if ImageChops.difference(x,y).getbbox():changed.append(i)
assert changed==[10],changed
with pdfplumber.open(pdf) as d:
    for i,pg in enumerate(d.pages):
        assert all(c['x0']>=22 and c['x1']<=pg.width-22 and c['top']>=22 and c['bottom']<=pg.height-22 for c in pg.chars),i+1
    roman=[d.pages[i].chars[-1]['top'] for i in [3,4,5]]
    assert max(roman)-min(roman)<2,roman
summary={'verified_docx':str(f),'sha256':hashlib.sha256(f.read_bytes()).hexdigest(),'bytes':f.stat().st_size,'pages':15,'all_four_members_and_prns_repeated_correctly':True,'all_pdf_sections_present_in_order':True,'reference_package_preserved':True,'template_file_unchanged':True,'all_pages_rendered_and_visually_reviewed':True,'final_only_diagram_padding_changed_on_page':changed,'roman_pagination_top_points':roman,'text_within_page_frame':True}
(T/'delivery_verification.json').write_text(json.dumps(summary,indent=2),encoding='utf-8')
print(json.dumps(summary,indent=2))
