from pathlib import Path
import re, html
from reportlab.platypus import BaseDocTemplate, PageTemplate, Frame, Paragraph, Spacer, Table, TableStyle, PageBreak, KeepTogether
from reportlab.platypus.tableofcontents import TableOfContents
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.pdfbase.pdfmetrics import stringWidth

ROOT=Path('outputs/Week4_Research_Package')
NAVY=colors.HexColor('#143047'); TEAL=colors.HexColor('#16746F')
MUTED=colors.HexColor('#526675'); LINE=colors.HexColor('#D5DFE4')
PAGE_W,PAGE_H=A4
MARGIN=48
WIDTH=PAGE_W-2*MARGIN
styles=getSampleStyleSheet()
styles.add(ParagraphStyle(name='ReportTitle',fontName='Helvetica-Bold',fontSize=26,leading=31,textColor=NAVY,spaceAfter=18))
styles.add(ParagraphStyle(name='Deck',fontName='Helvetica',fontSize=11,leading=16,textColor=MUTED,spaceAfter=10))
styles.add(ParagraphStyle(name='Section',fontName='Helvetica-Bold',fontSize=16,leading=21,textColor=NAVY,spaceBefore=18,spaceAfter=10,keepWithNext=True))
styles.add(ParagraphStyle(name='Subsection',fontName='Helvetica-Bold',fontSize=11.5,leading=16,textColor=TEAL,spaceBefore=10,spaceAfter=6,keepWithNext=True))
styles.add(ParagraphStyle(name='Copy',fontName='Helvetica',fontSize=10,leading=14.5,textColor=NAVY,spaceAfter=8,splitLongWords=True))
styles.add(ParagraphStyle(name='BulletCopy',parent=styles['Copy'],leftIndent=12,firstLineIndent=-9,spaceAfter=5))
styles.add(ParagraphStyle(name='QuoteCopy',parent=styles['Copy'],leftIndent=14,rightIndent=12,textColor=TEAL,spaceBefore=5,spaceAfter=10))
styles.add(ParagraphStyle(name='Cell',parent=styles['Copy'],fontSize=8.8,leading=12,spaceAfter=0))
styles.add(ParagraphStyle(name='CellHead',parent=styles['Cell'],fontName='Helvetica-Bold',textColor=colors.white))
styles.add(ParagraphStyle(name='Reference',parent=styles['Copy'],fontSize=9,leading=12.5,spaceAfter=9))


def inline(s, reference=False):
    s=html.escape(s,quote=False)
    s=re.sub(r'\[([^\]]+)\]\((https?://[^)]+)\)',lambda m:f'<link href="{html.escape(m.group(2),quote=True)}" color="#16746F"><u>{m.group(1)}</u></link>',s)
    s=re.sub(r'`([^`]+)`',r'<font name="Courier" size="9">\1</font>',s)
    s=re.sub(r'\*\*([^*]+)\*\*',r'<b>\1</b>',s)
    if reference:
        m=re.match(r'\[([RADU]\d+)\]',s)
        if m: s=f'<a name="ref-{m.group(1)}"/>'+s
    s=re.sub(r'\[([RADU]\d+)\]',lambda m:f'<link href="#ref-{m.group(1)}" color="#16746F">[{m.group(1)}]</link>',s)
    return s

class ReportDoc(BaseDocTemplate):
    def afterFlowable(self,flowable):
        if isinstance(flowable,Paragraph) and flowable.style.name=='Section':
            text=flowable.getPlainText()
            self.notify('TOCEntry',(0,text,self.page))
            key='section-'+str(self.seq.nextf('section'))
            self.canv.bookmarkPage(key)
            self.canv.addOutlineEntry(text,key,0)


def page_chrome(canvas,doc):
    canvas.saveState()
    canvas.setFillColor(NAVY)
    canvas.rect(MARGIN,PAGE_H-31,28,3,fill=1,stroke=0)
    canvas.setFont('Helvetica',8)
    canvas.setFillColor(MUTED)
    canvas.drawString(MARGIN+36,PAGE_H-31,'RESOURCE-LEVEL SECURITY FORECASTING')
    canvas.setStrokeColor(LINE)
    canvas.line(MARGIN,37,PAGE_W-MARGIN,37)
    canvas.setFont('Helvetica',8)
    canvas.drawString(MARGIN,24,'Research and design | 16 October 2026 | Synthetic examples identified')
    canvas.drawRightString(PAGE_W-MARGIN,24,str(doc.page))
    canvas.restoreState()

lines=(ROOT/'Research_Report.md').read_text().splitlines()
story=[];i=0;cover=True;toc_added=False
while i<len(lines):
    line=lines[i].strip()
    if not line:
        i+=1;continue
    if line.startswith('# '):
        story.append(Spacer(1,34))
        story.append(Paragraph(inline(line[2:]),styles['ReportTitle']));i+=1;continue
    if line.startswith('## '):
        title=line[3:]
        if title=='Executive finding':
            story.append(Paragraph(title,styles['Subsection']))
        else:
            if not toc_added:
                story.append(PageBreak())
                story.append(Paragraph('Reading map',styles['ReportTitle']))
                toc=TableOfContents()
                toc.levelStyles=[ParagraphStyle(name='TOC',fontName='Helvetica',fontSize=10,leading=16,textColor=NAVY,spaceBefore=5,leftIndent=0,firstLineIndent=0)]
                story.append(toc)
                story.append(Spacer(1,18))
                story.append(Paragraph('The main report covers the completed research/design task. Appendix A compares the original studies with the proposed adaptation. Appendix B provides clickable source references. The runnable synthetic demonstration and audit record are supplied separately.',styles['Copy']))
                story.append(PageBreak());toc_added=True
            elif title.startswith('Appendix') or title.startswith('13.'):
                story.append(PageBreak())
            story.append(Paragraph(inline(title),styles['Section']))
        i+=1;continue
    if line.startswith('### '):
        story.append(Paragraph(inline(line[4:]),styles['Subsection']));i+=1;continue
    if line.startswith('|'):
        rows=[]
        while i<len(lines) and lines[i].strip().startswith('|'):
            cells=[c.strip() for c in lines[i].strip().strip('|').split('|')]
            if not all(re.fullmatch(r'[: -]+',c) for c in cells): rows.append(cells)
            i+=1
        n=len(rows[0]); ratios={3:[.23,.37,.40],4:[.39,.19,.20,.22]}.get(n,[1/n]*n)
        if 'Synthetic case' in rows[0][0]:ratios=[.43,.19,.19,.19]
        if 'Reference'==rows[0][0]:ratios=[.25,.34,.41]
        data=[[Paragraph(inline(c),styles['CellHead'] if j==0 else styles['Cell']) for c in row] for j,row in enumerate(rows)]
        t=Table(data,colWidths=[WIDTH*r for r in ratios],repeatRows=1,hAlign='LEFT',splitByRow=1)
        t.setStyle(TableStyle([
            ('BACKGROUND',(0,0),(-1,0),NAVY),('VALIGN',(0,0),(-1,-1),'TOP'),
            ('LEFTPADDING',(0,0),(-1,-1),8),('RIGHTPADDING',(0,0),(-1,-1),8),
            ('TOPPADDING',(0,0),(-1,-1),8),('BOTTOMPADDING',(0,0),(-1,-1),8),
            ('LINEBELOW',(0,0),(-1,0),.5,NAVY),('LINEBELOW',(0,1),(-1,-1),.35,LINE),
            ('ROWBACKGROUNDS',(0,1),(-1,-1),[colors.HexColor('#F1F6F7'),colors.white]),
        ]))
        story.extend([t,Spacer(1,11)]);continue
    is_list=bool(re.match(r'^(?:- |\d+\. )',line))
    if is_list:
        text=re.sub(r'^- ','&#8226; ',line)
        story.append(Paragraph(inline(text).replace('&amp;#8226;','&#8226;'),styles['BulletCopy']));i+=1;continue
    if line.startswith('> '):
        story.append(Paragraph(inline(line[2:]),styles['QuoteCopy']));i+=1;continue
    parts=[line];i+=1
    while i<len(lines) and lines[i].strip() and not re.match(r'^(#|\||>|- |\d+\. )',lines[i].strip()):
        parts.append(lines[i].strip());i+=1
    text=' '.join(parts)
    is_ref=bool(re.match(r'^\[[RADU]\d+\]',text))
    style=styles['Reference'] if is_ref else (styles['Deck'] if not toc_added and not text.startswith('**') else styles['Copy'])
    story.append(Paragraph(inline(text,reference=is_ref),style))

doc=ReportDoc(str(ROOT/'Research_Report.pdf'),pagesize=A4,rightMargin=MARGIN,leftMargin=MARGIN,topMargin=52,bottomMargin=51,title='Forecasting Future Security Impact in Multi-Agent Systems',author='Prepared for Karim Abdallah with Codex assistance')
frame=Frame(MARGIN,51,WIDTH,PAGE_H-103,id='main',leftPadding=0,rightPadding=0,topPadding=0,bottomPadding=0)
doc.addPageTemplates(PageTemplate(id='Report',frames=frame,onPage=page_chrome))
doc.multiBuild(story)
print('PDF written:',ROOT/'Research_Report.pdf')
